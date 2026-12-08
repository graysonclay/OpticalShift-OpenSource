"""Trace opaque bead envelopes inferred from actual Kobra X extrusion commands.

Project a sampled stack of planar bead footprints across the ribs. This is a
slicer diagnostic; free-surface shape, deposited width and transmission require a print.
"""
import argparse
import json
import math
import re
import sys
import zipfile
from collections import defaultdict
from pathlib import Path

import numpy as np
from metrics import sha,geometry_signature
from shapely import buffer,linestrings,union_all,convex_hull,multipoints
from shapely.geometry import box
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'research/colorshift'))
from sweep_rectangles import variants

HEIGHT=.08
TOP_OF_BACKING=.84
ANG=(0,-5,5,-30,30,-45,45)
# Empty pixel, floor, cool cyan wall, cool magenta wall, warm cap.
FLOOR,CYAN,MAGENTA,CAP=1,2,3,4


def tracks(sliced,layout,layers):
    origins={n:np.array(layout['tiles'][n])+[layout['ox'],layout['oy']] for n in layers}
    result={n:defaultdict(list) for n in layers}
    with zipfile.ZipFile(sliced) as z:
        g=z.read('Metadata/plate_1.gcode').decode().splitlines()
        cfg=json.loads(z.read('Metadata/project_settings.config'))
    area=math.pi*(np.array(cfg['filament_diameter'],float)/2)**2
    x=y=0.;k=-20;tool=None;relative=False
    for line in g:
        if line.startswith('M83'): relative=True
        if line.startswith('M82'): relative=False
        if line.startswith(';Z:'):
            height=float(line[3:]);k=round((height-TOP_OF_BACKING)/HEIGHT)-1
            if k>=0 and not math.isclose(height,TOP_OF_BACKING+(k+1)*HEIGHT,abs_tol=1e-5):
                raise ValueError('unexpected variable layer schedule')
        if re.fullmatch(r'T[0-3]',line):tool=int(line[1:])
        if line.startswith(('G2 ','G3 ','G91 ')):raise ValueError('unsupported motion mode')
        if not line.startswith(('G0 ','G1 ')):continue
        fields={key:float(v) for key,v in re.findall(r'([XYE])(-?[\d.]+)',line.split(';')[0])}
        nx,ny=fields.get('X',x),fields.get('Y',y)
        length=math.hypot(nx-x,ny-y)
        if k>=0 and length>0 and fields.get('E',0)>0:
            for n,(ox,oy) in origins.items():
                # We only support the separated coupons with internal toolpaths.
                if not (ox<=.5*(x+nx)<=ox+24 and oy<=.5*(y+ny)<=oy+25):continue
                if not relative or tool is None:raise ValueError('unsupported extruder state')
                if k>=layers[n]+6:raise ValueError(f'extra relief above {n}')
                if k<3: cls=FLOOR; required=(2,1,2)[k]
                elif k<3+layers[n]:
                    required=(0,1,1)[(k-3)%3];cls=CYAN if required==0 else MAGENTA
                else: cls=CAP;required=(2,1,2)[k-3-layers[n]]
                if tool!=required:raise ValueError(f'wrong tool in {n} layer {k}')
                result[n][k].append((x-ox,y-oy,nx-ox,ny-oy,area[tool]*fields['E']/length,cls,tool))
        x,y=nx,ny
    for n in layers:
        if set(result[n])!=set(range(layers[n]+6)):raise ValueError(f'missing layers for {n}')
    return result


def bead_radius(area,cls,stadium,scale,cap_scale):
    return .5*(scale*(cap_scale if cls==CAP else 1.)*area/HEIGHT
               +(HEIGHT*(1-math.pi/4) if stadium else 0.))


def top_area(tile,stadium=True,scale=1.,cyan_shift=0.,cap_scale=1.):
    # All three warm cap layers are above every cool wall layer. For the 0°
    # wall coverage we can directly subtract their unions and avoid pixel aliasing.
    groups={CAP:{},CYAN:{}}
    for paths in tile.values():
        for ax,ay,bx,by,area,cls,tool in paths:
            if cls==FLOOR:continue
            shift=cyan_shift if tool==0 else 0
            ends=tuple(sorted(((ax+shift,ay),(bx+shift,by))))
            radii=groups[CAP if cls==CAP else CYAN]
            radii[ends]=max(radii.get(ends,0.),bead_radius(area,cls,stadium,scale,cap_scale))
    def outline(group):
        if not group:raise ValueError('no wall or cap toolpaths')
        return union_all(buffer(linestrings(list(group)),list(group.values()),quad_segs=16))
    visible=outline(groups[CYAN]).difference(outline(groups[CAP]))
    return {n:visible.intersection(rect).area/rect.area for n,rect in
            [('whole',box(0,0,24,25)),('center',box(3,4,21,21))]}


def projected_wall_areas(tile,angle):
    # Higher warm caps occlude lower walls. Sweep each capsule between the
    # two horizontal projections of its layer boundaries. Rounded ends are
    # polygonized, but this projection does not round offsets to raster cells.
    slope=math.tan(math.radians(angle))
    by_class={CAP:[],CYAN:[]}
    for k,paths in tile.items():
        cls=paths[0][5]
        if cls==FLOOR:continue
        if any(p[5]!=cls for p in paths):raise ValueError('unexpected mixed layer type')
        quad=[];radii=[]
        a=(k-3)*HEIGHT*slope;b=(k-2)*HEIGHT*slope
        for x,y,nx,ny,area,_,_ in paths:
            quad.append([(x-a,y),(nx-a,ny),(x-b,y),(nx-b,ny)])
            radii.append(bead_radius(area,cls,True,1.,1.))
        swept=buffer(convex_hull(multipoints(quad)),radii,quad_segs=12)
        by_class[CAP if cls==CAP else CYAN].append(union_all(swept))
    visible=union_all(by_class[CYAN]).difference(union_all(by_class[CAP]))
    return {n:visible.intersection(r).area/r.area for n,r in
            [('whole',box(0,0,24,25)),('center',box(3,4,21,21))]}


def footprint(paths,x,y,stadium=True,scale=1.,cyan_shift=0.,cap_scale=1.):
    mask=np.zeros((len(y),len(x)),np.uint8)
    for ax,ay,bx,by,area,cls,tool in paths:
        if tool==0:ax+=cyan_shift;bx+=cyan_shift
        # Cross-section approximations using commanded bead area. A stadium
        # is wider than an equal-volume rectangular section of the same height.
        radius=bead_radius(area,cls,stadium,scale,cap_scale)
        i,j=np.searchsorted(x,(min(ax,bx)-radius,max(ax,bx)+radius))
        l,r=np.searchsorted(y,(min(ay,by)-radius,max(ay,by)+radius))
        if i==j or l==r:continue
        xx=x[None,i:j]-ax;yy=y[l:r,None]-ay
        dx=bx-ax;dy=by-ay
        t=np.clip((xx*dx+yy*dy)/(dx*dx+dy*dy),0,1)
        mask[l:r,i:j][(xx-t*dx)**2+(yy-t*dy)**2<=radius**2]=cls
    return mask


def project_masks(masks,angle,step):
    tangent=math.tan(math.radians(angle))
    surface=np.zeros_like(masks[0])
    # Project each layer slab: rays within its height can intersect the
    # footprint at any intervening horizontal offset.
    for k,m in enumerate(masks):
        a=round((k-3)*HEIGHT*tangent/step)
        b=round((k-2)*HEIGHT*tangent/step)
        for shift in range(min(a,b),max(a,b)+1):
            start=max(0,-shift);stop=min(m.shape[1],m.shape[1]-shift)
            if start>=stop:continue
            incoming=m[:,start+shift:stop+shift]
            view=surface[:,start:stop]
            np.copyto(view,incoming,where=incoming!=0)
    return surface


def measure(tile,step,scenario,angles=ANG):
    x=np.arange(step/2,24,step);y=np.arange(step/2,25,step)
    masks=[footprint(tile[k],x,y,**scenario) for k in range(len(tile))]
    values={}
    for angle in angles:
        visible=project_masks(masks,angle,step)
        areas={'whole':visible,'center':visible[np.ix_((y>=4)&(y<21),(x>=3)&(x<21))]}
        values[angle]={n:dict(wall=float(np.mean((region==CYAN)|(region==MAGENTA))),
                              cyan=float(np.mean(region==CYAN)),magenta=float(np.mean(region==MAGENTA)),
                              uncovered=float(np.mean(region==0))) for n,region in areas.items()}
    if 0 in angles:
        values[0]['polygon_wall_fraction']=top_area(tile,**scenario)
    return values


def post_gate(sliced,layout):
    source=tracks(sliced,layout,{'T0':24,'T1':24,'T2':36})
    result={}
    errors=[]
    for n,tile in source.items():
        views=measure(tile,.05,{},angles=(0,-45,45))
        result[n]=views
        for area,leak in views[0]['polygon_wall_fraction'].items():
            if leak>.01:errors.append(f'{n} {area}: bead paths expose more than 1% cool wall overhead')
        for angle in (-45,45):
            for area in ('whole','center'):
                v=views[angle][area]
                if min(v['cyan'],v['magenta'])<.12:
                    errors.append(f'{n} {area} at {angle}: missing visible ingredient in sliced paths')
    return result,errors


def evaluate(model,sliced,campaign,names,step,angles=ANG,exact_sides=False):
    if not 0<step<=.125:raise ValueError('grid step must be in (0, 0.125] mm')
    if geometry_signature(model)!=geometry_signature(sliced):raise ValueError('sliced geometry differs from candidate')
    layout=json.loads(model.with_suffix('.layout.json').read_text())
    layer_counts={'cs3':[24]*4+[36]*4,'cs4':[s[2] for s in variants()],'posts':[24,24,36]}
    counts=layer_counts[campaign]
    layers={f'T{i}':n for i,n in enumerate(counts) if not names or f'T{i}' in names}
    if names and set(names)!=set(layers):raise ValueError('unknown tile for campaign')
    source=tracks(sliced,layout,layers)
    scenarios={'nominal':{},'rectangle':{'stadium':False},
               'minus5pct':{'scale':.95},'plus5pct':{'scale':1.05},
               'cyan_shift_0.08mm':{'cyan_shift':.08},
               'narrow_cap':{'cap_scale':.90},
               'shift_and_narrow_cap':{'cyan_shift':.08,'cap_scale':.90}}
    report=dict(model_sha256=sha(model),slice_sha256=sha(sliced),grid_mm=step,
                scenarios=scenarios,tiles={n:{label:measure(tile,step,s,angles) for label,s in scenarios.items()}
                                          for n,tile in source.items()})
    if exact_sides:
        report['nominal_polygon_walls']={n:{a:projected_wall_areas(t,a) for a in (-45,45)} for n,t in source.items()}
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('campaign',choices=['cs3','cs4','posts']);p.add_argument('model',type=Path)
    p.add_argument('sliced',type=Path);p.add_argument('--tiles',nargs='+');p.add_argument('--step',type=float,default=.05)
    p.add_argument('--angles',type=int,nargs='+',choices=ANG,default=ANG)
    p.add_argument('--exact-sides',action='store_true')
    a=p.parse_args()
    print(json.dumps(evaluate(a.model,a.sliced,a.campaign,a.tiles,a.step,a.angles,a.exact_sides),indent=2,allow_nan=False))
