"""CS4 bounded geometry search. Dimensions are mm, angles measured from normal."""
import csv
import math
import sys


def wall_share(pitch, top, layers, angle):
    tangent = math.tan(math.radians(abs(angle)))
    gap = pitch-top
    # The near cap edge occludes the uppermost 0.24 mm of the colored profile.
    return (min(gap, (layers*.08+.24)*tangent)-min(gap, .24*tangent))/pitch


def search():
    baseline = (4., 1.2, 36)  # CS3 T5
    rows = []
    for count in range(5, 17):
        for hundredths in (48, 60, 72, 80, 96, 120, 144, 160):
            for layers in range(9, 40, 3):
                p, w = 24/count, hundredths/100
                if w+.8 > p:
                    continue
                s = [wall_share(p,w,layers,a) for a in (5,30,45)]
                passes = (s[0] <= wall_share(*baseline,5)+1e-9 and
                          all(a+1e-9 >= wall_share(*baseline,b) for a,b in zip(s[1:],(30,45))))
                rows.append((p,w,layers,*s,passes))
    return rows


def winner(min_width):
    return min((r for r in search() if r[-1] and r[1]>=min_width),
               key=lambda r:(r[0], r[3], -r[1], -r[5]))[:3]


def variants():
    conservative, thin = winner(.8), winner(.48)
    return [conservative, thin, (4,1.2,30), (4,1.2,24), (4,1.2,36),
            (conservative[0],conservative[1],conservative[2]-3),
            (thin[0],thin[1],thin[2]-3), (2.4,.8,21)]


if __name__ == '__main__':
    writer=csv.writer(sys.stdout)
    writer.writerow(['pitch','top','wall_layers','sidewall_at_5','sidewall_at_30','sidewall_at_45','matches_T5_limits'])
    writer.writerows(search())
