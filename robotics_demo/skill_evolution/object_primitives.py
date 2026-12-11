"""Human-provided RGB-D, OSC-pose and gripper primitives. No pick/place macro.

Object GT and contacts are consumed ONLY by score(), never returned to a skill.
Existing look_perception.py remains untouched and retains its step prohibition.
"""
from __future__ import annotations
import json
from pathlib import Path
import subprocess
import time
import numpy as np
from scipy.ndimage import binary_erosion
from scipy.spatial.transform import Rotation
from look_perception import check_memory, transform_points, unproject, estimate_upright_can
import perception_gdino as detector
detector.PROMPTS.update({'salad dressing':'salad dressing bottle','bbq sauce':'barbecue sauce bottle','chocolate pudding':'chocolate pudding cup'})


class ControlFailure(RuntimeError): pass


def estimate_generic_object(points,scene,box,K,T):
    """Depth-only height and camera-facing-surface correction; no object GT dimensions."""
    surface=np.median(points,axis=0)
    top=float(np.percentile(points[:,2],97))
    half=(box[2]-box[0])*np.linalg.norm(surface-T[:3,3])/K[0,0]/2
    ray=surface[:2]-T[:2,3];ray/=np.linalg.norm(ray)
    xy=surface[:2]+ray*min(float(half),.07)
    radial=np.linalg.norm(scene[:,:2]-xy,axis=1)
    z=scene[(radial>max(half+.012,.04))&(radial<half+.14)&
            (scene[:,2]<top-.01)&(scene[:,2]>np.percentile(points[:,2],3)-.17),2]
    if len(z)<30:raise ControlFailure('Supporting plane unavailable for generic object')
    counts,edges=np.histogram(z,bins=np.arange(z.min()-.001,z.max()+.003,.002));i=counts.argmax()
    plane=float(np.median(z[(z>=edges[i])&(z<edges[i+1])]))
    return np.r_[xy,(top+plane)/2],dict(method='visible half-width surface correction + local depth plane',
        estimated_half_width_m=float(half),top_world_z_m=top,support_plane_world_z_m=plane,
        uncertainty='shape-dependent; no GT dimensions used')


class Primitives:
    def __init__(self, out_dir, init_id=0, horizon=280, task_id=0):
        check_memory()
        from libero.libero import benchmark, get_libero_path
        from libero.libero.envs import OffScreenRenderEnv
        import torch
        self.out=Path(out_dir);self.out.mkdir(parents=True,exist_ok=False)
        suite=benchmark.get_benchmark_dict()['libero_object']();task=suite.get_task(task_id)
        self.task_id=task_id
        self.target_name=task.language.removeprefix('pick up the ').removesuffix(' and place it in the basket')
        self.target_prefix=self.target_name.replace(' ','_')+'_1_'
        self.target_body=self.target_prefix+'main'
        self.env=OffScreenRenderEnv(bddl_file_name=str(Path(get_libero_path('bddl_files'))/task.problem_folder/task.bddl_file),
            camera_names=['agentview'],camera_heights=360,camera_widths=360,camera_depths=True,
            camera_segmentations=None,initialization_noise=None,ignore_done=True,control_freq=20)
        self.steps=0;self.horizon=horizon;self.trace=[];self.actions=[];self.frames=[]
        self.grip=-1.;self.call_count=0;self.max_calls=32;self.min_free=100;self.cache={}
        self.initial_gt=None;self.max_lift_gt=0.;self.bilateral_seen=False
        self.init_id=init_id;self.seed=100000+100*task_id+init_id;self.language=task.language
        try:
            self.env.seed(self.seed);self.env.reset()
            path=Path(get_libero_path('init_states'))/task.problem_folder/task.init_states_file
            portable=path.with_suffix(path.suffix+'.npy')
            states=np.load(portable) if portable.exists() else torch.load(path,weights_only=False)
            self.raw=self.env.set_init_state(states[init_id])
            self.sim=self.env.sim;self.rs=self.env.env
            bid=self.sim.model.body_name2id('robot0_base')
            self.world_T_base=np.eye(4)
            self.world_T_base[:3,:3]=self.sim.data.body_xmat[bid].reshape(3,3)
            self.world_T_base[:3,3]=self.sim.data.body_xpos[bid]
            self.base_T_world=np.linalg.inv(self.world_T_base)
            self.initial_orientation=np.asarray(self.raw['robot0_eef_quat']).tolist()
            controller=self.rs.robots[0].controller
            self.pos_scale=np.asarray(controller.output_max[:3],float)
            self.rot_scale=np.asarray(controller.output_max[3:6],float)
            if not np.allclose(self.pos_scale,.05):raise RuntimeError('Unexpected OSC position scale')
            self._score_sample();self._frame_record()
            # A fixed reset settling protocol, identical across versions/inits.
            for _ in range(10):self._step(np.r_[np.zeros(6),-1.])
            self.write('environment.json',dict(suite='libero_object',task_id=task_id,target=self.target_name,init_id=init_id,seed=self.seed,task=task.language,
                horizon=horizon,settle_steps=10,coordinate_frame='robot0_base',control_freq=20,
                position_scale=self.pos_scale.tolist(),rotation_scale=self.rot_scale.tolist(),
                depth_source='MuJoCo RGB-D; predicted DINO/SAM masks',gt='score only',
                world_T_base=self.world_T_base.tolist(),initial_orientation=self.initial_orientation))
        except BaseException:
            self.env.close();raise

    def write(self,name,value):
        (self.out/name).write_text(json.dumps(value,indent=2,ensure_ascii=False))

    def _begin(self):
        self.call_count+=1
        if self.call_count>self.max_calls:raise ControlFailure('Primitive-call limit')
        self.min_free=min(self.min_free,check_memory())

    def _log(self,name,args,result):
        self.trace.append(dict(primitive=name,args=args,result=result,step=self.steps))
        self.write('trace.json',self.trace)
        return result

    def _frame_record(self):
        self.frames.append(np.ascontiguousarray(self.raw['agentview_image'][::-1]))

    def _step(self,action):
        if self.steps>=self.horizon:raise ControlFailure('Episode step horizon')
        if self.steps%20==0:self.min_free=min(self.min_free,check_memory())
        action=np.clip(np.asarray(action,float),-1,1)
        self.raw,*_=self.env.step(action)
        self.steps+=1;self.actions.append(action.tolist())
        self._score_sample()  # evaluator-only state; not a skill input
        if self.steps%2==0:self._frame_record()

    def _rgbd(self):
        m,d=self.sim.model,self.sim.data
        rgb=np.ascontiguousarray(self.raw['agentview_image'][::-1])
        buf=np.asarray(self.raw['agentview_depth']).squeeze()[::-1]
        near,far=m.vis.map.znear*m.stat.extent,m.vis.map.zfar*m.stat.extent
        depth=(near/(1-buf*(1-near/far))).astype(np.float32)
        cid=m.camera_name2id('agentview');f=.5*len(rgb)/np.tan(m.cam_fovy[cid]*np.pi/360)
        K=np.array([[f,0,rgb.shape[1]/2],[0,f,rgb.shape[0]/2],[0,0,1.]])
        T=np.eye(4);T[:3,:3]=d.cam_xmat[cid].reshape(3,3)@np.diag([1.,-1.,-1.]);T[:3,3]=d.cam_xpos[cid]
        return rgb,depth,K,T

    def observe(self):
        self._begin()
        pos=transform_points(np.asarray(self.raw['robot0_eef_pos'])[None],self.base_T_world)[0]
        q=self.raw['robot0_gripper_qpos']
        result=dict(position=pos.tolist(),orientation=np.asarray(self.raw['robot0_eef_quat']).tolist(),
                    gripper_width=float(q[0]-q[1]),opening_command=1. if self.grip<0 else 0.,steps=self.steps)
        return self._log('observe',{},result)

    def locate(self,object_name):
        self._begin()
        aliases={self.target_name:self.target_name,'basket':'basket'}
        if object_name not in aliases:raise ControlFailure('Unsupported perception name')
        name=aliases[object_name];rgb,depth,K,T=self._rgbd()
        vision_provenance=None
        if name in ['alphabet soup','tomato sauce']:
            det=detector.detect_cans(rgb,[name])[name]
        elif name=='basket':
            det=detector.detect(rgb,[name])[name]
        else:
            from vision_box import resolve
            vision=resolve(name,rgb,self.out)
            vision_provenance={k:vision.get(k) for k in ['backend_version','cache_hit','execution','original_provider','origin_snapshot']}
            det=(vision['box_px'],float(vision.get('confidence',0)),'Qwen RGB box')
        if det is None:raise ControlFailure(f'Fresh RGB detection missing: {name}')
        box,confidence,label=det;mask=detector.segment(rgb,box)
        used=binary_erosion(mask,iterations=2)
        pc,uv=unproject(depth,K,used)
        if len(pc)<30:raise ControlFailure(f'Too few depth pixels: {name}')
        world=transform_points(pc,T)
        top=float(np.percentile(world[:,2],97))
        if name in ['alphabet soup','tomato sauce']:
            full,_=unproject(depth,K,np.ones(depth.shape,bool))
            center,geometry=estimate_upright_can(world,transform_points(full,T))
        elif name!='basket':
            full,_=unproject(depth,K,np.ones(depth.shape,bool))
            center,geometry=estimate_generic_object(world,transform_points(full,T),box,K,T)
        else:
            # Segmented container footprint, no simulator object bounds or poses.
            center=(np.percentile(world,2,axis=0)+np.percentile(world,98,axis=0))/2
            geometry={'method':'segmented RGB-D footprint percentile midpoint'}
        pos=transform_points(center[None],self.base_T_world)[0]
        top_base=float(transform_points(np.array([[center[0],center[1],top]]),self.base_T_world)[0,2])
        result=dict(position=pos.tolist(),top_z=top_base,score=float(confidence),source='fresh RGB-D',
                    detector='DINO' if name in ['alphabet soup','tomato sauce','basket'] else 'Qwen4-Max RGB box',
                    vision_provenance=vision_provenance,
                    geometry=geometry)
        # Persist the exact RGB/mask offered to perception, never GT segmentation.
        from PIL import Image,ImageDraw
        prefix=f'{self.call_count:02d}_{name.replace(" ","_")}'
        overlay=rgb.copy();overlay[mask]=(overlay[mask]*.5+np.array([255,80,40])*.5).astype(np.uint8)
        im=Image.fromarray(overlay);ImageDraw.Draw(im).rectangle(box,outline='yellow',width=2)
        im.save(self.out/f'{prefix}.png')
        np.savez_compressed(self.out/f'{prefix}.npz',rgb=rgb,depth_m=depth,K=K,world_T_camera=T,
                            predicted_mask=mask,points_robot_base=transform_points(world,self.base_T_world))
        self.cache[name]=result
        return self._log('locate',{'object_name':object_name},result)

    def move_to(self,position,orientation):
        self._begin();target=np.asarray(position,float);quat=np.asarray(orientation,float)
        if target.shape!=(3,) or quat.shape!=(4,) or not np.isfinite(target).all() or not np.isfinite(quat).all():
            raise ControlFailure('Bad target shape or nonfinite pose')
        if not (-.15<target[0]<.95 and -.65<target[1]<.65 and -.025<target[2]<.70):
            raise ControlFailure('Target outside broad robot-base workspace bounds')
        desired=Rotation.from_quat(quat).as_matrix()
        world=transform_points(target[None],self.world_T_base)[0]
        best=9.;stale=0;start=self.steps
        for _ in range(100):
            err=world-self.raw['robot0_eef_pos'];distance=float(np.linalg.norm(err))
            current=self.rs.robots[0].controller.ee_ori_mat
            rot=Rotation.from_matrix(desired@current.T).as_rotvec()
            if distance<.008 and np.linalg.norm(rot)<.06:break
            if distance<best-.001:best=distance;stale=0
            else:stale+=1
            if stale>=25:break
            self._step(np.r_[np.clip(err/self.pos_scale,-1,1),np.clip(rot/self.rot_scale,-1,1),self.grip])
        error=float(np.linalg.norm(world-self.raw['robot0_eef_pos']))
        rotation_error=float(np.linalg.norm(Rotation.from_matrix(desired@self.rs.robots[0].controller.ee_ori_mat.T).as_rotvec()))
        result=dict(ok=error<.016 and rotation_error<.12,error_m=error,rotation_error_rad=rotation_error,
                    steps=self.steps-start)
        self._log('move_to',dict(position=target.tolist(),orientation=quat.tolist()),result)
        if not result['ok']:raise ControlFailure(f'Move blocked/inaccurate: {error:.4f}m, rotation {rotation_error:.3f}rad')
        return result

    def gripper(self,opening):
        self._begin()
        if opening not in (0,0.,1,1.):raise ControlFailure('opening is 1=open or 0=close')
        self.grip=-1. if opening else 1.
        for _ in range(20):self._step(np.r_[np.zeros(6),self.grip])
        q=self.raw['robot0_gripper_qpos'];width=float(q[0]-q[1])
        return self._log('gripper',{'opening':opening},dict(ok=True,gripper_width=width))

    def _score_sample(self):
        """GT scoring storage is never exposed by the four primitives."""
        model,data=self.env.sim.model,self.env.sim.data
        p=data.body_xpos[model.body_name2id(self.target_body)].copy()
        if self.initial_gt is None:self.initial_gt=p.copy()
        self.max_lift_gt=max(self.max_lift_gt,float(p[2]-self.initial_gt[2]))
        touch=0
        for i in range(data.ncon):
            c=data.contact[i]
            for finger,other in [(c.geom1,c.geom2),(c.geom2,c.geom1)]:
                fn=model.geom_id2name(finger) or '';on=model.geom_id2name(other) or ''
                if on.startswith(self.target_prefix) and 'gripper0' in fn:
                    if 'finger1' in fn:touch|=1
                    if 'finger2' in fn:touch|=2
        self.bilateral_seen=self.bilateral_seen or touch==3

    def score(self):
        goals={' '.join(g):bool(self.rs._eval_predicate(g)) for g in self.rs.parsed_problem['goal_state']}
        subset=[v for k,v in goals.items() if self.target_prefix.removesuffix('_') in k]
        q=self.raw['robot0_gripper_qpos'];width=float(q[0]-q[1])
        score=dict(object_in_basket=bool(subset and all(subset)),full_environment_success=bool(self.env.check_success()),
            predicates=goals,steps=self.steps,gt_max_lift_m=self.max_lift_gt,
            gt_bilateral_contact_seen=self.bilateral_seen,released=bool(self.grip<0 and width>.06),
            memory_min_free_percent=self.min_free,role='independent GT score; never supplied to generated skill')
        score['task_success']=bool(score['object_in_basket'] and self.max_lift_gt>.04 and
                                   self.bilateral_seen and score['released'])
        self.write('score.json',score);return score

    def finish(self):
        self.write('actions.json',self.actions)
        from PIL import Image
        Image.fromarray(self.raw['agentview_image'][::-1]).save(self.out/'final.png')
        try:
            h,w=self.frames[0].shape[:2]
            proc=subprocess.Popen(['/opt/homebrew/bin/ffmpeg','-v','error','-y','-f','rawvideo','-pix_fmt','rgb24',
                '-s',f'{w}x{h}','-r','10','-i','-','-c:v','libx264','-crf','22','-pix_fmt','yuv420p',str(self.out/'rollout.mp4')],stdin=subprocess.PIPE)
            for frame in self.frames:proc.stdin.write(frame.tobytes())
            proc.stdin.close()
            if proc.wait():raise RuntimeError('ffmpeg failed')
        finally:self.env.close()


class SkillPort:
    """Only capabilities reachable by AST-validated generated code."""
    __slots__=('__backend',)
    def __init__(self,backend):self.__backend=backend
    def observe(self):return self.__backend.observe()
    def locate(self,object_name):return self.__backend.locate(object_name)
    def move_to(self,position,orientation):return self.__backend.move_to(position,orientation)
    def gripper(self,opening):return self.__backend.gripper(opening)
