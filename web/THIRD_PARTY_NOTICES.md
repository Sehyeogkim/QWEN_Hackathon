# Reused asset and runtime notices

Application code was written anew after 13:00 KST on 2026-12-10. Only supplied scene descriptors, meshes, textures, recorded rollouts and memory data were reused.

- Three.js: MIT, https://github.com/mrdoob/three.js.
- MuJoCo / mujoco-js: Apache-2.0, https://github.com/google-deepmind/mujoco and https://www.npmjs.com/package/mujoco-js.
- Spark: MIT, https://github.com/sparkjsdev/spark.
- LIBERO/robosuite task assets preserve the supplied original geometry, material textures and license files. https://github.com/Lifelong-Robot-Learning/LIBERO. Included LIBERO/Franka license files retain their paths in the asset archive. Scanned object visuals originate from collections used by LIBERO, including HOPE.
- Factory: supplied World Labs Marble 1.1 AI-generated industrial scene. `worlds/factory-conveyor-hq/ATTRIBUTION.txt` and `world.json` retain source provenance. This is a visual backdrop, not a real facility photo or simulator collision geometry.

Runtime package licenses remain in dependencies; original asset LICENSE/ATTRIBUTION files are in the archive. The manifest records asset hashes and paths. Browser replay does not establish policy training, physical conveyor operation or real-world robot safety.
