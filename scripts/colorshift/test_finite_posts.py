import unittest
import numpy as np
from shapely.geometry import box
from finite_posts import exact_wall_area, highest, lit

class FinitePostTest(unittest.TestCase):
    def test_single_post_casts_finite_wall_projection(self):
        posts=np.array([[2.,2.,3.,4.,1.24]])
        roi=box(0,0,5,5)
        self.assertAlmostEqual(exact_wall_area(posts,roi,45),2/25)
        self.assertAlmostEqual(exact_wall_area(posts,roi,-45),2/25)
        self.assertAlmostEqual(exact_wall_area(posts,roi,0),0)
        # Leaving out the terminal post length must reduce whole-coupon coverage.
        shorter=posts.copy()
        shorter[0,3]=3
        self.assertAlmostEqual(exact_wall_area(shorter,roi,45),1/25)

    def test_taller_neighbor_can_shade_shorter_cap(self):
        posts=np.array([[0.,0.,1.,1.,1.],[1.6,0.,2.6,1.,3.]])
        x=np.array([.4]);y=np.array([.5])
        surface,_=highest(posts,x,y,0,0)
        self.assertEqual(lit(posts,x,y,surface,1.,0.)[0,0],0.)
        self.assertEqual(lit(posts,x,y,surface,-1.,0.)[0,0],1.)
