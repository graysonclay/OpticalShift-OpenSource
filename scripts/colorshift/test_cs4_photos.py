import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image
from cs4_photos import centered_shots,compare


class CS4CaptureTests(unittest.TestCase):
    def test_view_mismatch_and_small_differences_cannot_win(self):
        a=dict(estimated_cross_rib_deg=2.,front_stripe_score=[10.,11.,12.])
        b=dict(estimated_cross_rib_deg=2.,front_stripe_score=[12.5,13.,14.])
        self.assertEqual(compare(a,b,'front_stripe_score'),'below_screening_margin')
        b.update(estimated_cross_rib_deg=11.,front_stripe_score=[20,21,22])
        self.assertEqual(compare(a,b,'front_stripe_score'),'angle_mismatch')
        self.assertEqual(compare(a,b,'front_stripe_score',centered=True),'first_lower')

    def test_equal_area_covers_complete_periods(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);manifest={}
            # 8 px/mm, with 3/2/4 mm pitches in T0/T1/T3.
            for i,(name,pitch) in enumerate([('T0',3),('T1',2),('T3',4)]):
                x=np.arange(192)/8
                stripe=128+np.where(x%pitch<pitch/2,-1,1)*(25 if i==1 else 55)
                img=np.full((224,224,3),128,dtype=np.uint8)
                img[12:212,16:208]=stripe[None,:,None]
                Image.fromarray(img).save(root/f'{name}.png')
                manifest[name]=dict(file=f'{name}.png',corners=[[16,12],[208,12],[208,212],[16,212]])
            p=root/'captures.json';p.write_text(json.dumps(manifest))
            obs=centered_shots(p)
            self.assertTrue(all(o['usable'] for o in obs.values()))
            self.assertEqual(compare(obs['T1'],obs['T0'],'front_stripe_score',centered=True),'first_lower')
            self.assertLess(abs(obs['T0']['front_stripe_score'][1]-obs['T3']['front_stripe_score'][1]),1)
            manifest['T1']['file']='T0.png';p.write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError,'separate images'):centered_shots(p)
