import struct,math
def prism(fn,poly,L=30):
    # poly: list of (x,z) CCW, extruded along y 0..L, triangulated fan (convex only)
    tris=[]
    n=len(poly)
    for i in range(n):
        a=poly[i];b=poly[(i+1)%n]
        tris+=[((a[0],0,a[1]),(b[0],0,b[1]),(b[0],L,b[1])),((a[0],0,a[1]),(b[0],L,b[1]),(a[0],L,a[1]))]
    for i in range(1,n-1):
        p=poly[0];q=poly[i];r=poly[i+1]
        tris.append(((p[0],0,p[1]),(r[0],0,r[1]),(q[0],0,q[1])) if False else ((p[0],0,p[1]),(q[0],0,q[1]),(r[0],0,r[1])))
        tris.append(((p[0],L,p[1]),(r[0],L,r[1]),(q[0],L,q[1])))
    return tris
def write(fn,tr):
    with open(fn,'wb') as f:
        f.write(b'\0'*80+struct.pack('<I',len(tr)))
        for t in tr:
            f.write(struct.pack('<12fH',0,0,0,*t[0],*t[1],*t[2],0))
def area(p): return .5*sum(p[i][0]*p[(i+1)%len(p)][1]-p[(i+1)%len(p)][0]*p[i][1] for i in range(len(p)))
def many(fn,polys,N,P,base=0.0):
    tr=[];v=0
    for k in range(N):
        for p in polys:
            q=[(x+k*P,z+base) for x,z in p]
            tr+=prism(fn,q); v+=area(q)*30
    if base:
        b=[(0,0),(N*P,0),(N*P,base),(0,base)]; tr+=prism(fn,b); v+=area(b)*30
    write(fn,tr);print(fn,'mesh mm3',round(v,1),len(tr))
B=.32;N=14
many('rib42.stl',[[(0,0),(.42,0),(.42,1.0),(0,1.0)]],N,1.26,B)
many('rib27.stl',[[(0,0),(.27,0),(.27,1.0),(0,1.0)]],N,.81,B)
for P,H,sk in ((2.0,1.0,.84),(3.0,1.5,.84),(2.0,1.0,.42)):
    # left flank skin only (a parallelogram-ish: from apex down): core below by horizontal skin
    a=(0,0);ap=(P/2,H);sl=H/(P/2)
    fl=[(0,0),(sk,0),(P/2,H-sk*sl) if P/2>sk else (P/2,0),(P/2,H)]
    many(f'saw{P}_{sk}_flank.stl',[fl],N if P==2 else 9,P,0)
