import json,tempfile,unittest,zipfile
from pathlib import Path
from sheet_walls import geometry,sliced_sheets
ROOT=Path(__file__).resolve().parents[2];D=ROOT/'research/colorshift/sheet-wall-print'
class SheetWallTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.layout=json.loads((D/'Sheet-walls.layout.json').read_text())
    def test_geometry_outer_sheets_face_their_views(self):
        g=geometry(D/'Sheet-walls.3mf',self.layout)
        self.assertGreater(g['T4'][-45]['materials'][0],.45)  # cyan faces left
        self.assertGreater(g['T4'][45]['materials'][1],.45)   # magenta faces right
        self.assertEqual(g['T1'][-45]['materials'][0],0)      # M|C|M hides cyan from opaque rays
    def test_archived_slice_has_every_sheet_layer(self):
        self.assertEqual(sliced_sheets(D/'Sheet-walls-Kobra-X-sliced.3mf',self.layout)[0],[])
    def test_swapped_filament_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'bad.3mf'
            with zipfile.ZipFile(D/'Sheet-walls-Kobra-X-sliced.3mf') as src,zipfile.ZipFile(p,'w') as dst:
                for n in src.namelist():
                    b=src.read(n)
                    if n=='Metadata/plate_1.gcode':b=b.replace(b'\nT0\n',b'\nTX\n').replace(b'\nT1\n',b'\nT0\n').replace(b'\nTX\n',b'\nT1\n')
                    dst.writestr(n,b)
            self.assertTrue(sliced_sheets(p,self.layout)[0])
if __name__=='__main__':unittest.main()
