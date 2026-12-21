"""Offline conversion of TeamParadox/parallax-team-number-reader S1 for CPU scoring.
Architecture from the PARSeq paper, 32x128, 12 encoder layers, 1 two-stream decoder.
The graph returns digit log probabilities for up to six whole team numbers at once.
"""
from pathlib import Path
from math import sqrt
import torch
from torch import nn
import torch.nn.functional as F

class TeamDigits(nn.Module):
    def __init__(self,weights):
        super().__init__()
        self.weights={k:v.detach().float() for k,v in weights.items()}

    def forward(self, image, choices):
        w=self.weights
        def norm(value,name):
            return F.layer_norm(value,(384,),w[name+'.weight'],w[name+'.bias'],1e-6 if name.startswith('encoder') else 1e-5)
        def linear(value,name):
            return F.linear(value,w[name+'.weight'],w[name+'.bias'])
        def heads(v,n):
            return v.reshape(v.shape[0],v.shape[1],n,384//n).transpose(1,2)
        def attention(q,k,v,count,causal=False):
            q,k,v=[heads(a,count) for a in (q,k,v)]
            logits=(q @ k.transpose(2,3))*(count/384)**.5
            if causal:
                logits=logits+torch.triu(torch.full((7,7),-1.e4),diagonal=1)
            value=logits.softmax(dim=-1)@v
            return value.transpose(1,2).reshape(value.shape[0],value.shape[2],384)
        prefix='encoder.patch_embed.proj'
        patches=F.conv2d(image,w[prefix+'.weight'],w[prefix+'.bias'],stride=(4,8))
        memory=patches.flatten(2).transpose(1,2)+w['encoder.pos_embed']
        for i in range(12):
            p=f'encoder.blocks.{i}.'
            x=norm(memory,p+'norm1')
            q,k,v=linear(x,p+'attn.qkv').chunk(3,-1)
            memory=memory+linear(attention(q,k,v,6),p+'attn.proj')
            x=norm(memory,p+'norm2')
            memory=memory+linear(F.gelu(linear(x,p+'mlp.fc1')),p+'mlp.fc2')
        memory=norm(memory,'encoder.norm')
        positions=w['pos_queries']
        targets=F.embedding(choices,w['text_embed.embedding.weight'])*sqrt(384)
        context=torch.cat((targets[:,:1],targets[:,1:]+positions[:,:6]),dim=1)
        p='decoder.layers.0.'
        def attend(x,y,key):
            name=p+key+'_attn.'
            prior=w[name+'in_proj_weight'].chunk(3,0)
            bias=w[name+'in_proj_bias'].chunk(3,0)
            q,k,v=[F.linear(a,b,c) for a,b,c in zip((x,y,y),prior,bias)]
            return linear(attention(q,k,v,12,key=='self'),name+'out_proj')
        x=positions+attend(norm(positions,p+'norm_q'),norm(context,p+'norm_c'),'self')
        x=x+attend(norm(x,p+'norm1'),memory,'cross')
        x=x+linear(F.gelu(linear(norm(x,p+'norm2'),p+'linear1')),p+'linear2')
        return linear(norm(x,'decoder.norm'),'head').log_softmax(-1)

if __name__=='__main__':
    torch.set_num_threads(3)
    path=Path(__file__).resolve().parent
    checkpoint=torch.load(next(path.glob('*s1_digits.pt')),weights_only=True,map_location='cpu')
    model=TeamDigits(checkpoint['state_dict']).eval()
    args=(torch.zeros(1,3,32,128),torch.zeros(6,7,dtype=torch.long))
    with torch.inference_mode():
        torch.onnx.export(model,args,str(path/'digits.onnx'),input_names=['image','choices'],
                          output_names=['log_probs'],dynamo=False,opset_version=17)

