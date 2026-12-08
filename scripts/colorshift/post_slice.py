"""Measure tool identity and commanded extrusion per post, per layer."""
import argparse
import json
import math
import re
import sys
import zipfile
from pathlib import Path
import numpy as np
from metrics import sha,sliced_metrics
from mixed import clipped_fraction
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'research/colorshift'))
from segmented_layout import COUPONS,islands,end_filled


def evaluate(model,sliced,fill_ends=False):
    layout=json.loads(model.with_suffix('.layout.json').read_text())
    bounds=[]; spans=[]; expected=[]; ratios={}
    for i,s in enumerate(COUPONS):
        ox,oy=layout['tiles'][f'T{i}']
        sx,sy=layout['ox']+ox,layout['oy']+oy
        lo=len(bounds)
        rects=list(end_filled(s) if fill_ends and i==0 else islands(s))
        for x,y,w,d in rects:
            bounds.append((sx+x,sy+y,sx+x+w,sy+y+d))
        spans.append(slice(lo,len(bounds)))
        expected.append([0,1,1]*(s[-1]//3)+[2,1,2])
    bounds=np.array(bounds)
    areas=(bounds[:,2]-bounds[:,0])*(bounds[:,3]-bounds[:,1])
    dose=np.zeros((len(bounds),39,4))
    with zipfile.ZipFile(sliced) as z:
        lines=z.read('Metadata/plate_1.gcode').decode().splitlines()
        settings=json.loads(z.read('Metadata/project_settings.config'))
    filament_area=np.pi*(np.asarray(settings['filament_diameter'],float)/2)**2
    x=y=0.;k=-1;tool=None
    extra=np.zeros(3)
    floors=np.zeros((3,3,4))
    for line in lines:
        if line.startswith(';Z:'):
            k=round((float(line[3:])-1.08)/.08)-1
        if line in ('T0','T1','T2','T3'):
            tool=int(line[1:])
        if not line.startswith(('G1 ','G0 ')):
            continue
        vals={a:float(b) for a,b in re.findall(r'([XYE])(-?[\d.]+)',line.split(';')[0])}
        nx,ny=vals.get('X',x),vals.get('Y',y)
        if k>=-3 and tool is not None and vals.get('E',0)>0 and (x,y)!=(nx,ny):
            vol=vals['E']*filament_area[tool]
            for i,sl in enumerate(spans):
                px,py=layout['tiles'][f'T{i}']
                l=px+layout['ox'];b=py+layout['oy']
                tile_fraction=clipped_fraction(x,y,nx,ny,l,l+24,b,b+25)
                if tile_fraction==0:
                    continue
                if k<0:
                    floors[i,k+3,tool]+=vol*tile_fraction
                    continue
                inside=0.
                edges=bounds[sl]
                near=((edges[:,0]<=max(x,nx))&(edges[:,2]>=min(x,nx))&
                      (edges[:,1]<=max(y,ny))&(edges[:,3]>=min(y,ny)))
                for local in np.flatnonzero(near):
                    a,c,b1,d=edges[local]
                    f=clipped_fraction(x,y,nx,ny,a,b1,c,d)
                    if k<len(expected[i]):
                        dose[sl.start+local,k,tool]+=f*vol
                        inside+=f
                extra[i]+=max(0,tile_fraction-inside)*vol
        x,y=nx,ny
    for i,recipe in enumerate(expected):
        sl=spans[i]
        good=np.stack([dose[sl,k,material] for k,material in enumerate(recipe)],axis=1)
        total=dose[sl].sum(axis=2)[:,:len(recipe)]
        ideal=areas[sl,None]*.08
        ratio=good/ideal
        wrong=(total-good).sum()/max(total.sum(),1e-12)
        floor_fraction=[floors[i,k,t]/max(floors[i,k].sum(),1e-9) for k,t in enumerate([2,1,2])]
        ratios[f'T{i}']=dict(posts=sl.stop-sl.start,post_layers=int(ratio.size),
              minimum_volume_ratio=float(ratio.min()),median_volume_ratio=float(np.median(ratio)),
              worst_absolute_volume_error=float(np.max(abs(ratio-1))),wrong_tool_volume_fraction=float(wrong),
              stray_centerline_volume_mm3=extra[i],floor_correct_tool_fraction=floor_fraction,
              passes=bool(ratio.min()>=.75 and ratio.max()<=1.25 and wrong<.001
                          and min(floor_fraction)>.99 and extra[i]<.1))
    return dict(model_sha256=sha(model),sliced_sha256=sha(sliced),
                slice=sliced_metrics(sliced,layout),coupons=ratios)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('model',type=Path);p.add_argument('sliced',type=Path)
    p.add_argument('--fill-ends',action='store_true')
    a=p.parse_args(); report=evaluate(a.model,a.sliced,a.fill_ends)
    print(json.dumps(report,indent=2,allow_nan=False))
    sys.exit(int(not all(v['passes'] for v in report['coupons'].values())))
