"""RGB-D -> a predicted can mask -> point cloud -> robot-base XYZ.

Perception functions accept ONLY images and camera/base calibration. Simulator
object poses are read separately by LiberoCamera.evaluate(), after perception.
No action, physics step, or gripper command is issued anywhere in this module.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import numpy as np


def write_json(path, value):
    Path(path).write_text(json.dumps(value, indent=2, ensure_ascii=False))


def check_memory():
    output = subprocess.check_output(["memory_pressure"], text=True, timeout=10)
    found = re.search(r"System-wide memory free percentage: (\d+)%", output)
    if found is None or int(found[1]) < 20:
        raise RuntimeError("Required 20% free memory is unavailable; stop this demo")
    return int(found[1])


def transform_points(points, transform):
    """Transform Nx3 row vectors by a homogeneous target_T_source matrix."""
    points = np.asarray(points, dtype=np.float64)
    transform = np.asarray(transform, dtype=np.float64)
    if points.ndim != 2 or points.shape[1] != 3 or transform.shape != (4, 4):
        raise ValueError("Expected Nx3 points and a 4x4 transform")
    if not np.isfinite(points).all() or not np.isfinite(transform).all():
        raise ValueError("Nonfinite point or calibration transform")
    # Explicit 3-axis contraction avoids BLAS floating-status warnings after MPS inference.
    result = np.einsum("nj,ij->ni", points, transform[:3, :3], optimize=False) + transform[:3, 3]
    if not np.isfinite(result).all():
        raise ValueError("Nonfinite transformed point")
    return result


def unproject(depth, K, mask):
    """Return camera-optical XYZ and aligned (u,v); invalid depth is discarded."""
    if depth.shape != mask.shape:
        raise ValueError("Depth and mask must have identical aligned dimensions")
    v, u = np.nonzero(mask & np.isfinite(depth) & (depth > .05) & (depth < 5))
    z = depth[v, u]
    points = np.column_stack(((u-K[0, 2])*z/K[0, 0],
                              (v-K[1, 2])*z/K[1, 1], z))
    return points, np.column_stack((u, v))


class LiberoCamera:
    """One stationary LIBERO scene. All step entry points explicitly refuse actions."""

    def __init__(self, init_id=0, size=360):
        self.free_before = check_memory()
        from libero.libero import benchmark, get_libero_path
        from libero.libero.envs import OffScreenRenderEnv
        suite = benchmark.get_benchmark_dict()["libero_10"]()
        task = suite.get_task(0)
        self.task = task; self.init_id = init_id; self.size = size
        path = Path(get_libero_path("bddl_files"))/task.problem_folder/task.bddl_file
        self.env = OffScreenRenderEnv(bddl_file_name=str(path),
            camera_names=["agentview"], camera_heights=size, camera_widths=size,
            camera_depths=True, camera_segmentations=None, initialization_noise=None)
        try:
            self.env.seed(100000+init_id)
            self.env.reset()
            init_path = Path(get_libero_path("init_states"))/task.problem_folder/task.init_states_file
            portable = init_path.with_suffix(init_path.suffix+".npy")
            if portable.exists():
                states = np.load(portable, allow_pickle=False)
            else:
                import torch
                states = torch.load(init_path, weights_only=False)
            if not 0 <= init_id < len(states):
                raise ValueError(f"init_id must be between 0 and {len(states)-1}")
            # Only the standard benchmark reset, before acquisition. No pose edits afterward.
            self.raw = self.env.set_init_state(states[init_id])
            self.state_before = np.asarray(self.env.get_sim_state()).copy()
            self.qpos_before = self.env.sim.data.qpos.copy()
            self.step_attempts = 0
            self.env.step = self._forbid_step
            self.env.env.step = self._forbid_step
            self.env.sim.step = self._forbid_step
        except BaseException:
            self.env.close()
            raise

    def _forbid_step(self, *args, **kwargs):
        self.step_attempts += 1
        raise RuntimeError("This look-only demo forbids all simulator steps and actions")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.env.close()

    def capture(self, output_dir):
        """Return RGB-D + calibration only; excludes all object-state observations."""
        from PIL import Image
        out = Path(output_dir)
        m, d = self.env.sim.model, self.env.sim.data
        rgb = np.ascontiguousarray(self.raw["agentview_image"][::-1])
        normalized = np.asarray(self.raw["agentview_depth"]).squeeze()[::-1]
        near, far = m.vis.map.znear*m.stat.extent, m.vis.map.zfar*m.stat.extent
        depth = (near/(1-normalized*(1-near/far))).astype(np.float32)
        cid = m.camera_name2id("agentview")
        h, w = depth.shape
        focal = .5*h/np.tan(m.cam_fovy[cid]*np.pi/360)
        K = np.array([[focal, 0, w/2], [0, focal, h/2], [0, 0, 1.]])
        world_T_camera = np.eye(4)
        world_T_camera[:3, :3] = d.cam_xmat[cid].reshape(3, 3) @ np.diag([1., -1., -1.])
        world_T_camera[:3, 3] = d.cam_xpos[cid]
        bid = m.body_name2id("robot0_base")
        world_T_base = np.eye(4)
        world_T_base[:3, :3] = d.body_xmat[bid].reshape(3, 3)
        world_T_base[:3, 3] = d.body_xpos[bid]
        base_T_camera = np.linalg.inv(world_T_base) @ world_T_camera
        frame = dict(rgb=rgb, depth_m=depth, K=K, world_T_camera=world_T_camera,
                     world_T_base=world_T_base, base_T_camera=base_T_camera)
        np.savez_compressed(out/"frame_rgbd.npz", **frame)
        Image.fromarray(rgb).save(out/"rgb.png")
        write_json(out/"capture.json", dict(
            suite="libero_10", task_id=0, init_id=self.init_id,
            task=self.task.language, camera="agentview", size=[w, h],
            depth_source="MuJoCo camera depth buffer, converted to metric camera Z",
            calibration_source="MuJoCo camera and robot0_base transforms; exact simulator calibration",
            rgb_depth_alignment="same camera, same reset state, vertical flip applied to both",
            camera_axes="+X right, +Y down, +Z forward",
            output_frame="robot0_base body axes, metres",
            simulator_segmentation=False, settle_steps=0, control_steps=0,
            memory_free_percent=self.free_before,
            K=K.tolist(), world_T_camera=world_T_camera.tolist(),
            world_T_base=world_T_base.tolist(), base_T_camera=base_T_camera.tolist()))
        return frame

    def evaluate(self, result, output_dir):
        """Independent evaluation only. Its return is never used by look()."""
        sim = self.env.sim
        delta = float(np.max(np.abs(np.asarray(self.env.get_sim_state())-self.state_before)))
        qdelta = float(np.max(np.abs(sim.data.qpos-self.qpos_before)))
        if self.step_attempts or delta or qdelta:
            raise RuntimeError("Stationary-scene invariant failed")
        body = {"tomato_can": "tomato_sauce_1_main",
                "tomato sauce": "tomato_sauce_1_main",
                "alphabet soup": "alphabet_soup_1_main"}[result["object"]]
        gt_world = sim.data.body_xpos[sim.model.body_name2id(body)].copy()
        base_T_world = np.linalg.inv(result["_world_T_base"])
        gt = transform_points(gt_world[None], base_T_world)[0]
        estimated = np.array(result["xyz_robot_base_m"])
        surface = np.array(result["surface_median_robot_base_m"])
        record = dict(role="evaluation only; not a perception input or target correction",
            object_body=body, object_body_origin_gt_base_m=gt.tolist(),
            estimate_error_vector_m=(estimated-gt).tolist(),
            estimate_error_norm_m=float(np.linalg.norm(estimated-gt)),
            surface_median_error_norm_m=float(np.linalg.norm(surface-gt)),
            note="Body origin is the simulator reference, not necessarily the exact geometric centre",
            control_steps=0, gripper_commands=0, step_attempts=self.step_attempts,
            sim_state_max_abs_change=delta, qpos_max_abs_change=qdelta,
            memory_free_percent_after=check_memory())
        write_json(Path(output_dir)/"evaluation.json", record)
        return record


def estimate_upright_can(points_world, scene_world):
    """A declared geometry prior, not GT: fit side-wall circle and supporting table plane."""
    from scipy.optimize import least_squares
    if len(points_world) < 30:
        raise ValueError("Too few valid can points")
    lo, hi = np.percentile(points_world[:, 2], [3, 97])
    side = points_world[(points_world[:, 2] > lo+.004) & (points_world[:, 2] < hi-.012)]
    if len(side) < 20:
        raise ValueError("Not enough side-wall points for an upright-can centre estimate")
    xy = side[:, :2]
    A = np.column_stack((2*xy[:, 0], 2*xy[:, 1], np.ones(len(xy))))
    b = np.sum(xy*xy, axis=1)
    cx, cy, c = np.linalg.lstsq(A, b, rcond=None)[0]
    radius = float(np.sqrt(max(c+cx*cx+cy*cy, 1e-6)))
    fit = least_squares(lambda v: np.linalg.norm(xy-v[:2], axis=1)-v[2],
        [cx, cy, np.clip(radius, .011, .079)],
        bounds=([-2., -2., .01], [2., 2., .08]), loss="soft_l1", f_scale=.002)
    cx, cy, radius = fit.x
    residual = float(np.median(np.abs(np.linalg.norm(xy-fit.x[:2], axis=1)-radius)))
    # Find a horizontal supporting plane around the can, using depth only.
    distance = np.linalg.norm(scene_world[:, :2]-[cx, cy], axis=1)
    z = scene_world[(distance > radius+.012) & (distance < radius+.10) &
                    (scene_world[:, 2] < hi-.02) & (scene_world[:, 2] > lo-.15), 2]
    if len(z) < 30:
        raise ValueError("No supporting plane found in nearby depth")
    bins = np.arange(z.min()-.001, z.max()+.003, .002)
    counts, edges = np.histogram(z, bins=bins)
    i = counts.argmax()
    support = z[(z >= edges[i]) & (z < edges[i+1])]
    table = float(np.median(support))
    if not (.035 < hi-table < .20) or residual > .008:
        raise ValueError("Upright cylinder prior does not fit the observed cloud")
    return np.array([cx, cy, (hi+table)/2]), dict(
        method="upright cylinder: robust side-circle fit; local depth plane + visible top",
        prior="upright can on a locally horizontal support; radius constrained to 1-8 cm",
        fitted_radius_m=float(radius), radial_residual_m=residual,
        support_plane_world_z_m=table, observed_top_world_z_m=float(hi),
        side_points=len(side), support_points=len(support))


def look_can(object_name, frame, output_dir, detector_root=None):
    """Find a can from RGB; return base-frame XYZ plus point-cloud artifact paths."""
    from scipy.ndimage import binary_erosion
    from PIL import Image
    names = {"tomato_can": "tomato sauce", "tomato sauce": "tomato sauce",
             "alphabet soup": "alphabet soup"}
    if object_name not in names:
        raise ValueError(f"This first look supports {list(names)}, got {object_name!r}")
    root = Path(detector_root or Path.home()/"project/Qwen_hackathon/prototype")
    if not (root/"perception_gdino.py").is_file():
        raise FileNotFoundError(f"Existing cached-model backend not found: {root}")
    sys.path.insert(0, str(root))
    import perception_gdino as model
    check_memory(); t0=time.monotonic()
    rgb, depth, K = frame["rgb"], frame["depth_m"], frame["K"]
    name = names[object_name]
    # DINO finds generic cans; the existing backend distinguishes the two by label colour.
    detection = model.detect_cans(rgb, [name])[name]
    if detection is None:
        raise RuntimeError(f"DINO did not detect {name}; no GT or last-seen fallback")
    box, score, label = detection
    mask = model.segment(rgb, box)
    eroded = binary_erosion(mask, iterations=2)
    if eroded.sum() < 30:
        raise RuntimeError("SAM mask is too small after depth-edge erosion")
    points_camera, pixels = unproject(depth, K, eroded)
    if len(points_camera) < 30:
        raise RuntimeError("Too few valid depth pixels in the predicted mask")
    points_world = transform_points(points_camera, frame["world_T_camera"])
    points_base = transform_points(points_camera, frame["base_T_camera"])
    all_camera, all_pixels = unproject(depth, K, np.ones(depth.shape, bool))
    scene_world = transform_points(all_camera, frame["world_T_camera"])
    estimate_world, geometry = estimate_upright_can(points_world, scene_world)
    estimate_base = transform_points(estimate_world[None], np.linalg.inv(frame["world_T_base"]))[0]
    surface_base = np.median(points_base, axis=0)
    # Coordinate round-trip and transform-chain checks, independent of object GT.
    u = K[0,0]*points_camera[:,0]/points_camera[:,2]+K[0,2]
    v = K[1,1]*points_camera[:,1]/points_camera[:,2]+K[1,2]
    pixel_error=float(np.max(np.abs(np.column_stack((u,v))-pixels)))
    via_world=transform_points(points_world, np.linalg.inv(frame["world_T_base"]))
    transform_error=float(np.max(np.abs(via_world-points_base)))
    if pixel_error>1e-8 or transform_error>1e-10:
        raise RuntimeError("Camera/base transform verification failed")
    colors=rgb[pixels[:,1],pixels[:,0]]
    out=Path(output_dir)
    np.savez_compressed(out/"can_cloud.npz", xyz_camera_m=points_camera,
        xyz_world_m=points_world, xyz_robot_base_m=points_base,
        rgb=colors, pixels_uv=pixels, predicted_mask=mask, used_mask=eroded)
    Image.fromarray(mask.astype(np.uint8)*255).save(out/"can_mask.png")
    save_ply(out/"can_robot_base.ply", points_base, colors)
    result=dict(object=object_name, found=True, xyz_robot_base_m=estimate_base.tolist(),
        xyz_world_m=estimate_world.tolist(), surface_median_robot_base_m=surface_base.tolist(),
        point_count=len(points_base), mask_pixels=int(mask.sum()), box_px=box,
        detection_score=score, detection_label=label,
        detection_method="Grounding DINO generic can + existing LIBERO label-colour heuristic",
        dino_model=model.DINO_ID, sam_model=model.SAM_ID,
        backend_sha256=hashlib.sha256((root/"perception_gdino.py").read_bytes()).hexdigest(),
        depth_source="simulator metric camera depth; no GT object pose or GT segmentation",
        xyz_meaning="estimated geometric centre under upright-cylinder prior; not a grasp pose",
        coordinate_frame="robot0_base", unit="metres", geometry=geometry,
        pixel_roundtrip_max_error_px=pixel_error, transform_chain_max_error_m=transform_error,
        wall_s=round(time.monotonic()-t0,3), memory_free_percent=check_memory())
    write_json(out/"look.json",result)
    make_plots(frame, result, mask, points_base, colors, all_camera, all_pixels, out)
    result["_world_T_base"]=frame["world_T_base"]  # calibration only, for separate evaluator
    return result


def save_ply(path, xyz, colors):
    with Path(path).open("w") as f:
        f.write("ply\nformat ascii 1.0\ncomment frame robot0_base; metres; predicted mask and simulator depth\n")
        f.write(f"element vertex {len(xyz)}\nproperty float x\nproperty float y\nproperty float z\n")
        f.write("property uchar red\nproperty uchar green\nproperty uchar blue\nend_header\n")
        for p,c in zip(xyz,colors):
            f.write("%.7f %.7f %.7f %d %d %d\n" % (*p,*c))


def make_plots(frame, result, mask, points, colors, scene_camera, scene_pixels, out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    rgb=frame["rgb"]; depth=frame["depth_m"]
    overlay=rgb.copy()
    overlay[mask]=(overlay[mask]*.45+np.array([255,60,50])*.55).astype(np.uint8)
    from PIL import Image, ImageDraw
    image=Image.fromarray(overlay); draw=ImageDraw.Draw(image)
    draw.rectangle(result["box_px"],outline=(255,210,0),width=2)
    image.save(out/"overlay.png")
    fig=plt.figure(figsize=(12,10),layout="constrained")
    ax=fig.add_subplot(221); ax.imshow(rgb); ax.set_title("1. LIBERO RGB (stationary)"); ax.axis("off")
    ax=fig.add_subplot(222); ax.imshow(image); ax.set_title("2. DINO box + SAM predicted can mask"); ax.axis("off")
    ax=fig.add_subplot(223)
    valid=depth[np.isfinite(depth)&(depth>.05)&(depth<5)]
    im=ax.imshow(depth,cmap="viridis",vmin=np.percentile(valid,5),vmax=np.percentile(valid,95))
    ax.contour(mask,levels=[.5],colors=["red"],linewidths=.8)
    ax.set_title("3. MuJoCo camera depth (metres)"); ax.axis("off"); fig.colorbar(im,ax=ax,shrink=.7,label="Camera Z [m]")
    ax=fig.add_subplot(224,projection="3d")
    ax.scatter(*points.T,c=colors/255.,s=3,alpha=.8)
    center=np.array(result["xyz_robot_base_m"])
    ax.scatter(*center,c="red",marker="*",s=160,label="Estimated can centre")
    ax.scatter(*np.median(points,axis=0),c="blue",marker="x",s=45,label="Visible-surface median")
    ax.set(xlabel="Base X [m]",ylabel="Base Y [m]",zlabel="Base Z [m]")
    ax.set_title(f"4. Can point cloud: {len(points)} measured points")
    ax.set_box_aspect([1,1,1.6]); ax.legend(fontsize=7); ax.view_init(elev=24,azim=-58)
    fig.suptitle("LOOK ONLY | RGB-D + calibration -> robot-base XYZ | 0 control steps",fontsize=13)
    fig.savefig(out/"look_summary.png",dpi=150); plt.close(fig)
    fig,axes=plt.subplots(1,3,figsize=(13,4),layout="constrained")
    for ax,(a,b) in zip(axes,[(0,1),(0,2),(1,2)]):
        ax.scatter(points[:,a],points[:,b],c=colors/255.,s=5)
        ax.scatter(center[a],center[b],c="red",marker="*",s=150)
        ax.set(xlabel=f"Base {'XYZ'[a]} [m]",ylabel=f"Base {'XYZ'[b]} [m]")
        ax.set_aspect("equal"); ax.grid(alpha=.2)
    fig.suptitle("Measured can surface from three directions; red star = cylinder centre estimate")
    fig.savefig(out/"can_cloud_views.png",dpi=160); plt.close(fig)
    # Whole-scene context exposes the actual base origin and orientation.
    scene=transform_points(scene_camera[::16],frame["base_T_camera"])
    pc=scene_pixels[::16]; scene_colors=rgb[pc[:,1],pc[:,0]]/255.
    fig=plt.figure(figsize=(9,7)); ax=fig.add_subplot(111,projection="3d")
    valid=(scene[:,2]>-.1)&(scene[:,2]<1.5)&(np.linalg.norm(scene[:,:2],axis=1)<1.4)
    ax.scatter(*scene[valid].T,c=scene_colors[valid],s=1,alpha=.25)
    ax.scatter(*points.T,c="orangered",s=4,label="Can from RGB-D")
    for i,c in enumerate(["red","green","blue"]):
        vec=np.eye(3)[i]*.2; ax.quiver(0,0,0,*vec,color=c,linewidth=2)
    ax.scatter(0,0,0,c="black",s=25,label="robot0_base origin")
    ax.set(xlabel="Base X [m]",ylabel="Base Y [m]",zlabel="Base Z [m]")
    ax.set_title("Scene point cloud in robot-base coordinates"); ax.legend(); ax.view_init(elev=28,azim=-60)
    fig.savefig(out/"scene_cloud.png",dpi=150); plt.close(fig)
