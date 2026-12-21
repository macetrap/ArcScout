"""Explicit, temporary access from the PC's own private IPv4 network."""
import base64
import ipaddress
import os
from pathlib import Path
import subprocess
import cv2 as cv

PRIVATE = [ipaddress.ip_network(s) for s in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')]

def private_interface():
    route=Path(os.environ['SystemRoot'])/'System32'/'route.exe'
    rows=subprocess.check_output([str(route),'print','-4']).decode('ascii','ignore').splitlines()
    options=[]
    for row in rows:
        parts=row.split()
        if len(parts)!=5 or parts[:2]!=['0.0.0.0','0.0.0.0']:continue
        ip=ipaddress.IPv4Address(parts[3])
        if any(ip in r for r in PRIVATE):options.append((int(parts[-1]),ip))
    for _,ip in sorted(options):
        nets=[]
        for row in rows:
            parts=row.split()
            if len(parts)!=5 or parts[-2]!=str(ip):continue
            try:net=ipaddress.IPv4Network((parts[0],parts[1]))
            except ValueError:continue
            if 8<=net.prefixlen<=30 and ip in net and any(net.subnet_of(r) for r in PRIVATE):
                nets.append(net)
        if nets:return str(ip),max(nets,key=lambda n:n.prefixlen)
    raise RuntimeError("Connect the PC to your trusted home network and relaunch phone mode.")

def qr_image(url):
    # A particular token can produce an awkward QR mask. Check our own
    # rendering before displaying it. Changing correction level or version
    # changes the pattern without changing the URL or the session.
    reader=cv.QRCodeDetector()
    for level,version in ((cv.QRCodeEncoder_CORRECT_LEVEL_M,0),
                          (cv.QRCodeEncoder_CORRECT_LEVEL_Q,0),
                          (cv.QRCodeEncoder_CORRECT_LEVEL_L,0),
                          (cv.QRCodeEncoder_CORRECT_LEVEL_M,6)):
        options=cv.QRCodeEncoder_Params()
        options.correction_level=level
        options.version=version
        code=cv.QRCodeEncoder_create(options).encode(url)
        code=cv.copyMakeBorder(code,4,4,4,4,cv.BORDER_CONSTANT,value=255)
        image=cv.resize(code,None,fx=10,fy=10,interpolation=cv.INTER_NEAREST)
        try:
            if reader.detectAndDecode(image)[0]==url:return image
        except cv.error:pass
    # The page also contains a plain link for entering by hand.
    return image

def make_page(folder,url):
    img=base64.b64encode(cv.imencode('.png',qr_image(url))[1]).decode('ascii')
    page=Path(folder)/'ArcScout-pair.html'
    page.write_text('''<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="referrer" content="no-referrer"><title>ArcScout | Connect your phone</title>
<style>
body{background:#0d1114;color:#eef4f4;font:17px/1.5 "Segoe UI",sans-serif;text-align:center;margin:5vh auto;padding:0 22px;max-width:610px}
strong{color:#c4fa68;letter-spacing:2px;font-size:14px}h1{letter-spacing:-1px;margin:12px auto;font-size:32px}
p{margin:12px auto}img{width:min(280px,65vw);border-radius:12px;image-rendering:pixelated;margin:10px}
a{display:inline-block;background:#c4fa68;color:#131c20;font-weight:600;padding:10px 24px;border-radius:9px;text-decoration:none}
code{display:block;background:#1b2329;color:#d4edff;overflow-wrap:anywhere;padding:12px;font-size:14px;border-radius:8px}
small{display:block;color:#acbbc6;margin-top:16px}
</style><strong>ARCSCOUT &nbsp; / &nbsp; PHONE ACCESS</strong>
<h1>Scan to open ArcScout</h1>
<p>Connect your iPhone to the same home network as this PC. Scan the code with Camera and tap the link.</p>
<img alt="Session QR code" src="data:image/png;base64,'''+img+'''">
<p><a href="'''+url+'''" target="_blank" rel="noreferrer">Open ArcScout on this PC</a></p>
<p>Open videos on either device. Choose <b>Share setup</b> to continue on the other, or analyze and review the results together.</p>
<code>'''+url+'''</code>
<p>Keep the PC awake and the terminal open. Press Ctrl+C in the terminal to end the session.</p>
<small>Anyone on this subnet with the link can use this session. Keep it private. The connection uses unencrypted HTTP. Access expires after two hours. Closing this browser tab alone does not stop it.</small></html>''',encoding='utf-8')
    return page.as_uri()
