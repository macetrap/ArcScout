"""Regenerate detector ONNX files from the original model checkpoints.

Run only on the verified checkpoints listed in SHA256SUMS. Training and export
tools are separate from the installed scouting program.
"""
from pathlib import Path
import os
import hashlib

root=Path(__file__).resolve().parent
os.environ.setdefault('YOLO_CONFIG_DIR',str(root/'settings'))
import torch
from torch import nn
from ultralytics.nn.tasks import DetectionModel
import ultralytics.nn.modules as m

allowed=[DetectionModel,m.block.C3k,m.Conv,m.Concat,m.block.PSABlock,m.DWConv,
         m.Bottleneck,m.C2PSA,m.block.Attention,m.SPPF,m.Detect,m.C3k2,
         nn.SiLU,nn.Sequential,nn.Upsample,nn.MaxPool2d,nn.ModuleList,
         nn.Conv2d,nn.Identity,nn.BatchNorm2d]

def export(path,arch,classes,width,height,limit,out):
    expected={name:digest for digest,name in (s.split() for s in (root/'SHA256SUMS').read_text().splitlines())}
    if hashlib.sha256(path.read_bytes()).hexdigest()!=expected[path.name]:
        raise ValueError('Please use the verified checkpoint for '+path.name)
    with torch.serialization.safe_globals(allowed):
        checkpoint=torch.load(path,weights_only=True,map_location='cpu')
    model=DetectionModel('yolo26'+arch+'.yaml',nc=classes,verbose=False)
    model.load_state_dict(checkpoint['model'].state_dict(),strict=True)
    model.eval().fuse(verbose=False)
    head=model.model[-1]
    head.export=True
    head.format='onnx'
    head.max_det=limit
    with torch.inference_mode():
        dummy=torch.zeros((1,3,height,width))
        print(out,model(dummy).shape)
        torch.onnx.export(model,dummy,str(root/out),opset_version=17,
                          input_names=['images'],output_names=['detections'],dynamo=False)

if __name__=='__main__':
    torch.set_num_threads(4)
    export(root/'fuel.pt','n',1,640,384,200,'fuel.onnx')
    export(root/'fuel-detector-fuel_yolo26s.pt','s',1,960,544,300,'fuel-detector-960.onnx')
    export(root/'det-v5-det_v5_main_yolo26l.pt','l',5,960,544,300,'det-v5-960.onnx')

