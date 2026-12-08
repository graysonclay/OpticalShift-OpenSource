import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image
from recipe_photos import evaluate, PAIRS, PROJECT


class MatchedControlCaptureTest(unittest.TestCase):
    def captures(self, root, fault=None):
        # Different channel casts act on both the card and the patch in linear light.
        magenta=np.array([.46,.08,.26])
        yellow=np.array([.48,.39,.05])
        cyan=np.array([.06,.29,.37])
        views={}
        for j,(view,pair) in enumerate(PAIRS.items()):
            endpoints=(magenta,cyan if j else yellow)
            mixed=(endpoints[0]+endpoints[1])/2
            labels=('T0','T0_repeat',*pair)
            shots={}
            for k,(label,color) in enumerate(zip(labels,[mixed,mixed,*endpoints])):
                if j==1 and fault=='substitution' and k<2:
                    color=magenta
                if fault=='lighting' and k<2:
                    color=magenta*(.7 if j else 1.)
                if fault=='repeat' and j==2 and k==1:
                    color=cyan
                if fault=='collapsed' and j==2 and k==3:
                    color=magenta
                cast=np.array([.77+.05*k,.86+.03*j,1.08-.07*k])
                raw=np.full((96,120,3),.22)*cast
                raw[8:88,8:88]=color*cast
                encoded=np.round(255*(1.055*raw**(1/2.4)-.055)).astype('uint8')
                encoded[0,0]=[j,k,0]
                name=f'{view}-{label}.png'
                Image.fromarray(encoded).save(root/name)
                shots[label]=dict(file=name,tile_corners=[[8,8],[87,8],[87,87],[8,87]],
                                  gray_xyxy=[94,16,116,80])
            views[view]=shots
        manifest=dict(print_id='synthetic-test',sliced_sha256=hashlib.sha256(PROJECT.read_bytes()).hexdigest(),views=views)
        path=root/'manifest.json'
        path.write_text(json.dumps(manifest))
        return path

    def test_distinguishes_mixed_from_pure_casts_and_capture_failures(self):
        with tempfile.TemporaryDirectory() as d:
            for fault,status in [(None,'single_print_screen_pass'),
                                 ('substitution','pure_substitution_not_excluded'),
                                 ('lighting','pure_substitution_not_excluded'),
                                 ('repeat','inconclusive'),('collapsed','inconclusive')]:
                with self.subTest(fault=fault):
                    result=evaluate(self.captures(Path(d),fault))
                    self.assertEqual(result['status'],status)

    def test_duplicate_repeat_cannot_supply_evidence(self):
        with tempfile.TemporaryDirectory() as d:
            path=self.captures(Path(d))
            m=json.loads(path.read_text())
            front=m['views']['front']
            front['T0_repeat']['file']=front['T0']['file']
            path.write_text(json.dumps(m))
            with self.assertRaisesRegex(ValueError,'distinct source'):
                evaluate(path)
