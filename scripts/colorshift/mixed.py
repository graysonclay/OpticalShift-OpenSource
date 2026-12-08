"""CS2 mixed-recipe checks; geometry does not predict translucent color."""
import json, math, re, zipfile
import numpy as np
from metrics import read_meshes, section
RECIPES={'A':[2,2,1], 'B':[0,1,1], 'D':[0,0,2]}
FACES={'T0':('A','B',4),'T1':('B','A',4),'T2':('D','B',4),'T3':('A','B',6),'T4':('A','A',4),'T5':('B','B',4),'T6':('D','D',4)}

def recipe_sequences(path,layout):
    meshes=read_meshes(path);result={}
    for name,(left,right,pitch) in FACES.items():
        tx,ty=layout['tiles'][name];s,tools=section(meshes,layout['oy']+ty+12.537)
        observed=None
        for tooth in range(int(24/pitch)):
            tooth_result=[]
            for side in (-1,1):
                seq=[];x=layout['ox']+tx+tooth*pitch+pitch/2+side*.01
                for k in range(24):
                    z=.84+(k+.5)*.08
                    a=s[:,0];b=s[:,1];mask=((a[:,1]<=z)&(b[:,1]>z))|((b[:,1]<=z)&(a[:,1]>z))
                    ids=np.where(mask)[0];cross=a[ids,0]+(z-a[ids,1])*(b[ids,0]-a[ids,0])/(b[ids,1]-a[ids,1])
                    inside=[t for t in range(4) if np.count_nonzero((tools[ids]==t)&(cross>x))%2]
                    if len(inside)!=1:raise ValueError(f'{name}: ambiguous/missing recipe volume at layer {k}')
                    seq.append(inside[0])
                tooth_result.append(seq)
            if observed is not None and tooth_result!=observed:raise ValueError(name+": recipe varies between teeth")
            observed=tooth_result
        result[name]=observed
    return result

def check_recipes(observed):
    errors=[]
    for name,(a,b,_) in FACES.items():
        for side,recipe in enumerate((a,b)):
            expected=[RECIPES[recipe][k%3] for k in range(24)]
            if observed[name][side]!=expected:errors.append(f'{name} side {side}: mixed recipe order/dose changed or replaced by a pure filament')
    return errors

def check_visibility(m):
    errors=[]
    for name,(left,right,_) in FACES.items():
        for angle,recipe in [('-45',left),('45',right)]:
            f=m['tiles'][name][angle]
            if any(f[t]<.10 for t in set(RECIPES[recipe])):errors.append(f'{name}/{angle}: a mixed-color ingredient contributes <10% of opaque projected area')
    # Both recipe identities must remain directionally distinguishable.
    for name in ('T0','T1','T2','T3'):
        a=m['tiles'][name]['-45'];b=m['tiles'][name]['45']
        if sum(abs(x-y) for x,y in zip(a,b))/2<.15:errors.append(name+': mixed recipe directional contrast lost')
    return errors

def clipped_fraction(x,y,nx,ny,x0,x1,y0,y1):
    lo,hi=0.,1.
    for start,delta,mn,mx in ((x,nx-x,x0,x1),(y,ny-y,y0,y1)):
        if abs(delta)<1e-12:
            if not mn<=start<=mx:return 0.
        else:
            a,b=sorted(((mn-start)/delta,(mx-start)/delta));lo=max(lo,a);hi=min(hi,b)
    return max(0,hi-lo)

def sliced_recipes(path,layout):
    """Measure deposited E per material on each face in first 12 relief layers.
    Samples center of each tile, within each half ridge, away from the seam.
    Upper narrowing tips are separately covered by height/cost/reference checks.
    """
    result={name:[[[0.]*4 for _ in range(12)] for _ in range(2)] for name in FACES}
    with zipfile.ZipFile(path) as z:g=z.read('Metadata/plate_1.gcode').decode()
    x=y=zz=0.;tool=None;relative=False
    for line in g.splitlines():
        if line.startswith('M83'):relative=True
        if line.startswith('M82'):relative=False
        if line.startswith(';Z:'):zz=float(line[3:])
        mt=re.match(r'^T(\d+)',line)
        if mt and int(mt[1])<4:tool=int(mt[1])
        if not line.startswith(('G0 ','G1 ')):continue
        args={k:float(v) for k,v in re.findall(r'([XYE])(-?[\d.]+)',line.split(';')[0])};nx=args.get('X',x);ny=args.get('Y',y)
        k=round((zz-.84)/.08)-1
        if 0<=k<12 and abs(zz-(.84+(k+1)*.08))<1e-5 and args.get('E',0)>0 and tool is not None:
            if not relative:raise ValueError('absolute E unsupported')
            for name,(_,_,pitch) in FACES.items():
                tx,ty=layout['tiles'][name];xx=layout['ox']+tx;yy=layout['oy']+ty
                if max(y,ny)<yy+8 or min(y,ny)>yy+17:continue
                inset=((k+.5)*.08)/ (1.92/(pitch/2))+.05
                for tooth in range(int(24/pitch)):
                    base=xx+tooth*pitch;peak=base+pitch/2
                    for side,(a,b) in enumerate(((base+inset,peak-.21),(peak+.21,base+pitch-inset))):
                        f=clipped_fraction(x,y,nx,ny,a,b,yy+8,yy+17)
                        if f:result[name][side][k][tool]+=args['E']*f
        x,y=nx,ny
    return result

def check_sliced_recipes(result):
    errors=[]
    for name,(a,b,_) in FACES.items():
        for side,r in enumerate((a,b)):
            for k,doses in enumerate(result[name][side]):
                total=sum(doses);expected=RECIPES[r][k%3]
                if total<=0 or doses[expected]/total<.75:errors.append(f'{name} face {side} relief layer {k}: missing/wrong mixed ingredient in actual extrusion')
    return errors

def physical_mixed(path,candidate_sha):
    """Use paired measured controls, not assumed orange/violet RGB targets."""
    from metrics import sha
    d=json.loads(path.read_text())
    if d.get('candidate_sha256')!=candidate_sha:raise ValueError('physical export hash mismatch')
    for key in ('printer','lighting','measurement_method','instrument_or_camera','capture_protocol'):
        if not d.get(key):raise ValueError('missing '+key)
    if d.get('nozzle_mm')!=.4 or d.get('layer_height_mm')!=.08:raise ValueError('wrong physical setup')
    if len(set(d.get('spool_ids',[])))!=4:raise ValueError('four actual spool identifiers required')
    if not d.get('source_files'):raise ValueError('source captures/instrument files required')
    for f in d['source_files']:
        if sha(path.parent/f['path'])!=f['sha256']:raise ValueError('source hash mismatch')
    rows={}
    for r in d['measurements']:
        lab=r['lab'];key=(r['print_id'],r['tile'],r['angle_deg'])
        if key in rows or len(lab)!=3 or not all(type(v) in (int,float) and math.isfinite(v) for v in lab) or not 0<=lab[0]<=100 or any(abs(v)>160 for v in lab[1:]):raise ValueError('invalid/duplicate Lab sample')
        rows[key]=lab
    prints=sorted({k[0] for k in rows})
    if len(prints)<3:raise ValueError('three independent prints required')
    errors=[];details={};refs={'A':'T4','B':'T5','D':'T6'}
    dist=lambda a,b:math.sqrt(sum((x-y)**2 for x,y in zip(a,b)))
    ab=lambda a,b:dist(a[1:],b[1:])
    for pid in prints:
        for tile in [f'T{i}' for i in range(16)]:
            for angle in (-45,0,45):
                if (pid,tile,angle) not in rows:raise ValueError(f'missing {pid}/{tile}/{angle}')
        details[pid]={}
        for tile in ('T0','T1','T2','T3'):
            left,right,_=FACES[tile];v={}
            for angle,recipe in ((-45,left),(45,right)):
                actual=rows[pid,tile,angle];target=rows[pid,refs[recipe],angle]
                error=dist(actual,target);pure=min(ab(actual,rows[pid,'T'+str(i),angle]) for i in range(12,16))
                v[str(angle)]={'deltaE76_to_mixed_ridge_reference':error,'min_ab_distance_to_pure_controls':pure}
                if error>12:errors.append(f'{pid}/{tile}/{angle}: mixed reference error >12 DeltaE76')
                if pure<5:errors.append(f'{pid}/{tile}/{angle}: appearance indistinguishable from a pure control (<5 ab units)')
            shift=ab(rows[pid,tile,-45],rows[pid,tile,45]);v['chromatic_shift_ab']=shift
            control=max(ab(rows[pid,refs[r],-45],rows[pid,refs[r],45]) for r in (left,right))
            if shift<10 or shift-control<5:errors.append(f'{pid}/{tile}: insufficient shift beyond same-mixture controls')
            details[pid][tile]=v
    for tile in ('T0','T1','T2','T3'):
        shifts=[details[p][tile]['chromatic_shift_ab'] for p in prints]
        if max(shifts)-min(shifts)>5:errors.append(tile+': repeat spread >5 ab units')
    return {'status':'FAIL' if errors else 'PASS_MEASURED_CRITERIA','errors':errors,'per_print':details,'criteria':'Provisional: DeltaE76 <=12 to mixed ridge control, >=5 ab from pure controls, shift >=10 and >=5 above controls, repeat spread <=5. Flat references recorded for diagnosis. Not instrument certification.'}
