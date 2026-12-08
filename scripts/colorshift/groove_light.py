"""Ideal diffuse-sky floor visibility for parallel opaque flared/rectangular ribs."""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'research/colorshift'))
from shape_search import Shape,finalists,search
from sweep_rectangles import variants as cs4_variants


def diffuse_front(shape,samples=2048):
    # Model periodic, effectively infinitely long, perfectly diffuse ribs, a
    # uniform sky, equal floor/cap reflectance and no interreflection. In a 2D
    # cross section, integrating over the along-rib direction gives cos(angle)/2.
    levels=np.arange(1,shape.layers+4)
    widths=np.array([shape.width(k) for k in levels])
    if max(widths.max(),shape.width(0))>shape.width(shape.layers)+1e-9:
        raise ValueError('top-down view of sloped colored faces is outside this model')
    height=levels*.08
    x=(np.arange(samples)+.5)*shape.pitch/samples
    floor=(x>widths.max()/2)&(x<shape.pitch-widths.max()/2)
    xf=x[floor,None]
    left=np.max((widths/2-xf)/height,axis=1)
    right=np.min((shape.pitch-widths/2-xf)/height,axis=1)
    def angular_integral(slope):
        return slope/np.sqrt(1+slope**2)
    sky=(angular_integral(right)-angular_integral(left))/2
    profile=np.ones(samples)
    profile[floor]=sky
    return profile


def metrics(shape):
    sky=diffuse_front(shape)
    # Preserve the physical repeat size in the low-pass scenario. It is not
    # a fitted human acuity or camera model.
    freq=np.fft.rfftfreq(len(sky),shape.pitch/len(sky))
    values={}
    for sigma in (0,.25,.5,1.):
        blurred=np.fft.irfft(np.fft.rfft(sky)*np.exp(-2*np.pi**2*sigma**2*freq**2),len(sky))
        values[str(sigma)]=float(blurred.std()/blurred.mean())
    return dict(mean_sky_fraction=float(sky.mean()),stripe_relative_rms_by_blur_mm=values)


def evaluate(path):
    observations=json.loads(path.read_text())['tiles']
    # Predictions made from dimensions alone, without fitting to photos.
    cases=[Shape('straight',4,w,0,n) for n in (24,36) for w in (.8,1.2,1.6,2.)]
    measured=np.array([observations[f'T{i}']['lightness_rms'][1] for i in range(8)])
    predictions=[metrics(case) for case in cases]
    expected=np.array([p['stripe_relative_rms_by_blur_mm']['0'] for p in predictions])
    concordance=sum(bool((expected[i]-expected[j])*(measured[i]-measured[j])>0)
                    for i in range(8) for j in range(i))
    return dict(physical_reference='one CS3 print; uncalibrated overhead JPEG',
                model='uniform hemisphere, opaque Lambertian surfaces, no bounce light',
                cs3=predictions,cs3_order_agreement=[concordance,28],
                cs3_pearson_r=float(np.corrcoef(expected,measured)[0,1]),
                cs3_same_width_taller_increased_measured_and_modeled=[
                    bool(measured[i+4]>measured[i] and expected[i+4]>expected[i]) for i in range(4)],
                cs4={f'T{i}':metrics(Shape('straight',p,w,0,n))
                     for i,(p,w,n) in enumerate(cs4_variants())},
                cs5={f'T{i}':metrics(s) for i,s in enumerate(finalists(search()))})


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cs3_contrast_report',type=Path)
    args=parser.parse_args()
    print(json.dumps(evaluate(args.cs3_contrast_report),indent=2,allow_nan=False))
