import unittest

import numpy as np
from groove_light import diffuse_front,metrics,Shape
from rib_contrast import profile,periodic_metrics


class GrooveLightTest(unittest.TestCase):
    def test_rectangle_matches_analytic_floor_average(self):
        s=Shape('straight',4,1.2,0,24)
        field=diffuse_front(s,8192)
        gap=s.pitch-s.stem
        height=(s.layers+3)*.08
        # Integral of the 2-D sky view factor over the whole groove.
        expected=(np.hypot(gap,height)-height)/gap
        self.assertAlmostEqual(field[field<1].mean(),expected,places=4)

    def test_neutral_dark_bands_and_isoluminant_bands_separate(self):
        rgb=np.ones((10,128,3))*.6
        phase=np.arange(128)%32<16
        rgb[:,phase]*=.7
        scores=periodic_metrics(profile(rgb),4)
        self.assertGreater(scores['lightness_rms'],5)
        self.assertLess(scores['fixed_luminance_chroma_rms'],1e-4)
        linear=np.full((10,128,3),.25)
        linear[:,phase,0]+=.12
        linear[:,phase,1]-=.12*.2126729/.7151522
        chroma=periodic_metrics(profile(1.055*linear**(1/2.4)-.055),4)
        self.assertGreater(chroma['fixed_luminance_chroma_rms'],3)
        self.assertLess(chroma['lightness_rms'],1e-5)
