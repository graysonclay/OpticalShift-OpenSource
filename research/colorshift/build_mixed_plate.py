#!/usr/bin/env python3
"""CS-2 mixed: ColorShift tile plate. Standalone; no app code. Slots 1 C, 2 M, 3 Y, 4 K.
usage: build_mixed_plate.py <unpacked Kobra X CMYK shell dir> <out.3mf>
Ridges run along Y, so tilt the plate left/right (around Y). All parts are closed convex prisms."""
import json,sys,zipfile,re
from pathlib import Path
C,M,Y,K=0,1,2,3
THIN_BASE = "--sheet-walls" in sys.argv
BASE=0.44 if THIN_BASE else 0.84  # 0.20 first layer + 3 (sheet walls) or 8 x 0.08
L=25.0           # ridge length
W=24.0           # tile width across ridges
PITCH_X,PITCH_Y=W+4,L+10
MARGIN=4.0
parts={C:[],M:[],Y:[],K:[]}
def prism_xz(ch,poly,x0,y0,z0,length=L):
    """convex CCW (x,z) polygon extruded along +y"""
    parts[ch].append([[(x+x0,y0,z+z0) for x,z in poly],[(x+x0,y0+length,z+z0) for x,z in poly]])
def box(ch,x,y,w,d,z,h):
    prism_xz(ch,[(0,0),(w,0),(w,h),(0,h)],x,y,z,d)
def saw(x0,y0,P,H,sk,a,b,n):
    s=H/(P/2)
    for i in range(n):
        ox=x0+i*P
        prism_xz(a,[(0,0),(sk,0),(P/2,H-sk*s),(P/2,H)],ox,y0,BASE)
        prism_xz(b,[(P/2,H-sk*s),(P-sk,0),(P,0),(P/2,H)],ox,y0,BASE)
        prism_xz(K,[(sk,0),(P-sk,0),(P/2,H-sk*s)],ox,y0,BASE)
FONT={'T':['111','010','010','010','010'],'0':['111','101','101','101','111'],'1':['010','110','010','010','111'],
 '2':['111','001','111','100','111'],'3':['111','001','111','001','111'],'4':['101','101','111','001','001'],
 '5':['111','100','111','001','111'],'6':['111','100','111','101','111'],'7':['111','001','010','010','010'],'8':['111','101','111','101','111'],'9':['111','101','111','001','111'],'U':['101','101','101','101','111'],'P':['111','101','111','100','100']}
def text(s,x,y,px=0.84,ch=Y,h=0.24):
    for c in s:
        for r,row in enumerate(FONT[c]):
            for col,v in enumerate(row):
                if v=='1': box(ch,x+col*px,y+(4-r)*px,px,px,BASE,h)
        x+=4*px
    return x
# Candidate recipes, bottom-to-top repeating 0.08 mm bands. Names are IDs,
# not calibrated color promises. A=M:Y 1:2, B=C:M 1:2, D=C:Y 2:1.
RECIPES={'A':[Y,Y,M], 'B':[C,M,M], 'D':[C,C,Y]}
cols = rows = 3 if any(f in sys.argv for f in ("--recipe-controls", "--sheet-walls")) else 4
if "--posts" in sys.argv:
    cols,rows=3,1
PW=2*MARGIN+cols*W+(cols-1)*4
PH=2*MARGIN+rows*PITCH_Y+7
box(K,0,0,PW,PH,0,BASE)
def tile(ix,iy):return MARGIN+ix*PITCH_X,MARGIN+7.5+iy*PITCH_Y
def label(ix,iy,s):
    x,y=tile(ix,iy);text(s,x,y-6)
def clip(poly,z,above):
    out=[]
    for a,b in zip(poly,poly[1:]+poly[:1]):
        ia=(a[1]>=z-1e-9) if above else (a[1]<=z+1e-9)
        ib=(b[1]>=z-1e-9) if above else (b[1]<=z+1e-9)
        if ia:out.append(a)
        if ia!=ib:
            t=(z-a[1])/(b[1]-a[1]);out.append((a[0]+t*(b[0]-a[0]),z))
    clean=[]
    for p in out:
        if not clean or abs(p[0]-clean[-1][0])+abs(p[1]-clean[-1][1])>1e-8:clean.append(p)
    if len(clean)>1 and abs(clean[0][0]-clean[-1][0])+abs(clean[0][1]-clean[-1][1])<1e-8:clean.pop()
    return clean
specs=[('A','B',4),('B','A',4),('D','B',4),('A','B',6),
       ('A','A',4),('B','B',4),('D','D',4),([C],[M],4),
       ('A',None,0),('B',None,0),('D',None,0),([M,Y],None,0),
       ([C],None,0),([M],None,0),([Y],None,0),([K],None,0)]
if "--posts" in sys.argv:
    from segmented_layout import populate
    locations=populate(tile,label,box,BASE,fill_ends="--fill-ends" in sys.argv)
elif "--sheet-walls" in sys.argv:
    from sheet_layout import populate
    locations = populate(tile, label, box, BASE, W, L)
elif "--recipe-controls" in sys.argv:
    from rectangular_layout import shaped_ribs
    from shape_search import Shape
    profile = Shape('flare',3,.48,.24,27)  # Match the physical CS5 T6 file.
    locations = {}
    for i in range(9):
        col, row = i%3, i//3
        x,y = tile(col,2-row)
        name = f'T{i}'
        locations[name] = [x,y]
        label(col,2-row,name)
        cap = ((Y,M,Y),(M,M,M),(Y,Y,Y))[col]
        wall = ((C,M,M),(M,M,M),(C,C,C))[row]
        for k,tool in enumerate(cap):
            box(tool,x,y,W,L,BASE+k*.08,.08)
        shaped_ribs(prism_xz,x,y,BASE,W,profile,cap,wall)
elif any(flag in sys.argv for flag in ("--rectangular", "--cs4", "--cs5")):
    from rectangular_layout import populate
    from sweep_rectangles import variants
    shapes = None
    if "--cs5" in sys.argv:
        from shape_search import finalists, search
        shapes = finalists(search())
    locations = populate(tile, label, box, prism_xz, clip, BASE, W, L, variants() if "--cs4" in sys.argv else None, shapes)
else:
    locations={}
    for i,(left,right,pitch) in enumerate(specs):
        ix=i%4;iy=3-i//4;x,y=tile(ix,iy);locations['T'+str(i)]=[x,y];label(ix,iy,'T'+str(i))
        seq=lambda r: RECIPES[r] if isinstance(r,str) else r
        if not pitch:
            for k in range(12):box(seq(left)[k%len(seq(left))],x,y,W,L,BASE+k*.08,.08)
            continue
        for tooth in range(int(W/pitch)):
            for recipe,poly in [(seq(left),[(0,0),(pitch/2,0),(pitch/2,1.92)]),(seq(right),[(pitch/2,0),(pitch,0),(pitch/2,1.92)])]:
                for k in range(24):
                    cut=clip(clip(poly,k*.08,True),(k+1)*.08,False)
                    if len(cut)>=3:prism_xz(recipe[k%len(recipe)],cut,x+tooth*pitch,y,BASE)
# orientation: arrow + UP, reads correctly from above when +Y is away from you
tx=PW-MARGIN-11; ty=PH-MARGIN-3.4
box(Y,tx-5.5,ty,1.26,4.2,BASE,.24)
for j,hw in enumerate((2.52,1.68,0.84)): box(Y,tx-4.87-hw/2,ty+4.2+j*.42-.0,hw,.42,BASE,.24)
text('UP',tx,ty)
def mesh(ch):
    v=[];t=[]
    for a,b in parts[ch]:
        o=len(v);n=len(a);v+=a+b
        for i in range(n):
            j=(i+1)%n
            t+=[(o+i,o+n+j,o+j),(o+i,o+n+i,o+n+j)]   # outward for CCW xz extruded +y
        for i in range(1,n-1):
            t+=[(o,o+i,o+i+1),(o+n,o+n+i+1,o+n+i)]
    return v,t
def signed_volume(v,t):
    s=0
    for a,b,c in t:
        A,B,D=v[a],v[b],v[c]
        s+=(A[0]*(B[1]*D[2]-B[2]*D[1])-A[1]*(B[0]*D[2]-B[2]*D[0])+A[2]*(B[0]*D[1]-B[1]*D[0]))/6
    return s
NAMES={C:'Cyan',M:'Magenta',Y:'Yellow',K:'Black'}
objs=[];comp=[];cfg=[]
for ch,oid in ((C,1),(M,2),(Y,3),(K,4)):
    v,t=mesh(ch)
    sv=signed_volume(v,t)
    assert sv>0,(ch,sv)
    print(NAMES[ch],'volume mm3',round(sv,1),'tris',len(t))
    vs=''.join(f'<vertex x="{x:.4f}" y="{y:.4f}" z="{z:.4f}"/>' for x,y,z in v)
    ts=''.join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a,b,c in t)
    objs.append(f'<object id="{oid}" type="model"><mesh><vertices>{vs}</vertices><triangles>{ts}</triangles></mesh></object>')
    comp.append(f'<component p:path="/3D/Objects/cs2.model" objectid="{oid}" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>')
    cfg.append(f'''<part id="{oid}" subtype="normal_part"><metadata key="name" value="CS2 {NAMES[ch]}"/><metadata key="matrix" value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"/><metadata key="source_file" value="cs2"/><metadata key="source_object_id" value="0"/><metadata key="source_volume_id" value="{ch}"/><metadata key="extruder" value="{ch+1}"/></part>''')
NS='xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" xmlns:BambuStudio="http://schemas.bambulab.com/package/2021" xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06" requiredextensions="p"'
sub=f'<?xml version="1.0" encoding="UTF-8"?><model unit="millimeter" xml:lang="en-US" {NS}><metadata name="BambuStudio:3mfVersion">1</metadata><resources>{"".join(objs)}</resources><build/></model>'
ox,oy=130-PW/2,130-PH/2
top=f'<?xml version="1.0" encoding="UTF-8"?><model unit="millimeter" xml:lang="en-US" {NS}><metadata name="Application">BambuStudio-2.0.0.3</metadata><metadata name="BambuStudio:3mfVersion">1</metadata><metadata name="Title">CS-2 mixed ColorShift tiles</metadata><resources><object id="5" type="model"><components>{"".join(comp)}</components></object></resources><build><item objectid="5" transform="1 0 0 0 1 0 0 0 1 {ox} {oy} 0" printable="1"/></build></model>'
ms=f'''<?xml version="1.0" encoding="UTF-8"?><config><object id="5"><metadata key="name" value="CS-2 mixed ColorShift tiles"/><metadata key="extruder" value="4"/>{"".join(cfg)}</object><plate><metadata key="plater_id" value="1"/><metadata key="plater_name" value=""/><metadata key="locked" value="false"/><metadata key="filament_map_mode" value="Auto For Flush"/><metadata key="filament_maps" value="1 1 1 1"/><model_instance><metadata key="object_id" value="5"/><metadata key="instance_id" value="0"/><metadata key="identify_id" value="8"/></model_instance></plate><assemble></assemble></config>'''
if any(flag in sys.argv for flag in ("--rectangular", "--cs4", "--cs5")):
    top = top.replace("CS-2 mixed", "CS-3 rectangular")
    ms = ms.replace("CS-2 mixed", "CS-3 rectangular").replace("CS2 ", "CS3 ")
if "--cs4" in sys.argv:
    top = top.replace("CS-3", "CS-4")
    ms = ms.replace("CS-3", "CS-4").replace("CS3 ", "CS4 ")
if "--cs5" in sys.argv:
    top = top.replace("CS-3 rectangular", "CS-5 shape search")
    ms = ms.replace("CS-3 rectangular", "CS-5 shape search").replace("CS3 ", "CS5 ")
if "--recipe-controls" in sys.argv:
    top = top.replace("CS-2 mixed", "OpticalShift matched recipe")
    ms = ms.replace("CS-2 mixed", "OpticalShift matched recipe").replace("CS2 ", "Recipe control ")
if "--sheet-walls" in sys.argv:
    top = top.replace("CS-2 mixed", "OpticalShift sheet walls")
    ms = ms.replace("CS-2 mixed", "OpticalShift sheet walls").replace("CS2 ", "Sheet wall ")
if "--posts" in sys.argv:
    top=top.replace("CS-2 mixed","Segmented OpticalShift")
    ms=ms.replace("CS-2 mixed","Segmented OpticalShift").replace("CS2 ","Post ")
sh=Path(sys.argv[1]);ps=json.load(open(sh/'Metadata/project_settings.config',encoding='utf-8'))
ps.update({'initial_layer_print_height':'0.2','layer_height':'0.08','wall_generator':'arachne','wall_loops':'2','top_shell_layers':'4','bottom_shell_layers':'4',
           'initial_layer_line_width':'0.42','seam_position':'back','enable_support':'0','outer_wall_speed':'35','inner_wall_speed':'60','gap_infill_speed':'30','wipe_tower_x':['15'],'wipe_tower_y':['190']})
rels='<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/Objects/cs2.model" Id="rel-1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>'
root='<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel-1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>'
with zipfile.ZipFile(sys.argv[2],'w',zipfile.ZIP_DEFLATED) as z:
    z.write(sh/'[Content_Types].xml','[Content_Types].xml')
    z.writestr('_rels/.rels',root);z.writestr('3D/3dmodel.model',top);z.writestr('3D/_rels/3dmodel.model.rels',rels)
    z.writestr('3D/Objects/cs2.model',sub);z.writestr('Metadata/model_settings.config',ms)
    z.writestr('Metadata/project_settings.config',json.dumps(ps,indent=1))
print('plate',PW,'x',PH,'at',ox,oy)
json.dump({'PW':PW,'PH':PH,'ox':ox,'oy':oy,**({'base_mm':BASE} if THIN_BASE else {}),'tiles':locations},open(Path(sys.argv[2]).with_suffix('.layout.json'),'w'))
