"""Score a straight-on sRGB PNG crop with its ridges vertical, excluding borders."""
import argparse
import json
import numpy as np
from PIL import Image


def to_lab(linear):
    xyz = linear @ np.array([[.4124564,.2126729,.0193339],
                             [.3575761,.7151522,.1191920],
                             [.1804375,.0721750,.9503041]])
    xyz /= [.95047, 1., 1.08883]
    f = np.where(xyz > (6/29)**3, np.cbrt(xyz), xyz/(3*(6/29)**2)+4/29)
    x,y,z = f.transpose(2,0,1)
    return np.stack([116*y-16,500*(x-y),200*(y-z)],axis=-1)


def score(rgb):
    linear = np.where(rgb <= .04045, rgb/12.92, ((rgb+.055)/1.055)**2.4)
    lab = to_lab(linear)
    columns = np.median(lab,axis=0)
    delta = columns - np.median(columns,axis=0)
    return dict(p95_column_delta_E76=float(np.percentile(np.linalg.norm(delta,axis=1),95)),
                p95_column_chroma_plane_distance=float(np.percentile(np.linalg.norm(delta[:,1:],axis=1),95)),
                median_Lab=np.median(columns,axis=0).tolist())


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('png')
    args=parser.parse_args()
    print(json.dumps(score(np.asarray(Image.open(args.png).convert('RGB'))/255.), indent=2))
