# RGB-D look and Qwen robot skill evolution — checkpoint

This directory is a **2026-12-11 work-in-progress checkpoint**. It does not change the shared `web/` app or factory replay UI. The robot experiments run in LIBERO/MuJoCo, not on physical hardware.

## What has actually run

- RGB + simulator depth → predicted can mask → point cloud → robot-base XYZ: one stationary scene verified, zero control steps. See [LOOK.md](LOOK.md).
- Real `qwen4-max` calls: initial smoke used thinking high; subsequent evolution, frozen inference and RGB localization use **xhigh**. Model identity, usage and completion status are checked. No model fallback.
- Two Qwen-written can-skill revisions were frozen and physically executed in LIBERO. Both succeeded on practice init 0 and selection-validation inits 1/2 for **one-can** pickup and basket placement. Mean validation steps changed from 192.5 to 164.0. The original two-can task remained incomplete. See [small generated-code and result samples](samples/).
- Preliminary LIBERO-Object evaluation covered all ten tasks with practice init 0 and selection-validation init 1, sharded between MacBook Air and Mac mini. Validation: **2/10 task successes**. These runs expose failures in grasping, motion and perception. They are not a generalization benchmark.

## Important checkpoint boundaries

The first runtime (`runtime.py`, `pilot.py`, `object_plan.py`) allows only one named skill. It demonstrates code revision/freeze/evaluation but **does not demonstrate autonomous growth of a multi-skill library**.

The new `library_runtime.py` supports model-selected names/count, whole-library snapshots, acyclic skill dependencies, and existing-skill-only frozen task programs. Its offline capability/dependency/tamper tests pass. **At this checkpoint, the new same-runtime baseline is still being evaluated; a new multi-skill Qwen candidate has not yet completed generation/evaluation.** No multi-skill performance improvement is claimed.

Earlier Object runs also had an incomplete remote freeze boundary: Air RPC used mutable root detector files, and its cache omitted backend/settings versioning. Those actual physics results remain useful diagnostics, but are not evidence of a fully frozen end-to-end condition. The new condition:

- invokes the same immutable snapshot on the remote host;
- verifies the remote manifest against the caller's expected hash;
- keys RGB detections by image, object, model, effort, prompt, backend/client hashes and output settings;
- records cache hits and original provider-request provenance;
- pins local DINO/SAM cached revisions and checks simulation/package versions.

The older localization output-limit failure is recorded separately; the new matched condition uses the same larger output budget for both baseline and candidate. Skill-only improvement must be measured **within the same primitive/perception/runtime condition**, on the same host/init assignment. Existing snapshots and results are never overwritten.

## Architecture

Human-provided fixed primitives: `observe`, `locate`, `move_to`, `gripper`. The LLM writes parameterized skills and task programs using those capabilities. Object positions come from current RGB-D and calibration; simulator object poses and contacts stay in the independent evaluator. Object pose teleportation is not used. Skill accumulation changes Python code, not model weights.

For Object tasks, two cans/basket use DINO boxes; the other grocery products use RGB-only Qwen boxes. SAM supplies masks and simulator depth supplies 3D geometry. These are our implementation choices, not claims about Waddle's internal models.

## Reproducing in the existing lab environment

The launchers currently target the existing `macmini` SSH alias and `/Users/jeff/project/Qwen_hackathon` installation. A fresh machine must configure LIBERO assets/init files, local model caches, camera environment and credential/ledger paths first. This checkpoint is not a one-command installer for arbitrary hardware.

```sh
# From this directory; requires the configured Mac mini.
python3 run_look.py

# Starts actual model calls and the original small can pilot.
python3 run_evolution.py
```

The Air experiment environment was installed with Python 3.12 on Apple Silicon. [requirements-sim.lock.txt](requirements-sim.lock.txt) records its exact packages. Use `MUJOCO_GL=cgl`, `HF_HUB_OFFLINE=1`, `PYTHONDONTWRITEBYTECODE=1` and a scoped `LIBERO_CONFIG_PATH`. See [the implementation notes](skill_evolution/README.md) and each script's CLI for the in-progress Object pipeline.

Offline checks, using a configured environment:

```sh
cd skill_evolution
python -m unittest -v test_runtime test_qwen_client test_library_runtime test_vision_cache
cd ..
python -m unittest -v test_look_geometry
```

## Budget and excluded artifacts

The user-set **total experiment ceiling is $300 including previous canonical-ledger expenditure**. Temporary $2/request-count restrictions were lifted. Air requests route through the Mini canonical ledger and lock/reservations. Usage is recorded; when the provider supplies no billing amount, cost is a conservative published-rate estimate (including reasoning in completion tokens). Failed-request billing uncertainty is retained separately. This is not an account-balance assertion.

Credentials, private reasoning text, virtual environments, model weights, simulator assets, raw run logs, full run directories, NPZ/PLY data and videos are **not included** in this public checkpoint. Full local artifacts remain under the lab project's `look_runs/` and `skill_evolution/runs/`. Only small sanitized summaries and actual generated skill examples are committed.

The current validation fixtures are also used for version selection. There is no untouched final test, and this checkpoint does not establish sufficient evolution or generalization.
