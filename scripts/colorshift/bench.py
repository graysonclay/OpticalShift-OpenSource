#!/usr/bin/env python3
"""Regression checks for the CS1, CS2 mixed, and finite post plate campaigns."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import zipfile
from metrics import measure, compare, sha, sliced_metrics, compare_slices, geometry_signature
from physical import evaluate
import mixed

ROOT=Path(__file__).resolve().parents[2]
DATA=ROOT/'research/colorshift'

def git(*args):
    p=subprocess.run(['git',*args],cwd=ROOT,capture_output=True,timeout=15)
    return p.stdout.decode(errors='replace').strip()

def once(args):
    start=time.monotonic();out=Path(args.out).resolve();out.mkdir(parents=True,exist_ok=True)
    report={'schema':1,'status':'FAIL','errors':[],
            'evidence':'Geometry visibility is an opaque-material upper-bound model, not predicted printed color.',
            'physical':{'status':'NOT_RUN'},'slice':{'status':'NOT_RUN'},
            'git':{'commit':git('rev-parse','HEAD'),'branch':git('branch','--show-current'),
                   'dirty':bool(git('status','--porcelain')),'diff_sha256':hashlib.sha256(git('diff','HEAD').encode()).hexdigest()}}
    try:
        fixtures=Path(args.fixtures).resolve()
        baseline=json.loads((fixtures/'baseline.json').read_text());layout=json.loads((fixtures/'layout.json').read_text())
        if sha(fixtures/'reference.3mf')!=baseline['reference_sha256'] or sha(fixtures/'reference-sliced.3mf')!=baseline['sliced_sha256']:
            raise ValueError('sealed reference artifact hash mismatch')
        report['baseline_sha256']=sha(fixtures/'baseline.json')
        report['evaluator_sha256']=hashlib.sha256(b''.join(p.read_bytes() for p in sorted(Path(__file__).parent.glob('*.py')))).hexdigest()
        candidate=Path(args.candidate).resolve() if args.candidate else out/'candidate.3mf'
        if not args.candidate:
            p=subprocess.run([sys.executable,str(Path(args.generator).resolve()),str(Path(args.settings).resolve()),str(candidate)],cwd=ROOT,capture_output=True,timeout=60)
            (out/'generator.log').write_bytes(p.stdout+p.stderr)
            if p.returncode:raise ValueError('candidate generator failed; see generator.log')
            report['generator_sha256']=sha(Path(args.generator))
        report['candidate_sha256']=sha(candidate)
        def settings(path):
            with zipfile.ZipFile(path) as z:return json.loads(z.read('Metadata/project_settings.config'))
        if settings(candidate)!=settings(fixtures/'reference.3mf'):
            report['errors'].append('candidate print settings differ from qualified CS1 reference')
        report['geometry']=measure(candidate,layout)
        report['errors']+=compare(report['geometry'],baseline['geometry'], **({'pairs':{}} if args.campaign=='mixed' else {}))
        if args.campaign=='mixed':
            report['mixed_recipes']=mixed.recipe_sequences(candidate,layout)
            report['errors']+=mixed.check_recipes(report['mixed_recipes'])+mixed.check_visibility(report['geometry'])
        sliced=Path(args.sliced).resolve() if args.sliced else None
        if args.slicer:
            target=out/'candidate-sliced.3mf'
            target.unlink(missing_ok=True)
            p=subprocess.run([args.slicer,'--slice','0','--orient','0','--arrange','0','--outputdir',str(out),'--export-3mf',target.name,str(candidate)],capture_output=True,timeout=300)
            (out/'slicer.log').write_bytes(p.stdout+p.stderr)
            if p.returncode or not target.is_file():raise ValueError('slicer failed or did not create a fresh artifact')
            sliced=target
        if sliced:
            # Verify the supplied slice also carries the candidate's geometry.
            if geometry_signature(sliced)!=geometry_signature(candidate):
                raise ValueError('slice is stale or contains different candidate geometry/material assignments')
            geometry=measure(sliced,layout)
            mismatch=compare(geometry,report['geometry'], **({'pairs':{}} if args.campaign=='mixed' else {}))
            if mismatch:raise ValueError('slice geometry differs from candidate: '+'; '.join(mismatch[:3]))
            sm=sliced_metrics(sliced,layout);se=compare_slices(sm,baseline['slice'])
            report['slice']={'status':'FAIL' if se else 'PASS','artifact_sha256':sha(sliced),'metrics':sm,'errors':se}
            report['errors']+=se
            if args.campaign=='mixed':
                report['slice']['mixed_face_layer_doses']=mixed.sliced_recipes(sliced,layout)
                report['errors']+=mixed.check_sliced_recipes(report['slice']['mixed_face_layer_doses'])
        elif args.require_slice:
            report['errors'].append('required slice evidence missing')
        if args.physical:
            report['physical']=(mixed.physical_mixed if args.campaign=='mixed' else evaluate)(Path(args.physical).resolve(),report['candidate_sha256'])
            report['errors']+=report['physical']['errors']
        elif args.require_physical:
            report['errors'].append('required physical evidence missing')
        report['status']='FAIL' if report['errors'] else 'PASS_REQUESTED_GATES'
    except Exception as e:
        report['errors'].append(f'{type(e).__name__}: {e}')
    report['seconds']=round(time.monotonic()-start,3)
    temp=out/'report.tmp';temp.write_text(json.dumps(report,indent=2,allow_nan=False)+'\n');temp.replace(out/'report.json')
    print(f"{report['status']} in {report['seconds']}s; slice={report['slice']['status']}; physical={report['physical']['status']}",flush=True)
    for error in report['errors']:print('  REJECT:',error,flush=True)
    print(out/'report.json',flush=True)
    return 1 if report['errors'] else 0

def fingerprint(args):
    paths=list((ROOT/'scripts/colorshift').glob('*.py'))+[ROOT/'package.json']
    if args.campaign=='posts':
        paths.extend(DATA.glob('*.py'))
    else:
        paths.extend((ROOT/'src').rglob('*'))
        paths.extend(DATA.rglob('*'))
    if args.candidate:
        candidate=Path(args.candidate).resolve()
        paths.append(candidate)
        if args.campaign=='posts':paths.append(candidate.with_suffix('.layout.json'))
    if args.sliced:paths.append(Path(args.sliced).resolve())
    if args.physical:paths.append(Path(args.physical).resolve())
    paths.append(Path(args.generator).resolve())
    paths.extend(Path(args.settings).resolve().rglob('*'))
    paths.extend(Path(args.fixtures).resolve().rglob('*'))
    h=hashlib.sha256()
    for p in sorted(set(paths)):
        if p.is_file() and '__pycache__' not in p.parts:
            h.update(str(p).encode());h.update(p.read_bytes())
    return h.hexdigest()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--campaign',choices=['mixed','cs1','posts'],default='mixed')
    p.add_argument('--candidate',help='evaluate an actual campaign export instead of generating one')
    p.add_argument('--generator',default=None,help='candidate exporter adapter (shell settings directory, output 3MF)')
    p.add_argument('--settings',default=str(DATA/'source-settings'))
    p.add_argument('--fixtures',default=None,help='trusted reference directory; never auto-updated')
    p.add_argument('--out',default=str(ROOT/'test-results/colorshift'))
    p.add_argument('--sliced',help='existing Anycubic 2.0.0.3 sliced candidate project')
    p.add_argument('--slicer',help='path to local AnycubicSlicerNext executable; slices fresh candidate')
    p.add_argument('--require-slice',action='store_true')
    p.add_argument('--physical',help='measured-data JSON with matching candidate hash')
    p.add_argument('--require-physical',action='store_true')
    p.add_argument('--watch',action='store_true',help='rerun after content changes; Ctrl-C exits')
    args=p.parse_args()
    args.generator=args.generator or str(DATA/('build_plate.py' if args.campaign=='cs1' else 'build_mixed_plate.py'))
    args.fixtures=args.fixtures or str(DATA/{'mixed':'mixed-fixtures','cs1':'fixtures','posts':'post-print/end-filled'}[args.campaign])
    if args.campaign=='posts' and args.slicer and args.sliced:
        p.error('choose one of --slicer and --sliced')
    if not args.watch:
        if args.campaign=='posts':
            from post_gate import run
            return run(args)
        return once(args)
    previous=None
    try:
        while True:
            current=fingerprint(args)
            if current!=previous:
                # Run a fresh interpreter so edits to evaluator code also take effect.
                argv=[a for a in sys.argv[1:] if a!='--watch']
                result=subprocess.run([sys.executable,str(Path(__file__).resolve()),*argv])
                print('watch: last gate exit',result.returncode,flush=True)
                previous=current
            time.sleep(1)
    except KeyboardInterrupt:return 0

if __name__=='__main__':sys.exit(main())
