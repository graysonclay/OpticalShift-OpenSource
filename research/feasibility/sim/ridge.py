# ColorShift feasibility: ray-march a periodic cross-section with per-0.08mm slabs. ROUGH [sim].
# usage: ridge.py slabs.json  (write slabs.json with: research/colorshift/view/optics.py slabs OUT.json)
import numpy as np,sys,json
d=json.load(open(sys.argv[1]))
R=np.array(d['r']);T=np.array(d['t']);BED=np.array(d['bed'])
C,M,Y,K=0,1,2,3; NAME='CMYK'
L=0.08
def slab(i,ds):
    t=T[i]**(ds/L); r=R[i]*(1-t*t)/(1-T[i]**2); return r,t
def add(Rf,Tf,r,t):
    den=1-Rf*r; return Rf+Tf*Tf*r/den, Tf*t/den
def lab(rgb):
    M3=np.array([[.4124,.3576,.1805],[.2126,.7152,.0722],[.0193,.1192,.9505]])
    x=M3@np.clip(rgb,1e-6,None)/np.array([.9505,1,1.089])
    f=np.where(x>.008856,np.cbrt(x),7.787*x+16/116)
    return np.array([116*f[1]-16,500*(f[0]-f[1]),200*(f[1]-f[2])])
def de(a,b):
    L1,a1,b1=a;L2,a2,b2=b
    c1=np.hypot(a1,b1);c2=np.hypot(a2,b2);cm=(c1+c2)/2
    G=.5*(1-np.sqrt(cm**7/(cm**7+25**7)));a1p=(1+G)*a1;a2p=(1+G)*a2
    c1p=np.hypot(a1p,b1);c2p=np.hypot(a2p,b2)
    h1=np.degrees(np.arctan2(b1,a1p))%360;h2=np.degrees(np.arctan2(b2,a2p))%360
    dL=L2-L1;dC=c2p-c1p;dh=h2-h1
    if c1p*c2p==0:dh=0
    elif dh>180:dh-=360
    elif dh<-180:dh+=360
    dH=2*np.sqrt(c1p*c2p)*np.sin(np.radians(dh/2))
    Lm=(L1+L2)/2;Cm=(c1p+c2p)/2
    hs=h1+h2
    if c1p*c2p==0:hm=hs
    elif abs(h1-h2)<=180:hm=hs/2
    else:hm=(hs+360)/2 if hs<360 else (hs-360)/2
    Tt=1-.17*np.cos(np.radians(hm-30))+.24*np.cos(np.radians(2*hm))+.32*np.cos(np.radians(3*hm+6))-.2*np.cos(np.radians(4*hm-63))
    dth=30*np.exp(-((hm-275)/25)**2);Rc=2*np.sqrt(Cm**7/(Cm**7+25**7))
    Sl=1+.015*(Lm-50)**2/np.sqrt(20+(Lm-50)**2);Sc=1+.045*Cm;Sh=1+.015*Cm*Tt
    Rt=-np.sin(np.radians(2*dth))*Rc
    return float(np.sqrt((dL/Sl)**2+(dC/Sc)**2+(dH/Sh)**2+Rt*dC/Sc*dH/Sh))
def trace(mat,P,H,floor,th,ds=.02,n=80,shade=None):
    out=[];s=np.sin(th);c=np.cos(th)
    fr,ft=np.zeros(3),np.ones(3)
    for i in floor: fr,ft=add(fr,ft,R[i],T[i])
    fb=fr+ft*ft*BED/(1-fr*BED)
    st={m:slab(m,ds) for m in (C,M,Y,K)}
    for i in range(n):
        x=(i+.5)/n*P;z=H;Rr,Tt=np.zeros(3),np.ones(3);first=None
        while z>0:
            m=mat(x%P,z)
            if m>=0:
                if first is None:first=m
                r,t=st[m];Rr,Tt=add(Rr,Tt,r,t)
            x+=ds*s/c if False else ds*s; z-=ds*c
        out.append(Rr+Tt*Tt*fb/(1-Rr*fb))
    return np.array(out)
def view(mat,P,H,floor,deg,crosstalk=0,shade=1.0):
    A=[trace(mat,P,H,floor,np.radians(a)).mean(0) for a in deg]
    A=np.array(A)*shade
    if crosstalk: A=(1-crosstalk)*A+crosstalk*A.mean(0)
    return A
deg=[-60,-45,-30,0,30,45,60]
def rep(name,mat,P,H,floor,ct=0,shade=1):
    A=view(mat,P,H,floor,deg,ct,shade);Lb=[lab(a) for a in A]
    print(f"{name:44s} P={P:.2f} H={H:.2f} ct={ct:.0%} L0={Lb[3][0]:4.0f} | dE(+/-30)={de(Lb[2],Lb[4]):5.1f} (+/-45)={de(Lb[1],Lb[5]):5.1f} (+/-60)={de(Lb[0],Lb[6]):5.1f} | 0 vs 45={de(Lb[3],Lb[5]):5.1f} 0 vs 60={de(Lb[3],Lb[6]):5.1f}")
    return Lb
# stripe contrast helpers
def rib(a,w,g):  # single-material rib width w, gap g
    return (lambda x,z:(a if x<w else -1)), w+g
def two(a,b,wb,g,core=None,wc=0.42):
    w=2*wb+(wc if core is not None else 0)
    def m(x,z):
        if x<wb:return a
        if core is not None and x<wb+wc:return core
        if x<w:return b
        return -1
    return m,w+g
def saw(a,b,P,H,core,skin):
    # triangle tooth: apex at P/2. left flank a, right flank b, core below skin thickness (measured horizontally)
    def m(x,z):
        top=H*(1-abs(x-P/2)/(P/2))
        if z>top:return -1
        if core is not None and top-z>skin:return core
        return a if x<P/2 else b
    return m,P
print('--- ZERO ARMS (must be 0 / known)')
for th in (0,):
    fr,ft=np.zeros(3),np.ones(3)
    for i in [C,C,M,Y]: fr,ft=add(fr,ft,R[i],T[i])
    ex=fr+ft*ft*BED/(1-fr*BED)
    # same stack as solid column in ray-marcher
    def col(x,z): return C if z>.24 else (M if z>.16 else (Y if z>.08 else -1)) if False else (C if z>.16 else (M if z>.08 else Y))
    g=trace(col,1.,.32,[],0).mean(0);print('flat CCMY stack vs composed, dE00 =',round(de(lab(ex),lab(g)),3),'(substep error)')
m,p=two(M,M,.42,.84);rep('ZERO same material both faces, ray path live',m,p,1.6,[K]*4)
m,p=rib(K,.42,.84);A=view(m,p,1.0,[Y]*6,[0,20,40]);print('occlusion arm: black rib over Y; lum',[round(float(a.mean()),3) for a in A],'analytic visible floor frac',[round(max(0,1-.42/1.26-1.0*np.tan(np.radians(t))/1.26),3) for t in (0,20,40)])
print('--- G1 LOUVER: ribs one colour, floor another. head-on vs tilted (symmetric)')
for nm,lw in (('0.4 nozzle',.42),('0.25 nozzle',.27)):
  for a,b,na in ((M,Y,'M rib/Y floor'),(C,Y,'C rib/Y floor'),(C,M,'C rib/M floor')):
    for H in (1.0,2.0):
        m,p=rib(a,lw,2*lw);rep(f'{nm} {na}',m,p,H,[b]*8)
print('--- G2 TWO-SIDED RIB, K floor: +/- views')
for a,b,na in ((C,Y,'C|Y'),(C,M,'C|M'),(M,Y,'M|Y')):
    m,p=two(a,b,.42,.84);rep(f'{na} no divider',m,p,1.6,[K]*4)
    m,p=two(a,b,.42,.84,K);rep(f'{na} black divider',m,p,1.6,[K]*4)
    m,p=two(a,b,.42,.84,K);rep(f'{na} black divider',m,p,1.6,[K]*4,ct=.3)
    m,p=two(a,b,.84,.84,K);rep(f'{na} double-bead faces+divider',m,p,1.6,[K]*4)
print('--- G3 SAWTOOTH with black core, skin .42 / .84')
for a,b,na in ((C,Y,'C/Y'),(C,M,'C/M'),(M,Y,'M/Y')):
  for P,H,sk in ((2.0,1.0,.42),(2.0,1.0,.84),(3.0,1.5,.84),(1.26,.63,.42)):
    m,p=saw(a,b,P,H,K,sk);rep(f'{na} saw skin {sk}',m,p,H,[K]*4)
    if P==2.0 and sk==.84:
        m,p=saw(a,b,P,H,K,sk);rep(f'{na} saw skin {sk}',m,p,H,[K]*4,ct=.3)
print('--- G4 STANDING (layers across the tooth, 0.08 layers): A/K/B bands')
for a,b,na in ((C,Y,'C|Y'),(C,M,'C|M')):
  for wb,wc,g in ((.16,.08,.32),(.24,.08,.32),(.32,.16,.48)):
    m,p=two(a,b,wb,g,K,wc);rep(f'{na} band {wb}/core {wc}',m,p,.8,[K]*4)
