#!/usr/bin/env python3
"""CS-1: ColorShift tile plate. Standalone; no app code. Slots 1 C, 2 M, 3 Y, 4 K.
usage: build_plate.py <unpacked Kobra X CMYK shell dir> <out.3mf>
Ridges run along Y, so tilt the plate left/right (around Y). All parts are closed convex prisms."""
import json,sys,zipfile,re
from pathlib import Path
C,M,Y,K=0,1,2,3
BASE=0.84        # 0.20 first layer + 8 x 0.08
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
 '5':['111','100','111','001','111'],'6':['111','100','111','101','111'],'7':['111','001','010','010','010'],'8':['111','101','111','101','111'],'U':['101','101','101','101','111'],'P':['111','101','111','100','100']}
def text(s,x,y,px=0.84,ch=Y,h=0.24):
    for c in s:
        for r,row in enumerate(FONT[c]):
            for col,v in enumerate(row):
                if v=='1': box(ch,x+col*px,y+(4-r)*px,px,px,BASE,h)
        x+=4*px
    return x
cols=3;rows=3
PW=2*MARGIN+cols*W+(cols-1)*4
PH=2*MARGIN+rows*PITCH_Y+7
box(K,0,0,PW,PH,0,BASE)
def tile(ix,iy): return MARGIN+ix*PITCH_X, MARGIN+7.5+iy*PITCH_Y
def label(ix,iy,s):
    x,y=tile(ix,iy); text(s,x,y-6)
saw(*tile(0,1),2.0,0.96,0.6,M,M,12); label(0,1,'T0')   # same relief, one colour: must not shift
saw(*tile(1,1),2.0,0.96,0.6,M,Y,12); label(1,1,'T1')
saw(*tile(2,1),2.0,0.96,0.6,C,M,12); label(2,1,'T2')
saw(*tile(0,0),3.0,1.52,0.84,M,Y,8); label(0,0,'T3')
x,y=tile(1,0); box(Y,x,y,W,L,BASE,0.48); label(1,0,'T4')  # 19 ribs: 18 x 1.26 + 0.42 = 23.1
for i in range(19): box(M,x+i*1.26+.24,y,0.42,L,BASE+.48,1.0)
x,y=tile(2,0); box(Y,x,y,W,L,BASE,0.32); box(M,x,y,W,L,BASE+.32,0.16); label(2,0,'T5')
# Additional controlled geometries: shallow, steep, and no black core.
saw(*tile(0,2),2.0,0.56,0.6,M,Y,12); label(0,2,'T6')
saw(*tile(1,2),2.0,1.76,0.6,M,Y,12); label(1,2,'T7')
x,y=tile(2,2)
for i in range(12):
    prism_xz(M,[(0,0),(1,0),(1,.96)],x+2*i,y,BASE)
    prism_xz(Y,[(1,0),(2,0),(1,.96)],x+2*i,y,BASE)
label(2,2,'T8')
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
    comp.append(f'<component p:path="/3D/Objects/cs1.model" objectid="{oid}" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>')
    cfg.append(f'''<part id="{oid}" subtype="normal_part"><metadata key="name" value="CS1 {NAMES[ch]}"/><metadata key="matrix" value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"/><metadata key="source_file" value="cs1"/><metadata key="source_object_id" value="0"/><metadata key="source_volume_id" value="{ch}"/><metadata key="extruder" value="{ch+1}"/></part>''')
NS='xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" xmlns:BambuStudio="http://schemas.bambulab.com/package/2021" xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06" requiredextensions="p"'
sub=f'<?xml version="1.0" encoding="UTF-8"?><model unit="millimeter" xml:lang="en-US" {NS}><metadata name="BambuStudio:3mfVersion">1</metadata><resources>{"".join(objs)}</resources><build/></model>'
ox,oy=130-PW/2,130-PH/2
top=f'<?xml version="1.0" encoding="UTF-8"?><model unit="millimeter" xml:lang="en-US" {NS}><metadata name="Application">BambuStudio-2.0.0.3</metadata><metadata name="BambuStudio:3mfVersion">1</metadata><metadata name="Title">CS-1 ColorShift tiles</metadata><resources><object id="5" type="model"><components>{"".join(comp)}</components></object></resources><build><item objectid="5" transform="1 0 0 0 1 0 0 0 1 {ox} {oy} 0" printable="1"/></build></model>'
ms=f'''<?xml version="1.0" encoding="UTF-8"?><config><object id="5"><metadata key="name" value="CS-1 ColorShift tiles"/><metadata key="extruder" value="4"/>{"".join(cfg)}</object><plate><metadata key="plater_id" value="1"/><metadata key="plater_name" value=""/><metadata key="locked" value="false"/><metadata key="filament_map_mode" value="Auto For Flush"/><metadata key="filament_maps" value="1 1 1 1"/><model_instance><metadata key="object_id" value="5"/><metadata key="instance_id" value="0"/><metadata key="identify_id" value="8"/></model_instance></plate><assemble></assemble></config>'''
sh=Path(sys.argv[1]);ps=json.load(open(sh/'Metadata/project_settings.config',encoding='utf-8'))
ps.update({'initial_layer_print_height':'0.2','layer_height':'0.08','wall_generator':'arachne','wall_loops':'2','top_shell_layers':'4','bottom_shell_layers':'4',
           'initial_layer_line_width':'0.42','seam_position':'back','enable_support':'0','outer_wall_speed':'35','inner_wall_speed':'60','gap_infill_speed':'30','wipe_tower_x':['15'],'wipe_tower_y':['190']})
rels='<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/Objects/cs1.model" Id="rel-1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>'
root='<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel-1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>'
with zipfile.ZipFile(sys.argv[2],'w',zipfile.ZIP_DEFLATED) as z:
    z.write(sh/'[Content_Types].xml','[Content_Types].xml')
    z.writestr('_rels/.rels',root);z.writestr('3D/3dmodel.model',top);z.writestr('3D/_rels/3dmodel.model.rels',rels)
    z.writestr('3D/Objects/cs1.model',sub);z.writestr('Metadata/model_settings.config',ms)
    z.writestr('Metadata/project_settings.config',json.dumps(ps,indent=1))
print('plate',PW,'x',PH,'at',ox,oy)
json.dump({'PW':PW,'PH':PH,'ox':ox,'oy':oy,'tiles':{f'T{i}':tile(*p) for i,p in enumerate([(0,1),(1,1),(2,1),(0,0),(1,0),(2,0),(0,2),(1,2),(2,2)])}},open(Path(sys.argv[2]).with_suffix('.layout.json'),'w'))
