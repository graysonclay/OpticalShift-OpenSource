"""CS5 independent exported mesh and sliced track checks."""
import argparse
import json
import math
import re
import sys
import zipfile
from pathlib import Path

import numpy as np
from metrics import read_meshes, section, sha, sliced_metrics, topology, visible_fractions
from rectangular import check_layers

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'research/colorshift'))
from shape_search import ANGLES, Shape, finalists, search


def widths_at_midline(path, layout, shapes):
    """Infer deposited width from extrusion per length for long tracks across tile centers."""
    result = {}
    x=y=z=0.
    with zipfile.ZipFile(path) as archive:
        lines = archive.read('Metadata/plate_1.gcode').decode().splitlines()
        settings=json.loads(archive.read('Metadata/project_settings.config'))
    diameters=list(map(float,settings['filament_diameter']))
    tool=None
    for line in lines:
        if line.startswith(';Z:'):
            z=float(line[3:])
        if re.fullmatch(r'T[0-3]',line):
            tool=int(line[1:])
        if not line.startswith(('G1 ','G0 ')):
            continue
        values={k:float(v) for k,v in re.findall(r'([XYE])(-?[\d.]+)',line.split(';')[0])}
        nx,ny=values.get('X',x),values.get('Y',y)
        if z>1.08 and abs(ny-y)>2 and abs(nx-x)<.01 and values.get('E',0)>0 and tool is not None:
            width=values['E']*math.pi*(diameters[tool]/2)**2/(abs(ny-y)*.08)+.08*(1-math.pi/4)
            for i,s in enumerate(shapes):
                tx,ty=layout['tiles'][f'T{i}']
                xx=x-layout['ox']-tx
                yy=layout['oy']+ty+12.513
                if 0 < xx < 24 and min(y,ny)<yy<max(y,ny):
                    k=round((z-1.08)/.08)-1
                    result.setdefault((i,int(xx/s.pitch),k),[]).append((xx-width/2,xx+width/2))
        x,y=nx,ny
    return result


def sliced_report(sliced,layout,shapes):
    """The --sliced check on its own: slice metrics, the central portion of every layer of each tooth
    (rectangular.check_layers), and each tooth's deposited width against its shape, layer by layer. Returns
    (report entries, {tile: width entries}); raises ValueError when the slice does not match."""
    report={'slice':sliced_metrics(sliced,layout),'slice_sha256':sha(sliced)}
    # Central portion present in every layer of each tooth.
    check_layers(sliced,layout,[(s.pitch,min(s.width(k) for k in range(s.layers+1)),s.layers) for s in shapes])
    widths=widths_at_midline(sliced,layout,shapes)
    tiles={}
    for i,s in enumerate(shapes):
        name=f'T{i}'
        errors=[]
        for tooth in range(round(24/s.pitch)):
            for k in range(s.layers+3):
                tracks=widths.get((i,tooth,k),[])
                if not tracks:
                    raise ValueError(f'{name} rib {tooth} layer {k}: no midline track')
                actual=max(t[1] for t in tracks)-min(t[0] for t in tracks)
                errors.append(abs(actual-(s.width(k)+s.width(k+1))/2))
        tiles[name]={'max_width_error_mm':round(max(errors),4),
                     'p95_width_error_mm':round(float(np.percentile(errors,95)),4)}
        if max(errors)>.12:
            raise ValueError(f'{name} track envelope error {max(errors):.3f} mm')
    return report,tiles


def evaluate(model,sliced):
    layout=json.loads(model.with_suffix('.layout.json').read_text())
    meshes=read_meshes(model)
    topology(meshes)
    shapes=finalists(search())
    report={'model_sha256':sha(model),'physical':'NOT_RUN','tiles':{}}
    if sliced:
        entries,slice_tiles=sliced_report(sliced,layout,shapes)
        report.update(entries)
    for i,s in enumerate(shapes):
        name=f'T{i}'
        tx,ty=layout['tiles'][name]
        seg,tools=section(meshes,layout['oy']+ty+12.517)
        mid_z=seg[:,:,1].mean(axis=1)
        wall=((mid_z>1.08+1e-6)&(mid_z<1.08+s.layers*.08-1e-6)).astype(int)
        observed={}
        for angle in sorted(set(ANGLES)|{-a for a in ANGLES}):
            footprint=(7.017,7.017+3*s.pitch)
            fraction=visible_fractions(seg,wall,layout['ox']+tx,angle,601,footprint)[1]
            if abs(fraction-s.shares([angle])[0])>.014:
                raise ValueError(f'{name} at {angle}: wall visibility disagrees with mesh')
            obs=visible_fractions(seg,tools,layout['ox']+tx,angle,601,footprint)
            if abs(angle)==45 and min(obs[:2])<.12:
                raise ValueError(f'{name}: mixed ingredients lost')
            observed[angle]=round(fraction,4)
        entry={'shape':vars(s),'mesh_wall_fraction':observed,
               'shaded_floor_fraction':{a:s.shaded_floor(a) for a in (15,30,45)}}
        if s.family=='flare':
            # Sensitivity scenario only. Perturb stem and cap widths independently
            # and move the wall/cap boundary by up to one printed layer.
            trials = [Shape('flare',s.pitch,s.stem+dw,s.change+dc-dw,s.layers+dz)
                      for dw in (-.05,0,.05) for dc in (-.05,0,.05) for dz in (-1,0,1)]
            entry['sensitivity_min_max'] = {}
            for angle in (5,10,30,45,55):
                values = [trial.shares([angle])[0] for trial in trials]
                entry['sensitivity_min_max'][angle] = [min(values),max(values)]
        if sliced:
            entry.update(slice_tiles[name])
        report['tiles'][name]=entry
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model',type=Path)
    parser.add_argument('--sliced',type=Path)
    args=parser.parse_args()
    print(json.dumps(evaluate(args.model,args.sliced),indent=2))
