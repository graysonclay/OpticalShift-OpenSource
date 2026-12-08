"""Compare CS4 patches on equal physical areas. Keep unresolvable comparisons open."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image,ImageOps
from registered_photos import homography,project,pixel_sample,run
from stripe_photo import score


def summary(values):
    return [float(v) for v in np.percentile(values,[0,50,100])]


def compare(a,b,key,*,centered=False):
    # The crop envelope quantifies sensitivity, not a statistical confidence interval.
    if not centered:
        angles=[a['estimated_cross_rib_deg'],b['estimated_cross_rib_deg']]
        lo,hi=(0.,5.) if key=='front_stripe_score' else (30.,60.)
        if abs(angles[0]-angles[1])>5 or not all(lo<=abs(t)<=hi for t in angles):
            return 'angle_mismatch'
    u,v=a[key],b[key]
    margin=1. if key=='front_stripe_score' else 3.
    if u[2]+margin<v[0]:return 'first_lower'
    if v[2]+margin<u[0]:return 'second_lower'
    if u[2]<v[0] or v[2]<u[0]:return 'below_screening_margin'
    return 'ranges_overlap'


def centered_shots(manifest):
    data=json.loads(manifest.read_text())
    required=('T0','T1','T3')
    observations={}
    for n in required:
        s=data[n];path=manifest.parent/s['file']
        with Image.open(path) as im:
            img=np.asarray(ImageOps.exif_transpose(im).convert('RGB'),dtype=float)
        # XY coordinates in millimeters. First edge crosses the ribs.
        coords=np.asarray(s['corners'],dtype=float)
        if coords.shape!=(4,2) or not np.isfinite(coords).all():
            raise ValueError(f'{n}: invalid corner array')
        edges=np.roll(coords,-1,axis=0)-coords
        cross=edges[:,0]*np.roll(edges[:,1],-1)-edges[:,1]*np.roll(edges[:,0],-1)
        if not (np.all(cross>0) or np.all(cross<0)):raise ValueError(f'{n}: corners must be cyclic')
        h=homography(np.array([[0,0],[24,0],[24,25],[0,25]]),coords)
        distances=np.linalg.norm(edges,axis=1)
        scale=distances/[24,25,24,25]
        center=project(h,np.array([[12,12.5]]))[0]
        # Filter strongly oblique, off-center or under-resolved nominal overhead shots.
        # This screen cannot verify exact normal incidence or focus from four corners.
        usable=bool(scale.min()>=4 and scale.max()/scale.min()<=1.1 and
                    np.linalg.norm(center-np.array(img.shape[1::-1])/2)<=.10*min(img.shape[:2]))
        stripe=[]
        for ox in (-1,0,1):
            for oy in (-3,0,3):
                x,y=np.meshgrid(ox+np.arange(6.0625,18,.125),oy+np.arange(8.0625,17,.125))
                crop=pixel_sample(img,project(h,np.stack((x,y),axis=-1)))
                stripe.append(score(crop/255)['p95_column_delta_E76'])
        observations[n]=dict(sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                             scale_px_mm=float(scale.mean()),usable=usable,front_stripe_score=summary(stripe))
    if len({s['sha256'] for s in observations.values()})!=3:
        raise ValueError('centered captures must be separate images')
    return observations


def comparison_report(reg,centered=None):
    tiles=reg['tiles']
    results={}
    # Keep the front and the two side observations independent. Do not award
    # a winner based on less stripe contrast if side coverage was lost.
    for a,b in [('T1','T0'),('T1','T3'),('T0','T3'),('T1','T4'),('T0','T4')]:
        row={name:compare(tiles[a][j],tiles[b][j],key) for j,name,key in (
              (0,'left_purple','purple_pct'),(1,'front_stripes','front_stripe_score'),(2,'right_purple','purple_pct'))}
        if any(tiles[n][0]['estimated_cross_rib_deg']*tiles[n][2]['estimated_cross_rib_deg']>=0 for n in (a,b)):
            row['left_purple']=row['right_purple']='missing_opposite_view'
        if centered and a in centered and b in centered:
            u,v=centered[a],centered[b]
            if not u['usable'] or not v['usable'] or max(u['scale_px_mm'],v['scale_px_mm'])>1.15*min(u['scale_px_mm'],v['scale_px_mm']):
                row['centered_front_stripes']='unmatched_capture'
            else:row['centered_front_stripes']=compare(u,v,'front_stripe_score',centered=True)
        results[f'{a}_vs_{b}']=row
    return dict(comparisons=results,centered_overhead=centered,registered=reg)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('layout',type=Path);p.add_argument('landmarks',type=Path)
    p.add_argument('photos',nargs=3,type=Path,metavar='PHOTO')
    p.add_argument('--centered',type=Path)
    a=p.parse_args()
    reg=run(a.photos,json.loads(a.landmarks.read_text()),json.loads(a.layout.read_text()),crop_width=12.)
    print(json.dumps(comparison_report(reg,centered_shots(a.centered) if a.centered else None),indent=2,allow_nan=False))
