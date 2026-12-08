"""Exercise a realistic stale or tool-remapped slice through the public CLI."""
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
ARCHIVE=ROOT/'research/colorshift/post-print'


class PostGateTests(unittest.TestCase):
    def invoke(self,sliced,temp):
        result=subprocess.run([sys.executable,str(ROOT/'scripts/colorshift/bench.py'),'--campaign','posts',
            '--sliced',str(sliced),'--out',str(temp)],capture_output=True,text=True)
        self.assertEqual(result.returncode,1,result.stdout+result.stderr)
        return json.loads((temp/'report.json').read_text())['errors']

    def test_rejects_stale_geometry_and_substituted_toolpaths(self):
        with tempfile.TemporaryDirectory() as d:
            tmp=Path(d)
            errors=self.invoke(ARCHIVE/'Posts-Kobra-X-sliced.3mf',tmp)
            self.assertIn('does not match candidate geometry',' '.join(errors))
            bad=tmp/'changed.3mf'
            with zipfile.ZipFile(ARCHIVE/'end-filled/Posts-C-Kobra-X-sliced.3mf') as a,zipfile.ZipFile(bad,'w',zipfile.ZIP_DEFLATED) as b:
                for n in a.namelist():
                    data=a.read(n)
                    if n=='Metadata/plate_1.gcode':
                        substituted=data.replace(b'\nT0\n',b'\nT1\n')
                        self.assertNotEqual(data,substituted)
                        data=substituted
                    b.writestr(n,data)
            errors=self.invoke(bad,tmp)
            self.assertIn('post tool/volume check failed',' '.join(errors))
