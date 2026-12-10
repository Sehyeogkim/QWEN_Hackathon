// Written during the hackathon on 2026-12-10, after 13:00 KST.
// Geometry and recorded poses come from the supplied MuJoCo scene/rollout data.
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import loadMujoco from "mujoco-js";
import { createWorkcell } from "./workcell.js";
import { chooseToteLanding } from "./placement.js";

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
  controls.target.set(-0.15, -0.3, 0.95);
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
  const writtenAssets = new Set();

  function clearModel() {
    if (!current) return;
    scene.remove(current.group);
    current.resources.forEach((resource) => resource.dispose());
    current.data.delete();
    current.model.delete();
    current = null;
    lastFrame = -1;
  }

  const clamp = (v, low, high) => Math.max(low, Math.min(high, v));
  const smooth = (v) => {
    const t = clamp(v, 0, 1);
    return t * t * (3 - 2 * t);
  };
  function groupBounds(items, displayed = false) {
    const result = new THREE.Box3();
    for (const item of items) {
      if (!item.object.geometry.boundingBox)
        item.object.geometry.computeBoundingBox();
      const bounds = item.object.geometry.boundingBox
        .clone()
        .applyMatrix4(displayed ? item.object.matrix : item.originalMatrix);
      if (displayed) bounds.translate(new THREE.Vector3(0, 0, current.offset));
      result.union(bounds);
    }
    return result;
  }
  function frameOriginalView() {
    if (!current?.layout) return;
    const l = current.layout;
    controls.target.set(
      (l.x0 + l.x1) / 2 + 0.1,
      (l.y0 + l.y1) / 2,
      l.top + 0.15,
    );
    const minX = Math.min(l.robotBase.x - 0.2, l.x0 - 0.1),
      maxX = l.b.x + l.b.width / 2 + 0.14;
    const minY = l.y0 - 1.56,
      maxY = l.a.y + l.a.depth / 2 + 0.05;
    const radius = Math.hypot(maxX - minX, maxY - minY, 1.82) / 2;
    const direction = new THREE.Vector3(1.1, -1.7, 1.55)
      .normalize()
      .multiplyScalar(Math.max(2.6, radius * 1.75));
    camera.position.copy(controls.target).add(direction);
    controls.update();
  }
  function configureLayout() {
    const groups = new Map();
    for (const item of current.objects) {
      if (!item.transportable && !item.basketObject) continue;
      const key = item.rootName;
      if (!groups.has(key))
        groups.set(key, {
          name: key,
          items: [],
          goal: item.goalObject,
          basket: item.basketObject,
          fall: null,
        });
      groups.get(key).items.push(item);
    }
    const tasks = [...groups.values()].filter((g) => !g.basket);
    const native = new THREE.Box3();
    for (const group of tasks) native.union(groupBounds(group.items));
    const basket = [...groups.values()].find((g) => g.basket);
    const basketBounds = basket
      ? groupBounds(basket.items)
      : new THREE.Box3(
          new THREE.Vector3(-0.1, 0.18, 0.42),
          new THREE.Vector3(0.1, 0.36, 0.59),
        );
    const baseId = current.payload.body_names.indexOf("robot0_base");
    const baseX = baseId >= 0 ? current.data.xpos[baseId * 3] : -0.51;
    const x0 = baseX + 0.15;
    const x1 = Math.max(native.max.x + 0.14, x0 + 0.68);
    let y0 = native.min.y - 0.1;
    let y1 = Math.max(
      native.max.y + 0.02,
      Math.min(native.max.y + 0.1, basketBounds.min.y - 0.03),
    );
    if (y1 - y0 < 0.62) y0 = (y0 + y1) / 2 - 0.31;
    const depth = Math.max(0.44, y1 - y0 + 0.06);
    const basketCenter = basketBounds.getCenter(new THREE.Vector3());
    const aX = clamp(basketCenter.x, x0 + 0.23 + 0.02, x1 - 0.23 - 0.02);
    const layout = {
      x0,
      x1,
      y0,
      y1,
      top: 0.87,
      a: {
        x: aX,
        y: y1 + depth / 2 + 0.035,
        width: 0.46,
        depth,
        height: 0.32,
        base: 0.55,
        floor: 0.558,
      },
      b: {
        x: x1 + 0.255,
        y: (y0 + y1) / 2,
        width: 0.46,
        depth,
        height: 0.32,
        base: 0.44,
        floor: 0.448,
      },
      parkX: x0 - 0.04,
      endX: x1 + 0.12,
      guideZ: 0.87 + Math.max(0.34, native.max.z - native.min.z + 0.06),
      robotBase: {
        x: baseX,
        y: baseId >= 0 ? current.data.xpos[baseId * 3 + 1] : 0,
        z:
          (baseId >= 0 ? current.data.xpos[baseId * 3 + 2] : 0.42) +
          (0.87 - native.min.z),
      },
    };
    current.offset = 0.87 - native.min.z;
    current.group.position.z = current.offset;
    current.layout = layout;
    current.taskGroups = tasks;
    current.forceCollect = false;
    current.aPlacements = new Map();
    const bPlacements = [];
    for (const g of tasks) {
      g.startBounds = groupBounds(g.items);
      g.center = g.startBounds.getCenter(new THREE.Vector3());
      const size = g.startBounds.getSize(new THREE.Vector3());
      const nativeCenterX = (native.min.x + native.max.x) / 2;
      const bx = clamp(
        layout.b.x + g.center.x - nativeCenterX,
        layout.b.x - 0.23 + 0.022 + size.x / 2,
        layout.b.x + 0.23 - 0.022 - size.x / 2,
      );
      const by = clamp(
        g.center.y,
        layout.b.y - depth / 2 + 0.022 + size.y / 2,
        layout.b.y + depth / 2 - 0.022 - size.y / 2,
      );
      if (!g.goal) {
        const landing = chooseToteLanding(
          layout.b,
          size,
          { x: bx, y: by },
          bPlacements,
        );
        bPlacements.push(landing);
        g.destination = landing;
      } else g.destination = { x: bx, y: by };
      g.fall = null;
    }
    workcell.configure(layout);
    frameOriginalView();
    applyTransport();
  }
  function applyTransport() {
    if (!current?.layout) return;
    const layout = current.layout;
    const progress = clamp(Number(stage.progress) || 0, 0, 1);
    const feeding = stage.phase === "feeding",
      idle = stage.phase === "idle";
    const success = current.rollout.result?.success === true;
    const discharge = stage.phase === "discharging" && success;
    const done = stage.phase === "finished" && success;
    const feedY = idle ? -1.5 : feeding ? -1.5 * (1 - smooth(progress)) : 0;
    const push = done ? 1 : discharge ? smooth(progress / 0.72) : 0;
    const dropB = done ? 1 : discharge ? smooth((progress - 0.58) / 0.3) : 0;
    const gripIndex = current.payload.site_names.indexOf("gripper0_grip_site");
    const grip =
      gripIndex >= 0
        ? new THREE.Vector3().fromArray(current.data.site_xpos, gripIndex * 3)
        : null;
    const open = current.data.qpos[7] - current.data.qpos[8] > 0.075;
    for (const item of current.objects)
      item.object.matrix.copy(item.originalMatrix);
    for (const g of current.taskGroups) {
      const raw = groupBounds(g.items);
      const center = raw.getCenter(new THREE.Vector3());
      let dx = 0,
        dy = feedY,
        dz = 0;
      if (g.goal && !idle && !feeding) {
        const inside =
          Math.abs(center.x - layout.a.x) < layout.a.width / 2 - 0.015 &&
          Math.abs(center.y - layout.a.y) < layout.a.depth / 2 - 0.015;
        const released = open || (grip && center.distanceTo(grip) > 0.13);
        if (inside && (released || current.forceCollect) && !g.fall) {
          const landing = chooseToteLanding(
            layout.a,
            raw.getSize(new THREE.Vector3()),
            center,
            [...current.aPlacements.values()],
          );
          current.aPlacements.set(g.name, landing);
          g.fall = { time: current.seconds, landing };
        }
        const collecting = Boolean(g.fall);
        if (collecting) {
          const ratio = current.forceCollect
            ? 1
            : smooth((current.seconds - g.fall.time) / 0.55);
          dx = (g.fall.landing.x - center.x) * ratio;
          dy = (g.fall.landing.y - center.y) * ratio;
          dz =
            Math.min(0, layout.a.floor - (raw.min.z + current.offset)) * ratio;
        }
      } else if (!g.goal && push > 0) {
        dx = (g.destination.x - center.x) * push;
        dy = (g.destination.y - center.y) * push;
        dz = Math.min(0, layout.b.floor - (raw.min.z + current.offset)) * dropB;
      }
      for (const item of g.items) {
        item.object.matrix.elements[12] += dx;
        item.object.matrix.elements[13] += dy;
        item.object.matrix.elements[14] += dz;
        item.object.matrixWorldNeedsUpdate = true;
      }
    }
    for (const item of current.objects)
      item.object.matrixWorldNeedsUpdate = true;
    workcell.updatePusher(discharge ? progress : 0);
  }
  function intersectsSweep(item, sweep) {
    if (!groupBounds([item], true).intersectsBox(sweep)) return false;
    const geometry = item.object.geometry;
    const positions = geometry.getAttribute("position"),
      indices = geometry.index;
    const matrix = item.object.matrix.clone();
    matrix.elements[14] += current.offset;
    const triangle = new THREE.Triangle(),
      count = indices ? indices.count : positions.count;
    for (let i = 0; i < count; i += 3) {
      triangle.a
        .fromBufferAttribute(positions, indices ? indices.getX(i) : i)
        .applyMatrix4(matrix);
      triangle.b
        .fromBufferAttribute(positions, indices ? indices.getX(i + 1) : i + 1)
        .applyMatrix4(matrix);
      triangle.c
        .fromBufferAttribute(positions, indices ? indices.getX(i + 2) : i + 2)
        .applyMatrix4(matrix);
      if (sweep.intersectsTriangle(triangle)) return true;
    }
    return false;
  }
  function dischargeState() {
    if (!current?.layout) return { clear: false, reason: "장면 준비 중" };
    const l = current.layout;
    const sweep = new THREE.Box3(
      new THREE.Vector3(l.parkX - 0.0125, l.y0 - 0.01, 0.8705),
      new THREE.Vector3(l.endX + 0.0125, l.y1 + 0.01, 0.9555),
    );
    const targets = current.taskGroups
      .filter((g) => g.goal && groupBounds(g.items, true).intersectsBox(sweep))
      .map((g) => g.name);
    const robot = current.objects.filter((item) => item.robotObject);
    const robotBlocked = robot.some((item) => intersectsSweep(item, sweep));
    return {
      clear: targets.length === 0 && !robotBlocked,
      targets,
      robotBlocked,
      reason: targets.length
        ? "목표 물체가 아직 밀대 구역에 있습니다."
        : robotBlocked
          ? "로봇이 아직 밀대 구역에 있습니다."
          : "",
    };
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
    if (recorded.t < current.seconds) {
      current.forceCollect = false;
      current.aPlacements?.clear();
      current.taskGroups?.forEach((g) => (g.fall = null));
    }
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
    current.seconds = recorded.t;
    applyTransport();
    lastFrame = lo;
  }

  async function load(rollout) {
    if (!rollout?.frames?.length)
      throw new Error("Rollout contains no recorded frames");
    const ticket = ++generation;
    stage = { phase: "working", progress: 0 };
    workcell.updatePusher(0);
    if (current?.hash === rollout.scene) {
      current.rollout = rollout;
      lastFrame = -1;
      seek(0);
      configureLayout();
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
        const path = `${folder}/${asset.path}`;
        if (writtenAssets.has(path)) return;
        const bytes = await getBytes(asset.url);
        if (ticket !== generation || disposed) return;
        // Keep scene assets immutable in MEMFS. Rewriting identical assets on
        // every compile can exhaust MuJoCo's 2GiB WASM limit on a third load.
        mujoco.FS.writeFile(path, bytes);
        writtenAssets.add(path);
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
    let model;
    try {
      model = mujoco.MjModel.loadFromXML(`${folder}/scene.xml`);
    } catch (error) {
      const detail = typeof error?.what === "function" ? error.what() : error?.message;
      throw new Error(detail || String(error));
    }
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
      const bottleTask =
        rollout.task_id === 100 || /water bottle/i.test(rollout.task || "");
      const goalObject = bottleTask
        ? /water_bottle/i.test(rootName)
        : /alphabet_soup|tomato_sauce/i.test(rootName);
      const basketObject = /basket/i.test(rootName);
      const robotObject = /robot|gripper|mount/i.test(
        payload.body_names[body] || "",
      );
      object.visible = !basketObject;
      group.add(object);
      objects.push({
        geom,
        object,
        rootName,
        basketObject,
        robotObject,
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
      payload,
      offset: 0,
      hash: rollout.scene,
      rollout,
      group,
      objects,
      resources,
      seconds: 0,
    };
    scene.add(group);
    seek(0);
    configureLayout();
    onStatus(
      `원본 기록 준비 완료 · ${objects.length}개 시각 메시 · ${rollout.frames.length}프레임`,
    );
  }

  return {
    load,
    seek,
    resize,
    prepareDischarge() {
      if (current?.rollout.result?.success) {
        current.forceCollect = true;
        applyTransport();
      }
      return dischargeState();
    },
    getDischargeState: dischargeState,
    setStage(value) {
      stage =
        typeof value === "string"
          ? { phase: value, progress: 0 }
          : {
              phase: value?.phase || "working",
              progress: value?.progress || 0,
            };
      if (stage.phase === "idle" || stage.phase === "feeding") {
        current?.taskGroups?.forEach((g) => (g.fall = null));
        if (current) {
          current.forceCollect = false;
          current.aPlacements?.clear();
        }
        seek(0);
      }
      applyTransport();
    },
    resetView() {
      frameOriginalView();
    },
    getDebugState() {
      return {
        scene: current?.hash,
        layout: current?.layout,
        displayOffset: current?.offset,
        discharge: dischargeState(),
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
