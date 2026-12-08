"""Screen a single matched-control print using centered shots and a neutral card."""
import argparse
import hashlib
import io
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageCms, ImageOps
from shapely.geometry import Polygon, box
from registered_photos import homography, pixel_sample, project

PAIRS = {'front': ('T1', 'T2'), 'left': ('T3', 'T6'), 'right': ('T3', 'T6')}
CORNERS = np.array([[0,0],[1,0],[1,1],[0,1]])
PROJECT = Path(__file__).resolve().parents[2]/'research/colorshift/recipe-control-print/Recipe-controls-Kobra-X-sliced.3mf'


def linear(rgb):
    return np.where(rgb<=.04045,rgb/12.92,((rgb+.055)/1.055)**2.4)


def norm_ab(rgb):
    # Set the patch's luminance to that of neutral 50%-reflectance gray.
    # This score tests chromaticity independently of brightness.
    xyz=rgb @ np.array([[.4124564,.2126729,.0193339],[.3575761,.7151522,.1191920],
                        [.1804375,.0721750,.9503041]])
    ratios=xyz*(.5/max(xyz[1],1e-9))/np.array([.95047,1.,1.08883])
    f=np.where(ratios>(6/29)**3,np.cbrt(ratios),ratios/(3*(6/29)**2)+4/29)
    return np.array([500*(f[0]-f[1]),200*(f[1]-f[2])])


def sample_shot(root,shot):
    path=root/shot['file']
    data=path.read_bytes()
    with Image.open(io.BytesIO(data)) as opened:
        im=ImageOps.exif_transpose(opened)
        profile=im.info.get('icc_profile')
        if profile:
            im=ImageCms.profileToProfile(im,ImageCms.ImageCmsProfile(io.BytesIO(profile)),
                                         ImageCms.createProfile('sRGB'),outputMode='RGB')
        img=np.asarray(im.convert('RGB'))/255.
    gray=shot['gray_xyxy']
    if len(gray)!=4 or any(type(n) is not int for n in gray):
        raise ValueError('gray_xyxy needs four integers')
    l,t,r,b=gray
    if not (0<=l<r<=img.shape[1] and 0<=t<b<=img.shape[0]) or min(r-l,b-t)<8:
        raise ValueError('invalid neutral card rectangle')
    ref=img[t:b,l:r]
    reference=np.median(linear(ref),axis=(0,1))
    quad=np.asarray(shot['tile_corners'],dtype=float)
    if quad.shape!=(4,2) or not np.isfinite(quad).all():
        raise ValueError('tile_corners needs four finite pixel-coordinate pairs')
    edges=np.roll(quad,-1,axis=0)-quad
    turns=edges[:,0]*np.roll(edges[:,1],-1)-edges[:,1]*np.roll(edges[:,0],-1)
    if not (np.all(turns>0) or np.all(turns<0)) or np.linalg.norm(edges,axis=1).min()<50:
        raise ValueError('patch corners must form a convex quadrilateral at least 50 px per side')
    if Polygon(quad).intersects(box(l,t,r,b)):
        raise ValueError("neutral card must be separate from tile")
    h=homography(CORNERS,quad)
    # Half the tile in X spans four complete periods; use multiple Y strips.
    x,y=np.meshgrid(.25+(np.arange(96)+.5)*.5/96,.25+(np.arange(64)+.5)*.5/64)
    sample=pixel_sample(img,project(h,np.stack((x,y),axis=-1)))
    if (reference.min()<.03 or reference.max()>.85 or
        (np.percentile(linear(ref),90,axis=(0,1))/reference).max()>1.15 or
        (np.percentile(linear(ref),10,axis=(0,1))/reference).min()<.85):
        raise ValueError(f'{path.name}: card too dark, bright or uneven')
    clipped=(sample.max(axis=-1)>=.99)|(sample.max(axis=-1)<=.04)
    if clipped.mean()>.05:
        raise ValueError(f'{path.name}: excessive clipped highlights or dark pixels')
    patch=linear(sample)/reference
    # Columns cross the ribs. Include brightness in this separate uniformity
    # diagnostic because shadows can remain even at constant chromaticity.
    columns=np.median(patch,axis=0)
    ab=np.array([norm_ab(col) for col in columns])
    brightness=columns@np.array([.2126729,.7151522,.0721750])
    banding=dict(chroma_p95=float(np.percentile(np.linalg.norm(ab-np.median(ab,axis=0),axis=1),95)),
                 brightness_p90_minus_p10_over_median=float((np.percentile(brightness,90)
                       -np.percentile(brightness,10))/max(np.median(brightness),1e-9)))
    return dict(banding=banding,file=shot['file'],sha256=hashlib.sha256(data).hexdigest(),
                corrected_ab=norm_ab(patch.mean(axis=(0,1))).tolist(),
                gray_linear_rgb=reference.tolist(),clipped_fraction=float(clipped.mean()),
                gray_xyxy=gray,tile_corners=quad.tolist())


def compare(first,second,end1,end2):
    center=(first+second)/2
    repeat=float(np.linalg.norm(first-second))
    margin=max(5.,2*repeat)
    axis=end2-end1
    span=float(np.linalg.norm(axis))
    distances=[float(np.linalg.norm(center-e)) for e in (end1,end2)]
    pos=float((center-end1)@axis/span**2) if span else 0.
    residual=float(np.linalg.norm(center-end1-pos*axis))
    if repeat>5 or span<3*margin:
        status='inconclusive'
    elif min(distances)<=margin:
        status='consistent_with_pure_substitution'
    elif 0<pos<1 and residual<=max(margin,.25*span):
        status='distinct_intermediate'
    else:
        status='inconclusive'
    return dict(status=status,repeat_distance=repeat,margin=margin,endpoint_span=span,
                candidate_to_endpoints=distances,position_between_endpoints=pos,
                distance_off_endpoint_axis=residual)


def evaluate(path):
    manifest=json.loads(path.read_text())
    digest=hashlib.sha256(PROJECT.read_bytes()).hexdigest()
    if manifest.get('sliced_sha256')!=digest or not manifest.get('print_id'):
        raise ValueError('manifest needs print ID and matching sliced-plate hash')
    results={}; seen=set(); candidate={}
    for view,(p,q) in PAIRS.items():
        shots={}
        for label in ('T0','T0_repeat',p,q):
            shot=sample_shot(path.parent,manifest['views'][view][label])
            if shot['sha256'] in seen:
                raise ValueError('each capture must have a distinct source photo')
            seen.add(shot['sha256']);shots[label]=shot
        a,b,c,d=[np.array(s['corrected_ab']) for s in shots.values()]
        results[view]=dict(compare(a,b,c,d),shots=shots)
        candidate[view]=(a+b)/2
    shifts={view:float(np.linalg.norm(candidate[view]-candidate['front'])) for view in ('left','right')}
    statuses=[v['status'] for v in results.values()]
    if 'consistent_with_pure_substitution' in statuses:
        decision='pure_substitution_not_excluded'
    elif all(s=='distinct_intermediate' for s in statuses) and all(
        shifts[v]>max(10.,results[v]['margin']+results['front']['margin']) for v in shifts):
        decision='single_print_screen_pass'
    else:
        decision='inconclusive'
    return dict(print_id=manifest['print_id'],sliced_sha256=digest,status=decision,
                candidate_front_side_chroma_distance=shifts,views=results)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('manifest',type=Path)
    p.add_argument('--require-pass',action='store_true')
    a=p.parse_args()
    report=evaluate(a.manifest)
    print(json.dumps(report,indent=2,allow_nan=False))
    raise SystemExit(int(a.require_pass and report['status']!='single_print_screen_pass'))
