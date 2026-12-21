"""Verify the matched recipe control matrix against the archived CS5 T6 mesh."""
import argparse
import json
from pathlib import Path
import numpy as np
from metrics import read_meshes,section,visible_fractions,topology,sliced_metrics,sha
from rectangular import check_layers

def cross_section(meshes,layout,name):
    x,y=layout['tiles'][name]
    return (*section(meshes,layout['oy']+y+12.517),layout['ox']+x)

CAPS=[[2,1,2],[1,1,1],[2,2,2]]
WALLS=[[0,1,1],[1,1,1],[0,0,0]]
RECIPES=[(c,w) for w in WALLS for c in CAPS]

def sliced_report(sliced,layout):
    """The --sliced check on its own: slice metrics, then every planned cap and wall layer of the nine
    recipes (rectangular.check_layers). Raises ValueError when the slice does not match."""
    report={'slice':sliced_metrics(sliced,layout)}
    check_layers(sliced,layout,[(3,.48,27)]*9,RECIPES)
    report['sliced_sha256']=sha(sliced)
    return report

def evaluate(model,sliced,reference):
    layout=json.loads(model.with_suffix('.layout.json').read_text())
    meshes=read_meshes(model)
    topology(meshes)
    ref_layout=json.loads(reference.with_suffix('.layout.json').read_text())
    ref_seg,ref_mat,ref_x=cross_section(read_meshes(reference),ref_layout,'T6')
    recipes=RECIPES
    report={'physical':'NOT_RUN','model_sha256':sha(model),'reference_sha256':sha(reference),'tiles':{}}
    def wall_mask(segments):
        z=segments[:,:,1].mean(axis=1)
        return ((z>1.080001)&(z<3.239999)).astype(int)
    for i,(cap,wall) in enumerate(recipes):
        name=f'T{i}'
        seg,mat,x=cross_section(meshes,layout,name)
        views={}
        for angle in (-55,-45,-30,-5,0,5,30,45,55):
            def view(s,m,start):
                return np.array(visible_fractions(s,m,start,angle,997,(7.019,16.019)))
            target=view(ref_seg,wall_mask(ref_seg),ref_x)
            shape=view(seg,wall_mask(seg),x)
            actual=view(seg,mat,x)
            if max(abs(shape-target))>.004:
                raise ValueError(f'{name} does not match reference geometry')
            if i==0 and max(abs(actual-view(ref_seg,ref_mat,ref_x)))>.004:
                raise ValueError('recipe candidate differs from CS5 T6')
            if angle==0 and actual[cap[-1]]<.998:
                raise ValueError(f'{name} wrong top material')
            if angle==45 and len(set(cap+wall))==1 and actual[cap[0]]<.998:
                raise ValueError(f'{name} single-ink control contaminated')
            views[angle]=actual.tolist()
        report['tiles'][name]=views
    if sliced:
        report.update(sliced_report(sliced,layout))
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('model',type=Path)
    p.add_argument('--sliced',type=Path)
    p.add_argument('--reference',type=Path,default=Path(__file__).resolve().parents[2]/
                   'research/colorshift/cs5-print/CS5.3mf')
    a=p.parse_args()
    print(json.dumps(evaluate(a.model,a.sliced,a.reference),indent=2))
