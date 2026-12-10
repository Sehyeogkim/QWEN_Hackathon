import * as THREE from "three";

/** New display geometry authored from the supplied workcell dimensions (world Z up). */
export function createWorkcell(scene) {
  const group = new THREE.Group();
  group.name = "display-workcell";
  const floor = new THREE.Mesh(
    new THREE.PlaneGeometry(12, 12),
    new THREE.MeshStandardMaterial({ color: "#727a7d", roughness: 0.96 }),
  );
  floor.name = "fallback-factory-floor";
  floor.position.z = -0.002;
  floor.receiveShadow = true;
  scene.add(group, floor);

  let pusher = null;
  let settings = null;
  let disposed = false;

  function disposeObjects(root) {
    const geometries = new Set();
    const materials = new Set();
    const textures = new Set();
    root.traverse((object) => {
      if (object.geometry) geometries.add(object.geometry);
      for (const material of Array.isArray(object.material)
        ? object.material
        : [object.material]) {
        if (!material) continue;
        materials.add(material);
        for (const value of Object.values(material)) {
          if (value?.isTexture) textures.add(value);
        }
      }
    });
    textures.forEach((texture) => texture.dispose());
    materials.forEach((material) => material.dispose());
    geometries.forEach((geometry) => geometry.dispose());
  }

  function material(color, roughness = 0.58, metalness = 0.06) {
    return new THREE.MeshStandardMaterial({ color, roughness, metalness });
  }

  function box(parent, name, center, size, finish) {
    const object = new THREE.Mesh(new THREE.BoxGeometry(...size), finish);
    object.name = name;
    object.position.set(...center);
    object.castShadow = true;
    object.receiveShadow = true;
    parent.add(object);
    return object;
  }

  function beam(parent, name, from, to, width, depth, finish) {
    const a = new THREE.Vector3(...from);
    const b = new THREE.Vector3(...to);
    const delta = b.clone().sub(a);
    const object = box(
      parent,
      name,
      a.clone().add(b).multiplyScalar(0.5).toArray(),
      [width, depth, delta.length()],
      finish,
    );
    object.quaternion.setFromUnitVectors(
      new THREE.Vector3(0, 0, 1),
      delta.normalize(),
    );
    return object;
  }

  function shellGeometry(width, depth, height, inset, wall) {
    // Four closed wall prisms; the top remains open, and the bottom narrows by inset.
    const vertices = [];
    const addQuad = (a, b, c, d) =>
      vertices.push(...a, ...b, ...c, ...a, ...c, ...d);
    const w = width / 2;
    const d = depth / 2;
    const outerBottom = [
      [-w + inset, -d + inset, 0],
      [w - inset, -d + inset, 0],
      [w - inset, d - inset, 0],
      [-w + inset, d - inset, 0],
    ];
    const outerTop = [
      [-w, -d, height],
      [w, -d, height],
      [w, d, height],
      [-w, d, height],
    ];
    const innerBottom = [
      [-w + inset + wall, -d + inset + wall, 0.008],
      [w - inset - wall, -d + inset + wall, 0.008],
      [w - inset - wall, d - inset - wall, 0.008],
      [-w + inset + wall, d - inset - wall, 0.008],
    ];
    const innerTop = [
      [-w + wall, -d + wall, height],
      [w - wall, -d + wall, height],
      [w - wall, d - wall, height],
      [-w + wall, d - wall, height],
    ];
    for (let i = 0; i < 4; i++) {
      const j = (i + 1) % 4;
      addQuad(outerBottom[i], outerBottom[j], outerTop[j], outerTop[i]);
      addQuad(innerBottom[j], innerBottom[i], innerTop[i], innerTop[j]);
      addQuad(outerTop[i], outerTop[j], innerTop[j], innerTop[i]);
      addQuad(outerBottom[j], outerBottom[i], innerBottom[i], innerBottom[j]);
      addQuad(outerBottom[i], outerTop[i], innerTop[i], innerBottom[i]);
      addQuad(outerBottom[j], innerBottom[j], innerTop[j], outerTop[j]);
    }
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute(
      "position",
      new THREE.Float32BufferAttribute(vertices, 3),
    );
    geometry.computeVertexNormals();
    return geometry;
  }

  function label(parent, letter, width, depth, height) {
    const canvas = document.createElement("canvas");
    canvas.width = 384;
    canvas.height = 240;
    const context = canvas.getContext("2d");
    context.clearRect(0, 0, canvas.width, canvas.height);
    context.fillStyle = "#ffffff";
    context.textAlign = "center";
    context.textBaseline = "middle";
    context.font = "bold 176px Arial, sans-serif";
    context.fillText(letter, canvas.width / 2, canvas.height / 2 + 4);
    const texture = new THREE.CanvasTexture(canvas);
    texture.colorSpace = THREE.SRGBColorSpace;
    const plate = new THREE.Mesh(
      new THREE.PlaneGeometry(0.12, 0.075),
      new THREE.MeshBasicMaterial({
        map: texture,
        transparent: true,
        depthWrite: false,
        side: THREE.DoubleSide,
      }),
    );
    plate.name = `${letter}-side-label`;
    // Plane's right direction is +Y, up is +Z, and its outward normal is +X.
    plate.quaternion.setFromRotationMatrix(
      new THREE.Matrix4().makeBasis(
        new THREE.Vector3(0, 1, 0),
        new THREE.Vector3(0, 0, 1),
        new THREE.Vector3(1, 0, 0),
      ),
    );
    const z = height * 0.58;
    const outsideX = width / 2 - 0.018 * (1 - z / height);
    plate.position.set(width / 2 + 0.014, 0, z);
    parent.add(plate);
  }

  function tote(name, input, color, rimColor) {
    const spec = {
      x: input.x,
      y: input.y,
      width: input.width ?? 0.46,
      depth: input.depth ?? 0.36,
      height: input.height ?? 0.32,
      base: input.base ?? (name === "A" ? 0.55 : 0.44),
    };
    const toteGroup = new THREE.Group();
    toteGroup.name = `industrial-tote-${name}`;
    toteGroup.position.set(spec.x, spec.y, spec.base);
    group.add(toteGroup);
    const plastic = material(color, 0.72, 0.02);
    const rim = material(rimColor, 0.62, 0.025);
    const { width, depth, height } = spec;
    const shell = new THREE.Mesh(
      shellGeometry(width, depth, height, 0.018, 0.007),
      plastic,
    );
    shell.name = `${name}-tapered-open-walls`;
    shell.castShadow = true;
    shell.receiveShadow = true;
    toteGroup.add(shell);
    box(
      toteGroup,
      `${name}-floor`,
      [0, 0, 0.004],
      [width - 0.036, depth - 0.036, 0.008],
      plastic,
    );

    // Rolled edge: four round rails with spherical corner joins.
    const lipRadius = 0.008;
    for (const side of [-1, 1]) {
      const alongX = new THREE.Mesh(
        new THREE.CylinderGeometry(lipRadius, lipRadius, width, 10),
        rim,
      );
      alongX.name = `${name}-rolled-lip-x-${side}`;
      alongX.rotation.z = Math.PI / 2;
      alongX.position.set(0, (side * depth) / 2, height - 0.003);
      alongX.castShadow = true;
      toteGroup.add(alongX);
      const alongY = new THREE.Mesh(
        new THREE.CylinderGeometry(lipRadius, lipRadius, depth, 10),
        rim,
      );
      alongY.name = `${name}-rolled-lip-y-${side}`;
      alongY.position.set((side * width) / 2, 0, height - 0.003);
      alongY.castShadow = true;
      toteGroup.add(alongY);
      for (const other of [-1, 1]) {
        const corner = new THREE.Mesh(
          new THREE.SphereGeometry(lipRadius, 10, 8),
          rim,
        );
        corner.position.set(
          (side * width) / 2,
          (other * depth) / 2,
          height - 0.003,
        );
        toteGroup.add(corner);
      }
    }
    for (const side of [-1, 1]) {
      // Reinforced vertical ribs follow the taper on all four walls.
      for (const t of [-0.32, 0, 0.32]) {
        beam(
          toteGroup,
          `${name}-x-wall-rib`,
          [side * (width / 2 - 0.017), t * (depth - 0.036), 0.024],
          [side * (width / 2 + 0.002), t * depth, height - 0.022],
          0.008,
          0.015,
          plastic,
        );
        beam(
          toteGroup,
          `${name}-y-wall-rib`,
          [t * (width - 0.036), side * (depth / 2 - 0.017), 0.024],
          [t * width, side * (depth / 2 + 0.002), height - 0.022],
          0.015,
          0.008,
          plastic,
        );
      }
      // Two stacking feet per side, outside the 8 mm container floor.
      for (const other of [-1, 1]) {
        box(
          toteGroup,
          `${name}-stack-foot`,
          [side * (width / 2 - 0.048), other * (depth / 2 - 0.048), -0.009],
          [0.052, 0.052, 0.018],
          rim,
        );
      }
    }
    label(toteGroup, name, width, depth, height);
    return toteGroup;
  }

  function configure(layout) {
    if (disposed) throw new Error("이미 정리된 작업대입니다.");
    const { x0, x1, y0, y1 } = layout;
    if (![x0, x1, y0, y1].every(Number.isFinite) || x1 <= x0 || y1 <= y0) {
      throw new Error("작업대의 x/y 경계가 올바르지 않습니다.");
    }
    disposeObjects(group);
    group.clear();
    const top = layout.top ?? 0.87;
    settings = {
      ...layout,
      top,
      parkX: layout.parkX ?? x0 - 0.04,
      endX: layout.endX ?? x1 + 0.12,
    };
    const width = x1 - x0;
    const backY = y0 - 1.5;
    const length = y1 - backY;
    const centerX = (x0 + x1) / 2;
    const centerY = (backY + y1) / 2;
    const steel = material("#aab4b9", 0.36, 0.76);
    const darkSteel = material("#37434a", 0.6, 0.62);
    const belt = material("#22282a", 0.94, 0.02);
    const tread = material("#30383a", 0.92, 0.015);
    const rubber = material("#242b2e", 0.92, 0);
    const pusherMaterial = material("#aab5bb", 0.42, 0.72);

    box(
      group,
      "single-stationary-conveyor",
      [centerX, centerY, top - 0.012],
      [width, length, 0.024],
      belt,
    );
    box(
      group,
      "conveyor-chassis",
      [centerX, centerY, top - 0.075],
      [width + 0.07, length + 0.025, 0.095],
      darkSteel,
    );
    for (const side of [-1, 1]) {
      box(
        group,
        "longitudinal-frame",
        [centerX + side * (width / 2 + 0.023), centerY, top - 0.04],
        [0.035, length + 0.05, 0.07],
        steel,
      );
    }
    for (const y of [backY + 0.16, y0 - 0.2, y1 - 0.12]) {
      box(
        group,
        "underbelt-crossmember",
        [centerX, y, top - 0.13],
        [width + 0.09, 0.045, 0.045],
        steel,
      );
      for (const side of [-1, 1]) {
        const x = centerX + side * (width / 2 - 0.065);
        box(
          group,
          "steel-conveyor-leg",
          [x, y, (top - 0.13) / 2],
          [0.055, 0.055, top - 0.13],
          steel,
        );
        box(
          group,
          "adjustable-rubber-foot",
          [x, y, 0.015],
          [0.095, 0.095, 0.03],
          rubber,
        );
      }
    }
    const treadCount = Math.max(12, Math.round(length / 0.075));
    for (let i = 1; i < treadCount; i++) {
      box(
        group,
        "belt-seam",
        [centerX, backY + (i * length) / treadCount, top + 0.0004],
        [width - 0.008, 0.003, 0.0008],
        tread,
      );
    }
    // Steel robot support stays on the working side of the single belt.
    const supportX = layout.robotBase?.x ?? x0 - 0.15;
    const supportY = layout.robotBase?.y ?? 0;
    const supportTop = layout.robotBase?.z ?? 0.84;
    box(
      group,
      "robot-support-column",
      [supportX, supportY, (supportTop - 0.025) / 2],
      [0.24, 0.29, supportTop - 0.025],
      darkSteel,
    );
    box(
      group,
      "robot-support-topplate",
      [supportX, supportY, supportTop - 0.0125],
      [0.37, 0.39, 0.025],
      steel,
    );
    box(
      group,
      "robot-support-floorplate",
      [supportX, supportY, 0.025],
      [0.4, 0.43, 0.05],
      steel,
    );

    if (layout.a) tote("A", layout.a, "#b23b35", "#76302e");
    if (layout.b) tote("B", layout.b, "#52645c", "#404d47");

    pusher = new THREE.Group();
    pusher.name = "separate-side-discharge-pusher";
    pusher.position.x = settings.parkX;
    group.add(pusher);
    const sweepY = (y0 + y1) / 2;
    const pusherDepth = y1 - y0 + 0.02;
    box(
      pusher,
      "pusher-plate",
      [0, sweepY, top + 0.0005 + 0.085 / 2],
      [0.025, pusherDepth, 0.085],
      pusherMaterial,
    );
    const guideY = y0 - 0.01 - 0.055;
    const guideZ = layout.guideZ ?? 1.21;
    const railStart = settings.parkX - 0.06;
    const railEnd = settings.endX + 0.06;
    for (const side of [-1, 1]) {
      box(
        group,
        "fixed-twin-linear-rail",
        [(railStart + railEnd) / 2, guideY + side * 0.018, guideZ],
        [railEnd - railStart, 0.012, 0.016],
        steel,
      );
    }
    box(
      pusher,
      "pusher-guide-carriage",
      [0, guideY, guideZ + 0.012],
      [0.085, 0.083, 0.032],
      darkSteel,
    );
    beam(
      pusher,
      "pusher-upright-bracket",
      [0, guideY, guideZ],
      [0, guideY, top + 0.065],
      0.024,
      0.027,
      steel,
    );
    beam(
      pusher,
      "pusher-short-bracket",
      [0, guideY, top + 0.065],
      [0, y0 + 0.025, top + 0.065],
      0.024,
      0.024,
      steel,
    );
    for (const x of [railStart, railEnd]) {
      box(
        group,
        "rail-support-post",
        [x, guideY, (guideZ + top - 0.06) / 2],
        [0.032, 0.042, guideZ - top + 0.06],
        darkSteel,
      );
    }
    updatePusher(0);
  }

  function updatePusher(progress) {
    if (!pusher || !settings) return;
    const t = Math.max(0, Math.min(1, Number(progress) || 0));
    const fraction = t <= 0.72 ? t / 0.72 : (1 - t) / 0.28;
    pusher.position.x = THREE.MathUtils.lerp(
      settings.parkX,
      settings.endX,
      fraction,
    );
  }

  function dispose() {
    if (disposed) return;
    disposed = true;
    disposeObjects(group);
    disposeObjects(floor);
    group.removeFromParent();
    floor.removeFromParent();
    group.clear();
    pusher = null;
    settings = null;
  }

  return {
    group,
    floor,
    get pusher() {
      return pusher;
    },
    configure,
    updatePusher,
    dispose,
  };
}
