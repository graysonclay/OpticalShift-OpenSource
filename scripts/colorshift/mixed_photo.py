"""Compare CS3 patch chromaticity against same-photo recipe and pure controls."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image
from registered_photos import corners, homography, pixel_sample, project


REFERENCES = ('T9','T10','T12','T13','T14')
NAMES = ('warm_recipe','cool_recipe','pure_cyan','pure_magenta','pure_yellow')


def chroma(rgb):
    # Chromaticities discount a common multiplier from neutral shading.
    # Dim signals and clipped highlights are handled separately.
    scaled=rgb/255.
    linear=np.where(scaled<=.04045,scaled/12.92,((scaled+.055)/1.055)**2.4)
    total=np.maximum(linear.sum(axis=-1,keepdims=True),1e-9)
    return linear/total


def classify(features, centers, radii):
    distance=np.linalg.norm(features[...,None,:]-centers,axis=-1)
    rank=np.argsort(distance,axis=-1)
    best,other=rank[...,0],rank[...,1]
    first=np.take_along_axis(distance,best[...,None],-1)[...,0]
    second=np.take_along_axis(distance,other[...,None],-1)[...,0]
    return np.where((first<=radii[best]) & (first<.8*second),best,-1)


def patch(img,h,origin,extent):
    x,y=np.meshgrid(origin[0]+np.arange(*extent[0],.16),
                    origin[1]+np.arange(*extent[1],.16))
    coords=project(h,np.stack((x,y),axis=-1))
    inside=((coords[...,0]>=0)&(coords[...,0]<img.shape[1]-1)
            &(coords[...,1]>=0)&(coords[...,1]<img.shape[0]-1))
    if inside.mean()<.25:
        raise ValueError("Too little of control or tile visible")
    return pixel_sample(img,coords[inside])


def usable(rgb):
    return (rgb.max(axis=-1)>30)&(rgb.max(axis=-1)<250)


def evaluate(layout,marks,paths):
    out=[]
    for mapping,path in zip(marks,paths):
        img=np.asarray(Image.open(path).convert('RGB'),dtype=float)
        world=np.concatenate([corners(*layout[n]) for n in mapping])
        h=homography(world,np.concatenate(list(mapping.values())))
        train=[];hold=[]
        for n in REFERENCES:
            # Interior left and right strips are disjoint in model space.
            # Central area of each control is visible even when its edge is clipped.
            for samples,span in ((train,(8,11)),(hold,(13,16))):
                rgb=patch(img,h,layout[n],(span,(6,20)))
                valid=usable(rgb)
                if valid.mean()<.5: raise ValueError(f'{n} control lacks usable pixels')
                samples.append(chroma(rgb[valid]))
        centers=np.array([np.median(v,axis=0) for v in train])
        radii=np.array([max(.025,2*np.percentile(np.linalg.norm(v-c,axis=-1),95))
                        for c,v in zip(centers,train)])
        recall=[float(np.mean(classify(v,centers,radii)==i)) for i,v in enumerate(hold)]
        result=dict(photo_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                    holdout_match=dict(zip(NAMES,recall)),tiles={})
        for i in range(9):
            n=f'T{i}'
            rgb=patch(img,h,layout[n],((4,20),(8,17)))
            c=classify(chroma(rgb),centers,radii)
            c[~usable(rgb)]=-1
            r,g,b=np.moveaxis(rgb,-1,0)
            purple=(r>g+7)&(b>g+7)
            stats={label:round(float(np.mean(c==k)),4) for k,label in enumerate(NAMES)}
            stats.update(unmatched=round(float(np.mean(c==-1)),4),purple_rgb=round(float(purple.mean()),4))
            if purple.any():
                stats['purple_pixels_matching_cool_control']=round(float(np.mean(c[purple]==1)),4)
                stats['purple_pixels_matching_magenta_control']=round(float(np.mean(c[purple]==3)),4)
            result['tiles'][n]=stats
        out.append(result)
    return out


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('layout',type=Path)
    p.add_argument('landmarks',type=Path)
    p.add_argument('photos',type=Path,nargs=3)
    a=p.parse_args()
    print(json.dumps(evaluate(json.loads(a.layout.read_text())['tiles'],json.loads(a.landmarks.read_text()),a.photos),indent=2))
