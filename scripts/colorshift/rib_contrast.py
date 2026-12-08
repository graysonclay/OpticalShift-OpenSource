"""Separate repeatable rib-scale lightness and chromaticity in a registered overhead photo."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image
from registered_photos import corners,homography,project,pixel_sample
from stripe_photo import to_lab


def profile(rgb):
    # Rescale linear RGB to a common luminance before evaluating chromaticity.
    linear=np.where(rgb<=.04045,rgb/12.92,((rgb+.055)/1.055)**2.4)
    luma=linear@np.array([.2126729,.7151522,.0721750])
    normalized=linear*(.5/np.maximum(luma,1e-9))[...,None]
    fixed_ab=to_lab(normalized)[...,1:]
    actual=to_lab(linear)
    values=np.concatenate((actual,fixed_ab),axis=2)
    return np.median(values,axis=0)


def periodic_metrics(columns,periods):
    phase=columns.reshape(periods,-1,5)
    # Estimate gradual lighting slope by comparing identical phases.
    slope=np.median(np.diff(phase,axis=0),axis=(0,1))/phase.shape[1]
    corrected=(columns-np.arange(len(columns))[:,None]*slope).reshape(phase.shape)
    centered=corrected-corrected.mean(axis=1,keepdims=True)
    pattern=np.median(centered,axis=0)
    energy=(pattern**2).mean(axis=0)
    predicted=np.stack([np.median(np.delete(centered,i,axis=0),axis=0) for i in range(periods)])
    residual=((centered-predicted)**2).mean(axis=(0,1))
    total=(centered**2).mean(axis=(0,1))
    per_rib=(centered[:,:,:3]**2).mean(axis=1)
    per_rib_total=per_rib.sum(axis=1)
    local_fraction=np.divide(per_rib[:,0],per_rib_total,out=np.zeros(periods),where=per_rib_total>1e-10)
    lab_power=energy[:3].sum()
    return dict(median_within_rib_lightness_fraction=float(np.median(local_fraction)) if np.all(per_rib_total>1e-10) else None,
                lightness_rms=float(np.sqrt(energy[0])),
                fixed_luminance_chroma_rms=float(np.sqrt(energy[3:].sum())),
                lightness_fraction_of_lab_energy=float(energy[0]/lab_power) if lab_power>1e-10 else None,
                phase_prediction_R2=float(1-residual[:3].sum()/total[:3].sum()) if total[:3].sum()>1e-10 else None)


def evaluate(path,marks,layout):
    img=np.asarray(Image.open(path).convert('RGB'))/255.
    h=homography(np.concatenate([corners(*layout[n]) for n in marks]),np.concatenate(list(marks.values())))
    results={}
    for name,(x,y) in layout.items():
        # Four complete periods of the CS3 4-mm pattern. Flat fields get identical sampling.
        bands=[]
        for off_y in (-3,0,3):
            xx,yy=np.meshgrid(x+4+(np.arange(128)+.5)*.125,y+8+off_y+(np.arange(48)+.5)*.1875)
            samples=pixel_sample(img,project(h,np.stack((xx,yy),axis=-1)))
            bands.append(periodic_metrics(profile(samples),4))
        results[name]={k:[round(float(v),4) for v in np.percentile([b[k] for b in bands],[0,50,100])]
                       if all(b[k] is not None for b in bands) else None for k in bands[0]}
    return dict(photo_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),tiles=results)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('overhead_photo',type=Path)
    p.add_argument('layout',type=Path)
    p.add_argument('landmarks',type=Path)
    a=p.parse_args()
    print(json.dumps(evaluate(a.overhead_photo,json.loads(a.landmarks.read_text())[1],
                              json.loads(a.layout.read_text())['tiles']),indent=2,allow_nan=False))
