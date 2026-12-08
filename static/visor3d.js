// Visor 3D de skins: el arma con su skin, el float y el patrón, pintada con el shader de CS2.
// El servidor (cs2stats/visor3d.py) saca de tu instalación de CS2 el modelo, las texturas y el shader
// «csgo_customweapon» descompilado y traducido a WebGL. Aquí:
//  1) se reparte el patrón con el seed como CS2 (generador de números aleatorios de Source, ran1),
//  2) se evalúan las expresiones del propio shader (colocación del patrón, colores…),
//  3) se pinta la textura de la skin con ese shader (color y rugosidad/metal) y se pone en el modelo.
import * as THREE from "three";
import { GLTFLoader } from "three/addons/GLTFLoader.js";
import { OrbitControls } from "three/addons/OrbitControls.js";
import { RoomEnvironment } from "three/addons/RoomEnvironment.js";
import { EXRLoader } from "three/addons/EXRLoader.js";

const EN = window.I18N && I18N.lang === "en";
const t = (es, en) => EN ? en : es;
const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const post = (u, b) => fetch(u, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b || {}) }).then(r => r.json());
const LS = "cs2fp.visor3d";
const WEARS = [[0, .07, "FN", "Recién fabricado", "Factory New"], [.07, .15, "MW", "Casi nuevo", "Minimal Wear"],
  [.15, .38, "FT", "Algo desgastado", "Field-Tested"], [.38, .45, "WW", "Bastante desgastado", "Well-Worn"],
  [.45, 1, "BS", "Deplorable", "Battle-Scarred"]];
const wearOf = f => WEARS.find(w => f < w[1]) || WEARS[4];

// ---------------------------------------------------------------- números aleatorios de Source (ran1)
class SourceRandom {
  constructor(seed) { this.idum = seed < 0 ? seed : -seed; this.iy = 0; this.iv = new Array(32).fill(0); }
  next() {
    const NTAB = 32, IA = 16807, IM = 2147483647, IQ = 127773, IR = 2836, NDIV = 1 + Math.floor((IM - 1) / NTAB);
    let j, k;
    if (this.idum <= 0 || !this.iy) {
      this.idum = -this.idum < 1 ? 1 : -this.idum;
      for (j = NTAB + 7; j >= 0; j--) {
        k = Math.trunc(this.idum / IQ);
        this.idum = IA * (this.idum - k * IQ) - IR * k;
        if (this.idum < 0) this.idum += IM;
        if (j < NTAB) this.iv[j] = this.idum;
      }
      this.iy = this.iv[0];
    }
    k = Math.trunc(this.idum / IQ);
    this.idum = IA * (this.idum - k * IQ) - IR * k;
    if (this.idum < 0) this.idum += IM;
    j = Math.trunc(this.iy / NDIV);
    if (j >= NTAB || j < 0) j = (j % NTAB) & 0x7fffffff;
    this.iy = this.iv[j];
    this.iv[j] = this.idum;
    return this.iy;
  }
  float(lo, hi) {
    let fl = Math.fround(Math.fround(1 / 2147483647) * this.next());
    if (fl > 1 - 1.2e-7) fl = 1 - 1.2e-7;
    return Math.fround(fl * (hi - lo) + lo);
  }
}

// ---------------------------------------------------------------- expresiones compiladas del shader (VfxEval)
const splat = v => [v, v, v, v];
const X = v => v[0];
const FN = {
  0: a => a.map(Math.sin), 1: a => a.map(Math.cos), 2: a => a.map(Math.tan), 3: a => a.map(x => x - Math.floor(x)),
  4: a => a.map(Math.floor), 5: a => a.map(Math.ceil), 6: a => a.map(x => Math.min(1, Math.max(0, x))),
  7: (a, lo, hi) => a.map((x, i) => Math.min(hi[i], Math.max(lo[i], x))), 8: (a, b, c) => a.map((x, i) => x + (b[i] - x) * c[i]),
  9: (a, b) => splat(a[0] * b[0] + a[1] * b[1] + a[2] * b[2] + a[3] * b[3]), 10: (a, b) => splat(a[0] * b[0] + a[1] * b[1] + a[2] * b[2]),
  11: (a, b) => splat(a[0] * b[0] + a[1] * b[1]), 12: a => a.map(Math.log), 13: a => a.map(Math.log2), 14: a => a.map(Math.log10),
  15: a => a.map(Math.exp), 16: a => a.map(x => 2 ** x), 17: a => a.map(Math.sqrt), 18: a => a.map(x => 1 / Math.sqrt(x)),
  19: a => a.map(Math.sign), 20: a => a.map(Math.abs), 21: (a, b) => a.map((x, i) => x ** b[i]), 22: (a, b) => a.map((x, i) => b[i] >= x ? 1 : 0),
  23: (a, b, x) => x.map((v, i) => { const k = Math.min(1, Math.max(0, (v - a[i]) / (b[i] - a[i]))); return k * k * (3 - 2 * k); }),
  24: (a, b, c, d) => [X(a), X(b), X(c), X(d)], 25: (a, b, c) => [X(a), X(b), X(c), 0], 26: (a, b) => [X(a), X(b), 0, 0],
  27: () => splat(performance.now() / 1000), 28: (a, b) => a.map((x, i) => Math.min(x, b[i])), 29: (a, b) => a.map((x, i) => Math.max(x, b[i])),
  30: a => a.map(c => c <= .0031308 ? c * 12.92 : 1.055 * c ** (1 / 2.4) - .055), 31: a => a.map(c => c <= .04045 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4),
  33: a => { const l = Math.hypot(a[0], a[1], a[2]) || 1; return [a[0] / l, a[1] / l, a[2] / l, a[3]]; }, 34: a => splat(Math.hypot(a[0], a[1], a[2])),
  35: a => a.map(x => x * x),
};
const ARGS = { 7: 3, 8: 3, 9: 2, 10: 2, 11: 2, 21: 2, 22: 2, 23: 3, 24: 4, 25: 3, 26: 2, 27: 0, 28: 2, 29: 2 };

function vfxEval(hex, getVar) {
  const b = new Uint8Array(hex.match(/../g).map(h => parseInt(h, 16)));
  const dv = new DataView(b.buffer);
  const st = [], loc = {};
  let pc = 0;
  const u16 = i => b[i] | (b[i + 1] << 8);
  for (let guard = 0; pc < b.length && guard < 10000; guard++) {
    const op = b[pc++];
    switch (op) {
      case 0x00: return st.pop();
      case 0x02: pc = u16(pc); break;
      case 0x04: { const tt = u16(pc), ff = u16(pc + 2); pc = X(st.pop()) !== 0 ? tt : ff; break; }
      case 0x06: {
        const id = b[pc]; pc += 2;
        const n = ARGS[id] ?? 1, args = st.splice(st.length - n, n);
        if (!FN[id]) throw new Error("función " + id);
        st.push(FN[id](...args)); break;
      }
      case 0x07: st.push(splat(dv.getFloat32(pc, true))); pc += 4; break;
      case 0x08: loc[b[pc++]] = st.pop(); break;
      case 0x09: st.push(loc[b[pc++]] || splat(0)); break;
      case 0x0C: st.push(splat(X(st.pop()) ? 0 : 1)); break;
      case 0x0D: case 0x0E: case 0x0F: case 0x10: case 0x11: case 0x12: {
        const y = X(st.pop()), x = X(st.pop());
        st.push(splat([x === y, x !== y, x > y, x >= y, x < y, x <= y][op - 0x0D] ? 1 : 0)); break;
      }
      case 0x13: case 0x14: case 0x15: case 0x16: case 0x17: {
        const y = st.pop(), x = st.pop();
        st.push(x.map((v, i) => [v + y[i], v - y[i], v * y[i], v / y[i], v % y[i]][op - 0x13])); break;
      }
      case 0x18: st.push(st.pop().map(v => -v)); break;
      case 0x1A: st.push(getVar(null, u16(pc))); pc += 2; break;      // feature (F_*) por su posición
      case 0x1D: st.push(getVar(dv.getUint32(pc, true) >>> 0)); pc += 4; break;
      case 0x1E: { const s = b[pc++], v = st.pop(); st.push([s & 3, (s >> 2) & 3, (s >> 4) & 3, (s >> 6) & 3].map(c => v[c])); break; }
      default: throw new Error("op 0x" + op.toString(16));
    }
  }
  return st.pop() || splat(0);
}

// Valores de un parámetro: lo que fija el visor > material/skin > defecto del shader; o su expresión
function makeResolver(man, over, stage) {
  const sp = man.shader_params || {}, P = man.params || {};
  const raw = name => {
    if (name in over) return over[name];
    for (const k of ["vector", "float", "int"]) {
      const v = P[k] && P[k][name];
      if (v != null) return Array.isArray(v) ? [0, 1, 2, 3].map(i => +(v[i] ?? 0)) : splat(+v);
    }
    return null;
  };
  const busy = new Set();
  const value = name => {
    const e = sp[name], expr = e && ((stage === "vs" && e.expr_vs) || e.expr || e.expr_vs);
    if (expr && !busy.has(name)) {
      busy.add(name);
      try {
        return vfxEval(expr, (h, fi) => {
          const n = h == null ? (man.features || [])[fi] : man.hashes[String(h)];
          return n == null ? splat(0) : (raw(n) ?? value(n));
        });
      }
      catch (err) { console.warn("[visor3d] expresión", name, err); }
      finally { busy.delete(name); }
    }
    const r = raw(name);
    if (r) return r;
    if (e && e.f) return e.f.slice(0, 4);
    if (e && e.i) return e.i.slice(0, 4);
    return splat(0);
  };
  return value;
}

// El seed reparte (en este orden) desplazamiento y giro del patrón, y escala/desplazamiento/giro del desgaste y la suciedad
function rollSeed(man, seed) {
  const out = {}, rnd = new SourceRandom(seed | 0);
  for (const r of man.rolls || []) {
    const [, name, comps] = r.split(".");
    const b = man.bounds[name];
    if (!b) continue;
    const base = (out[name] || [0, 0, 0, 0]).slice();
    [...(comps || "x")].forEach((c, i) => { const bb = b[i] || b[0]; base["xyzw".indexOf(c)] = rnd.float(bb[0], bb[1]); });
    out[name] = name.startsWith("g_fl") ? splat(base[0]) : base;
  }
  return out;
}

// ---------------------------------------------------------------- escena
let S = null;            // { renderer, scene, camera, controls, model, … }
let cat = null, cur = null, man = null, texCache = new Map(), busy = false, autoRot = true;
const st = (() => { try { return JSON.parse(localStorage.getItem(LS)) || {}; } catch { return {}; } })();
const save = () => localStorage.setItem(LS, JSON.stringify(st));

function initScene(canvas) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, preserveDrawingBuffer: true });
  renderer.setPixelRatio(Math.min(2, devicePixelRatio));
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.05;
  const scene = new THREE.Scene();
  const pm = new THREE.PMREMGenerator(renderer);
  scene.environment = pm.fromScene(new RoomEnvironment(), .04).texture;
  const camera = new THREE.PerspectiveCamera(30, 1, .1, 1000);
  camera.position.set(0, 4, 60);
  const controls = new OrbitControls(camera, canvas);
  controls.enableDamping = true;
  controls.addEventListener("start", () => { autoRot = false; syncAuto(); });
  const key = new THREE.DirectionalLight(0xffffff, 1.6); key.position.set(20, 30, 25); scene.add(key);
  const rim = new THREE.DirectionalLight(0xc9a8ff, .7); rim.position.set(-25, 10, -20); scene.add(rim);
  const group = new THREE.Group(); scene.add(group);
  S = { renderer, scene, camera, controls, group, canvas };
  const resize = () => {
    const r = canvas.parentElement.getBoundingClientRect();
    if (!r.width) return;
    renderer.setSize(r.width, r.height, false);
    camera.aspect = r.width / r.height; camera.updateProjectionMatrix();
  };
  new ResizeObserver(resize).observe(canvas.parentElement);
  resize();
  const loop = () => {
    requestAnimationFrame(loop);
    if (!canvas.isConnected || document.body.dataset.view !== "visor3d") return;
    if (autoRot) S.group.rotation.y += .004;
    controls.update();
    renderer.render(scene, camera);
  };
  loop();
}

function frameModel(obj) {
  // Solo lo que se ve (el modelo trae la malla legacy y la HD superpuestas)
  obj.position.set(0, 0, 0);
  obj.updateMatrixWorld(true);
  const box = new THREE.Box3();
  obj.traverse(o => { if (o.isMesh && o.visible) box.expandByObject(o); });
  if (box.isEmpty()) box.setFromObject(obj);
  const size = box.getSize(new THREE.Vector3()), c = box.getCenter(new THREE.Vector3());
  obj.position.sub(c);
  const r = Math.max(size.x, size.y, size.z) / 2;
  const fov = THREE.MathUtils.degToRad(S.camera.fov / 2), fit = Math.min(1, S.camera.aspect);
  const d = r / Math.tan(fov) / fit * 1.1;
  // De lado: la cámara mira perpendicular al eje largo del arma
  if (size.x >= size.z) S.camera.position.set(d * .08, d * .1, d);
  else S.camera.position.set(d, d * .1, -d * .08);
  S.camera.near = d / 100; S.camera.far = d * 10; S.camera.updateProjectionMatrix();
  S.controls.target.set(0, 0, 0); S.controls.update();
}

// ---------------------------------------------------------------- texturas
const FILE = rel => "/visor3d/f/" + rel.split("/").map(encodeURIComponent).join("/");
function loadTex(rel, srgb) {
  const k = rel + "|" + srgb;
  if (texCache.has(k)) return texCache.get(k);
  const p = rel.endsWith(".exr")
    ? new EXRLoader().loadAsync(FILE(rel)).then(tx => {   // el EXR viene con las filas al revés que los PNG
        const { width: w, height: h, data } = tx.image, row = data.length / h, tmp = data.slice(0, row);
        for (let y = 0; y < h / 2; y++) {
          const a = y * row, b = (h - 1 - y) * row;
          tmp.set(data.subarray(a, a + row)); data.copyWithin(a, b, b + row); data.set(tmp, b);
        }
        tx.needsUpdate = true; tx.flipY = false; return tx;
      })
    : new THREE.TextureLoader().loadAsync(FILE(rel)).then(tx => { tx.flipY = false; tx.colorSpace = srgb ? THREE.SRGBColorSpace : THREE.NoColorSpace; return tx; });
  texCache.set(k, p);
  return p;
}
const white = new THREE.DataTexture(new Uint8Array([255, 255, 255, 255]), 1, 1); white.needsUpdate = true;
const ADDR = [THREE.RepeatWrapping, THREE.MirroredRepeatWrapping, THREE.ClampToEdgeWrapping, THREE.ClampToEdgeWrapping, THREE.MirroredRepeatWrapping];

// ---------------------------------------------------------------- composición de la skin con el shader de CS2
function vertexShader(inputs) {
  const lines = inputs.map(i => {
    if (i.loc === 0) return `${i.name} = ${i.type}(vec4(1.0));`;
    if (i.loc === 1) return `${i.name} = vec4(t, dot(t, g_vPatternTexCoordXform0.xy) + g_vPatternTexCoordXform0.w, dot(t, g_vPatternTexCoordXform1.xy) + g_vPatternTexCoordXform1.w);`;
    if (i.loc === 2) return `${i.name} = vec4(dot(t, g_vWearTexCoordXform0.xy) + g_vWearTexCoordXform0.w, dot(t, g_vWearTexCoordXform1.xy) + g_vWearTexCoordXform1.w, dot(t, g_vGrungeTexCoordXform0.xy) + g_vGrungeTexCoordXform0.w, dot(t, g_vGrungeTexCoordXform1.xy) + g_vGrungeTexCoordXform1.w);`;
    return `${i.name} = ${i.type === "vec2" ? "" : i.type}(${i.type === "vec2" ? "cs2_ov(t)" : "vec4(cs2_ov(t), 0.0, 0.0)"});`;
  });
  return `#version 300 es
precision highp float;
in vec3 position;
in vec2 uv;
uniform vec4 g_vPatternTexCoordXform0, g_vPatternTexCoordXform1, g_vWearTexCoordXform0, g_vWearTexCoordXform1, g_vGrungeTexCoordXform0, g_vGrungeTexCoordXform1, g_vOverlayTexCoordXform0, g_vOverlayTexCoordXform1;
uniform int g_bOverlayUsesPatternUVs, g_bOverlayUsesUniqueUVs;
${inputs.map(i => `out ${i.type} ${i.name};`).join("\n")}
vec2 cs2_ov(vec2 t) {
  if (g_bOverlayUsesPatternUVs == 0) return t;
  if (g_bOverlayUsesUniqueUVs != 0) return vec2(dot(t, g_vOverlayTexCoordXform0.xy) + g_vOverlayTexCoordXform0.w, dot(t, g_vOverlayTexCoordXform1.xy) + g_vOverlayTexCoordXform1.w);
  return vec2(dot(t, g_vPatternTexCoordXform0.xy) + g_vPatternTexCoordXform0.w, dot(t, g_vPatternTexCoordXform1.xy) + g_vPatternTexCoordXform1.w);
}
void main() {
  vec2 t = uv;
  ${lines.join("\n  ")}
  gl_Position = vec4(t * 2.0 - 1.0, 0.0, 1.0);
}`;
}
const VS_UNIFORMS = ["g_vPatternTexCoordXform0", "g_vPatternTexCoordXform1", "g_vWearTexCoordXform0", "g_vWearTexCoordXform1",
  "g_vGrungeTexCoordXform0", "g_vGrungeTexCoordXform1", "g_vOverlayTexCoordXform0", "g_vOverlayTexCoordXform1"];

let comp = null;   // { material, mesh, scene, cam, rtColor, rtRough, size }
async function buildComposite(m) {
  const sh = m.shader;
  const uniforms = { cs2_post: { value: 0 }, g_bOverlayUsesPatternUVs: { value: 0 }, g_bOverlayUsesUniqueUVs: { value: 0 } };
  VS_UNIFORMS.forEach(n => uniforms[n] = { value: new THREE.Vector4() });
  sh.uniforms.forEach(u => uniforms[u.name] = { value: u.type.startsWith("vec") ? new (u.type === "vec2" ? THREE.Vector2 : u.type === "vec3" ? THREE.Vector3 : THREE.Vector4)() : 0 });
  const sampling = n => {
    const v = m.params.int || {};
    return [ADDR[v.g_nPatternTextureHorizontalSampling | 0] ?? THREE.RepeatWrapping, ADDR[v.g_nPatternTextureVerticalSampling | 0] ?? THREE.RepeatWrapping];
  };
  await Promise.all(Object.entries(sh.textures).map(async ([n, d]) => {
    let tx = white;
    if (d.file) {
      try { tx = (await loadTex(d.file, d.srgb)).clone(); } catch (e) { console.warn("[visor3d] textura", n, e); }
    }
    if (tx !== white) {
      const s = d.sampler || "";
      const [wu, wv] = /Clamp/i.test(s) ? [THREE.ClampToEdgeWrapping, THREE.ClampToEdgeWrapping] : /dynamic/i.test(s) ? sampling(n) : [THREE.RepeatWrapping, THREE.RepeatWrapping];
      tx.wrapS = wu; tx.wrapT = wv; tx.anisotropy = 8; tx.needsUpdate = true;
    }
    uniforms[n] = { value: tx };
  }));
  const noVer = src => src.replace(/^\s*#version[^\n]*\n/, "");   // three.js pone el #version (GLSL3) delante de sus #define
  const material = new THREE.RawShaderMaterial({ glslVersion: THREE.GLSL3, vertexShader: noVer(vertexShader(sh.inputs)), fragmentShader: noVer(sh.frag), uniforms, depthTest: false, depthWrite: false });
  const scene = new THREE.Scene(), cam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), material); mesh.frustumCulled = false; scene.add(mesh);
  const size = +(st.res || 2048);
  const opt = { type: THREE.UnsignedByteType, generateMipmaps: true, minFilter: THREE.LinearMipmapLinearFilter, magFilter: THREE.LinearFilter, anisotropy: 8 };
  const rtColor = new THREE.WebGLRenderTarget(size, size, { ...opt, colorSpace: THREE.SRGBColorSpace });
  const rtRough = new THREE.WebGLRenderTarget(size, size, { ...opt, colorSpace: THREE.NoColorSpace });
  if (comp) { comp.rtColor.dispose(); comp.rtRough.dispose(); comp.material.dispose(); }
  comp = { material, scene, cam, rtColor, rtRough, size };
}

function setUniform(u, type, v) {
  if (!u) return;
  if (u.value && u.value.isVector4) u.value.set(v[0], v[1], v[2], v[3]);
  else if (u.value && u.value.isVector3) u.value.set(v[0], v[1], v[2]);
  else if (u.value && u.value.isVector2) u.value.set(v[0], v[1]);
  else u.value = type === "int" ? Math.round(v[0]) : v[0];
}

function paint() {
  if (!comp || !man) return;
  const wear = +st.float, seed = +st.seed | 0;
  const base = { ...rollSeed(man, seed), g_flWearAmount: splat(wear), g_nRandomSeed: splat(seed) };
  const r = S.renderer, prevRT = r.getRenderTarget(), prevTM = r.toneMapping;
  r.toneMapping = THREE.NoToneMapping;
  for (const pass of [0, 1]) {
    const over = { ...base, F_ROUGHNESS_MODE: splat(pass), F_SEPARATE_CHANNEL_INPUTS: splat(1) };
    const val = makeResolver(man, over, "ps"), valVs = makeResolver(man, over, "vs");
    VS_UNIFORMS.forEach(n => setUniform(comp.material.uniforms[n], "vec4", valVs(n)));
    ["g_bOverlayUsesPatternUVs", "g_bOverlayUsesUniqueUVs"].forEach(n => setUniform(comp.material.uniforms[n], "int", valVs(n)));
    man.shader.uniforms.forEach(u => setUniform(comp.material.uniforms[u.name], u.type, val(u.name)));
    comp.material.uniforms.cs2_post.value = pass ? 2 : 3;
    r.setRenderTarget(pass ? comp.rtRough : comp.rtColor);
    r.render(comp.scene, comp.cam);
  }
  r.setRenderTarget(prevRT);
  r.toneMapping = prevTM;
  if (S.finalMat) { S.finalMat.map = comp.rtColor.texture; S.finalMat.roughnessMap = S.finalMat.metalnessMap = comp.rtRough.texture; S.finalMat.needsUpdate = true; }
}

// ---------------------------------------------------------------- modelo
async function loadModel(m) {
  const gltf = await new GLTFLoader().loadAsync(FILE(m.model));
  const root = gltf.scene;
  const [normal, ao] = await Promise.all([m.final.g_tNormal ? loadTex(m.final.g_tNormal, false) : null, m.final.g_tAmbientOcclusion ? loadTex(m.final.g_tAmbientOcclusion, false) : null]);
  const fin = new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 1, metalness: 1, envMapIntensity: 1 });
  if (normal) { fin.normalMap = normal; fin.normalScale = new THREE.Vector2(1, -1); }
  if (ao) { fin.aoMap = ao; fin.aoMapIntensity = 1; }
  const other = new THREE.MeshStandardMaterial({ color: 0x222226, roughness: .6, metalness: .2 });
  // GLTFLoader limpia los nombres (quita los puntos): se comparan igual de limpios, mirando también al padre
  const keep = m.show.map(n => THREE.PropertyBinding.sanitizeNodeName(n));
  const wanted = o => { for (let p = o; p; p = p.parent) if (keep.some(n => p.name === n || p.name.startsWith(n + "_"))) return true; return false; };
  root.traverse(o => {
    if (!o.isMesh) return;
    const idx = o.material && /^m(\d+)$/.test(o.material.name) ? +o.material.name.slice(1) : -1;
    o.visible = wanted(o) && idx === m.target_material;
    o.material = idx === m.target_material ? fin : other;
  });
  S.group.clear();
  S.group.rotation.set(0, 0, 0);
  S.group.add(root);
  frameModel(root);
  S.finalMat = fin;
}

// ---------------------------------------------------------------- interfaz
function wearChips() {
  const k = man || {}, lo = k.wmin ?? 0, hi = k.wmax ?? 1;
  return WEARS.map(w => {
    const a = Math.max(w[0], lo), b = Math.min(w[1], hi);
    return `<button class="v3-chip" data-f="${a < b ? ((a + b) / 2).toFixed(4) : ""}" ${a < b ? "" : "disabled"} title="${esc(t(w[3], w[4]))}">${w[2]}</button>`;
  }).join("");
}

function render() {
  const box = $("#visorBody");
  if (!box) return;
  box.innerHTML = `<div class="v3-wrap">
    <aside class="card v3-side">
      <label class="v3-l">${t("Arma", "Weapon")}<select id="v3W"></select></label>
      <label class="v3-l">${t("Skin", "Skin")}<input id="v3Q" type="search" placeholder="${t("Buscar skin…", "Search skin…")}" autocomplete="off"></label>
      <div class="v3-list" id="v3List"></div>
      <div class="v3-l">${t("Float (desgaste)", "Float (wear)")} <b id="v3FV"></b><small id="v3FN"></small>
        <input id="v3F" type="range" min="0" max="1" step="0.0001"><div class="v3-chips" id="v3Chips"></div></div>
      <div class="v3-l">${t("Patrón (seed)", "Pattern (seed)")}
        <div class="v3-row"><input id="v3S" type="number" min="0" max="1000" step="1"><button class="btn ghost" id="v3Rand" title="${t("Patrón al azar", "Random pattern")}">🎲</button></div>
        <input id="v3SR" type="range" min="0" max="1000" step="1"></div>
      <div class="v3-row v3-tools">
        <button class="btn ghost" id="v3Rot"></button>
        <button class="btn ghost" id="v3Reset">${t("Centrar", "Reset view")}</button>
        <button class="btn ghost" id="v3Png">${t("Captura", "Screenshot")}</button>
      </div>
      <label class="v3-l v3-res">${t("Calidad de la textura", "Texture quality")}<select id="v3Res"><option value="1024">1024</option><option value="2048">2048</option><option value="4096">4096</option></select></label>
    </aside>
    <section class="card v3-stage"><canvas id="v3C"></canvas><div class="v3-msg" id="v3Msg"></div><div class="v3-name" id="v3Name"></div></section>
  </div>
  <p class="aim-note">${t("Modelo, texturas y shader salen de tu propia instalación de CS2 (solo se leen) y se guardan en este PC. La skin se pinta con el shader original de CS2 («csgo_customweapon»), descompilado y traducido a WebGL; el patrón se reparte con el seed igual que en el juego. La luz y el fondo no son los del inventario del juego.",
    "Model, textures and shader come from your own CS2 install (read only) and are stored on this PC. The skin is painted with CS2's original shader (“csgo_customweapon”), decompiled and translated to WebGL; the pattern is placed with the seed just like the game. Lighting and background are not the in-game inventory ones.")}</p>`;
  initScene($("#v3C"));
  const ws = cat.weapons;
  const groups = [[t("Armas", "Weapons"), ws.filter(w => !w.knife)], [t("Cuchillos", "Knives"), ws.filter(w => w.knife)]];
  $("#v3W").innerHTML = groups.map(([g, l]) => `<optgroup label="${g}">${l.map(w => `<option value="${w.id}">${esc(w.name)} (${w.skins.length})</option>`).join("")}</optgroup>`).join("");
  if (!ws.some(w => w.id === st.weapon)) st.weapon = (ws.find(w => w.id === "ak47") || ws[0]).id;
  $("#v3W").value = st.weapon;
  $("#v3Res").value = String(st.res || 2048);
  st.float = st.float ?? .15; st.seed = st.seed ?? 661;
  $("#v3W").onchange = () => { st.weapon = $("#v3W").value; st.kit = null; save(); listSkins(true); };
  $("#v3Q").oninput = () => listSkins(false);
  const setF = f => { f = Math.min(man ? man.wmax : 1, Math.max(man ? man.wmin : 0, +f)); st.float = +f.toFixed(4); save(); syncF(); schedule(); };
  $("#v3F").oninput = e => setF(e.target.value);
  $("#v3Chips").onclick = e => { const b = e.target.closest("[data-f]"); if (b && b.dataset.f) setF(b.dataset.f); };
  const setS = s => { st.seed = Math.max(0, Math.min(1000, s | 0)); save(); $("#v3S").value = $("#v3SR").value = st.seed; schedule(); };
  $("#v3S").onchange = e => setS(e.target.value);
  $("#v3SR").oninput = e => setS(e.target.value);
  $("#v3Rand").onclick = () => setS(Math.floor(Math.random() * 1001));
  $("#v3Rot").onclick = () => { autoRot = !autoRot; syncAuto(); };
  $("#v3Reset").onclick = () => { if (S.group.children[0]) { S.group.rotation.set(0, 0, 0); frameModel(S.group.children[0]); } };
  $("#v3Png").onclick = () => {
    const a = document.createElement("a");
    a.href = S.renderer.domElement.toDataURL("image/png");
    a.download = `${(man?.weapon_name || "arma")} - ${(man?.name || "skin")} - ${st.float} - ${st.seed}.png`.replace(/[\\/:*?"<>|]/g, "");
    a.click();
  };
  $("#v3Res").onchange = async () => { st.res = +$("#v3Res").value; save(); if (man) { await buildComposite(man); paint(); } };
  $("#v3S").value = $("#v3SR").value = st.seed;
  syncAuto();
  listSkins(true);
}
function syncAuto() { const b = $("#v3Rot"); if (b) b.textContent = autoRot ? t("Parar giro", "Stop spin") : t("Girar", "Spin"); }
function syncF() {
  const f = +st.float, w = wearOf(f);
  $("#v3F").value = f; $("#v3FV").textContent = f.toFixed(4);
  $("#v3FN").textContent = ` · ${t(w[3], w[4])}${man ? ` · ${t("rango", "range")} ${man.wmin.toFixed(2)}–${man.wmax.toFixed(2)}` : ""}`;
  $("#v3Chips").innerHTML = wearChips();
}
let schT = 0;
function schedule() { cancelAnimationFrame(schT); schT = requestAnimationFrame(paint); }

function listSkins(pick) {
  const w = cat.weapons.find(x => x.id === st.weapon);
  if (!w) return;
  const q = ($("#v3Q").value || "").toLowerCase().normalize("NFD").replace(/\p{M}/gu, "");
  const items = w.skins.filter(s => !q || (s.name + " " + (s.variant || "")).toLowerCase().normalize("NFD").replace(/\p{M}/gu, "").includes(q));
  $("#v3List").innerHTML = items.map(s => `<button class="v3-skin${s.kit === st.kit ? " on" : ""}" data-kit="${s.kit}" style="--rc:${s.color || "#888"}">${esc(s.name)}${s.variant ? ` <small>${esc(s.variant)}</small>` : ""}</button>`).join("") ||
    `<div class="empty">${t("Ninguna skin", "No skins")}</div>`;
  $("#v3List").onclick = e => { const b = e.target.closest("[data-kit]"); if (b) choose(b.dataset.kit); };
  if (pick) choose(w.skins.some(s => s.kit === st.kit) ? st.kit : (w.skins.find(s => /asiimov|redline|case|oiled/i.test(s.kit)) || w.skins[0]).kit);
}

async function choose(kit) {
  st.kit = kit; save();
  document.querySelectorAll(".v3-skin").forEach(b => b.classList.toggle("on", b.dataset.kit === kit));
  const on = document.querySelector(".v3-skin.on"); if (on) on.scrollIntoView({ block: "nearest" });
  const key = st.weapon + "|" + kit;
  cur = key;
  msg(t("Preparando…", "Preparing…"));
  let j;
  for (;;) {
    try { j = await post("/api/visor3d/preparar", { weapon: st.weapon, kit }); }
    catch (e) { j = { state: "error", error: String(e) }; }
    if (cur !== key) return;
    if (j.state !== "running") break;
    msg(t(j.step || "Preparando…", stepEn(j.step)));
    await new Promise(r => setTimeout(r, 700));
  }
  if (j.state === "error") { msg(t("No se pudo preparar: ", "Could not prepare: ") + (j.error || ""), true); return; }
  const m = j.manifest;
  try {
    msg(t("Cargando el modelo…", "Loading the model…"));
    const sameModel = man && man.model === m.model;
    man = m;
    if (!sameModel) await loadModel(m);
    else if (S.finalMat) { /* el mismo modelo: solo cambia la skin */ }
    msg(t("Pintando la skin con el shader de CS2…", "Painting the skin with CS2's shader…"));
    await buildComposite(m);
    if (cur !== key) return;
    st.float = Math.min(m.wmax, Math.max(m.wmin, +st.float));
    syncF();
    paint();
    const err = S.renderer.getContext().getError();
    msg("");
    $("#v3Name").innerHTML = `<b>${esc(m.weapon_name)}</b> | ${esc(m.name)}`;
    if (err) console.warn("[visor3d] WebGL error", err);
  } catch (e) {
    console.error(e);
    msg(t("Error al pintar: ", "Paint error: ") + e.message, true);
  }
}
const STEP_EN = { "Extrayendo el modelo del arma…": "Extracting the weapon model…", "Leyendo los materiales…": "Reading the materials…",
  "Leyendo la skin…": "Reading the skin…", "Descompilando el shader de CS2…": "Decompiling CS2's shader…", "Extrayendo texturas…": "Extracting textures…" };
const stepEn = s => STEP_EN[s] || "Preparing…";
function msg(text, bad) { const el = $("#v3Msg"); if (!el) return; el.textContent = text || ""; el.hidden = !text; el.classList.toggle("bad", !!bad); }

// ---------------------------------------------------------------- estado inicial (herramienta y CS2)
async function load() {
  const box = $("#visorBody");
  if (!box) return;
  if (cat && S && S.canvas.isConnected) return;
  const s = await fetch("/api/visor3d").then(r => r.json()).catch(() => null);
  if (!s) { box.innerHTML = `<div class="empty">${t("No se pudo comprobar el visor", "Could not check the viewer")}</div>`; return; }
  if (!s.cs2) { box.innerHTML = `<section class="card"><h2>${t("No encuentro CS2", "CS2 not found")}</h2><p class="aim-note">${t("El visor saca los modelos y el shader de tu instalación de CS2. Comprueba la carpeta del juego en Configuración.", "The viewer takes models and the shader from your CS2 install. Check the game folder in Settings.")}</p></section>`; return; }
  if (!s.cli) { toolCard(box, s); return; }
  box.innerHTML = `<div class="empty">${t("Leyendo las armas y skins de tu CS2…", "Reading weapons and skins from your CS2…")}</div>`;
  const c = await fetch("/api/visor3d/catalogo" + (EN ? "?lang=en" : "")).then(r => r.json()).catch(e => ({ ok: false, message: String(e) }));
  if (!c.ok) { box.innerHTML = `<div class="empty">${esc(c.message || "error")}</div>`; return; }
  cat = c;
  render();
}

function toolCard(box, s) {
  const d = s.download || {};
  box.innerHTML = `<section class="card v3-tool"><h2>${t("Hace falta Source 2 Viewer", "Source 2 Viewer is needed")}</h2>
    <p>${t("Para sacar de tu CS2 los modelos de las armas, las texturas de las skins y el shader con el que el juego las pinta, el visor usa <b>Source 2 Viewer CLI</b>, una herramienta gratuita y de código abierto (MIT).",
      "To take weapon models, skin textures and the shader the game paints them with from your CS2, the viewer uses <b>Source 2 Viewer CLI</b>, a free open-source tool (MIT).")}</p>
    <ul class="fc-steps"><li>${t(`Se descarga de su página oficial de GitHub (versión ${s.cli_version}, unos ${s.cli_size_mb} MB) y se comprueba que es idéntica a la oficial antes de usarla.`, `It is downloaded from its official GitHub page (version ${s.cli_version}, about ${s.cli_size_mb} MB) and checked to be identical to the official one before use.`)}</li>
      <li>${t("Se guarda en la carpeta de datos de la app; no se instala nada en Windows.", "It is stored in the app's data folder; nothing is installed in Windows.")}</li>
      <li>${t("Solo lee los archivos de CS2: no los cambia, no toca el juego mientras juegas ni tiene nada que ver con VAC.", "It only reads CS2's files: it doesn't change them, doesn't touch the game while you play and has nothing to do with VAC.")}</li></ul>
    <div class="v3-row"><button class="btn primary" id="v3Dl" ${d.state === "running" ? "disabled" : ""}>${d.state === "running" ? t(`Descargando… ${d.pct}%`, `Downloading… ${d.pct}%`) : t("Descargar Source 2 Viewer CLI", "Download Source 2 Viewer CLI")}</button>
      <a class="btn ghost" href="https://github.com/ValveResourceFormat/ValveResourceFormat" target="_blank" rel="noopener">GitHub</a></div>
    ${d.state === "error" ? `<p class="aim-note bad">${esc(d.error)}</p>` : ""}</section>`;
  $("#v3Dl").onclick = async () => { await post("/api/visor3d/herramienta"); poll(); };
  if (d.state === "running") poll();
}
async function poll() {
  const s = await fetch("/api/visor3d").then(r => r.json()).catch(() => null);
  if (!s) return;
  if (s.cli) { load(); return; }
  toolCard($("#visorBody"), s);
  if (s.download.state === "running") setTimeout(poll, 800);
}

window.loadVisor3d = load;
// Depuración: la textura que ha pintado el shader (0 = color, 1 = rugosidad/metal) como imagen
window.Visor3D = {
  dump(which = 0, size = 512) {
    if (!comp) return null;
    const rt = which ? comp.rtRough : comp.rtColor, n = comp.size, buf = new Uint8Array(n * n * 4);
    S.renderer.readRenderTargetPixels(rt, 0, 0, n, n, buf);
    const c = document.createElement("canvas"); c.width = c.height = n;
    const img = new ImageData(new Uint8ClampedArray(buf.buffer), n, n);
    c.getContext("2d").putImageData(img, 0, 0);
    const o = document.createElement("canvas"); o.width = o.height = size;
    o.getContext("2d").drawImage(c, 0, 0, size, size);
    return o.toDataURL("image/png");
  },
};
if (location.hash === "#visor3d") load();
