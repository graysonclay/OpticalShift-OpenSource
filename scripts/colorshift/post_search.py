"""Orthographic visibility and diffuse illumination of periodic segmented rectangular ribs."""
import argparse
import csv
import json
import math
from dataclasses import dataclass,asdict
from pathlib import Path

import numpy as np


@dataclass(frozen=True)
class Posts:
    pitch: float
    width: float
    length: float
    gap: float
    stagger: bool
    wall_layers: int

    @property
    def height(self):
        return .08*self.wall_layers+.24

    def grid(self,n):
        # The full repeating cell includes two adjacent columns.
        return np.meshgrid((np.arange(n)+.5)*2*self.pitch/n,
                           (np.arange(n)+.5)*(self.length+self.gap)/n)


def first_hit(s,x,y,dx,dy):
    """Distance in Z to first intersection along (dx,dy,1). All posts have
    constant cross section, so this also traces from top to bottom."""
    h=s.height
    hit=np.full(x.shape,np.inf)
    period=s.length+s.gap
    lo=math.floor((x.min()+min(0,h*dx))/s.pitch)-1
    hi=math.ceil((x.max()+max(0,h*dx))/s.pitch)+1
    for col in range(lo,hi+1):
        left=(col+.5)*s.pitch-s.width/2
        if abs(dx)<1e-12:
            enter=np.where((left<=x)&(x<left+s.width),0.,np.inf)
            leave=np.full(x.shape,h)
        else:
            a=(left-x)/dx
            b=(left+s.width-x)/dx
            enter=np.maximum(0,np.minimum(a,b))
            leave=np.minimum(h,np.maximum(a,b))
        valid=(enter<=leave)&(enter<hit)
        if not valid.any():
            continue
        start=enter[valid]
        phase=np.remainder(y[valid]+dy*start-(.5*period if s.stagger and col%2 else 0.),period)
        outside=phase>=s.length
        if abs(dy)<1e-12:
            distance=np.where(outside,np.inf,0.)
        elif dy>0:
            distance=np.where(outside,(period-phase)/dy,0.)
        else:
            distance=np.where(outside,(phase-s.length)/(-dy),0.)
        z=start+distance
        hit[valid]=np.minimum(hit[valid],np.where(z<=leave[valid],z,np.inf))
    return hit


def wall(s,tilt,yaw,grid):
    slope=math.tan(math.radians(tilt))
    a=math.radians(yaw)
    t=first_hit(s,*grid,slope*math.cos(a),slope*math.sin(a))
    return float(np.mean((t>=.24)&(t<s.height)))


def illumination(s,n,directions):
    grid=s.grid(n)
    floor=np.isinf(first_hit(s,*grid,0.,0.))
    # Deterministic equal-weight samples on the projected unit hemisphere.
    light=np.zeros(floor.shape)
    for k in range(directions):
        u=(k+.5)/directions
        slope=math.sqrt(u/(1-u))
        phi=k*math.pi*(3-math.sqrt(5))
        light+=np.isinf(first_hit(s,*grid,slope*math.cos(phi),slope*math.sin(phi)))
    light=np.where(floor,light/directions,1.)
    fx=np.fft.fftfreq(n,2*s.pitch/n)
    fy=np.fft.fftfreq(n,(s.length+s.gap)/n)
    k2=fx[None,:]**2+fy[:,None]**2
    def contrast(sigma):
        blurred=np.fft.ifft2(np.fft.fft2(light)*np.exp(-2*math.pi**2*sigma**2*k2)).real
        return float(blurred.std()/blurred.mean())
    return [float(light.mean()),contrast(0),contrast(.25),contrast(.5)]


def candidates():
    for pitch in (2.,2.4,3.):
        for width in (.6,.8):
            for length in (width,2*width,3.2,6.4):
                for gap in (.48,.8,1.2):
                    for stagger in (False,True):
                        for layers in (18,24,30,36):
                            yield Posts(pitch,width,length,gap,stagger,layers)


def characterize(s,n):
    grid=s.grid(n)
    return [wall(s,5,0,grid),wall(s,35,0,grid),wall(s,45,0,grid),
            wall(s,45,15,grid),wall(s,45,90,grid)]


def run(out):
    out.mkdir(exist_ok=True,parents=True)
    rows=[]; qualified=[]
    for s in candidates():
        near,mid,side,diag,end=characterize(s,96)
        # Screening bounds have slack relative to the independent final evaluation.
        accepted=near<=.09 and mid>=.33 and side>=.53 and diag>=.50
        rows.append([*asdict(s).values(),near,mid,side,diag,end,accepted])
        if accepted:
            qualified.append(s)
    with (out/'screen.csv').open('w',newline='') as f:
        w=csv.writer(f)
        w.writerow([*Posts.__annotations__,'wall5','wall35','wall45','wall45_yaw15','wall45_yaw90','screen'])
        w.writerows(rows)
    # Evaluate all first-round qualifiers against the same diffuse sky.
    controls=[Posts(3,.8,3.2,0,False,27),Posts(2,.48,3.2,0,False,18)]
    records=[]
    for s in controls+qualified:
        vis=characterize(s,192)
        lum=illumination(s,48,48)
        records.append(dict(shape=asdict(s),views=vis,light=lum,control=s in controls))
    pool=[r for r in records if not r['control'] and r['views'][0]<=.075 and
          r['views'][1]>=.35 and r['views'][2]>=.55 and r['views'][3]>=.52]
    # Refine the best coarse results for near and moderate spatial averaging;
    # include the best square and end-on candidate, if either qualifies.
    def best(items,key,count):
        return sorted(items,key=key)[:count]
    finalists=(records[:2]+best(pool,lambda r:r['light'][2],8)+best(pool,lambda r:r['light'][3],8)
               +best(pool,lambda r:-r['views'][4],2)
               +best([r for r in pool if r['shape']['length']==r['shape']['width']],lambda r:r['light'][2],2))
    # Include the strongest square even when it narrowly misses a screening
    # boundary, plus a matched continuous control to isolate the cost of gaps.
    squares=[r for r in records if r['shape']['length']==r['shape']['width']]
    finalists+=best(squares,lambda r:-min(r['views'][2],r['views'][3]),1)
    candidate=best(pool,lambda r:r['light'][2],1)[0]['shape']
    continuous=Posts(**dict(candidate,gap=0.,stagger=False))
    finalists.append(dict(shape=asdict(continuous),control=True,light=illumination(continuous,48,48)))
    unique={}
    for r in finalists:
        s=Posts(**r['shape'])
        if s not in unique:
            unique[s]=dict(shape=asdict(s),control=r['control'],views=characterize(s,384),
                           light=illumination(s,128,192),coarse_light=r['light'])
    # The print coupons include a revised segmented finalist after slicer review.
    sys_folder=Path(__file__).resolve().parents[2]/'research/colorshift'
    import sys
    sys.path.insert(0,str(sys_folder))
    from segmented_layout import COUPONS
    coupons=[]
    for spec in COUPONS:
        s=Posts(*spec)
        grid=s.grid(384)
        coupons.append(dict(shape=asdict(s),light=illumination(s,192,384),
                            wall45_by_yaw={a:wall(s,45,a,grid) for a in (0,15,30,45,60,90)}))
    report=dict(coupons=coupons,screened=len(rows),coarse_pass=len(qualified),second_pass=len(pool),
                coarse=records,finalists=list(unique.values()))
    (out/'report.json').write_text(json.dumps(report,indent=2)+'\n')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('out',type=Path)
    run(p.parse_args().out)
