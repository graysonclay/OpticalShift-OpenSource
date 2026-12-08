"""Periodic cross-section projection. Each profile consists of flat-ended layers."""
from dataclasses import dataclass
import math
import csv
import sys

STEP = .08

@dataclass(frozen=True)
class Shape:
    family: str
    pitch: float
    stem: float
    change: float
    layers: int

    def width(self, k):
        t = min(k/self.layers, 1.)
        if self.family == 'flare':
            factor = t
        elif self.family == 'taper':
            factor = -t
        elif self.family == 'waist':
            factor = -2*min(t, 1-t)
        elif self.family == 'bulge':
            factor = 2*min(t, 1-t)
        elif self.family == 'lip':
            factor = max(0, (t-.5)*2)
        else:
            factor = 0.
        return self.stem+self.change*factor

    def shaded_floor(self, angle):
        """Fraction of a top-down period that is exposed floor in direct shadow."""
        tangent = math.tan(math.radians(angle))
        widths = [self.width(k) for k in range(self.layers+4)]
        edge = max(widths)/2
        # Project the continuous rib onto the floor along light rays and
        # intersect periodic shadow intervals with the overhead-visible groove.
        lo = min(k*STEP*tangent-w/2 for k,w in enumerate(widths))
        hi = max(k*STEP*tangent+w/2 for k,w in enumerate(widths))
        if hi-lo >= self.pitch:
            return 1-2*edge/self.pitch
        amount = 0.
        for i in range(math.floor(-hi/self.pitch),math.ceil((self.pitch-lo)/self.pitch)+1):
            amount += max(0,min(self.pitch-edge,hi+i*self.pitch)-max(edge,lo+i*self.pitch))
        return amount/self.pitch

    def shares(self, angles):
        # Orthographic projected intervals. Add each connected trapezoid from
        # top to bottom. Only newly covered rays see that material.
        widths = [self.width(i) for i in range(self.layers+4)]
        result = []
        for a in angles:
            slope = math.tan(math.radians(a))
            lo = hi = -(self.layers+3)*STEP*slope
            previous = wall = 0.
            for k in reversed(range(self.layers+3)):
                for j in (k,k+1):
                    center = -j*STEP*slope
                    lo = min(lo,center-widths[j]/2)
                    hi = max(hi,center+widths[j]/2)
                covered = min(self.pitch, hi-lo)
                if k < self.layers:
                    wall += covered-previous
                previous = covered
            result.append(wall/self.pitch)
        return result

ANGLES = (0,5,10,30,35,45,55)
CONTROL = Shape('straight',3,.8,0,27)

def search():
    baseline = CONTROL.shares(ANGLES)
    rows = []
    for family in ('straight','flare','lip','waist','taper','bulge'):
        for p in (2.,2.4,3.):
            for stem in (.48,.56,.64,.72,.8,.96,1.2):
                for delta in ((0.,) if family=='straight' else (.08,.16,.24,.32,.48,.64)):
                    for layers in (18,21,24,27,30,33,36):
                        s = Shape(family,p,stem,delta,layers)
                        ws = [s.width(k) for k in range(layers+1)]
                        if min(ws)<.48-1e-6 or max(ws)>p-.8+1e-6:
                            continue
                        a=s.shares(ANGLES)
                        # Preserve the warm face and side shift across a range.
                        eligible = a[0]<.001 and all(a[i]>=baseline[i]-.04 for i in (3,4,5,6))
                        rows.append((s,a,eligible))
    return rows


def finalists(rows):
    def best(family,pitch):
        candidates = [(s,a) for s,a,ok in rows if ok and s.family==family and s.pitch==pitch]
        return min(candidates,key=lambda v:(v[1][1]+v[1][2],-min(v[1][4:]),v[0].layers))[0]
    stable_shadow = [(s,a) for s,a,ok in rows if ok and
                     s.shaded_floor(30)<=CONTROL.shaded_floor(30)+1e-8]
    shadow_pick = min(stable_shadow,key=lambda v:(round(v[1][1],8),-v[1][5]))[0]
    return [best('flare',3),best('lip',3),best('waist',3),CONTROL,
            best('flare',2.4),Shape('flare',3,.64,.16,27),shadow_pick,Shape('straight',2,.48,0,18)]


if __name__=='__main__':
    w=csv.writer(sys.stdout)
    w.writerow(['shape','pitch','stem','width_change','layers',*ANGLES,'floor_shadow_30','passes'])
    for s,a,ok in search():
        w.writerow([s.family,s.pitch,s.stem,s.change,s.layers,*a,s.shaded_floor(30),ok])
