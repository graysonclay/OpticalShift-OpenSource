"""Known-bad mutations must be rejected. Never update the reference from these tests."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile
import xml.etree.ElementTree as ET
import numpy as np
from metrics import measure, compare, sliced_metrics, compare_slices, read_meshes, sha, NS, geometry_signature
from physical import evaluate

ROOT=Path(__file__).resolve().parents[2]
FIX=ROOT/'research/colorshift/fixtures'

class Gates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.baseline=json.loads((FIX/'baseline.json').read_text())
        cls.layout=json.loads((FIX/'layout.json').read_text())

    def mutate(self, mutation):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        p=Path(self.temp.name)/'bad.3mf'
        with zipfile.ZipFile(FIX/'reference.3mf') as z:files={n:z.read(n) for n in z.namelist()}
        mutation(files)
        with zipfile.ZipFile(p,'w',zipfile.ZIP_DEFLATED) as z:
            for name,value in files.items():z.writestr(name,value)
        return p

    def rejected(self,p):
        try:m=measure(p,self.layout)
        except ValueError:return
        self.assertTrue(compare(m,self.baseline['geometry']))

    def mesh_mutation(self, fn):
        def mutation(files):
            name='3D/Objects/cs1.model';root=ET.fromstring(files[name]);fn(root);files[name]=ET.tostring(root)
        return self.mutate(mutation)

    def test_reference_integrity_and_measured_baseline(self):
        self.assertEqual(sha(FIX/'reference.3mf'),self.baseline['reference_sha256'])
        actual=measure(FIX/'reference.3mf',self.layout)
        self.assertEqual(compare(actual,self.baseline['geometry']),[])
        self.assertTrue(np.allclose(actual['volumes_mm3'],self.baseline['geometry']['volumes_mm3']))
        for tile in actual['tiles']:
            for angle in actual['tiles'][tile]:
                self.assertTrue(np.allclose(actual['tiles'][tile][angle],self.baseline['geometry']['tiles'][tile][angle],atol=1e-8))

    def test_analytic_visibility_oracle(self):
        m=measure(FIX/'reference.3mf',self.layout)
        # Equal-area opaque 2mm-pitch, 0.56mm-high triangular facets:
        # f=(1 + tan(alpha)*tan(theta))/2 = (1+0.56)/2 at 45 degrees.
        self.assertAlmostEqual(m['tiles']['T6']['-45'][1],.78,delta=.01)
        self.assertAlmostEqual(m['tiles']['T6']['45'][2],.78,delta=.01)
        self.assertAlmostEqual(m['tiles']['T1']['0'][1],.5,delta=.01)
        self.assertAlmostEqual(m['tiles']['T0']['45'][1],1,delta=.01)

    def test_swapped_magenta_yellow(self):
        def swap(f):
            text=f['Metadata/model_settings.config'].decode().replace('key="extruder" value="2"','key="extruder" value="99"').replace('key="extruder" value="3"','key="extruder" value="2"').replace('key="extruder" value="99"','key="extruder" value="3"')
            f['Metadata/model_settings.config']=text.encode()
        self.rejected(self.mutate(swap))

    def test_flattened_ridges(self):
        def flatten(root):
            for v in root.findall('.//m:vertex',NS):
                z=float(v.attrib['z'])
                if z>.84:v.set('z',str(.84+(z-.84)*.2))
        self.rejected(self.mesh_mutation(flatten))

    def test_open_mesh(self):
        def remove(root):
            ts=root.find('.//m:triangles',NS);ts.remove(list(ts)[0])
        self.rejected(self.mesh_mutation(remove))

    def test_reversed_triangle(self):
        def reverse(root):
            t=root.find('.//m:triangle',NS);a=t.attrib['v1'];t.set('v1',t.attrib['v2']);t.set('v2',a)
        self.rejected(self.mesh_mutation(reverse))

    def test_small_overlap_below_volume_tolerance(self):
        def overlap(root):
            for v in root.find("m:resources/m:object[@id='1']",NS).findall('.//m:vertex',NS):v.set('x',str(float(v.attrib['x'])+.05))
        with self.assertRaisesRegex(ValueError,'overlapping'):measure(self.mesh_mutation(overlap),self.layout)

    def test_floating_plate(self):
        def move(f):
            root=ET.fromstring(f['3D/3dmodel.model']);item=root.find('m:build/m:item',NS)
            a=item.attrib['transform'].split();a[-1]='1';item.set('transform',' '.join(a));f['3D/3dmodel.model']=ET.tostring(root)
        self.rejected(self.mutate(move))

    def test_sliced_reference_and_cost_regressions(self):
        r=self.baseline['slice'];actual=sliced_metrics(FIX/'reference-sliced.3mf',self.layout)
        self.assertEqual(compare_slices(actual,r),[])
        self.assertEqual(geometry_signature(FIX/'reference-sliced.3mf'),geometry_signature(FIX/'reference.3mf'))
        self.assertEqual(compare(measure(FIX/'reference-sliced.3mf',self.layout),self.baseline['geometry']),[])
        for field in ('grams','seconds'):
            bad=copy.deepcopy(r);bad[field]*=1.2;self.assertTrue(compare_slices(bad,r))
        bad=copy.deepcopy(r);bad['tiles']['T1']['tools']=[3];self.assertTrue(compare_slices(bad,r))
        bad=copy.deepcopy(r);bad['tiles']['T7']['top_z']-=.24;self.assertTrue(compare_slices(bad,r))
        bad=copy.deepcopy(r);bad['settings_sha256']='changed';self.assertTrue(compare_slices(bad,r))

    def test_generated_candidate_and_fail_closed_cli(self):
        with tempfile.TemporaryDirectory() as d:
            args=[sys.executable,str(ROOT/'scripts/colorshift/bench.py'),'--out',d,'--campaign','cs1']
            r=subprocess.run(args,capture_output=True,timeout=60)
            self.assertEqual(r.returncode,0,r.stdout.decode()+r.stderr.decode())
            report=json.loads((Path(d)/'report.json').read_text())
            self.assertEqual(report['physical']['status'],'NOT_RUN')
            for extra in (['--candidate',d+'/absent.3mf'],['--require-physical'],['--require-slice']):
                r=subprocess.run(args+extra,capture_output=True,timeout=60)
                self.assertNotEqual(r.returncode,0)
                self.assertEqual(json.loads((Path(d)/'report.json').read_text())['status'],'FAIL')

    def test_mismatched_or_incomplete_measurements_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'physical.json';p.write_text(json.dumps({'candidate_sha256':'wrong'}))
            with self.assertRaises(ValueError):evaluate(p,'candidate')

    def test_physical_gate_logic_with_explicitly_synthetic_inputs(self):
        # This exercises acceptance logic only; it is NOT measured evidence.
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder);source=folder/'synthetic.txt';source.write_text('UNIT TEST ONLY, NOT A PRINT')
            d={k:'synthetic-test-only' for k in ('printer','nozzle_mm','layer_height_mm','lighting','measurement_method','instrument_or_camera','capture_protocol')}
            d.update(nozzle_mm=.4,layer_height_mm=.08)
            d.update(candidate_sha256='candidate',spool_ids=['test-C','test-M','test-Y','test-K'],source_files=[{'path':source.name,'sha256':sha(source)}],measurements=[])
            for pid in ('test-print-1','test-print-2','test-print-3'):
                for tile in ('T0','T1','T2','T3','T5','T6','T7','T8'):
                    for angle in (-45,0,45):
                        d['measurements'].append({'print_id':pid,'tile':tile,'angle_deg':angle,'lab':[50,0 if tile in ('T0','T5') else angle/4.5,0]})
            p=folder/'input.json';p.write_text(json.dumps(d))
            self.assertEqual(evaluate(p,'candidate')['status'],'PASS_MEASURED_CRITERIA')
            bad=copy.deepcopy(d)
            for row in bad['measurements']:row['lab']=[50,0,0]
            p.write_text(json.dumps(bad));self.assertEqual(evaluate(p,'candidate')['status'],'FAIL')
            bad=copy.deepcopy(d);bad['measurements'].append(bad['measurements'][0]);p.write_text(json.dumps(bad))
            with self.assertRaisesRegex(ValueError,'duplicate'):evaluate(p,'candidate')
            bad=copy.deepcopy(d);bad['measurements'][0]['lab'][0]=float('nan');p.write_text(json.dumps(bad))
            with self.assertRaises(ValueError):evaluate(p,'candidate')
            p.write_text(json.dumps({'candidate_sha256':'candidate'}))
            with self.assertRaises(ValueError):evaluate(p,'candidate')

if __name__=='__main__':unittest.main()
