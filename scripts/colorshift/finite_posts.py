"""Trace the finite rectilinear post plate from its exported 3MF boxes."""
import argparse
import json
import math
from pathlib import Path

import numpy as np
from metrics import read_meshes,sha
from shapely import union_all
from shapely.geometry import box


def post_boxes(model):
    """Read actual axis-aligned rectangular recipe volumes; reject other exporters' layouts."""
    stacks={}
    for tool,v,f in read_meshes(model):
        if len(v)%8 or len(f)!=len(v)//8*12:
            raise ValueError('expected independently indexed cuboids')
        for i,points in enumerate(v.reshape(-1,8,3)):
            lo,hi=np.round(points.min(axis=0),4),np.round(points.max(axis=0),4)
            if hi[2]<=1.08001:
                continue
            ids=f[12*i:12*i+12]-8*i
            if ids.min()!=0 or ids.max()!=7 or len(np.unique(points,axis=0))!=8:
                raise ValueError('invalid box indexing')
            if not np.all(np.isclose(points,lo,atol=1e-5)|np.isclose(points,hi,atol=1e-5)):
                raise ValueError('not a rectangular post')
            stacks.setdefault((lo[0],lo[1],hi[0],hi[1]),[]).append((lo[2],hi[2],tool))
    posts=[]
    for rect,segments in stacks.items():
        tip=1.08
        recipe=[]
        for bottom,top,tool in sorted(segments):
            layers=round((top-bottom)/.08)
            if abs(bottom-tip)>1e-5 or abs(top-bottom-layers*.08)>1e-5 or layers<=0:
                raise ValueError('noncontiguous or off-layer post volume')
            recipe.extend([tool]*layers)
            tip=top
        if recipe[-3:]!=[2,1,2] or recipe[:-3]!=[0,1,1]*((len(recipe)-3)//3):
            raise ValueError('wrong actual cap/wall recipe')
        posts.append((*rect,tip-1.08))
    if not posts:
        raise ValueError('no exported post volumes')
    return np.asarray(posts)


def axis_interval(coords,a,b,slope):
    if abs(slope)<1e-10:
        inside=(coords>=a)&(coords<b)
        return np.where(inside,-np.inf,np.inf),np.where(inside,np.inf,-np.inf)
    u,v=(a-coords)/slope,(b-coords)/slope
    return np.minimum(u,v),np.maximum(u,v)


def highest(posts,x,y,sx,sy):
    """Highest visible Z on rays starting at coordinates on the floor plane.
    Localized slab intersection; neighboring coupons participate in occlusion."""
    z=np.zeros((len(y),len(x)))
    height=np.zeros_like(z)
    for l,b,r,t,h in posts:
        # Bounding box of the floor projection of the swept rectangle.
        xa,xb=np.searchsorted(x,[l-max(0,sx*h),r-min(0,sx*h)],side='left')
        ya,yb=np.searchsorted(y,[b-max(0,sy*h),t-min(0,sy*h)],side='left')
        if xa==xb or ya==yb:
            continue
        xlo,xhi=axis_interval(x[xa:xb],l,r,sx)
        ylo,yhi=axis_interval(y[ya:yb],b,t,sy)
        enter=np.maximum(xlo[None,:],ylo[:,None])
        leave=np.minimum(h,np.minimum(xhi[None,:],yhi[:,None]))
        current=z[ya:yb,xa:xb]
        wins=(leave>=enter)&(leave>current)
        current[wins]=leave[wins]
        height[ya:yb,xa:xb][wins]=h
    return z,height


def exact_wall_area(posts,region,tilt):
    """Sweep footprints onto the floor along X. All posts inside this tile
    share a cap height; a cap on a ray therefore occludes any lower wall."""
    slope=math.tan(math.radians(tilt))
    full=[];caps=[];heights=set()
    for l,b,r,t,h in posts:
        x0,x1=sorted((0.,-h*slope))
        silhouette=box(l+x0,b,r+x1,t)
        if not silhouette.intersection(region).area:
            continue
        heights.add(round(h,6))
        full.append(silhouette)
        c0,c1=sorted((-h*slope,-(h-.24)*slope))
        caps.append(box(l+c0,b,r+c1,t))
    if len(heights)>1:
        raise ValueError("ray reached unequal-height neighbor: exact single-height method invalid")
    walls=union_all(full).difference(union_all(caps))
    return walls.intersection(region).area/region.area


def visibility(posts,x,y,tilt,azimuth):
    slope=math.tan(math.radians(tilt))
    a=math.radians(azimuth)
    z,h=highest(posts,x,y,slope*math.cos(a),slope*math.sin(a))
    return (z>0)&(z<h-.24-1e-8)


def lit(posts,x,y,surface,sx,sy):
    # Each horizontal visible plane casts rays from itself towards the light.
    intensity=np.ones_like(surface)
    for z0 in np.unique(surface):
        blockers=posts[posts[:,4]>z0+1e-8].copy()
        blockers[:,4]-=z0
        z,_=highest(blockers,x,y,sx,sy)
        intensity[(surface==z0)&(z>0)]=0.
    return intensity


def blur(image,sigma,step):
    if sigma==0:
        return image
    radius=math.ceil(4*sigma/step)
    u=np.arange(-radius,radius+1)*step
    kernel=np.exp(-.5*(u/sigma)**2)
    kernel/=kernel.sum()
    # No periodic wrap from the opposite end of the finite sample.
    for ax in (0,1):
        image=np.apply_along_axis(lambda row:np.convolve(np.pad(row,radius,'edge'),kernel,'valid'),ax,image)
    return image


def contrast(image,mask):
    sample=image[mask]
    return float(sample.std()/sample.mean())


def run(model,step,directions):
    if step<=0 or directions<1:
        raise ValueError('positive grid step and hemisphere sample count required')
    layout=json.loads(model.with_suffix('.layout.json').read_text())
    posts=post_boxes(model)
    report=dict(sha256=sha(model),step_mm=step,directions=directions,tiles={})
    for name,(dx,dy) in layout['tiles'].items():
        x=np.arange(step/2,24,step)
        y=np.arange(step/2,25,step)
        middle=(y[:,None]>=4)&(y[:,None]<=21)&(x[None,:]>=3)&(x[None,:]<=21)
        masks=dict(center=middle,edge=~middle,whole=np.ones(middle.shape,bool))
        x=x+dx+layout['ox'];y=y+dy+layout['oy']
        left,bottom=dx+layout['ox'],dy+layout['oy']
        outer=box(left,bottom,left+24,bottom+25)
        inner=box(left+3,bottom+4,left+21,bottom+21)
        regions=dict(whole=outer,center=inner,edge=outer.difference(inner))
        surface,_=highest(posts,x,y,0,0)
        views={}
        for angle in (-55,-45,-30,0,30,45,55):
            val=visibility(posts,x,y,angle,0)
            views[angle]={n:exact_wall_area(posts,region,angle) for n,region in regions.items()}
            if any(abs(views[angle][n]-val[m].mean())>.035 for n,m in masks.items()):
                raise ValueError(f'{name} raster disagrees with exact projected area at {angle}')
        sky=np.zeros_like(surface)
        for k in range(directions):
            u=(k+.5)/directions
            slope=math.sqrt(u/(1-u))
            phi=k*math.pi*(3-math.sqrt(5))
            sky+=lit(posts,x,y,surface,slope*math.cos(phi),slope*math.sin(phi))
        sky/=directions
        smooth=blur(sky,.25,step)
        light={n:contrast(smooth,m) for n,m in masks.items()}
        sensitivity=[]
        for polar in (20,40,60):
            for azimuth in range(0,360,45):
                t=math.tan(math.radians(polar));a=math.radians(azimuth)
                lamp=lit(posts,x,y,surface,t*math.cos(a),t*math.sin(a))
                mixed=blur(.5*(sky+lamp),.25,step)
                sensitivity.append(dict(polar=polar,azimuth=azimuth,
                                        whole=contrast(mixed,masks['whole']),center=contrast(mixed,middle)))
        report['tiles'][name]=dict(wall_fraction_by_tilt=views,
                                   diffuse_contrast=light,half_directional_contrast=sensitivity)
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('model',type=Path)
    p.add_argument('--step',type=float,default=.1);p.add_argument('--directions',type=int,default=128)
    a=p.parse_args()
    print(json.dumps(run(a.model,a.step,a.directions),indent=2))
