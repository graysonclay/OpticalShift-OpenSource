import unittest
from groove_light import Shape,metrics
from post_search import Posts,characterize,illumination,wall
from sweep_rectangles import wall_share


class SegmentedRibTests(unittest.TestCase):
    def test_continuous_limit_recovers_independent_angular_and_light_models(self):
        s=Posts(3,.8,3.2,0,True,27)
        vals=characterize(s,240)
        for result,angle in zip(vals,(5,35,45)):
            self.assertAlmostEqual(result,wall_share(3,.8,27,angle),delta=.014)
        self.assertEqual(vals[-1],0)
        light=illumination(s,80,120)
        ref=metrics(Shape('straight',3,.8,0,27))
        self.assertAlmostEqual(light[0],ref['mean_sky_fraction'],delta=.025)
        self.assertAlmostEqual(light[2],ref['stripe_relative_rms_by_blur_mm']['0.25'],delta=.025)

    def test_square_grid_symmetry_and_missing_length(self):
        s=Posts(2.,.8,.8,1.2,False,21)
        grid=s.grid(240)
        expected=.4*wall_share(2,.8,21,45)
        for yaw in (0,90,180,270):
            self.assertAlmostEqual(wall(s,45,yaw,grid),expected,delta=.012)
        self.assertEqual(wall(s,0,0,grid),0)
