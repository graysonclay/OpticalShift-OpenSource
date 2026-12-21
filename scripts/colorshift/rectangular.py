"""Check CS3 across the ridges in the exported mesh and deposited material."""
import argparse
import json
import re
import zipfile
from pathlib import Path
from metrics import read_meshes, section, sha, sliced_metrics, topology, visible_fractions
from mixed import clipped_fraction


def evaluate(model, layout, sliced, variants=None):
    meshes = read_meshes(model)
    topology(meshes)
    tiles = {}
    for i in range(9):
        name = f'T{i}'
        tx, ty = layout['tiles'][name]
        x = layout['ox'] + tx
        segments, tools = section(meshes, layout['oy'] + ty + 12.517)
        bins = [visible_fractions(segments, tools, x, 0, 20, (6+j/4, 6+(j+1)/4)) for j in range(48)]
        # Along each 0.25 mm strip, look for an exposed non-yellow tool.
        leakage = max(1-b[2] for b in bins)
        sides = [visible_fractions(segments, tools, x, a) for a in (-45,45)]
        tiles[name] = dict(worst_front_strip_non_yellow=leakage, side_CMYK_miss=sides)
        if variants and i < 8:
            # Independent mesh check. Use three whole periods to avoid boundary bias.
            pitch = variants[i][0]
            for angle in (-45,-30,-5,0,5,30,45):
                observed = visible_fractions(segments, tools, x, angle, 720,
                                             (7.017,7.017+3*pitch))
                result = expected_cmyk(*variants[i], angle)
                if max(abs(a-b) for a,b in zip(observed,result)) > .03:
                    raise ValueError(f'{name} {angle}° disagrees with projected material coverage')
        if i == 8:
            if leakage < .5:
                raise ValueError('triangle no longer exposes contrasting bands')
        elif leakage > .01 or any(min(s[0], s[1]) < .08 or sum(s[:2]) < .39 for s in sides):
            raise ValueError(f'{name} front stripe or insufficient angled C/M visibility')
    report = dict(model_sha256=sha(model), tiles=tiles, physical='NOT_RUN')
    if sliced:
        report.update(sliced_report(sliced, layout, variants))
    return report


def sliced_report(sliced, layout, variants=None):
    """The --sliced check on its own: slice metrics, then every planned layer of every rib and floor
    (check_layers). Raises ValueError when the slice does not match."""
    report = {'slice': sliced_metrics(sliced, layout), 'slice_sha256': sha(sliced)}
    check_layers(sliced, layout, variants)
    return report


def expected_cmyk(pitch, width, layers, angle):
    import math
    t = math.tan(math.radians(abs(angle)))
    gap = pitch-width
    fractions = [0.,0.,1.,0.]
    for k,tool in enumerate([2,1,2]+[1,1,0]*(layers//3)):
        span = (min(gap,(k+1)*.08*t)-min(gap,k*.08*t))/pitch
        fractions[tool] += span
        fractions[2] -= span
    return fractions


def check_layers(path, layout, variants=None, recipes=None):
    # For each rib and adjacent floor, sample positive extrusion through the
    # central Y band. Require all scheduled layers and both recipe ingredients.
    import numpy as np
    regions = []
    warm = [2, 1, 2]
    for i in range(len(variants) if variants else 8):
        tx, ty = layout['tiles'][f'T{i}']
        rib = (.8, 1.2, 1.6, 2.)[i%4]
        walls = 24 if i < 4 else 36
        pitch = 4
        if variants:
            pitch, rib, walls = variants[i]
        cap,wall = recipes[i] if recipes else (warm,[0,1,1])
        for tooth in range(round(24/pitch)):
            center = layout['ox'] + tx + pitch*(tooth+.5)
            for offset, half, recipe in [(0, rib/2, cap+wall*(walls//3)+cap),
                                         (-(pitch+rib)/4, (pitch-rib)/4, cap)]:
                xx = center+offset
                yy = layout['oy']+ty
                regions.append((xx-half+.03,xx+half-.03,yy+8,yy+17,recipe,np.zeros((42,4))))
    with zipfile.ZipFile(path) as z:
        lines = z.read('Metadata/plate_1.gcode').decode().splitlines()
    x=y=0.
    layer=-1
    tool=None
    for line in lines:
        if line.startswith(';Z:'):
            layer=round((float(line[3:])-.84)/.08)-1
        if line in ('T0','T1','T2','T3'):
            tool=int(line[1])
        if not line.startswith(('G0 ','G1 ')):
            continue
        fields={k:float(v) for k,v in re.findall(r'([XYE])(-?[\d.]+)',line.split(';')[0])}
        nx,ny=fields.get('X',x),fields.get('Y',y)
        if 0<=layer<42 and fields.get('E',0)>0 and tool is not None and (x,y)!=(nx,ny):
            for l,r,b,t,_,dose in regions:
                if max(y,ny)<b or min(y,ny)>t or max(x,nx)<l or min(x,nx)>r:
                    continue
                dose[layer,tool]+=fields['E']*clipped_fraction(x,y,nx,ny,l,r,b,t)
        x,y=nx,ny
    for l,_,b,_,recipe,dose in regions:
        for k,expected in enumerate(recipe):
            if dose[k,expected]<.01 or dose[k,expected]<.90*dose[k].sum():
                raise ValueError(f'missing/wrong material at {l},{b} relief layer {k+1}')
        if dose[len(recipe):].sum()>.02:
            raise ValueError(f'extra extrusion above intended surface at {l},{b}')


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model', type=Path)
    parser.add_argument('--sliced', type=Path)
    parser.add_argument('--cs4', action='store_true')
    args=parser.parse_args()
    variants=None
    if args.cs4:
        import sys
        sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'research/colorshift'))
        from sweep_rectangles import variants as candidates
        variants=candidates()
    layout=json.loads(args.model.with_suffix('.layout.json').read_text())
    print(json.dumps(evaluate(args.model,layout,args.sliced,variants), indent=2))
