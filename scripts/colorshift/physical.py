"""Measured-data gate. Accepts measured CIELAB, never derives it from simulation.
Thresholds are provisional engineering acceptance criteria, not calibration accuracy.
"""
import json
import math
from pathlib import Path
from statistics import mean
from metrics import sha, PAIRS

def evaluate(path, candidate_sha):
    d=json.loads(path.read_text())
    if d.get('candidate_sha256')!=candidate_sha:raise ValueError('physical data belongs to another export')
    for field in ('printer','nozzle_mm','layer_height_mm','spool_ids','lighting','measurement_method','instrument_or_camera','capture_protocol'):
        if not d.get(field):raise ValueError('missing physical provenance: '+field)
    if d['nozzle_mm']!=.4 or d['layer_height_mm']!=.08:raise ValueError('physical setup does not match CS1 0.4/0.08 mm protocol')
    if len(d['spool_ids'])!=4 or len(set(d['spool_ids']))!=4:raise ValueError('four distinct spool IDs required')
    sources=d.get('source_files',[])
    if not sources:raise ValueError('missing measurement/capture source files')
    for item in sources:
        p=(path.parent/item['path']).resolve()
        if not p.is_file() or sha(p)!=item['sha256']:raise ValueError('physical source hash mismatch')
    groups={}
    for row in d['measurements']:
        lab=row['lab'];angle=row['angle_deg'];tile=row['tile'];pid=row['print_id']
        if len(lab)!=3 or not all(type(x) in (int,float) and math.isfinite(x) for x in lab):raise ValueError('invalid measured Lab')
        if not 0<=lab[0]<=100 or any(abs(x)>160 for x in lab[1:]):raise ValueError('Lab outside permitted range')
        if angle not in (-45,0,45) or tile not in ('T0','T1','T2','T3','T4','T5','T6','T7','T8') or not pid:raise ValueError('invalid measurement identity')
        key=(pid,tile,angle)
        if key in groups:raise ValueError('duplicate measurement')
        groups[key]=lab
    ids=sorted(set(k[0] for k in groups))
    if len(ids)<3:raise ValueError('three independent print IDs required (not three photos of one print)')
    required={*PAIRS,'T0','T5'}
    errors=[];per_print={}
    for pid in ids:
        shifts={}
        vectors={}
        for tile in required:
            for angle in (-45,0,45):
                if (pid,tile,angle) not in groups:raise ValueError(f'missing {pid}/{tile}/{angle}')
            a=groups[pid,tile,-45];b=groups[pid,tile,45]
            vec=[b[i]-a[i] for i in (1,2)];vectors[tile]=vec
            shifts[tile]=math.hypot(*vec)
        control=max(shifts['T0'],shifts['T5'])
        # Release criterion is intentionally separate from baseline-code regression:
        # all six directional designs must exceed controls by a material margin.
        for tile in PAIRS:
            if shifts[tile]<10 or shifts[tile]-control<5:errors.append(f'{pid}/{tile}: chromatic shift <10 Lab ab units or <5 above controls')
        per_print[pid]={'chromatic_shift_ab':shifts,'vectors_ab':vectors}
    for tile in PAIRS:
        vectors=[per_print[p]['vectors_ab'][tile] for p in ids]
        for a in vectors[1:]:
            if sum(x*y for x,y in zip(a,vectors[0]))<=0:errors.append(f'{tile}: direction reverses between prints')
        shifts=[per_print[p]['chromatic_shift_ab'][tile] for p in ids]
        if max(shifts)-min(shifts)>5:errors.append(f'{tile}: repeat spread >5 Lab ab units')
    return {'status':'FAIL' if errors else 'PASS_MEASURED_CRITERIA','errors':errors,'per_print':per_print,
            'metric':'Euclidean distance in a*b* only (not DeltaE00; excludes brightness)',
            'threshold_status':'provisional; protocol and actual input measurements require human review'}
