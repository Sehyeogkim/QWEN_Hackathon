"""Small offline checks for the consequential camera/base-frame geometry."""
import unittest
import numpy as np
from look_perception import unproject, transform_points, estimate_upright_can


class GeometryTests(unittest.TestCase):
    def test_known_pixel_and_nonidentity_base_transform(self):
        depth=np.array([[2., np.nan], [0., 1.]])
        K=np.array([[2.,0.,0.], [0.,2.,0.], [0.,0.,1.]])
        points,pixels=unproject(depth,K,np.ones((2,2),bool))
        np.testing.assert_allclose(points,[[0,0,2],[.5,.5,1]])
        np.testing.assert_array_equal(pixels,[[0,0],[1,1]])
        T=np.array([[0.,-1.,0.,1.], [1.,0.,0.,2.], [0.,0.,1.,3.], [0.,0.,0.,1.]])
        transformed=transform_points(points,T)
        np.testing.assert_allclose(transformed,[[1,2,5],[.5,2.5,4]])
        np.testing.assert_allclose(transform_points(transformed,np.linalg.inv(T)),points)

    def test_no_valid_depth_is_empty(self):
        points,pixels=unproject(np.array([[0.,np.inf,-1.]]),np.eye(3),np.ones((1,3),bool))
        self.assertEqual(points.shape,(0,3))
        self.assertEqual(pixels.shape,(0,2))

    def test_partial_cylinder_centre_not_surface_median(self):
        # Analytic cylinder; only a front half is visible. No simulator is involved.
        theta,z=np.meshgrid(np.linspace(0,np.pi,45),np.linspace(.401,.50,35))
        can=np.column_stack((.2+.025*np.cos(theta.ravel()),
                             -.1+.025*np.sin(theta.ravel()),z.ravel()))
        x,y=np.meshgrid(np.linspace(.10,.30,70),np.linspace(-.20,0,70))
        table=np.column_stack((x.ravel(),y.ravel(),np.full(x.size,.40)))
        centre,info=estimate_upright_can(can,np.vstack((can,table)))
        np.testing.assert_allclose(centre,[.2,-.1,.45],atol=.002)
        self.assertAlmostEqual(info['fitted_radius_m'],.025,places=4)
        self.assertGreater(np.linalg.norm(np.median(can,axis=0)-centre),.01)

    def test_insufficient_geometry_fails(self):
        with self.assertRaises(ValueError):
            estimate_upright_can(np.zeros((5,3)),np.zeros((5,3)))

    def test_nonfinite_calibration_is_rejected(self):
        T=np.eye(4); T[0,0]=np.nan
        with self.assertRaises(ValueError):
            transform_points(np.zeros((1,3)),T)


if __name__=='__main__': unittest.main()
