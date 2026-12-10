// Written during the hackathon on 2026-12-10, after 13:00 KST.
// Geometry and recorded poses come from the supplied MuJoCo scene/rollout data.
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import loadMujoco from "mujoco-js";

let modulePromise;
let instanceSequence = 0;
const bytesCache = new Map();
const sceneCache = new Map();

async function getBytes(url) {
  if (!bytesCache.has(url))
    bytesCache.set(
      url,
      fetch(url)
        .then(async (response) => {
          if (!response.ok)
            throw new Error(`Asset HTTP ${response.status}: ${url}`);
          return new Uint8Array(await response.arrayBuffer());
        })
        .catch((error) => {
          bytesCache.delete(url);
          throw error;
        }),
    );
  return bytesCache.get(url);
}

async function getScene(hash) {
  if (!/^[a-f0-9]{64}$/.test(hash))
    throw new Error("Invalid recorded scene identifier");
  if (!sceneCache.has(hash))
    sceneCache.set(
      hash,
      (async () => {
        for (const url of [
          `/demo/scenes/${hash}.json`,
          `/scenes/${hash}.json`,
        ]) {
          const response = await fetch(url);
          if (
            response.ok &&
            (response.headers.get("content-type") || "").includes(
              "application/json",
            )
          )
            return response.json();
          if (response.ok) continue;
          if (response.status !== 404)
            throw new Error(`Scene HTTP ${response.status}`);
        }
        throw new Error(`Recorded scene was not found: ${hash.slice(0, 12)}`);
      })().catch((error) => {
        sceneCache.delete(hash);
        throw error;
      }),
    );
  return sceneCache.get(hash);
}

function meshGeometry(model, meshId) {
  const faceStart = model.mesh_faceadr[meshId];
  const count = model.mesh_facenum[meshId] * 3;
  const vertexStart = model.mesh_vertadr[meshId];
  const normalStart = model.mesh_normaladr[meshId];
  const uvStart = model.mesh_texcoordadr[meshId];
  const positions = new Float32Array(count * 3);
  const normals = new Float32Array(count * 3);
  const uvs = uvStart >= 0 ? new Float32Array(count * 2) : null;
  let validNormals = true;
  for (let corner = 0; corner < count; corner++) {
    const faceCorner = faceStart * 3 + corner;
    const vertex = vertexStart + model.mesh_face[faceCorner];
    const normalId = model.mesh_facenormal[faceCorner];
    for (let axis = 0; axis < 3; axis++) {
      positions[corner * 3 + axis] = model.mesh_vert[vertex * 3 + axis];
      if (normalId >= 0)
        normals[corner * 3 + axis] =
          model.mesh_normal[(normalStart + normalId) * 3 + axis];
      else validNormals = false;
    }
    if (uvs) {
      const uvId = model.mesh_facetexcoord[faceCorner];
      if (uvId >= 0) {
        uvs[corner * 2] = model.mesh_texcoord[(uvStart + uvId) * 2];
        uvs[corner * 2 + 1] = model.mesh_texcoord[(uvStart + uvId) * 2 + 1];
      }
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
  if (validNormals)
    geometry.setAttribute("normal", new THREE.BufferAttribute(normals, 3));
  else geometry.computeVertexNormals();
  if (uvs) geometry.setAttribute("uv", new THREE.BufferAttribute(uvs, 2));
  geometry.computeBoundingSphere();
  return geometry;
}

function primitiveGeometry(type, size) {
  switch (type) {
    case 0:
      return new THREE.PlaneGeometry(
        Math.max(2, size[0] * 2),
        Math.max(2, size[1] * 2),
      );
    case 2:
      return new THREE.SphereGeometry(size[0], 24, 16);
    case 3:
      return new THREE.CapsuleGeometry(size[0], size[1] * 2, 8, 20).rotateX(
        Math.PI / 2,
      );
    case 4:
      return new THREE.SphereGeometry(1, 24, 16).scale(
        size[0],
        size[1],
        size[2],
      );
    case 5:
      return new THREE.CylinderGeometry(
        size[0],
        size[0],
        size[1] * 2,
        32,
      ).rotateX(Math.PI / 2);
    case 6:
      return new THREE.BoxGeometry(size[0] * 2, size[1] * 2, size[2] * 2);
    default:
      return null;
  }
}

function createWorkcell(scene) {
  const group = new THREE.Group();
  const resources = [];
  const steel = new THREE.MeshStandardMaterial({
    color: "#6d7c8c",
    metalness: 0.65,
    roughness: 0.42,
  });
  const rubber = new THREE.MeshStandardMaterial({
    color: "#263e4b",
    roughness: 0.9,
  });
  const red = new THREE.MeshStandardMaterial({
    color: "#be514b",
    roughness: 0.65,
  });
  resources.push(steel, rubber, red);
  function box(size, position, material) {
    const geometry = new THREE.BoxGeometry(...size);
    const mesh = new THREE.Mesh(geometry, material);
    mesh.position.set(...position);
    mesh.receiveShadow = true;
    mesh.castShadow = true;
    resources.push(geometry);
    group.add(mesh);
    return mesh;
  }
  // Display furniture only. It does not alter recorded robot or object coordinates.
  box([1.12, 1.65, 0.07], [0.02, -0.43, 0.385], steel);
  box([1.02, 1.65, 0.014], [0.02, -0.43, 0.427], rubber);
  for (const x of [-0.47, 0.51])
    for (const y of [-1.1, 0.23])
      box([0.045, 0.045, 0.38], [x, y, 0.19], steel);
  for (let y = -1.2; y < 0.4; y += 0.16)
    box([1.01, 0.006, 0.002], [0.02, y, 0.436], steel);
  box([0.22, 0.25, 0.4], [-0.51, 0, 0.2], steel);
  const binX = 0.98,
    binY = -0.1;
  box([0.78, 0.65, 0.025], [binX, binY, 0.4075], red);
  for (const x of [binX - 0.38, binX + 0.38])
    box([0.02, 0.65, 0.2], [x, binY, 0.52], red);
  for (const y of [binY - 0.315, binY + 0.315])
    box([0.78, 0.02, 0.2], [binX, y, 0.52], red);
  const pusher = box([0.018, 0.62, 0.16], [-0.44, -0.1, 0.52], steel);
  const floorGeometry = new THREE.PlaneGeometry(12, 12);
  const floorMaterial = new THREE.MeshStandardMaterial({
    color: "#a5afb7",
    roughness: 0.96,
  });
  const floor = new THREE.Mesh(floorGeometry, floorMaterial);
  floor.position.z = -0.015;
  floor.receiveShadow = true;
  resources.push(floorGeometry, floorMaterial);
  group.add(floor);
  scene.add(group);
  return {
    group,
    floor,
    pusher,
    dispose() {
      scene.remove(group);
      resources.forEach((resource) => resource.dispose());
    },
  };
}

export async function createReplayScene(
  container,
  { onStatus = () => {} } = {},
) {
  const id = ++instanceSequence;
  let disposed = false;
  let generation = 0;
  let current = null;
  let animation = 0;
  let lastFrame = -1;
  let stage = { phase: "working", progress: 0 };
  const scene = new THREE.Scene();
  scene.background = new THREE.Color("#dce5ea");
  const camera = new THREE.PerspectiveCamera(40, 1, 0.015, 100);
  camera.up.set(0, 0, 1);
  camera.position.set(1.85, 1.05, 1.85);
  const renderer = new THREE.WebGLRenderer({
    antialias: true,
    alpha: false,
    powerPreference: "high-performance",
  });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.75));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.18;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.domElement.setAttribute(
    "aria-label",
    "원본 MuJoCo 자세로 재생하는 로봇 작업 장면. 드래그로 회전하고 스크롤로 확대할 수 있습니다.",
  );
  renderer.domElement.style.cssText =
    "width:100%;height:100%;display:block;touch-action:none";
  container.appendChild(renderer.domElement);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.target.set(-0.1, -0.24, 0.69);
  controls.enableDamping = true;
  controls.minDistance = 0.55;
  controls.maxDistance = 6;
  controls.maxPolarAngle = Math.PI * 0.49;
  controls.update();
  scene.add(new THREE.HemisphereLight(0xe8f4ff, 0x73746b, 2.6));
  const sun = new THREE.DirectionalLight(0xfff4df, 3.0);
  sun.position.set(1, -2, 5);
  sun.castShadow = true;
  sun.shadow.mapSize.set(1024, 1024);
  sun.shadow.camera.left = -2;
  sun.shadow.camera.right = 2;
  sun.shadow.camera.top = 2;
  sun.shadow.camera.bottom = -2;
  sun.shadow.normalBias = 0.015;
  scene.add(sun);
  const workcell = createWorkcell(scene);
  let spark = null,
    splats = null;
  // The original background asset is permitted data. Its calibration is preserved.
  const backdropPromise = (async () => {
    try {
      const [library, response] = await Promise.all([
        import("@sparkjsdev/spark"),
        fetch("/worlds/factory-conveyor-hq/world.json"),
      ]);
      if (!response.ok || disposed) return;
      const world = await response.json();
      if (disposed) return;
      spark = new library.SparkRenderer({ renderer, maxStdDev: 2.8 });
      scene.add(spark);
      splats = new library.SplatMesh({
        url: `/worlds/factory-conveyor-hq/${world.splats?.["500k"] || "factory-500k.spz"}`,
      });
      const transform = world.calibration?.rawToWorld;
      if (Array.isArray(transform) && transform.length === 4) {
        splats.matrix.set(...transform.flat());
        splats.matrixAutoUpdate = false;
      }
      scene.add(splats);
      await splats.initialized;
      if (!disposed) workcell.floor.visible = false;
    } catch (error) {
      console.warn(
        "Factory background unavailable; using display floor.",
        error,
      );
      if (splats) scene.remove(splats);
    }
  })();

  function resize() {
    if (disposed) return;
    const width = Math.max(1, container.clientWidth),
      height = Math.max(1, container.clientHeight);
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
  }
  const observer = new ResizeObserver(resize);
  observer.observe(container);
  resize();
  function animate() {
    if (disposed) return;
    controls.update();
    renderer.render(scene, camera);
    animation = requestAnimationFrame(animate);
  }
  animation = requestAnimationFrame(animate);
  onStatus("MuJoCo 기록 재생 엔진 준비 중…");
  const mujoco = await (modulePromise ||= loadMujoco());
  const fsRoot = `/replay_${id}`;
  mujoco.FS.mkdir(fsRoot);

  function clearModel() {
    if (!current) return;
    scene.remove(current.group);
    current.resources.forEach((resource) => resource.dispose());
    current.data.delete();
    current.model.delete();
    current = null;
    lastFrame = -1;
  }

  function applyTransport() {
    if (!current) return;
    const progress = Math.min(1, Math.max(0, Number(stage.progress) || 0));
    const smooth = (value) => value * value * (3 - 2 * value);
    const feeding = stage.phase === "feeding";
    const successful = current.rollout.result?.success === true;
    const discharge = stage.phase === "discharging" && successful;
    const done = stage.phase === "finished" && successful;
    const feedY =
      stage.phase === "idle"
        ? -1.05
        : feeding
          ? -1.05 * (1 - smooth(progress))
          : 0;
    const dischargeProgress = done
      ? 1
      : discharge
        ? smooth(Math.min(1, progress / 0.72))
        : 0;
    for (const item of current.objects) {
      item.object.matrix.copy(item.originalMatrix);
      if (item.transportable) {
        item.object.matrix.elements[13] += feedY;
        if (!item.goalObject)
          item.object.matrix.elements[12] += 1.15 * dischargeProgress;
      }
      item.object.matrixWorldNeedsUpdate = true;
    }
    // This plate and the translations above are presentation only. No physics
    // state, recorded qpos, success flag, or collision outcome is changed.
    const plateProgress = !discharge
      ? 0
      : progress <= 0.72
        ? smooth(progress / 0.72)
        : 1 - smooth((progress - 0.72) / 0.28);
    workcell.pusher.position.x = -0.44 + 1.15 * plateProgress;
  }

  function seek(seconds) {
    if (!current || disposed) return;
    const frames = current.rollout.frames;
    let lo = 0,
      hi = frames.length - 1;
    const t =
      stage.phase === "idle" || stage.phase === "feeding"
        ? 0
        : Math.max(0, Number(seconds) || 0);
    while (lo < hi) {
      const mid = Math.ceil((lo + hi) / 2);
      if (frames[mid].t <= t) lo = mid;
      else hi = mid - 1;
    }
    if (lo === lastFrame) return;
    const recorded = frames[lo];
    if (recorded.qpos.length !== current.model.nq)
      throw new Error("Recorded qpos dimension differs from scene");
    current.data.qpos.set(recorded.qpos);
    current.data.qvel.fill(0);
    mujoco.mj_forward(current.model, current.data);
    const positions = current.data.geom_xpos,
      rotations = current.data.geom_xmat;
    for (const item of current.objects) {
      const { geom } = item;
      const o = geom * 9;
      item.originalMatrix.set(
        rotations[o],
        rotations[o + 1],
        rotations[o + 2],
        positions[geom * 3],
        rotations[o + 3],
        rotations[o + 4],
        rotations[o + 5],
        positions[geom * 3 + 1],
        rotations[o + 6],
        rotations[o + 7],
        rotations[o + 8],
        positions[geom * 3 + 2],
        0,
        0,
        0,
        1,
      );
    }
    applyTransport();
    current.seconds = recorded.t;
    lastFrame = lo;
  }

  async function load(rollout) {
    if (!rollout?.frames?.length)
      throw new Error("Rollout contains no recorded frames");
    const ticket = ++generation;
    stage = { phase: "working", progress: 0 };
    workcell.pusher.position.x = -0.44;
    if (current?.hash === rollout.scene) {
      current.rollout = rollout;
      lastFrame = -1;
      seek(0);
      return;
    }
    onStatus("장면과 원본 모델 에셋을 불러오는 중…");
    const payload = await getScene(rollout.scene);
    if (ticket !== generation || disposed) return;
    const folder = `${fsRoot}/${rollout.scene}`;
    try {
      mujoco.FS.mkdir(folder);
    } catch {
      /* Cached virtual directory. */
    }
    try {
      mujoco.FS.mkdir(`${folder}/assets`);
    } catch {
      /* Cached virtual directory. */
    }
    const assetLookup = new Map(
      payload.assets.map((asset) => [asset.path, asset.url]),
    );
    let completed = 0;
    await Promise.all(
      payload.assets.map(async (asset) => {
        if (!/^assets\/[\w.-]+$/.test(asset.path))
          throw new Error("Unexpected asset path");
        const bytes = await getBytes(asset.url);
        if (ticket !== generation || disposed) return;
        mujoco.FS.writeFile(`${folder}/${asset.path}`, bytes);
        completed++;
        if (completed % 10 === 0 || completed === payload.assets.length)
          onStatus(`원본 에셋 ${completed}/${payload.assets.length}`);
      }),
    );
    if (ticket !== generation || disposed) return;
    const dom = new DOMParser().parseFromString(payload.xml, "text/xml");
    // Contact workspace limits in the recording were sized for native simulation.
    // Playback runs forward kinematics only; constrain workspace without changing
    // joints, qpos layout, geometry, or recorded values.
    const size = dom.querySelector("mujoco > size");
    if (size) {
      size.removeAttribute("njmax");
      size.removeAttribute("nconmax");
      size.setAttribute("memory", "64M");
    }
    const displayXml = new XMLSerializer().serializeToString(dom);
    mujoco.FS.writeFile(`${folder}/scene.xml`, displayXml);
    onStatus("MuJoCo 장면을 컴파일하는 중…");
    clearModel();
    const model = mujoco.MjModel.loadFromXML(`${folder}/scene.xml`);
    if (!model || model.nq !== rollout.frames[0].qpos.length) {
      model?.delete();
      throw new Error("MuJoCo model and recording do not match");
    }
    const data = new mujoco.MjData(model);
    const group = new THREE.Group(),
      objects = [],
      resources = [],
      geometryCache = new Map(),
      textureCache = new Map();
    const materialXml = new Map(
      [...dom.querySelectorAll("asset > material")].map((node) => [
        node.getAttribute("name"),
        node,
      ]),
    );
    const textureXml = new Map(
      [...dom.querySelectorAll("asset > texture")].map((node) => [
        node.getAttribute("name"),
        node,
      ]),
    );
    const textureLoader = new THREE.TextureLoader();
    const hidden = new Set(payload.hidden_bodies || []);
    const freeBodies = new Set();
    for (let joint = 0; joint < model.njnt; joint++)
      if (model.jnt_type[joint] === 0) freeBodies.add(model.jnt_bodyid[joint]);
    const visibleBodies = new Set();
    for (let g = 0; g < model.ngeom; g++)
      if (model.geom_group[g] === 1) visibleBodies.add(model.geom_bodyid[g]);
    const materialType = mujoco.mjtObj.mjOBJ_MATERIAL.value;
    for (let geom = 0; geom < model.ngeom; geom++) {
      const body = model.geom_bodyid[geom];
      if (body === 0 && payload.hide_world_geoms) continue;
      let bodyId = body,
        isHidden = false;
      while (bodyId > 0) {
        if (
          hidden.has(payload.body_names[bodyId]) ||
          payload.body_names[bodyId] === "living_room_table_col"
        ) {
          isHidden = true;
          break;
        }
        bodyId = model.body_parentid[bodyId];
      }
      if (isHidden || (model.geom_group[geom] !== 1 && visibleBodies.has(body)))
        continue;
      if (
        (payload.hide_handle &&
          /handle/i.test(payload.geom_names?.[geom] || "")) ||
        model.geom_rgba[geom * 4 + 3] <= 0
      )
        continue;
      const type = model.geom_type[geom],
        meshId = model.geom_dataid[geom];
      let geometry;
      if (type === 7 && meshId >= 0) {
        if (!geometryCache.has(meshId)) {
          const value = meshGeometry(model, meshId);
          geometryCache.set(meshId, value);
          resources.push(value);
        }
        geometry = geometryCache.get(meshId);
      } else {
        geometry = primitiveGeometry(
          type,
          Array.from(model.geom_size.slice(geom * 3, geom * 3 + 3)),
        );
        if (geometry) resources.push(geometry);
      }
      if (!geometry) continue;
      const matId = model.geom_matid[geom];
      const color =
        matId >= 0
          ? model.mat_rgba.slice(matId * 4, matId * 4 + 4)
          : model.geom_rgba.slice(geom * 4, geom * 4 + 4);
      const material = new THREE.MeshStandardMaterial({
        color: new THREE.Color(color[0], color[1], color[2]),
        opacity: color[3],
        transparent: color[3] < 0.99,
        metalness: /robot|gripper/.test(payload.body_names[body] || "")
          ? 0.12
          : 0,
        roughness: 0.62,
        side: THREE.DoubleSide,
      });
      if (matId >= 0) {
        const materialName = mujoco.mj_id2name(model, materialType, matId);
        const texName = materialXml.get(materialName)?.getAttribute("texture");
        const file = textureXml.get(texName)?.getAttribute("file");
        const url = assetLookup.get(file);
        if (url) {
          if (!textureCache.has(url)) {
            const texture = textureLoader.load(url);
            texture.colorSpace = THREE.SRGBColorSpace;
            texture.anisotropy = Math.min(
              4,
              renderer.capabilities.getMaxAnisotropy(),
            );
            textureCache.set(url, texture);
            resources.push(texture);
          }
          material.map = textureCache.get(url);
        }
      }
      resources.push(material);
      const object = new THREE.Mesh(geometry, material);
      object.name = payload.geom_names?.[geom] || `geom_${geom}`;
      object.matrixAutoUpdate = false;
      object.castShadow = true;
      object.receiveShadow = true;
      let movingRoot = body;
      while (movingRoot > 0 && !freeBodies.has(movingRoot))
        movingRoot = model.body_parentid[movingRoot];
      const rootName = payload.body_names[movingRoot] || "";
      const transportable =
        movingRoot > 0 && !/basket|robot|gripper/i.test(rootName);
      const goalObject = /alphabet_soup|tomato_sauce|water_bottle/i.test(
        rootName,
      );
      group.add(object);
      objects.push({
        geom,
        object,
        originalMatrix: new THREE.Matrix4(),
        transportable,
        goalObject,
      });
    }
    if (ticket !== generation || disposed) {
      resources.forEach((resource) => resource.dispose());
      data.delete();
      model.delete();
      return;
    }
    clearModel();
    current = {
      model,
      data,
      hash: rollout.scene,
      rollout,
      group,
      objects,
      resources,
      seconds: 0,
    };
    scene.add(group);
    seek(0);
    onStatus(
      `원본 기록 준비 완료 · ${objects.length}개 시각 메시 · ${rollout.frames.length}프레임`,
    );
  }

  return {
    load,
    seek,
    resize,
    setStage(value) {
      stage =
        typeof value === "string"
          ? { phase: value, progress: 0 }
          : {
              phase: value?.phase || "working",
              progress: value?.progress || 0,
            };
      if (stage.phase === "idle" || stage.phase === "feeding") seek(0);
      applyTransport();
    },
    resetView() {
      camera.position.set(1.85, 1.05, 1.85);
      controls.target.set(-0.1, -0.24, 0.69);
      controls.update();
    },
    getDebugState() {
      return {
        scene: current?.hash,
        frame: lastFrame,
        time: current?.seconds,
        nq: current?.model.nq,
        meshes: current?.objects.length || 0,
        stage,
        renderer: "mujoco-forward-recording",
        physicsStepped: false,
      };
    },
    dispose() {
      disposed = true;
      generation++;
      cancelAnimationFrame(animation);
      observer.disconnect();
      controls.dispose();
      clearModel();
      workcell.dispose();
      splats?.dispose?.();
      spark?.dispose?.();
      renderer.dispose();
      renderer.domElement.remove();
      void backdropPromise;
    },
  };
}
