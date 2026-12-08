"""Three internal coupons for slicer qualification, from left to right."""
from itertools import groupby

# Pitch, width, length, longitudinal gap, stagger, colored wall layers.
COUPONS=((3.,.6,6.4,.8,True,24),(3.,.6,25.,0.,False,24),(2.,.8,.8,.48,True,36))


def end_filled(spec,segments=3):
    pitch,width,_,gap,stagger,_=spec
    span=(25-(segments-1)*gap)/segments
    for col in range(round(24/pitch)):
        lengths=[span]*segments
        if stagger and col%2:
            # Shift the two internal gaps by a quarter period. Both
            # terminal segments remain longer than five millimeters.
            shift=(span+gap)/4
            lengths[0]-=shift
            lengths[-1]+=shift
        y=0.
        for length in lengths:
            yield (col+.5)*pitch-width/2,y,width,length
            y+=length+gap


def islands(spec):
    pitch,width,length,gap,stagger,_=spec
    for col in range(round(24/pitch)):
        left=(col+.5)*pitch-width/2
        period=length+gap
        start=period/2 if stagger and col%2 else 0.
        for j in range(-1,round(25/period)+2):
            lo=max(0.,start+j*period)
            hi=min(25.,start+j*period+length)
            if hi-lo>=length-1e-8:
                yield left,lo,width,hi-lo


def populate(tile,label,box,base,fill_ends=False):
    layout={}
    for i,spec in enumerate(COUPONS):
        x,y=tile(i,0)
        layout[f'T{i}']=[x,y]
        label(i,0,f'T{i}')
        for k,mat in enumerate((2,1,2)):
            box(mat,x,y,24,25,base+k*.08,.08)
        tools=[0,1,1]*(spec[-1]//3)+[2,1,2]
        rectangles=end_filled(spec) if fill_ends and i==0 else islands(spec)
        for l,b,w,d in rectangles:
            k=0
            for mat,layers in groupby(tools):
                n=sum(1 for _ in layers)
                box(mat,x+l,y+b,w,d,base+.24+k*.08,n*.08)
                k+=n
    return layout
