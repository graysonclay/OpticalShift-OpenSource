"""Register flat control corners, infer camera poses and stress-test crop rankings.

Landmarks are image pixel coordinates in this order in model XY:
(+width,+length), (+width,0), (0,0), (0,+length).
Images must share focal length, dimensions and principal point for pose inference.
"""
import argparse
import hashlib
import json
from pathlib import Path
import numpy as np
from PIL import Image
from stripe_photo import score


def corners(x,y):
    return np.array([[x+24,y+25],[x+24,y],[x,y],[x,y+25]])


def homography(world, image):
    # Center/scale each coordinate set before homogeneous least squares.
    def normalize(p):
        center = p.mean(axis=0)
        scale = np.sqrt(2)/np.linalg.norm(p-center,axis=1).mean()
        transform = np.array([[scale,0,-scale*center[0]],[0,scale,-scale*center[1]],[0,0,1]])
        return (p-center)*scale, transform
    xy,t = normalize(world)
    uv,u = normalize(image)
    rows=[]
    for (x,y),(a,b) in zip(xy,uv):
        rows.extend([[x,y,1,0,0,0,-a*x,-a*y,-a],[0,0,0,x,y,1,-b*x,-b*y,-b]])
    h=np.linalg.svd(rows)[2][-1].reshape(3,3)
    return np.linalg.inv(u)@h@t


def project(h,points):
    q=points@h[:,:2].T+h[:,2]
    return q[...,:2]/q[...,2:]


def pixel_sample(img,coords):
    low=np.floor(coords).astype(int)
    x,y=low[...,0],low[...,1]
    if x.min()<0 or y.min()<0 or x.max()+1>=img.shape[1] or y.max()+1>=img.shape[0]:
        raise ValueError('ROI outside image')
    dx,dy=np.moveaxis(coords-low,-1,0)
    return ((1-dy)[...,None]*((1-dx)[...,None]*img[y,x]+dx[...,None]*img[y,x+1])
            +dy[...,None]*((1-dx)[...,None]*img[y+1,x]+dx[...,None]*img[y+1,x+1]))


def infer_pose(h,f,c):
    k=np.array([[f,0,c[0]],[0,f,c[1]],[0,0,1.]])
    m=np.linalg.solve(k,h)
    if m[2,2]<0:
        m=-m
    scale=np.linalg.norm(m[:,:2],axis=0).mean()
    axes=m[:,:2]/scale
    rot=np.column_stack([axes,np.cross(*axes.T)])
    u,_,v=np.linalg.svd(rot)
    return -(u@v).T@(m[:,2]/scale)


def run(paths,landmarks,layout,crop_width=16.):
    maps=[]
    images=[]
    diagnostics=[]
    constraints=[]
    if len(paths)!=3 or len(landmarks)!=3:
        raise ValueError('three photos and three landmark sets required')
    for path,marks in zip(paths,landmarks):
        img=np.asarray(Image.open(path).convert('RGB'),dtype=float)
        images.append(img)
        labels=[n for n,p in marks.items() if p]
        world=np.array([corners(*layout['tiles'][n]) for n in labels])
        obs=np.array([marks[n] for n in labels])
        h=homography(world.reshape(-1,2),obs.reshape(-1,2))
        maps.append(h)
        if len(labels)<3:
            raise ValueError('at least three flat controls needed per photo')
        # Leave one whole control patch out at a time.
        errs=[]
        for i in range(len(labels)):
            mask=np.arange(len(labels))!=i
            held=homography(world[mask].reshape(-1,2),obs[mask].reshape(-1,2))
            errs.extend(np.linalg.norm(project(held,world[i])-obs[i],axis=1))
        diagnostics.append(dict(sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                                held_out_control_rms_px=float(np.sqrt(np.mean(np.square(errs))))))
        c=np.array(img.shape[1::-1])/2
        a,b=h[:,:2].T
        aa=a[:2]-c*a[2]; bb=b[:2]-c*b[2]
        # Image axes representing equal perpendicular physical axes.
        norm=(aa@aa+bb@bb)
        constraints.extend([(aa@bb/norm,-a[2]*b[2]/norm),
                            ((aa@aa-bb@bb)/norm,(b[2]**2-a[2]**2)/norm)])
    if len({img.shape for img in images})!=1:
        raise ValueError('pose inference needs identical image dimensions')
    lhs,rhs=np.asarray(constraints).T
    inverse_f_squared=lhs@rhs/(lhs@lhs)
    if not np.isfinite(inverse_f_squared) or inverse_f_squared<=0:
        raise ValueError('camera focal length could not be inferred')
    focal=float(1/np.sqrt(inverse_f_squared))
    report=dict(estimated_focal_px=focal,crop_width_mm=crop_width,photos=diagnostics,tiles={})
    for i in range(9):
        name=f'T{i}'
        tx,ty=layout['tiles'][name]
        tile=[]
        for j,(img,h) in enumerate(zip(images,maps)):
            eye=infer_pose(h,focal,c)
            angle=float(np.rad2deg(np.arctan2(eye[0]-(tx+12),abs(eye[2]))))
            stripe=[];purple=[]
            for offset_x in (-1,0,1):
                for offset_y in (-3,0,3):
                    start=12-crop_width/2
                    x,y=np.meshgrid(tx+offset_x+np.arange(start+.0625,start+crop_width,.125),
                                    ty+offset_y+np.arange(8.0625,17,.125))
                    crop=pixel_sample(img,project(h,np.stack((x,y),axis=-1)))
                    r,g,b=crop.transpose(2,0,1)
                    for threshold in (4,7,10):
                        purple.append(100*((b>g+threshold)&(r>g+threshold)).mean())
                    if j==1:
                        stripe.append(score(crop/255)['p95_column_delta_E76'])
            def summary(values):
                return [round(float(v),2) for v in np.percentile(values,[0,50,100])]
            entry=dict(estimated_cross_rib_deg=round(angle,1),purple_pct=summary(purple))
            if stripe:
                entry['front_stripe_score']=summary(stripe)
            tile.append(entry)
        report['tiles'][name]=tile
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('layout',type=Path)
    p.add_argument('landmarks',type=Path)
    p.add_argument('photos',type=Path,nargs=3,metavar='PHOTO')
    args=p.parse_args()
    print(json.dumps(run(args.photos,json.loads(args.landmarks.read_text()),
                         json.loads(args.layout.read_text())),indent=2))
