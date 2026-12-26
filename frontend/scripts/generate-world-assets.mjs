import { chmod, mkdir, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";

import * as THREE from "three";
import { GLTFExporter } from "three/examples/jsm/exporters/GLTFExporter.js";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";

import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";

class NodeFileReader {
  result = null;
  onloadend = null;

  readAsArrayBuffer(blob) {
    blob.arrayBuffer().then((result) => {
      this.result = result;
      queueMicrotask(() => this.onloadend?.());
    });
  }

  readAsDataURL(blob) {
    blob.arrayBuffer().then((result) => {
      this.result = `data:${blob.type};base64,${Buffer.from(result).toString("base64")}`;
      queueMicrotask(() => this.onloadend?.());
    });
  }
}

globalThis.FileReader = NodeFileReader;

const PALETTE = {
  brick: 0xa45345,
  ember: 0xd86f45,
  ink: 0x172033,
  leaf: 0x78ad57,
  limewash: 0xe7e7e1,
  moss: 0x388269,
  paving: 0xb9b4aa,
  slate: 0x385975,
  stone: 0xb9b4aa,
  wallCool: 0xc8d2d0,
  windowAmber: 0xf2b45b,
  wood: 0x76513e,
};

function coloredGeometry(geometry, color, transform = {}) {
  const size = transform.scale;
  const bevel = geometry.type === "BoxGeometry" && size && Math.min(...size) >= 0.045;
  let copy = bevel
    ? new RoundedBoxGeometry(...size, 1, Math.min(0.035, Math.min(...size) * 0.32))
    : geometry.clone();
  if (copy.index) copy = copy.toNonIndexed();
  copy.deleteAttribute("uv");
  const { position = [0, 0, 0], rotation = [0, 0, 0], scale = [1, 1, 1] } = transform;
  if (!bevel) copy.scale(...scale);
  copy.rotateX(rotation[0]);
  copy.rotateY(rotation[1]);
  copy.rotateZ(rotation[2]);
  copy.translate(...position);
  const rgb = new THREE.Color(color);
  const colors = new Float32Array(copy.attributes.position.count * 3);
  for (let index = 0; index < copy.attributes.position.count; index += 1) {
    const shade = THREE.MathUtils.clamp(0.76 + copy.attributes.position.getY(index) * 0.18, 0.7, 1);
    colors[index * 3] = rgb.r * shade;
    colors[index * 3 + 1] = rgb.g * shade;
    colors[index * 3 + 2] = rgb.b * shade;
  }
  copy.setAttribute("color", new THREE.BufferAttribute(colors, 3));
  return copy;
}

function addFrontWindow(parts, glowParts, box, { x, y, z, width = 0.28, height = 0.24, frame = PALETTE.slate }) {
  for (const scale of [[0.018, height, 0.02], [width, 0.018, 0.02]]) {
    parts.push(coloredGeometry(box, 0xffe5ba, { position: [x, y, z + 0.048], scale }));
  }
  parts.push(coloredGeometry(box, frame, {
    position: [x, y, z], scale: [width + 0.08, height + 0.08, 0.045],
  }));
  glowParts.push(coloredGeometry(box, PALETTE.windowAmber, {
    position: [x, y, z + 0.026], scale: [width, height, 0.03],
  }));
  parts.push(coloredGeometry(box, PALETTE.stone, {
    position: [x, y - height / 2 - 0.055, z + 0.04], scale: [width + 0.12, 0.055, 0.1],
  }));
}

function addSideWindow(parts, glowParts, box, { x, y, z, width = 0.28, height = 0.24, frame = PALETTE.slate }) {
  parts.push(coloredGeometry(box, frame, {
    position: [x, y, z], scale: [0.045, height + 0.08, width + 0.08],
  }));
  const direction = Math.sign(x) || 1;
  glowParts.push(coloredGeometry(box, PALETTE.windowAmber, {
    position: [x + direction * 0.026, y, z], scale: [0.03, height, width],
  }));
  parts.push(coloredGeometry(box, PALETTE.stone, {
    position: [x + direction * 0.04, y - height / 2 - 0.055, z], scale: [0.1, 0.055, width + 0.12],
  }));
}

function addDoorFrame(parts, box, { x, z, width = 0.3, height = 0.82 }) {
  for (const [color, dx, y, w, h] of [
    [0xf5cb8a, 0, 0.73, 0.72, 0.32], [PALETTE.wood, 0, 0.73, 0.05, 0.32],
    [0x56352b, 0, 0.3, 0.72, 0.29], [0xffc354, 0.36, 0.48, 0.1, 0.045],
  ]) {
    parts.push(coloredGeometry(box, color, {
      position: [x + width * dx, y * height, z + (w === 0.72 ? 0.055 : 0.068)],
      scale: [width * w, height * h, 0.02],
    }));
  }
  parts.push(coloredGeometry(box, PALETTE.ink, {
    position: [x, height / 2 + 0.02, z], scale: [width + 0.09, height + 0.08, 0.045],
  }));
  parts.push(coloredGeometry(box, PALETTE.wood, {
    position: [x, height / 2 + 0.02, z + 0.027], scale: [width, height, 0.05],
  }));
}

function addEntranceCanopy(parts, box, { x, z, width = 0.62, color = PALETTE.slate }) {
  parts.push(coloredGeometry(box, color, {
    position: [x, 0.9, z], scale: [width, 0.08, 0.36],
  }));
  parts.push(coloredGeometry(box, PALETTE.stone, {
    position: [x, 0.075, z + 0.04], scale: [width + 0.12, 0.07, 0.34],
  }));
  for (const supportX of [x - width * 0.38, x + width * 0.38]) {
    parts.push(coloredGeometry(box, PALETTE.wood, {
      position: [supportX, 0.46, z + 0.12], scale: [0.055, 0.8, 0.055],
    }));
  }
}

function tiledRoof(parts, x, y, width, depth, color) {
  const tile = new THREE.BoxGeometry();
  for (let i = 0; i < 6; i++) {
    const factor = 1 - i * 0.15;
    parts.push(coloredGeometry(tile, i % 2 ? color : new THREE.Color(color).multiplyScalar(0.84), {
      position: [x, y + i * 0.048, 0], scale: [width * factor, 0.067, depth * factor],
    }));
    const count = Math.round(width * factor / 0.14);
    for (let j = 1; j < count; j++) {
      const dx = (j / count - 0.5) * width * factor;
      parts.push(coloredGeometry(tile, new THREE.Color(color).multiplyScalar(0.61), {
        position: [x + dx, y + i * 0.048 + 0.034, depth * factor / 2 - 0.061],
        scale: [0.009, 0.005, 0.093],
      }));
    }
  }
}

function windowBox(parts, x, y, z) {
  const box = new THREE.BoxGeometry();
  const bud = new THREE.IcosahedronGeometry(0.5, 1);
  parts.push(coloredGeometry(box, 0xb65839, { position: [x, y, z], scale: [0.34, 0.082, 0.12] }));
  parts.push(coloredGeometry(box, 0xe28e57, { position: [x, y + 0.034, z], scale: [0.36, 0.023, 0.14] }));
  for (let i = -2; i <= 2; i++) {
    const dx = x + i * 0.062;
    parts.push(coloredGeometry(bud, i % 2 ? PALETTE.moss : PALETTE.leaf, {
      position: [dx, y + 0.064, z], scale: [0.095, 0.085, 0.103],
    }));
    parts.push(coloredGeometry(bud, i % 2 ? 0xffab32 : 0xff6660, {
      position: [dx, y + 0.101, z + 0.022], scale: [0.049, 0.049, 0.049],
    }));
  }
}

function buildCafeCorner() {
  const root = new THREE.Group();
  root.name = "CafeCorner";
  root.userData = { assetId: "cafe.corner", forward: "+Z", unit: "meter" };
  const opaque = [];
  const windows = [];
  const box = new THREE.BoxGeometry(1, 1, 1);
  const cylinder = new THREE.CylinderGeometry(0.5, 0.5, 1, 12);
  const foliage = new THREE.IcosahedronGeometry(0.5, 1);

  opaque.push(coloredGeometry(box, PALETTE.slate, { position: [0, 0.04, 0], scale: [1.66, 0.08, 1.56] }));
  opaque.push(coloredGeometry(box, PALETTE.limewash, { position: [0, 0.63, 0], scale: [1.5, 1.1, 1.4] }));
  opaque.push(coloredGeometry(box, PALETTE.stone, { position: [0, 1.17, 0], scale: [1.62, 0.08, 1.52] }));
  addDoorFrame(opaque, box, { x: 0, z: 0.72 });
  opaque.push(coloredGeometry(box, PALETTE.paving, { position: [0, 0.07, 0.86], scale: [0.48, 0.06, 0.28] }));
  opaque.push(coloredGeometry(box, PALETTE.ink, { position: [0, 0.78, 0.765], scale: [1.34, 0.08, 0.04] }));
  opaque.push(coloredGeometry(box, PALETTE.limewash, { position: [0, 0.9, 0.86], scale: [1.3, 0.12, 0.34] }));
  for (const [index, x] of [-0.48, -0.16, 0.16, 0.48].entries()) {
    opaque.push(coloredGeometry(box, index % 2 === 0 ? PALETTE.brick : PALETTE.limewash, {
      position: [x, 0.9, 1.02], scale: [0.18, 0.12, 0.05],
    }));
  }
  opaque.push(coloredGeometry(box, PALETTE.brick, { position: [0.48, 1.42, 0.12], scale: [0.16, 0.48, 0.16] }));
  opaque.push(coloredGeometry(box, PALETTE.wood, { position: [-0.56, 0.22, 0.98], scale: [0.42, 0.1, 0.42] }));
  opaque.push(coloredGeometry(cylinder, PALETTE.wood, { position: [-0.56, 0.48, 0.98], scale: [0.07, 0.5, 0.07] }));
  opaque.push(coloredGeometry(cylinder, PALETTE.wood, { position: [-0.76, 0.17, 0.98], scale: [0.08, 0.34, 0.08] }));
  opaque.push(coloredGeometry(cylinder, PALETTE.wood, { position: [-0.36, 0.17, 0.98], scale: [0.08, 0.34, 0.08] }));
  opaque.push(coloredGeometry(box, PALETTE.wood, { position: [0.68, 0.25, 0.88], scale: [0.26, 0.2, 0.26] }));
  opaque.push(coloredGeometry(foliage, PALETTE.leaf, { position: [0.68, 0.46, 0.88], scale: [0.34, 0.28, 0.34] }));
  opaque.push(coloredGeometry(box, PALETTE.ember, { position: [0.7, 0.86, 0.765], scale: [0.26, 0.2, 0.04] }));

  for (const x of [-0.46, 0.46]) {
    addFrontWindow(opaque, windows, box, { x, y: 0.62, z: 0.735 });
  }
  addSideWindow(opaque, windows, box, { x: -0.765, y: 0.64, z: 0.1, width: 0.42, height: 0.32 });

  windowBox(opaque, 0.46, 0.36, 0.79);
  // Freestanding menu beside the entrance.
  for (const x of [0.28, 0.49]) {
    for (const side of [-1, 1]) {
      opaque.push(coloredGeometry(box, PALETTE.wood, {
        position: [x, 0.204, 1.01 + side * 0.047], rotation: [-side * 0.23, 0, 0],
        scale: [0.028, 0.42, 0.026],
      }));
    }
  }
  opaque.push(coloredGeometry(box, 0x203e3a, {
    position: [0.385, 0.25, 1.05], rotation: [-0.23, 0, 0], scale: [0.2, 0.29, 0.024],
  }));
  for (let i = 0; i < 5; i++) {
    opaque.push(coloredGeometry(box, i ? 0xffefdc : 0xffb440, {
      position: [0.385, 0.34 - i * 0.044, 1.05 + i * 0.0103], rotation: [-0.23, 0, 0],
      scale: [i % 2 ? 0.134 : 0.098, i ? 0.009 : 0.022, 0.009],
    }));
  }
  tiledRoof(opaque, 0, 1.22, 1.68, 1.56, 0xd76441);
  opaque.push(coloredGeometry(box, PALETTE.slate, { position: [0.48, 1.68, 0.12], scale: [0.22, 0.065, 0.22] }));
  // Enamel coffee cup and saucer above the awning.
  opaque.push(coloredGeometry(cylinder, 0x265955, {
    position: [0, 1.09, 0.78], rotation: [Math.PI / 2, 0, 0], scale: [0.31, 0.065, 0.31],
  }));
  opaque.push(coloredGeometry(box, 0xffdfab, { position: [0, 1.1, 0.83], scale: [0.14, 0.1, 0.045] }));
  opaque.push(coloredGeometry(box, 0xffdfab, { position: [0, 1.03, 0.83], scale: [0.19, 0.018, 0.03] }));
  opaque.push(coloredGeometry(new THREE.TorusGeometry(0.034, 0.011, 6, 12), 0xffdfab, { position: [0.075, 1.11, 0.83] }));
  const shell = new THREE.Mesh(
    mergeGeometries(opaque, false),
    new THREE.MeshStandardMaterial({
      name: "CafeVertexPalette",
      vertexColors: true,
      roughness: 0.88,
      metalness: 0,
    }),
  );
  shell.name = "CafeShell";
  shell.castShadow = true;
  shell.receiveShadow = true;
  root.add(shell);
  root.add(buildWindowGlowMesh("CafeWindowGlow", windows));
  return root;
}

function buildHomeRow() {
  const root = new THREE.Group();
  root.name = "HomeRow";
  root.userData = { assetId: "home.row", forward: "+Z", unit: "meter" };
  const opaque = [];
  const windows = [];
  const box = new THREE.BoxGeometry(1, 1, 1);
  const cylinder = new THREE.CylinderGeometry(0.5, 0.5, 1, 12);
  const roof = new THREE.ConeGeometry(0.5, 0.56, 4);
  const foliage = new THREE.IcosahedronGeometry(0.5, 1);

  opaque.push(coloredGeometry(box, PALETTE.slate, { position: [0, 0.04, 0], scale: [1.64, 0.08, 1.54] }));
  opaque.push(coloredGeometry(box, PALETTE.limewash, { position: [-0.18, 0.62, 0], scale: [1.14, 1.08, 1.38] }));
  opaque.push(coloredGeometry(box, PALETTE.moss, { position: [0.5, 0.48, 0.08], scale: [0.34, 0.8, 1.16] }));
  opaque.push(coloredGeometry(box, PALETTE.stone, { position: [-0.18, 1.17, 0], scale: [1.28, 0.08, 1.5] }));
  opaque.push(coloredGeometry(box, PALETTE.brick, { position: [0.5, 0.89, 0.08], scale: [0.46, 0.07, 1.28] }));
  opaque.push(coloredGeometry(roof, PALETTE.brick, { position: [0.5, 1.06, 0.08], rotation: [0, Math.PI / 4, 0], scale: [0.54, 0.72, 1.38] }));
  opaque.push(coloredGeometry(box, PALETTE.brick, { position: [0.14, 1.4, -0.18], scale: [0.15, 0.5, 0.15] }));
  addDoorFrame(opaque, box, { x: 0.34, z: 0.7, width: 0.28 });
  opaque.push(coloredGeometry(box, PALETTE.paving, { position: [0.34, 0.07, 0.84], scale: [0.46, 0.06, 0.28] }));
  addFrontWindow(opaque, windows, box, { x: -0.42, y: 0.64, z: 0.705 });
  addFrontWindow(opaque, windows, box, { x: -0.05, y: 0.64, z: 0.705 });
  opaque.push(coloredGeometry(box, PALETTE.moss, { position: [-0.42, 0.64, 0.745], scale: [0.38, 0.04, 0.04] }));
  opaque.push(coloredGeometry(box, PALETTE.wood, { position: [-0.43, 0.2, 0.87], scale: [0.5, 0.1, 0.18] }));
  opaque.push(coloredGeometry(box, PALETTE.wood, { position: [-0.62, 0.13, 0.87], scale: [0.08, 0.26, 0.08] }));
  opaque.push(coloredGeometry(box, PALETTE.wood, { position: [-0.24, 0.13, 0.87], scale: [0.08, 0.26, 0.08] }));
  opaque.push(coloredGeometry(cylinder, PALETTE.wood, { position: [0.7, 0.26, 0.62], scale: [0.22, 0.22, 0.22] }));
  opaque.push(coloredGeometry(foliage, PALETTE.leaf, { position: [0.7, 0.43, 0.62], scale: [0.34, 0.28, 0.34] }));

  for (const x of [-0.42, -0.05]) windowBox(opaque, x, 0.38, 0.78);
  tiledRoof(opaque, -0.18, 1.22, 1.34, 1.55, 0x437884);
  opaque.push(coloredGeometry(box, PALETTE.stone, { position: [0.14, 1.65, -0.18], scale: [0.22, 0.065, 0.22] }));
  root.add(buildVertexColorMesh("HomeShell", opaque));
  root.add(buildWindowGlowMesh("HomeWindowGlow", windows));
  return root;
}

function buildHarbor(assetId) {
  const root = new THREE.Group();
  root.name = assetId.replace(".", "_");
  root.userData = { assetId, forward: "+Z", unit: "meter" };
  const parts = [], glass = [];
  const box = new THREE.BoxGeometry();
  const drum = new THREE.CylinderGeometry(0.5, 0.5, 1, 32);
  const { brick, wood, ink, leaf, slate, paving } = PALETTE;
  const cream = 0xffe6b9, marine = 0x226164, brass = 0xeab24f;
  const block = (color, position, scale, rotation, geometry = box) =>
    parts.push(coloredGeometry(geometry, color, { position, scale, rotation }));
  const disc = (color, y, diameter, z) =>
    block(color, [0, y, z], [diameter, 0.04, diameter], [Math.PI / 2, 0, 0], drum);
  if (assetId === "civic.clock") {
    for (const [y, width, color] of [[0.05, 1.78, paving], [0.13, 1.36, cream], [0.21, 0.88, marine]]) {
      block(color, [0, y, 0], [width, 0.1, width], undefined, drum);
    }
    block(brick, [0, 0.93, 0], [0.54, 1.4, 0.54]);
    for (const x of [-0.26, 0.26]) for (const z of [-0.26, 0.26]) {
      block(cream, [x, 0.92, z], [0.065, 1.4, 0.065]);
    }
    for (const y of [0.34, 1.03, 1.61]) block(cream, [0, y, 0], [0.66, 0.08, 0.66]);
    block(marine, [0, 1.83, 0], [0.96, 0.49, 0.96], [0, Math.PI / 4, 0], new THREE.ConeGeometry(0.5, 1, 4));
    block(brass, [0, 2.08, 0], [0.08, 0.17, 0.08], undefined, drum);
    for (const x of [-0.21, 0, 0.21]) block(marine, [x, 0.72, 0.28], [0.08, 0.36, 0.04]);
    for (const y of [0.45, 0.95, 1.69]) block(brass, [0, y, 0], [0.59, 0.035, 0.59]);
    disc(brass, 1.32, 0.5, 0.302);
    disc(cream, 1.32, 0.43, 0.326);
    for (let i = 0; i < 12; i++) {
      const a = i * Math.PI / 6;
      block(ink, [0.18 * Math.sin(a), 1.32 + 0.18 * Math.cos(a), 0.35], [0.014, 0.04, 0.012], [0, 0, -a]);
    }
    for (const a of [-1, 1]) block(ink, [0.06 * Math.sin(a), 1.355, 0.363], [0.022, 0.15, 0.02], [0, 0, -a]);
    for (const x of [-0.65, 0.65]) {
      block(wood, [x, 0.23, 0], [0.2, 0.13, 0.62]);
      block(wood, [x * 1.14, 0.36, 0], [0.05, 0.18, 0.62]);
    }
  } else {
    const shop = assetId === "mall.harbor";
    const width = shop ? 2.34 : 1.5;
    const top = shop ? 1.36 : 2.24;
    if (!shop) tiledRoof(parts, 0, top + 0.06, 1.64, 1.44, 0x356671);
    for (const x of [-1, 1]) {
      block(cream, [x * (width / 2 - 0.055), top / 2, 0.636], [0.09, top, 0.07]);
    }
    if (shop) {
      for (let i = -6; i <= 6; i++) {
        block(i % 2 ? cream : 0xd76a42, [i * 0.18, 0.78, 1], [0.18, 0.12, 0.055]);
      }
    }
    block(shop ? marine : brick, [0, top / 2, 0], [width, top, 1.26]);
    for (const y of [0.05, 0.94, top]) block(cream, [0, y, 0], [width + 0.09, 0.08, 1.36]);
    addDoorFrame(parts, box, { x: 0, z: 0.65, width: shop ? 0.42 : 0.26 });
    for (const sign of [-1, 1]) {
      const x = sign * (shop ? 0.74 : 0.48);
      addFrontWindow(parts, glass, box, { x, y: 0.51, z: 0.65, width: shop ? 0.68 : 0.33, height: 0.58 });
      block(wood, [x, 0.15, 0.74], [0.38, 0.16, 0.18]);
      for (const dx of [-0.1, 0, 0.1]) block(leaf, [x + dx, 0.26, 0.74], [0.19, 0.2, 0.17], undefined, new THREE.IcosahedronGeometry(0.5, 1));
    }
    if (shop) {
      for (let i = -6; i <= 6; i++) block(i % 2 ? cream : 0xd76a42, [i * 0.18, 0.88, 0.81], [0.18, 0.06, 0.41], [0.28, 0, 0]);
      for (const x of [-0.9, -0.54, 0.54, 0.9]) addFrontWindow(parts, glass, box, { x, y: 1.16, z: 0.65, height: 0.19 });
      disc(brass, 1.25, 0.57, 0.71);
      disc(marine, 1.25, 0.48, 0.74);
      block(cream, [0, 1.31, 0.78], [0.22, 0.24, 0.04], [0, 0.78, 0], new THREE.ConeGeometry(0.5, 1, 4));
      block(cream, [0, 1.15, 0.78], [0.29, 0.05, 0.04]);
      block(slate, [0, 1.44, -0.1], [1.48, 0.15, 0.72]);
    } else {
      addEntranceCanopy(parts, box, { x: 0, z: 0.77 });
      for (const y of [1.26, 1.88]) {
        for (const x of [-0.48, 0, 0.48]) addFrontWindow(parts, glass, box, { x, y, z: 0.65, height: 0.35 });
        block(slate, [0, y - 0.2, 0.74], [1.42, 0.045, 0.28]);
        block(ink, [0, y - 0.015, 0.86], [1.42, 0.025, 0.025]);
        for (let i = -7; i <= 7; i++) block(ink, [i / 10, y - 0.1, 0.86], [0.016, 0.18, 0.016]);
      }
      block(slate, [0.25, 2.37, -0.2], [0.72, 0.22, 0.64]);
    }
    for (const z of [-0.36, 0, 0.36]) addSideWindow(parts, glass, box, { x: width / 2 + 0.012, y: 0.53, z });
  }
  root.add(buildVertexColorMesh(root.name + "Shell", parts));
  if (glass.length) root.add(buildWindowGlowMesh(root.name + "Glass", glass));
  return root;
}

function buildOfficeMidrise() {
  const root = new THREE.Group();
  root.name = "OfficeMidrise";
  root.userData = { assetId: "office.midrise", forward: "+Z", unit: "display-unit" };
  const opaque = [];
  const windows = [];
  const box = new THREE.BoxGeometry(1, 1, 1);
  const foliage = new THREE.IcosahedronGeometry(0.5, 1);

  opaque.push(coloredGeometry(box, PALETTE.slate, {
    position: [0, 0.04, 0], scale: [1.42, 0.08, 1.42],
  }));
  opaque.push(coloredGeometry(box, PALETTE.wallCool, {
    position: [0, 0.9, 0], scale: [1.28, 1.72, 1.28],
  }));
  opaque.push(coloredGeometry(box, PALETTE.moss, {
    position: [-0.52, 0.9, 0.655], scale: [0.14, 1.58, 0.08],
  }));
  opaque.push(coloredGeometry(box, PALETTE.slate, {
    position: [0, 1.78, 0], scale: [1.4, 0.16, 1.4],
  }));
  opaque.push(coloredGeometry(box, PALETTE.ink, {
    position: [0, 1.94, 0], scale: [0.76, 0.18, 0.76],
  }));
  opaque.push(coloredGeometry(box, PALETTE.slate, {
    position: [0, 2.06, 0], scale: [0.88, 0.08, 0.88],
  }));

  addDoorFrame(opaque, box, { x: 0.08, z: 0.655, width: 0.34, height: 0.84 });
  addEntranceCanopy(opaque, box, { x: 0.08, z: 0.82, width: 0.66 });
  for (const y of [0.76, 1.13, 1.5]) {
    for (const x of [-0.32, 0.38]) {
      addFrontWindow(opaque, windows, box, { x, y, z: 0.655, width: 0.24, height: 0.19 });
    }
    for (const z of [-0.31, 0.31]) {
      addSideWindow(opaque, windows, box, { x: 0.655, y, z, width: 0.24, height: 0.19 });
    }
  }

  opaque.push(coloredGeometry(box, PALETTE.wood, {
    position: [-0.46, 0.18, 0.82], scale: [0.34, 0.18, 0.24],
  }));
  opaque.push(coloredGeometry(foliage, PALETTE.leaf, {
    position: [-0.46, 0.34, 0.82], scale: [0.4, 0.24, 0.3],
  }));

  for (const y of [0.94, 1.31, 1.68]) {
    opaque.push(coloredGeometry(box, 0x387779, { position: [0, y, 0], scale: [1.35, 0.047, 1.35] }));
  }
  for (const x of [-0.55, 0.55]) {
    opaque.push(coloredGeometry(box, 0x77a654, { position: [x, 1.9, 0], scale: [0.16, 0.13, 1.16] }));
  }
  root.add(buildVertexColorMesh("OfficeShell", opaque));
  root.add(buildWindowGlowMesh("OfficeWindowGlow", windows));
  return root;
}

function buildClinicCorner() {
  const root = new THREE.Group();
  root.name = "ClinicCorner";
  root.userData = { assetId: "clinic.corner", forward: "+Z", unit: "display-unit" };
  const opaque = [];
  const windows = [];
  const box = new THREE.BoxGeometry(1, 1, 1);
  const cylinder = new THREE.CylinderGeometry(0.5, 0.5, 1, 12);
  const foliage = new THREE.IcosahedronGeometry(0.5, 1);

  opaque.push(coloredGeometry(box, PALETTE.slate, {
    position: [0, 0.04, 0], scale: [1.47, 0.08, 1.47],
  }));
  opaque.push(coloredGeometry(box, PALETTE.limewash, {
    position: [0, 0.7, 0], scale: [1.35, 1.32, 1.35],
  }));
  opaque.push(coloredGeometry(box, PALETTE.wallCool, {
    position: [-0.48, 0.56, 0.04], scale: [0.34, 1.02, 1.22],
  }));
  opaque.push(coloredGeometry(box, PALETTE.stone, {
    position: [0, 1.38, 0], scale: [1.47, 0.14, 1.47],
  }));
  opaque.push(coloredGeometry(box, PALETTE.slate, {
    position: [-0.3, 1.53, -0.18], scale: [0.5, 0.16, 0.54],
  }));
  opaque.push(coloredGeometry(cylinder, PALETTE.ink, {
    position: [0.42, 1.52, -0.24], scale: [0.16, 0.2, 0.16],
  }));

  addDoorFrame(opaque, box, { x: 0.28, z: 0.69, width: 0.34, height: 0.84 });
  addEntranceCanopy(opaque, box, { x: 0.28, z: 0.84, width: 0.62, color: PALETTE.brick });
  addFrontWindow(opaque, windows, box, {
    x: -0.35, y: 0.58, z: 0.69, width: 0.3, height: 0.24, frame: PALETTE.moss,
  });
  for (const z of [-0.34, 0.28]) {
    addSideWindow(opaque, windows, box, {
      x: 0.69, y: 0.7, z, width: 0.3, height: 0.24, frame: PALETTE.moss,
    });
  }

  opaque.push(coloredGeometry(box, PALETTE.brick, {
    position: [-0.35, 1.08, 0.704], scale: [0.42, 0.11, 0.055],
  }));
  opaque.push(coloredGeometry(box, PALETTE.brick, {
    position: [-0.35, 1.08, 0.704], scale: [0.11, 0.42, 0.055],
  }));
  opaque.push(coloredGeometry(box, PALETTE.wood, {
    position: [-0.58, 0.17, 0.82], scale: [0.28, 0.16, 0.22],
  }));
  opaque.push(coloredGeometry(foliage, PALETTE.leaf, {
    position: [-0.58, 0.31, 0.82], scale: [0.34, 0.22, 0.28],
  }));

  for (const y of [0.16, 1.27]) {
    opaque.push(coloredGeometry(box, 0x53a094, { position: [0, y, 0], scale: [1.42, 0.075, 1.4] }));
  }
  for (const scale of [[0.43, 0.04, 0.13], [0.13, 0.04, 0.43]]) {
    opaque.push(coloredGeometry(box, 0xd54937, { position: [0.3, 1.46, 0.31], scale }));
  }
  root.add(buildVertexColorMesh("ClinicShell", opaque));
  root.add(buildWindowGlowMesh("ClinicWindowGlow", windows));
  return root;
}

function buildGarden() {
  const root = new THREE.Group();
  root.name = "LanternGarden";
  root.userData = { assetId: "garden.lantern", forward: "+Z", unit: "meter" };
  const parts = [];
  const ball = new THREE.IcosahedronGeometry(0.5, 1);
  const post = new THREE.CylinderGeometry(0.45, 0.5, 1, 12);
  const add = (shape, color, position, scale) =>
    parts.push(coloredGeometry(shape, color, { position, scale }));
  add(post, 0xedd3a3, [0, 0.055, 0], [2.52, 0.11, 1.62]);
  add(post, 0x508951, [0, 0.13, 0], [2.38, 0.08, 1.5]);
  for (let i = 0; i < 11; i++) {
    const a = i * 2 * Math.PI / 11;
    const h = 0.47 + 0.12 * Math.sin(i * 4);
    add(ball, [0x397555, 0x86ae46, 0x55a66a][i % 3],
      [0.78 * Math.cos(a), 0.28, 0.38 * Math.sin(a)], [0.61, h, 0.6]);
    for (let j = -1; j <= 1; j++) {
      add(ball, [0xffbf39, 0xff7458, 0xfff0bf][i % 3],
        [0.81 * Math.cos(a) + j * 0.11, 0.29 + h / 2, 0.42 * Math.sin(a) + j * j * 0.08],
        [0.12, 0.12, 0.12]);
    }
  }
  for (const [y, w, h, color] of [
    [1.02, 0.085, 1.8, 0x234652], [0.42, 0.2, 0.52, 0x234652],
    [1.84, 0.37, 0.1, 0x234652], [2.04, 0.3, 0.34, 0xffda78],
    [2.23, 0.46, 0.08, 0x234652], [2.32, 0.22, 0.12, 0xbe7937],
  ]) add(post, color, [0, y, 0], [w, h, w]);
  root.add(buildVertexColorMesh("LanternBed", parts));
  return root;
}

function buildParkOldOak() {
  const root = new THREE.Group();
  root.name = "ParkOldOak";
  root.userData = { assetId: "park.old-oak", forward: "+Z", unit: "meter" };
  const opaque = [];
  const box = new THREE.BoxGeometry(1, 1, 1);
  const cylinder = new THREE.CylinderGeometry(0.5, 0.5, 1, 12);
  const foliage = new THREE.IcosahedronGeometry(0.5, 1);

  opaque.push(coloredGeometry(cylinder, PALETTE.leaf, { position: [0, 0.025, 0], scale: [1.72, 0.05, 1.72] }));
  opaque.push(coloredGeometry(box, PALETTE.paving, { position: [0.22, 0.12, 0.1], rotation: [0, -0.38, 0], scale: [1.6, 0.05, 0.3] }));
  opaque.push(coloredGeometry(cylinder, PALETTE.wood, { position: [-0.34, 0.58, -0.18], scale: [0.3, 1.16, 0.3] }));
  opaque.push(coloredGeometry(cylinder, PALETTE.wood, { position: [-0.5, 1.02, -0.16], rotation: [0, 0, 0.62], scale: [0.16, 0.78, 0.16] }));
  opaque.push(coloredGeometry(cylinder, PALETTE.wood, { position: [-0.12, 1.08, -0.18], rotation: [0, 0, -0.58], scale: [0.15, 0.7, 0.15] }));
  opaque.push(coloredGeometry(foliage, PALETTE.moss, { position: [-0.42, 1.42, -0.18], scale: [1.04, 0.82, 1.04] }));
  opaque.push(coloredGeometry(foliage, PALETTE.leaf, { position: [-0.76, 1.34, -0.12], scale: [0.72, 0.64, 0.72] }));
  opaque.push(coloredGeometry(foliage, PALETTE.leaf, { position: [-0.06, 1.36, -0.26], scale: [0.78, 0.68, 0.78] }));
  opaque.push(coloredGeometry(box, PALETTE.wood, { position: [0.48, 0.3, 0.42], rotation: [0, -0.38, 0], scale: [0.68, 0.12, 0.18] }));
  opaque.push(coloredGeometry(box, PALETTE.wood, { position: [0.28, 0.17, 0.5], scale: [0.1, 0.34, 0.1] }));
  opaque.push(coloredGeometry(box, PALETTE.wood, { position: [0.7, 0.17, 0.34], scale: [0.1, 0.34, 0.1] }));
  for (const [x, z, color] of [
    [0.62, -0.58, PALETTE.ember],
    [0.78, -0.42, PALETTE.windowAmber],
    [0.48, -0.4, PALETTE.limewash],
  ]) {
    opaque.push(coloredGeometry(foliage, color, { position: [x, 0.18, z], scale: [0.18, 0.18, 0.18] }));
  }

  for (let i = 0; i < 7; i++) {
    const a = i * Math.PI * 2 / 7;
    opaque.push(coloredGeometry(foliage, [0x639c51, 0x9bbc52, 0x48855a][i % 3], {
      position: [-0.4 + 0.37 * Math.cos(a), 1.59 + 0.1 * Math.sin(a * 2), -0.18 + 0.32 * Math.sin(a)],
      scale: [0.54, 0.56, 0.54],
    }));
  }
  opaque.push(coloredGeometry(foliage, 0x8aba55, { position: [-0.42, 1.78, -0.18], scale: [0.75, 0.6, 0.68] }));
  root.add(buildVertexColorMesh("ParkShell", opaque));
  return root;
}

function buildVertexColorMesh(name, geometries) {
  const mesh = new THREE.Mesh(
    mergeGeometries(geometries, false),
    new THREE.MeshStandardMaterial({
      name: `${name}Palette`,
      vertexColors: true,
      roughness: 0.9,
      metalness: 0,
    }),
  );
  mesh.name = name;
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  return mesh;
}

function buildWindowGlowMesh(name, geometries) {
  const mesh = new THREE.Mesh(
    mergeGeometries(geometries, false),
    new THREE.MeshStandardMaterial({
      name: `${name}Palette`,
      color: 0xffffff,
      vertexColors: true,
      roughness: 0.34,
      metalness: 0.02,
      emissive: PALETTE.windowAmber,
      emissiveIntensity: 0.2,
    }),
  );
  mesh.name = name;
  mesh.castShadow = false;
  mesh.receiveShadow = false;
  return mesh;
}

async function exportGlb(object, relativePath) {
  const outputUrl = new URL(`../public/${relativePath}`, import.meta.url);
  await mkdir(new URL(".", outputUrl), { recursive: true });
  const result = await new GLTFExporter().parseAsync(object, {
    binary: true,
    onlyVisible: true,
  });
  const outputPath = fileURLToPath(outputUrl);
  await writeFile(outputPath, Buffer.from(result));
  await chmod(outputPath, 0o644);
  return { path: outputPath, bytes: result.byteLength };
}

const assets = [
  [buildGarden(), "world/vegetation/lantern-garden.glb"],
  [buildHarbor("mall.harbor"), "world/buildings/mall-harbor.glb"],
  [buildHarbor("home.central"), "world/buildings/home-central.glb"],
  [buildHarbor("civic.clock"), "world/landmarks/civic-clock.glb"],
  [buildCafeCorner(), "world/buildings/cafe-corner.glb"],
  [buildHomeRow(), "world/buildings/home-row.glb"],
  [buildOfficeMidrise(), "world/buildings/office-midrise.glb"],
  [buildClinicCorner(), "world/buildings/clinic-corner.glb"],
  [buildParkOldOak(), "world/vegetation/old-oak.glb"],
];
for (const [asset, relativePath] of assets) {
  const output = await exportGlb(asset, relativePath);
  console.log(`Generated ${output.path} (${output.bytes} bytes)`);
}
