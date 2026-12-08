"""Independent evaluation of exported CS1 3MF geometry. No optical color claims."""
import hashlib
import json
import math
import posixpath
import re
import zipfile
from collections import Counter, defaultdict
import xml.etree.ElementTree as ET
import numpy as np
from shapely.geometry import MultiPoint

NS = {'m': 'http://schemas.microsoft.com/3dmanufacturing/core/2015/02'}
PROD = '{http://schemas.microsoft.com/3dmanufacturing/production/2015/06}'
ANGLES = (-60, -45, -30, 0, 30, 45, 60)
PAIRS = {'T1': (1, 2), 'T2': (0, 1), 'T3': (1, 2), 'T6': (1, 2), 'T7': (1, 2), 'T8': (1, 2)}

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def matrix(s):
    m = np.eye(4)
    if s:
        a = np.array([float(x) for x in s.split()])
        if a.size != 12 or not np.isfinite(a).all():
            raise ValueError('invalid transform')
        m[:3, :3] = a[:9].reshape(3, 3).T
        m[:3, 3] = a[9:]
    return m

def read_meshes(path):
    """Resolve the actual build tree and transforms, not unused resource meshes."""
    with zipfile.ZipFile(path) as z:
        if sum(i.file_size for i in z.infolist()) > 100_000_000:
            raise ValueError('3MF exceeds benchmark resource limit')
        cfg = ET.fromstring(z.read('Metadata/model_settings.config'))
        part_tools = {}
        for obj in cfg.findall('object'):
            for part in obj.findall('part'):
                ids = [e.attrib['value'] for e in part.findall('metadata') if e.attrib.get('key') == 'extruder']
                if len(ids) != 1:
                    raise ValueError('part has no unique extruder')
                key = (obj.attrib['id'], part.attrib['id'])
                part_tools[key] = int(ids[0]) - 1
        cache = {}
        def resource(name):
            if name not in cache:
                cache[name] = ET.fromstring(z.read(name))
            root = cache[name]
            if root.attrib.get('unit', 'millimeter') != 'millimeter':
                raise ValueError('benchmark requires millimeters')
            return root
        meshes = []
        def visit(name, oid, transform, parent, stack):
            key = (name, oid)
            if key in stack or len(stack) > 16:
                raise ValueError('cyclic/deep build tree')
            obj = resource(name).find(f"m:resources/m:object[@id='{oid}']", NS)
            if obj is None:
                raise ValueError('missing component')
            mesh = obj.find('m:mesh', NS)
            if mesh is not None:
                tool = part_tools.get((parent, oid))
                if tool not in range(4):
                    raise ValueError('missing/invalid CMYK tool assignment')
                v = np.array([[float(e.attrib[k]) for k in ('x', 'y', 'z')] for e in mesh.findall('m:vertices/m:vertex', NS)])
                f = np.array([[int(e.attrib[k]) for k in ('v1', 'v2', 'v3')] for e in mesh.findall('m:triangles/m:triangle', NS)])
                if not len(v) or not len(f) or not np.isfinite(v).all() or f.min() < 0 or f.max() >= len(v):
                    raise ValueError('empty/nonfinite/invalid mesh')
                if len(v)>200000 or len(f)>100000:raise ValueError('mesh exceeds CS1 evaluator budget')
                v = v @ transform[:3, :3].T + transform[:3, 3]
                if not np.isfinite(v).all() or np.abs(v).max()>10000:raise ValueError('invalid transformed coordinates')
                meshes.append((tool, v, f))
            for c in obj.findall('m:components/m:component', NS):
                target = c.attrib.get(PROD + 'path', name)
                target = target.lstrip('/') if target.startswith('/') else (name if target == name else posixpath.normpath(posixpath.join(posixpath.dirname(name), target)))
                visit(target, c.attrib['objectid'], transform @ matrix(c.attrib.get('transform')), parent or oid, stack + [key])
        root = resource('3D/3dmodel.model')
        for item in root.findall('m:build/m:item', NS):
            if item.attrib.get('printable', '1') == '0':
                continue
            visit('3D/3dmodel.model', item.attrib['objectid'], matrix(item.attrib.get('transform')), None, [])
        if not meshes:
            raise ValueError('empty build')
        return meshes

def topology(meshes):
    volumes = [0.] * 4
    prisms=[]
    for tool, v, f in meshes:
        # Slicer round-trips use float32 coordinates. CS1 source is authored at
        # 0.0001 mm precision; normalize only topology/contact tests to that grid.
        v=np.round(v,4)
        edges = Counter()
        direction = Counter()
        parent = list(range(len(v)))
        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i
        for a, b, c in f:
            if len({a, b, c}) != 3 or np.linalg.norm(np.cross(v[b]-v[a], v[c]-v[a])) < 1e-9:
                raise ValueError('degenerate triangle')
            for x, y in ((a,b),(b,c),(c,a)):
                key = tuple(sorted((x,y)))
                edges[key] += 1
                direction[key] += 1 if x < y else -1
                parent[find(x)] = find(y)
        if any(n != 2 for n in edges.values()) or any(direction.values()):
            raise ValueError('nonmanifold/open/inconsistently wound shell')
        shell_vol = defaultdict(float)
        for a,b,c in f:
            shell_vol[find(a)] += float(np.dot(v[a],np.cross(v[b],v[c])))/6
        if min(shell_vol.values()) <= 1e-7:
            raise ValueError('inverted/zero-volume shell')
        shell_vertices=defaultdict(set)
        for a,b,c in f:shell_vertices[find(a)].update((a,b,c))
        for sid,indices in shell_vertices.items():
            points=v[list(indices)];ys=np.unique(np.round(points[:,1],6))
            if len(ys)!=2:raise ValueError('unsupported non-prismatic CS1 geometry; evaluator extension required')
            hull=MultiPoint(points[:,[0,2]]).convex_hull
            if hull.geom_type!='Polygon' or abs(hull.area*(ys[1]-ys[0])-shell_vol[sid])>max(1e-5,shell_vol[sid]*1e-5):
                raise ValueError('unsupported non-convex CS1 shell; evaluator extension required')
            prisms.append((tool,ys[0],ys[1],hull))
        volumes[tool] += sum(shell_vol.values())
    contacts=[set() for _ in prisms];grounded=set()
    bounds=[p[3].bounds for p in prisms]
    for i,(ch,lo,hi,a) in enumerate(prisms):
        if abs(bounds[i][1])<1e-6:grounded.add(i)
        for j in range(i):
            ch2,lo2,hi2,b=prisms[j];dy=min(hi,hi2)-max(lo,lo2)
            if dy < -1e-6:continue
            ax,az,bx,bz=bounds[i];cx,cz,dx,dz=bounds[j]
            if bx<cx-1e-6 or dx<ax-1e-6 or bz<cz-1e-6 or dz<az-1e-6:continue
            common=a.intersection(b)
            if dy>1e-6 and common.area*dy>1e-5:raise ValueError('overlapping solid volumes')
            if (dy>1e-6 and common.length>1e-6) or (abs(dy)<1e-6 and common.area>1e-6):
                contacts[i].add(j);contacts[j].add(i)
    queue=list(grounded)
    while queue:
        for j in contacts[queue.pop()]-grounded:grounded.add(j);queue.append(j)
    if len(grounded)!=len(prisms):raise ValueError('floating/disconnected solid')
    return volumes

def section(meshes, y):
    segments=[]; tools=[]
    for tool,v,f in meshes:
        triangles=v[f]
        cutting=(triangles[:,:,1].min(axis=1)<y)&(triangles[:,:,1].max(axis=1)>y)
        for tri in triangles[cutting]:
            pts=[]
            for a,b in ((tri[0],tri[1]),(tri[1],tri[2]),(tri[2],tri[0])):
                if (a[1] <= y < b[1]) or (b[1] <= y < a[1]):
                    q=(y-a[1])/(b[1]-a[1]); pts.append((a+q*(b-a))[[0,2]])
            if len(pts)==2 and np.linalg.norm(pts[0]-pts[1])>1e-8:
                segments.append(pts); tools.append(tool)
    return np.array(segments),np.array(tools)

def visible_fractions(segments, tools, x, angle, rays=240, footprint=(6, 18)):
    """Orthographic first-hit visibility, opaque geometry only. Include self-occlusion.
    Sample a fixed central 12 mm footprint to avoid neighboring tile contamination.
    Intersections are linear in view coordinates, not assigned by surface normals.
    """
    a=math.radians(angle); u=np.array([math.cos(a),-math.sin(a)]); w=np.array([math.sin(a),math.cos(a)])
    q=segments @ u; depth=segments @ w
    lo, hi = footprint
    samples = x + lo + (np.arange(rays) + .5) * ((hi-lo)/rays)
    samples=samples*math.cos(a)-.84*math.sin(a)
    denom=q[:,1]-q[:,0]
    valid=np.abs(denom)>1e-10
    q=q[valid];depth=depth[valid];tools=tools[valid];denom=denom[valid]
    t=(samples[:,None]-q[None,:,0])/denom
    d=depth[None,:,0]+t*(depth[:,1]-depth[:,0])
    d[(t < 0)|(t > 1)]=-np.inf
    hit=np.isfinite(d.max(axis=1))
    chosen=tools[d.argmax(axis=1)]
    return [float(np.count_nonzero(hit & (chosen==k))/rays) for k in range(4)]+[float(1-hit.mean())]

def measure(path, layout):
    meshes=read_meshes(path)
    volumes=topology(meshes)
    v=np.concatenate([v for _,v,_ in meshes])
    b=[v.min(axis=0).tolist(),v.max(axis=0).tolist()]
    result={'volumes_mm3':volumes,'bounds_mm':b,'tiles':{}}
    for name,(tx,ty) in layout['tiles'].items():
        views={str(a):[] for a in ANGLES}
        for offset in (3.137,12.537,21.137):
            s,t=section(meshes,layout['oy']+ty+offset)
            for a in ANGLES:
                views[str(a)].append(visible_fractions(s,t,layout['ox']+tx,a))
        result['tiles'][name]={a:np.mean(v,axis=0).tolist() for a,v in views.items()}
    return result

def geometry_signature(path):
    """Order-independent material/triangle signature at source precision."""
    faces=[]
    for tool,v,f in read_meshes(path):
        v=np.round(v,4)
        for triangle in v[f]:
            pts=[tuple(float(x) for x in p) for p in triangle]
            canonical=min(tuple(pts[i:]+pts[:i]) for i in range(3))
            faces.append((tool,canonical))
    return hashlib.sha256(repr(sorted(faces)).encode()).hexdigest()

def compare(candidate, reference, pairs=PAIRS):
    errors=[]
    def check(ok,message):
        if not ok:errors.append(message)
    check(np.allclose(candidate['bounds_mm'],reference['bounds_mm'],atol=.02,rtol=0),'CS1 dimensions/placement changed (>0.02 mm)')
    for k,(c,r) in enumerate(zip(candidate['volumes_mm3'],reference['volumes_mm3'])):
        check(abs(c-r)<=max(1,r*.02),f'tool {k}: material volume changed >2%')
    for tile,views in reference['tiles'].items():
        for angle,ref in views.items():
            actual=candidate['tiles'][tile][angle]
            check(actual[4]<.005,f'{tile} {angle}: missing surface')
            check(max(abs(a-b) for a,b in zip(actual,ref))<=.04,f'{tile} {angle}: visible material fraction drift >4 percentage points')
        if tile in pairs:
            left,right=pairs[tile]
            for angle,tool in [('-45',left),('45',right)]:
                gain=candidate['tiles'][tile][angle][tool]-candidate['tiles'][tile][str(-int(angle))][tool]
                check(gain>.25,f'{tile}: lost directional separation for tool {tool}')
    return errors

def sliced_metrics(path, layout):
    with zipfile.ZipFile(path) as z:
        g=z.read('Metadata/plate_1.gcode').decode()
        settings=json.loads(z.read('Metadata/project_settings.config'))
        info=ET.fromstring(z.read('Metadata/slice_info.config'))
    if 'AnycubicSlicerNext 2.0.0.3' not in g[:500]:
        raise ValueError('different slicer version: requalification required')
    if settings['printer_settings_id']!='Anycubic Kobra X 0.4 nozzle':
        raise ValueError('wrong printer profile')
    if re.search(r'^G[23] ',g,re.M):raise ValueError('arc G-code unsupported by this evaluator')
    fields={e.attrib['key']:e.attrib['value'] for e in info.findall('.//plate/metadata')}
    if fields.get('outside')!='false':raise ValueError('slice outside bed')
    x=y=0.;zz=0.;tool=None;relative=False; first=set()
    tiles={name:{'tools':set(),'top_z':0.,'extruded_mm':0.} for name in layout['tiles']}
    for line in g.splitlines():
        if line.startswith('M83'):relative=True
        if line.startswith('M82'):relative=False
        if line.startswith(';Z:'):zz=float(line[3:])
        mt=re.match(r'^T(\d+)',line)
        if mt and int(mt[1])<4:tool=int(mt[1])
        if not line.startswith(('G0 ','G1 ')):continue
        args={k:float(v) for k,v in re.findall(r'([XYE])(-?[\d.]+)',line.split(';')[0])}
        nx=args.get('X',x);ny=args.get('Y',y)
        if args.get('E',0)>0 and (nx!=x or ny!=y) and zz>0 and tool is not None:
            if not relative:raise ValueError('absolute E unsupported')
            if not all(0<=v<=260 for v in (x,y,nx,ny)):raise ValueError('extrusion outside bed')
            for name,(tx,ty) in layout['tiles'].items():
                # Clip long backing/infill lines; endpoints can lie outside a tile.
                lo,hi=0.,1.
                for start,delta,mn,mx in ((x,nx-x,layout['ox']+tx,layout['ox']+tx+24),(y,ny-y,layout['oy']+ty,layout['oy']+ty+25)):
                    if abs(delta)<1e-12:
                        if not mn<=start<=mx:hi=-1
                    else:
                        a,b=sorted(((mn-start)/delta,(mx-start)/delta));lo=max(lo,a);hi=min(hi,b)
                if hi>lo:
                    d=tiles[name];d['tools'].add(tool);d['top_z']=max(d['top_z'],zz);d['extruded_mm']+=args['E']*(hi-lo)
                    if abs(zz-.2)<1e-6:first.add(tool)
        x,y=nx,ny
    if first!={3}:raise ValueError('first layer is not black-only')
    for d in tiles.values():d['tools']=sorted(d['tools'])
    return {'tiles':tiles,'seconds':int(fields['prediction']),'grams':float(fields['weight']),
            'settings_sha256':hashlib.sha256(json.dumps(settings,sort_keys=True).encode()).hexdigest(),
            'warnings':[e.attrib for e in info.findall('.//warning')]}

def compare_slices(c,r):
    errors=[]
    if c['settings_sha256']!=r['settings_sha256']:errors.append('slicer settings changed: explicit requalification required')
    if c['warnings']!=r['warnings']:errors.append('slicer warnings changed')
    for k in ('seconds','grams'):
        if c[k]>r[k]*1.10:errors.append(f'slicer {k} increased >10%')
    for name,ref in r['tiles'].items():
        a=c['tiles'][name]
        if a['tools']!=ref['tools']:errors.append(f'{name}: sliced material missing/swapped')
        if abs(a['top_z']-ref['top_z'])>.081:errors.append(f'{name}: sliced height changed >one layer')
        if abs(a['extruded_mm']-ref['extruded_mm'])>max(.1,ref['extruded_mm']*.08):errors.append(f'{name}: sliced extrusion changed >8%')
    return errors
