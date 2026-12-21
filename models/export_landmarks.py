"""Local ONNX export for Team Paradox's 2026 field keypoint model.
See the corresponding model card and AGPL-3.0.txt. This implements the
ConvNeXt-S feature pyramid and spatial expectation head for inference only.
"""
from pathlib import Path
import torch
import torch.nn as nn
import torch.nn.functional as F


class Landmarks(nn.Module):
    def __init__(self,state):
        super().__init__()
        self.w={k:t.detach().float() for k,t in state.items()}

    def forward(self,image):
        w=self.w
        def conv(x,key,stride=1,pad=0,groups=1):
            return F.conv2d(x,w[key+'.weight'],w.get(key+'.bias'),stride,pad,groups=groups)
        def affine(x,key):
            return F.linear(x,w[key+'.weight'],w[key+'.bias'])
        def norm(x,key):
            scale=w[key+'.weight']
            return F.layer_norm(x,scale.shape,scale,w[key+'.bias'],1.e-6)
        def spatial_norm(x,key):
            return norm(x.permute(0,2,3,1),key).permute(0,3,1,2)
        def smooth(x,key):
            z=conv(x,key+'.net.0',pad=1)
            base=key+'.net.1.'
            return F.gelu(F.batch_norm(z,w[base+'running_mean'],w[base+'running_var'],
                                       w[base+'weight'],w[base+'bias'],False))
        def up(x,factor):
            return F.interpolate(x,scale_factor=float(factor),mode='bilinear',align_corners=False)
        x=spatial_norm(conv(image,'backbone.stem_0',4),'backbone.stem_1')
        pyramid=[]
        for i,(n,width) in enumerate(zip((3,3,27,3),(96,192,384,768))):
            prefix=f'backbone.stages_{i}.'
            if i:
                x=conv(spatial_norm(x,prefix+'downsample.0'),prefix+'downsample.1',2)
            for j in range(n):
                key=prefix+f'blocks.{j}.'
                t=conv(x,key+'conv_dw',pad=3,groups=width).permute(0,2,3,1)
                t=norm(t,key+'norm')
                t=affine(F.gelu(affine(t,key+'mlp.fc1')),key+'mlp.fc2')
                x=x+(t*w[key+'gamma']).permute(0,3,1,2)
            pyramid.append(conv(x,'lat.'+str(i)))
        for i in (2,1,0):pyramid[i]=pyramid[i]+up(pyramid[i+1],2)
        layers=[]
        for i,v in enumerate(pyramid):
            t=smooth(v,'smooth.'+str(i))
            layers.append(up(t,2**i) if i else t)
        x=smooth(smooth(torch.cat(layers,1),'fuse.0'),'fuse.1')
        logits=conv(x,'hm_head')*w['log_temp'].clamp(-2.,2.).exp()
        weights=logits.flatten(2).softmax(-1)
        detail=weights@x.flatten(2).transpose(1,2)
        context=x.mean(dim=(-2,-1)).unsqueeze(1)
        vis=affine(F.gelu(affine(detail,'vis_local')+affine(context,'vis_global')),'vis_cls.2')
        # Return normalized center coordinates, visibility and peak confidence.
        prob=weights.reshape(1,55,128,256)
        px=(prob.sum(2)*((torch.arange(256)+.5)/256.)).sum(-1,keepdim=True)
        py=(prob.sum(3)*((torch.arange(128)+.5)/128.)).sum(-1,keepdim=True)
        return torch.cat([px,py,torch.sigmoid(vis),weights.amax(-1,keepdim=True)],dim=-1)


if __name__=='__main__':
    torch.set_num_threads(2)
    root=Path(__file__).resolve().parent
    saved=torch.load(root/'field_keypoints_2026.pt',map_location='cpu',weights_only=True,mmap=True)
    assert saved['config']['input_hw']==[512,1024]
    model=Landmarks(saved['ema_state_dict']).eval()
    x=torch.zeros(1,3,512,1024)
    with torch.inference_mode():
        torch.onnx.export(model,x,str(root/'landmarks.onnx'),opset_version=17,
                          input_names=['image'],output_names=['field'],dynamo=False)
    print('Exported', (root/'landmarks.onnx').stat().st_size)

