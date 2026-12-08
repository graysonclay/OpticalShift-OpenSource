import copy,json,sys,tempfile,unittest,zipfile
from pathlib import Path
from metrics import sha
from mixed import recipe_sequences,check_recipes,check_visibility,sliced_recipes,check_sliced_recipes,physical_mixed,FACES
ROOT=Path(__file__).resolve().parents[2];FIX=ROOT/'research/colorshift/mixed-fixtures'
class MixedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.layout=json.loads((FIX/'layout.json').read_text());cls.baseline=json.loads((FIX/'baseline.json').read_text())
    def test_actual_reference_recipes_and_sliced_faces(self):
        self.assertEqual(sha(FIX/'reference.3mf'),self.baseline['reference_sha256'])
        self.assertEqual(check_recipes(recipe_sequences(FIX/'reference.3mf',self.layout)),[])
        self.assertEqual(check_sliced_recipes(sliced_recipes(FIX/'reference-sliced.3mf',self.layout)),[])
        self.assertEqual(check_visibility(self.baseline['geometry']),[])
    def test_pure_face_and_wrong_order_rejected(self):
        for change in ('pure','order'):
            x=copy.deepcopy(self.baseline['mixed_recipes'])
            x['T0'][0]=[1]*24 if change=='pure' else x['T0'][0][1:]+x['T0'][0][:1]
            self.assertTrue(check_recipes(x))
        x=copy.deepcopy(self.baseline['geometry']);x['tiles']['T0']['-45']=[0,1,0,0,0]
        self.assertTrue(check_visibility(x))
    def test_actual_gcode_missing_ingredient_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'bad.3mf'
            with zipfile.ZipFile(FIX/'reference-sliced.3mf') as src,zipfile.ZipFile(p,'w') as dst:
                for n in src.namelist():
                    b=src.read(n)
                    if n=='Metadata/plate_1.gcode':b=b.replace(b'\nT2\n',b'\nT1\n')
                    dst.writestr(n,b)
            self.assertTrue(check_sliced_recipes(sliced_recipes(p,self.layout)))
    def test_measured_mixture_fidelity_not_just_separation(self):
        # Synthetic acceptance-logic test only; never printed/measured evidence.
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder);raw=folder/'synthetic.txt';raw.write_text('synthetic unit test')
            d={k:'synthetic' for k in ('printer','lighting','measurement_method','instrument_or_camera','capture_protocol')}
            d.update(candidate_sha256='test',nozzle_mm=.4,layer_height_mm=.08,spool_ids=['c','m','y','k'],source_files=[{'path':raw.name,'sha256':sha(raw)}],measurements=[])
            colors={'A':[55,30,40],'B':[40,20,-35],'D':[50,-35,30]}
            for pid in ('p1','p2','p3'):
                for i in range(16):
                    for angle in (-45,0,45):
                        if i<7:
                            a,b,_=FACES['T'+str(i)];lab=colors[a if angle<=0 else b]
                        else:lab=[50,100,100] if i!=15 else [10,0,0]
                        d['measurements'].append({'print_id':pid,'tile':'T'+str(i),'angle_deg':angle,'lab':lab})
            p=folder/'data.json';p.write_text(json.dumps(d));self.assertEqual(physical_mixed(p,'test')['errors'],[])
            for r in d['measurements']:
                if r['tile']=='T0' and r['angle_deg']==-45:r['lab']=[50,100,100]
            p.write_text(json.dumps(d));errors=physical_mixed(p,'test')['errors']
            self.assertTrue(any('pure control' in e for e in errors));self.assertTrue(any('reference error' in e for e in errors))
if __name__=='__main__':unittest.main()
