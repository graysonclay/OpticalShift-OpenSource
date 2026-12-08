# flat stack, no relief: only effect = longer optical path. refracted path factor at 60deg air, n=1.5
import sys,random,numpy as np
sys.argv=['x','slabs.json']  # from research/colorshift/view/optics.py slabs
src=open('ridge.py').read().split("# stripe contrast helpers")[0].replace("A=view","A=view")
exec(src.split("deg=[-60")[0])
f=1/np.cos(np.arcsin(np.sin(np.radians(60))/1.5)); print('path factor 60deg',round(f,3))
def comp(seq,k):
    Rr,Tt=np.zeros(3),np.ones(3)
    for i in seq:
        t=T[i]**k; r=R[i]*(1-t*t)/(1-T[i]**2); Rr,Tt=add(Rr,Tt,r,t)
    return Rr+Tt*Tt*BED/(1-Rr*BED)
random.seed(1);v=[]
for _ in range(3000):
    s=[random.choice([C,M,Y,K] if random.random()<.15 else [C,M,Y]) for _ in range(random.randint(2,9))]
    v.append(de(lab(comp(s,1)),lab(comp(s,f))))
v=np.array(v);print('flat stacks dE00 0 vs 60deg: mean %.2f p50 %.2f p95 %.2f max %.2f'%(v.mean(),np.median(v),np.percentile(v,95),v.max()))
