#!/usr/bin/env python3
"""CS0 G-code VISUALISER, not a checker: it draws what the G-code extrudes (top view and cross-sections) and
prints a few slice numbers, for a person to look at. It asserts nothing and has no failing exit status, so a
wrong slice passes it. It also reads G2/G3 arcs as straight lines and ignores whether E is absolute or relative
(E is used only to tell extruding moves apart). For a pass/fail check of a plate's filaments per region and layer, use the
checkers in scripts/colorshift/ (view_plate_check.py, image_plate.py, rectangular.py ...).

usage: check_cs0.py <plate_1.gcode> <layout.json> <sliced.3mf> <out.png>"""
import re,sys,json,zipfile,numpy as np
from PIL import Image,ImageDraw
g,lay,s3,out=sys.argv[1:5]
L=json.load(open(lay));ox,oy=L['ox'],L['oy']
COL=[(35,163,199),(207,79,128),(243,229,0),(30,30,30)]
tool=None;x=y=z=0;e_rel=False;layer=-1;zs={};segs=[];feat='';changes=0;last=None
for l in open(g):
    if l.startswith(';LAYER_CHANGE'):layer+=1;continue
    if l.startswith(';Z:') and layer>=0:zs[layer]=float(l[3:]);continue
    if l.startswith('; FEATURE:') or l.startswith(';TYPE:'):feat=l.split(':',1)[1].strip();continue
    if l.startswith('M83'):e_rel=True
    m=re.match(r'^T(\d+)',l)
    if m:
        t=int(m.group(1))
        if t<4:
            if last is not None and t!=last:changes+=1
            tool=t;last=t
        continue
    if l.startswith(('G1 ','G0 ','G2 ','G3 ')):
        mx=re.search(r'X(-?[\d.]+)',l);my=re.search(r'Y(-?[\d.]+)',l);me=re.search(r'E(-?[\d.]+)',l)
        nx=float(mx.group(1)) if mx else x;ny=float(my.group(1)) if my else y
        if me and float(me.group(1))>0 and (mx or my) and layer>=0 and 'ower' not in feat:
            segs.append((layer,tool,x,y,nx,ny,float(me.group(1))))
        x,y=nx,ny
print('layers',layer+1,'top z',zs.get(layer),'first z',zs.get(0),zs.get(1),'tool changes',changes)
si=zipfile.ZipFile(s3).read('Metadata/slice_info.config').decode()
print('predicted s',re.search(r'key="prediction" value="(\d+)"',si).group(1),'g',re.search(r'key="weight" value="([\d.]+)"',si).group(1),re.findall(r'<filament id="(\d+)"[^>]*used_g="([\d.]+)"',si))
S=np.array(segs)
sc=40;zsc=40
ims=[]
info={}
for name,(tx,ty) in L['tiles'].items():
    x0=tx+ox;ymid=ty+oy+12.5;W=24;Hmax=2.6
    img=Image.new('RGB',(int(W*sc)+40,int(Hmax*zsc)+24),(245,245,245));d=ImageDraw.Draw(img)
    d.text((4,2),name,fill=(0,0,0))
    # per layer, per tool: x coverage of extrusion crossing the mid-Y band
    a=np.full((int(Hmax/0.02),int(W/0.01)),-1,int)
    tot={}
    for lyr,t,xa,ya,xb,yb,e in segs:
        if t is None:continue
        if max(xa,xb)<x0 or min(xa,xb)>x0+W:continue
        n=max(1,int(np.hypot(xb-xa,yb-ya)/.1))
        # keep segments within band 4 mm around mid
        if max(ya,yb)<ymid-2 or min(ya,yb)>ymid+2:continue
        zz=zs.get(lyr,0)
        xl,xr=min(xa,xb),max(xa,xb)
        if abs(ya-yb)<abs(xa-xb) and xr-xl>0:  # transverse fill
            pass
        px0=(xl-.21-x0)*sc;px1=(xr+.21-x0)*sc
        yy=int((Hmax-zz)*zsc)+20;h=max(2,int(.08*zsc))
        d.rectangle([px0+20,yy,px1+20,yy+h],fill=COL[t])
        tot[t]=tot.get(t,0)+1
    ims.append(img);info[name]=tot
print(info)
W_=max(i.width for i in ims)
sheet=Image.new('RGB',(W_*2,sum(i.height for i in ims[:3])),(255,255,255))
for k,i in enumerate(ims):sheet.paste(i,(W_*(k//3),(k%3)*i.height))
sheet.save(out)
# top-down at top of each layer: last tool painted
top=Image.new('RGB',(int(L['PW']*12),int(L['PH']*12)),(255,255,255));d=ImageDraw.Draw(top)
for lyr,t,xa,ya,xb,yb,e in segs:
    if t is None:continue
    H=L['PH']
    p=lambda X,Y:((X-ox)*12,(H-(Y-oy))*12)
    d.line([p(xa,ya),p(xb,yb)],fill=COL[t],width=5)
top.save(out.replace('.png','-top.png'))
