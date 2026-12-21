"""Local desktop service for ArcScout. Only accepts videos from its own session."""
import json, secrets, sys, threading, tempfile, re, webbrowser, ipaddress, math, traceback, os
os.environ.setdefault('OPENBLAS_NUM_THREADS','1')
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from field import scan, solve
from vision import analyze, FuelNet, ROOT, suggestions, preview_fuel

from session import Session, check_view, VIDEO_ID, CHUNK_SIZE, byte_range, PRACTICE
from recognition import parse_roster,release_optional
import gzip

from fusion import fuse

# One shared inference session per model. Each model serializes its own runs.
network=None
network_lock=threading.Lock()

def get_model():
    global network
    with network_lock:
        if network is None:
            network=FuelNet()
        return network


def run_job(cfg):
    try:
        views=[]
        release_optional()
        files=cfg['views']
        for i,v in enumerate(files):
            def report(fr,fps):
                with session.lock:
                    session.state.update(progress=(i+fr)/len(files),camera=i,fps=round(fps,1),
                        stage='Tracking flights' if fr>=.72 else 'Reading frames')
            report(0,0)
            path=ROOT/(cfg['sample']+str(i)+'.mp4') if cfg['demo'] else session.videos[cfg['sources'][i]['id']][0]
            views.append(analyze(path,v,cfg['mode'],get_model(),report,session.stop.is_set,compact=True))
        if session.stop.is_set():
            raise InterruptedError()
        result={'views':views,'events':fuse(views)}
        with session.lock:
            session.result=result
            session.state.update(status='done',progress=1)
    except InterruptedError:
        with session.lock:session.state.update(status='cancelled')
    except Exception as exc:
        traceback.print_exc()
        msg=str(exc)
        if isinstance(exc,MemoryError) or 'Insufficient memory' in msg or 'allocate memory' in msg.lower():
            msg='The PC ran out of memory. Close unused programs or use Fast with a shorter clip.'
        with session.lock:session.state.update(status='error',message=msg)


token=secrets.token_urlsafe(24)
class ScoutServer(ThreadingHTTPServer):
    allowed_subnet=None
    def verify_request(self,request,client_address):
        return self.allowed_subnet is None or ipaddress.ip_address(client_address[0]) in self.allowed_subnet


class Handler(BaseHTTPRequestHandler):
    timeout=90
    def log_message(self,*args):pass
    def headers_for(self,kind,length,status,extra=None):
        self.send_response(status)
        self.send_header('Content-Type',kind)
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Length',str(length))
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Cross-Origin-Resource-Policy','same-origin')
        self.send_header('Content-Security-Policy',"default-src 'self'; base-uri 'none'; object-src 'none'; media-src 'self' blob:; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
        for k,v in (extra or {}).items():
            self.send_header(k,v)
        self.end_headers()
    def reply(self,body,kind='application/json',status=200,extra=None):
        if not isinstance(body,bytes):
            body=json.dumps(body,separators=(',',':'),allow_nan=False).encode()
        if len(body)>20000 and 'gzip' in self.headers.get('Accept-Encoding','') and kind.startswith(('application/json','text/')):
            body=gzip.compress(body,compresslevel=1)
            extra=dict(extra or {},**{'Content-Encoding':'gzip'})
        self.headers_for(kind,len(body),status,extra)
        if self.command!='HEAD':
            try:self.wfile.write(body)
            except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):pass
    def route(self):
        p=urlsplit(self.path).path
        if self.headers.get('Host')!=address or not p.startswith('/'+token+'/'):return None
        return p[len(token)+2:]
    def video(self,path,kind):
        # Safari requests tiny byte ranges before seeking. Stream without
        # loading an entire recording into RAM or exposing its original filename.
        with path.open('rb') as stream:
            size=path.stat().st_size
            request=self.headers.get('Range')
            try:
                start,end=byte_range(request,size)
            except ValueError:
                return self.reply(b'',kind,416,{'Content-Range':f'bytes */{size}'})
            extra={'Accept-Ranges':'bytes'}
            if request:extra['Content-Range']=f'bytes {start}-{end}/{size}'
            remaining=end-start+1
            self.headers_for(kind,remaining,206 if request else 200,extra)
            if self.command=='HEAD':return
            stream.seek(start)
            try:
                while remaining:
                    block=stream.read(min(remaining,256*1024))
                    if not block:break
                    self.wfile.write(block)
                    remaining-=len(block)
            except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError,TimeoutError):pass
    def do_HEAD(self):
        self.do_GET()
    def do_GET(self):
        item=self.route()
        if item=='status':return self.reply(session.snapshot())
        if item=='session':return self.reply(session.snapshot(True))
        if item and item.startswith('result/'):
            with session.lock:
                result=session.result if item[7:]==session.state['id'] else None
            if result is not None:return self.reply(result)
            return self.reply({'message':'This match has been replaced.'},status=409)
        if item and re.fullmatch('video/'+VIDEO_ID,item):
            with session.lock:
                found=session.videos.get(item[6:])
            if found:return self.video(*found)
        if item in {f'{name}{i}.mp4' for name,n in PRACTICE.items() for i in range(n)}:
            return self.video(ROOT/item,'video/mp4')
        if item in ('','index.html','style.css','app.js','share.js','tools.js','review.js','timeline.js') or item in {k+'.json' for k in PRACTICE}:
            file=ROOT/(item or 'index.html')
            kind={'.js':'text/javascript; charset=utf-8','.html':'text/html; charset=utf-8','.css':'text/css','.json':'application/json'}[file.suffix]
            if file.is_file():return self.reply(file.read_bytes(),kind)
        self.reply({},status=404)
    def do_POST(self):
        item=self.route()
        if not item or self.headers.get('Origin')!='http://'+address or self.headers.get('X-ArcScout')!='1':
            return self.reply({},status=403)
        try:
            size=int(self.headers.get('Content-Length','0'))
            if item in ('scan/welded','scan/andymark') and 0<size<24000000:
                return self.reply(scan(self.rfile.read(size),item.split('/')[-1]))
            if item=='corners' and 0<size<4000:
                a=json.loads(self.rfile.read(size))
                return self.reply(solve(a['layout'],a['w'],a['h'],points=a['points'],left=a['left']))
            if item=='suggest' and 0<size<8000000:
                roster=parse_roster(json.loads(self.headers.get('X-Arc-Roster','{}')))
                with_banner=self.headers.get('X-Arc-Scoreboard')=='1'
                return self.reply(suggestions(self.rfile.read(size),roster,with_banner=with_banner))
            if item=='fuel' and 0<size<18000000:
                cfg=json.loads(self.headers.get('X-Arc-Settings','{}'))
                cfg.update(start=0,length=10,robots=[])
                check_view(cfg,False)
                return self.reply(preview_fuel(self.rfile.read(size),cfg,get_model()))
            if item=='cancel' and size<=100:
                job=self.rfile.read(size).decode()
                with session.lock:
                    if job==session.state['id'] and session.state['status']=='running':
                        session.stop.set()
                return self.reply({})
            m=re.fullmatch('upload/('+VIDEO_ID+r')/(\d{1,12})/(\d{1,12})',item)
            if m and 0<size<=CHUNK_SIZE:
                ident,offset,total=m.groups()
                data=self.rfile.read(size)
                if len(data)!=size:raise ValueError('Transfer interrupted. Please retry.')
                count=session.receive(ident,int(offset),int(total),self.headers.get_content_type(),data)
                return self.reply({'received':count})
            if item in ('start','share') and 0<size<1500000:
                cfg=session.begin(json.loads(self.rfile.read(size)),item=='start')
                if item=='start':
                    threading.Thread(target=run_job,args=(cfg,),daemon=True).start()
                return self.reply(session.snapshot())
            if item=='review' and 0<size<12000000:
                return self.reply({'revision':session.review(json.loads(self.rfile.read(size)))})
            self.reply({'message':'Unknown operation or invalid request size.'},status=400)
        except RuntimeError as ex:self.reply(dict(message=str(ex)),status=409)
        except Exception as ex:self.reply(dict(message=str(ex)),status=400)


if __name__=='__main__':
    phone_mode='--phone' in sys.argv
    host,subnet='127.0.0.1',None
    if phone_mode:
        from phone import private_interface,make_page
        host,subnet=private_interface()
    with tempfile.TemporaryDirectory(prefix='ArcScout-') as tempdir,ScoutServer((host,0),Handler) as server:
        session=Session(tempdir,phone_mode)
        server.allowed_subnet=subnet
        address=host+':'+str(server.server_port)
        url='http://'+address+'/'+token+'/'
        print('ArcScout is running. Keep this window open. Press Ctrl+C to exit.\n'+url,flush=True)
        page=url
        if phone_mode:
            page=make_page(tempdir,url)
            print('Phone access is enabled on your local subnet for two hours. Keep this link private.',flush=True)
            timer=threading.Timer(7200,server.shutdown)
            timer.daemon=True
            timer.start()
        if '--no-browser' not in sys.argv:webbrowser.open(page)
        try:server.serve_forever()
        except KeyboardInterrupt:pass
        finally:
            session.stop.set()
            if phone_mode:timer.cancel()


