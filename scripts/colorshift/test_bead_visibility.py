import unittest
from unittest.mock import patch
import numpy as np
from bead_visibility import projected_wall_areas,top_area,post_gate,project_masks,footprint,FLOOR,CYAN,MAGENTA,CAP,HEIGHT


class BeadVisibilityTests(unittest.TestCase):
    def test_top_view_detects_an_uncovered_wall_but_not_buried_wall(self):
        layers=[np.full((10,30),FLOOR,np.uint8) for _ in range(3)]
        for mat in (CYAN,MAGENTA,MAGENTA,CAP,CAP,CAP):
            m=np.zeros((10,30),np.uint8)
            m[:,10:20]=mat
            layers.append(m)
        self.assertFalse(np.any(project_masks(layers,0,.05)==MAGENTA))
        for cap in layers[-3:]:
            cap[:,10:12]=0
        self.assertEqual(np.count_nonzero(project_masks(layers,0,.05)==MAGENTA),20)

    def test_continuous_cap_coverage_catches_offset_without_any_volume_change(self):
        def stack(dx):
            layers={}
            for k,cls in enumerate([FLOOR]*3+[CYAN,MAGENTA,MAGENTA]*8+[CAP]*3):
                off=dx if cls==CAP else 0.
                layers[k]=[(1.5+3*j+off,.5,1.5+3*j+off,24.5,.6*HEIGHT,cls,0 if cls==CYAN else 1)
                           for j in range(8)]
            return layers
        sound=stack(0.)
        shifted=stack(.10)
        self.assertEqual(top_area(sound)['center'],0.)
        for angle in (-45,45):
            self.assertAlmostEqual(projected_wall_areas(sound,angle)['center'],1.92/3,places=4)
        self.assertAlmostEqual(top_area(shifted)['center'],.1/3)
        with patch('bead_visibility.tracks',return_value={'T0':shifted}):
            _,errors=post_gate(None,None)
        self.assertTrue(any('expose more than 1%' in e for e in errors))

    def test_single_track_uses_extruded_area_and_tool_offset(self):
        x=np.arange(0,2,.01)+.005; y=np.arange(0,3,.01)+.005
        paths=[(1,.5,1,2.5,.6*HEIGHT,CYAN,0)]
        nominal=footprint(paths,x,y,stadium=False)
        shifted=footprint(paths,x,y,stadium=False,cyan_shift=.08)
        np.testing.assert_allclose(x[nominal[150]!=0].mean(),1.)
        self.assertAlmostEqual(x[shifted[150]!=0].mean(),1.08)
        self.assertEqual(np.count_nonzero(nominal[150]),60)

    def test_ideal_rectangle_side_coverage_matches_exact_area(self):
        dx=.01
        floor=np.full((1,300),FLOOR,np.uint8)
        layers=[floor.copy() for _ in range(3)]
        # Isolated wall with sufficient margin to project left or right.
        for cls in [CYAN,MAGENTA,MAGENTA]*4+[CAP]*3:
            row=np.zeros_like(floor);row[:,125:175]=cls;layers.append(row)
        for angle in (-45,45):
            v=project_masks(layers,angle,dx)
            self.assertAlmostEqual(np.mean((v==CYAN)|(v==MAGENTA)),.96/3,delta=.004)
