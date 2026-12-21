"""Prepare mixed precision ONNX inference. No changes to weights outside float conversion."""
from pathlib import Path
import onnx
from onnxruntime.transformers.float16 import convert_float_to_float16
import warnings
import os, sys
base=Path(__file__).resolve().parent
warnings.filterwarnings('ignore',category=UserWarning)
for name in sys.argv[1:] or ['fuel-detector-960','det-v5-960','digits']:
    source=base/(name+'.onnx')
    out=base/(name+'-half.onnx')
    mixed=convert_float_to_float16(onnx.load(str(source)),keep_io_types=True)
    available={i.name for i in [*mixed.graph.initializer,*mixed.graph.input]}|{''}
    nodes=list(mixed.graph.node)
    order=[]
    while nodes:
        done=[]
        for i,a in enumerate(nodes):
            if all(b in available for b in a.input):
                order.append(a)
                available.update(a.output)
                done.append(i)
        if not done:raise ValueError('Invalid graph')
        for i in reversed(done):nodes.pop(i)
    mixed.graph.ClearField('node')
    mixed.graph.node.extend(order)
    onnx.checker.check_model(mixed)
    onnx.save(mixed,str(out))
    print(name,source.stat().st_size,out.stat().st_size,flush=True)
