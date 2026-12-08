"""Local and CI regression gate for end-filled post coupons."""
import json
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

from bead_visibility import post_gate as check_beads
from finite_posts import run as finite_run
from metrics import geometry_signature, sha
from post_slice import evaluate as check_slice


def compare_export(candidate, qualified):
    # Compare uncompressed entries: ZIP timestamps change on every generation.
    with zipfile.ZipFile(candidate) as a, zipfile.ZipFile(qualified) as b:
        return (set(a.namelist())==set(b.namelist())
                and all(a.read(n)==b.read(n) for n in b.namelist()))


def settings(path):
    with zipfile.ZipFile(path) as z:
        return json.loads(z.read('Metadata/project_settings.config'))


def contrast_errors(result):
    t=result['tiles']
    errors=[]
    for a in (-45,45):
        v=t['T0']['wall_fraction_by_tilt'][a]
        if v['whole']<.58 or v['edge']<.57:
            errors.append(f'{a}°: segmented coupon loses the mixed wall at its ends')
    if t['T0']['diffuse_contrast']['whole']>.98*t['T1']['diffuse_contrast']['whole']:
        errors.append('segmentation no longer improves diffuse front contrast by 2% against its control')
    return errors


def command(argv,limit):
    p=subprocess.run(argv,capture_output=True,text=True,timeout=limit)
    if p.returncode:
        raise ValueError(f'{Path(argv[0]).name} exited {p.returncode}: {(p.stderr or p.stdout)[-800:]}')


def run(args):
    base=Path(args.fixtures).resolve()
    out=Path(args.out).resolve()
    out.mkdir(parents=True,exist_ok=True)
    start=time.monotonic()
    report={'campaign':'posts','status':'FAIL','slice':'NOT_RUN','physical':'NOT_RUN','errors':[]}
    try:
        with tempfile.TemporaryDirectory(dir=out,prefix='post-run-') as tmp:
            wd=Path(tmp)
            ref=base/'Posts-C.3mf'
            ref_slice=base/'Posts-C-Kobra-X-sliced.3mf'
            sealed=json.loads((base/'volume.json').read_text())
            if sha(ref)!=sealed['model_sha256'] or sha(ref_slice)!=sealed['sliced_sha256']:
                raise ValueError('reference file differs from qualified post volume report')
            if args.candidate:
                candidate=Path(args.candidate).resolve()
            else:
                candidate=wd/'Posts-C.3mf'
                command([sys.executable,str(Path(args.generator).resolve()),str(Path(args.settings).resolve()),
                         str(candidate),'--posts','--fill-ends'],60)
            layout=candidate.with_suffix('.layout.json')
            if json.loads(layout.read_text())!=json.loads(ref.with_suffix('.layout.json').read_text()):
                raise ValueError('post layout differs from reference placement')
            report['candidate_sha256']=sha(candidate)
            if settings(candidate)!=settings(ref):
                raise ValueError('candidate print profile differs from qualified Kobra X profile')
            same=compare_export(candidate,ref)
            if args.slicer:
                sliced=wd/'fresh.3mf'
                command([args.slicer,'--slice','0','--orient','0','--arrange','0','--outputdir',
                         str(wd),'--export-3mf',sliced.name,str(candidate)],300)
                source='fresh'
            elif args.sliced:
                sliced=Path(args.sliced).resolve()
                source='supplied'
            elif same:
                sliced=ref_slice
                source='qualified_archive'
            else:
                raise ValueError('candidate export changed; supply --slicer or a matching --sliced file')
            if geometry_signature(candidate)!=geometry_signature(sliced):
                raise ValueError('sliced mesh does not match candidate geometry or material assignments')
            if settings(sliced)!=settings(ref_slice):
                raise ValueError('sliced settings differ from the qualified slice')
            verification=check_slice(candidate,sliced,fill_ends=True)
            report['slice_source']=source
            report['slice_report']=verification
            failed=[k for k,v in verification['coupons'].items() if not v['passes']]
            if failed:
                raise ValueError('post tool/volume check failed for '+', '.join(failed))
            report['bead_views'],bead_errors=check_beads(sliced,json.loads(layout.read_text()))
            report['errors']+=bead_errors
            report['slice']='FAIL' if bead_errors else 'PASS'
            for name in ('seconds','grams'):
                if verification['slice'][name]>1.10*sealed['slice'][name]:
                    report['errors'].append(f'slice {name} increased more than 10%')
            result=finite_run(candidate,.075,128)
            report['finite']=result
            report['errors']+=contrast_errors(result)
            if args.require_physical or args.physical:
                report['errors'].append('physical post qualification requires measured post data; no physical gate available')
            report['status']='FAIL' if report['errors'] else 'PASS_REQUESTED_GATES'
    except Exception as e:
        report['errors'].append(f'{type(e).__name__}: {e}')
    report['seconds']=round(time.monotonic()-start,3)
    with tempfile.NamedTemporaryFile(mode='w',dir=out,delete=False) as f:
        json.dump(report,f,indent=2,allow_nan=False)
        f.write('\n')
    Path(f.name).replace(out/'report.json')
    print(f"{report['status']} in {report['seconds']}s; slice={report['slice']} ({report.get('slice_source','none')}); physical={report['physical']}",flush=True)
    for error in report['errors']:
        print('  REJECT:',error,flush=True)
    print(out/'report.json',flush=True)
    return int(bool(report['errors']))
