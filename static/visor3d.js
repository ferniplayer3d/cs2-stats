// Visor 3D de skins: el arma con su skin, el float y el patrón, pintada con el shader de CS2.
// El servidor (cs2stats/visor3d.py) saca de tu instalación de CS2 el modelo, las texturas y el shader
// «csgo_customweapon» descompilado y traducido a WebGL. Aquí:
//  1) se reparte el patrón con el seed como CS2 (generador de números aleatorios de Source, ran1),
//  2) se evalúan las expresiones del propio shader (colocación del patrón, colores…),
//  3) se pinta la textura de la skin con ese shader (color y rugosidad/metal) y se pone en el modelo.
import * as THREE from "three";
import { GLTFLoader } from "three/addons/GLTFLoader.js";
import { OrbitControls } from "three/addons/OrbitControls.js";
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
  // Matrices de color (guantes nuevos): 16 valores por filas, que actúan sobre (r, g, b, 1)
  40: () => [.5, .5, .5, 1],                                            // TextureAverageColor (aprox.: gris medio)
  41: () => mIdent(),                                                   // MatrixIdentity
  42: a => [a[0], 0, 0, 0, 0, a[1], 0, 0, 0, 0, a[2], 0, 0, 0, 0, 1],   // MatrixScale
  46: (a, b) => mMul(mat(a), mat(b)),                                   // MatrixMultiply
  48: (csb, avg) => colorCorrect(csb, avg),                             // MatrixColorCorrect2
  49: (t, a) => colorTint(t, a), 54: (t, a) => colorTint(t, a), 55: (t, a) => colorTint(t, a),   // MatrixColorTint(2, 3)
};
const ARGS = { 7: 3, 8: 3, 9: 2, 10: 2, 11: 2, 21: 2, 22: 2, 23: 3, 24: 4, 25: 3, 26: 2, 27: 0, 28: 2, 29: 2,
  40: 1, 41: 0, 42: 1, 46: 2, 48: 2, 49: 2, 54: 2, 55: 2 };
const LUM = [.2126, .7152, .0722];
const mIdent = () => [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1];
const mat = a => a.length === 16 ? a : mIdent();
const mMul = (A, B) => Array.from({ length: 16 }, (_, k) => { const r = k >> 2, c = k & 3; let s = 0; for (let i = 0; i < 4; i++) s += A[r * 4 + i] * B[i * 4 + c]; return s; });
// Tinte que conserva la luminancia: el gris pasa a ser el color del tinte con el mismo brillo
function colorTint(t, a) {
  const l = Math.max(1e-4, t[0] * LUM[0] + t[1] * LUM[1] + t[2] * LUM[2]), k = X(a), m = mIdent();
  for (let r = 0; r < 3; r++) for (let c = 0; c < 3; c++) m[r * 4 + c] = (r === c ? 1 - k : 0) + k * t[r] / l * LUM[c];
  return m;
}
// Contraste (alrededor del color medio), saturación y brillo
function colorCorrect(csb, avg) {
  const [con, sat, bri] = csb, p = avg[0] * LUM[0] + avg[1] * LUM[1] + avg[2] * LUM[2], m = mIdent();
  for (let r = 0; r < 3; r++) {
    for (let c = 0; c < 3; c++) m[r * 4 + c] = bri * con * ((r === c ? sat : 0) + (1 - sat) * LUM[c]);
    m[r * 4 + 3] = bri * p * (1 - con);
  }
  return m;
}

function vfxEval(hex, getVar, gamma) {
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
        st.push(gamma && id === 31 ? args[0] : FN[id](...args)); break;     // gamma: sin SrgbGammaToLinear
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
      case 0x1A: st.push(getVar(null, b[pc++])); break;      // feature (F_*) por su posición (1 byte)
      case 0x1D: st.push(getVar(dv.getUint32(pc, true) >>> 0)); pc += 4; break;
      case 0x1E: { const s = b[pc++], v = st.pop(); st.push([s & 3, (s >> 2) & 3, (s >> 4) & 3, (s >> 6) & 3].map(c => v[c])); break; }
      default: throw new Error("op 0x" + op.toString(16));
    }
  }
  return st.pop() || splat(0);
}

// Valores de un parámetro: lo que fija el visor > material/skin > defecto del shader; o su expresión
// Los colores de pintura: CS2 los pasa a lineal (SrgbGammaToLinear). Las skins antiguas se componen aquí en gamma
// (post 3, el dibujo sin decodificar): ahí van sin pasar a lineal, o salían dos veces oscuros
const GAMMA_COLORS = /^g_vColor[0-3]$/;
function makeResolver(man, over, stage) {
  const gamma = !man.glove && (man.passes || PASSES).some(p => p.rt === "color" && p.post === 3);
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
        }, gamma && GAMMA_COLORS.test(name));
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
    const b = man.bounds[name] || [[0, 1]];      // sin rango: la tirada se gasta igual (no descuadra las siguientes)
    const base = (out[name] || [0, 0, 0, 0]).slice();
    [...(comps || "x")].forEach((c, i) => { const bb = b[i] || b[0]; base["xyzw".indexOf(c)] = rnd.float(bb[0], bb[1]); });
    if (!man.bounds[name]) continue;
    out[name] = name.startsWith("g_fl") ? splat(base[0]) : base;
  }
  return out;
}

// ---------------------------------------------------------------- escena
let S = null;            // { renderer, scene, camera, controls, model, … }
let cat = null, cur = null, man = null, texCache = new Map(), busy = false, autoRot = true;
const st = (() => { try { return JSON.parse(localStorage.getItem(LS)) || {}; } catch { return {}; } })();
const save = () => localStorage.setItem(LS, JSON.stringify(st));

// Estudio para los reflejos: cielo en degradado con dos luces grandes y suaves. Las de RoomEnvironment son
// paneles rectangulares de bordes duros y en el metal pintado (cargadores, hojas) se veían como franjas.
function studioEnv() {
  const scene = new THREE.Scene();
  const mat = new THREE.ShaderMaterial({
    side: THREE.BackSide, depthWrite: false,
    vertexShader: "varying vec3 d; void main() { d = normalize(position); gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }",
    fragmentShader: `varying vec3 d;
      float lobe(vec3 dir, float p) { return pow(max(dot(normalize(d), normalize(dir)), 0.0), p); }
      void main() {
        float y = normalize(d).y;
        vec3 c = y > 0.0 ? mix(vec3(0.42, 0.40, 0.46), vec3(0.85, 0.84, 0.88), pow(y, 0.7))
                         : mix(vec3(0.42, 0.40, 0.46), vec3(0.08, 0.07, 0.10), pow(-y, 0.6));
        c += vec3(1.0, 0.98, 0.95) * lobe(vec3(0.6, 0.7, 0.5), 6.0) * 1.6;      // luz principal
        c += vec3(0.75, 0.65, 1.0) * lobe(vec3(-0.7, 0.3, -0.6), 5.0) * 0.7;    // contraluz
        gl_FragColor = vec4(c, 1.0);
      }`,
  });
  scene.add(new THREE.Mesh(new THREE.SphereGeometry(50, 64, 32), mat));
  return scene;
}

// Cielo azul despejado con sol (HDR: el disco del sol vale ~50 para que dé un brillo fuerte en el metal) y un
// suelo claro y cálido, como un exterior a mediodía. Hecho a mano en un shader: no hace falta descargar nada.
const SUN = new THREE.Vector3(.5, .55, .67).normalize();
function skyEnv() {
  const scene = new THREE.Scene();
  const mat = new THREE.ShaderMaterial({
    side: THREE.BackSide, depthWrite: false,
    uniforms: { sun: { value: SUN } },
    vertexShader: "varying vec3 d; void main() { d = position; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }",
    // Con nubes y un horizonte con contraste: el metal pulido refleja lo que tiene alrededor y con un cielo
    // liso quedaba plano, como plástico de color.
    fragmentShader: `varying vec3 d; uniform vec3 sun;
      float h(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
      float n(vec2 p) { vec2 i = floor(p), f = fract(p); f = f * f * (3.0 - 2.0 * f);
        return mix(mix(h(i), h(i + vec2(1, 0)), f.x), mix(h(i + vec2(0, 1)), h(i + vec2(1, 1)), f.x), f.y); }
      float fbm(vec2 p) { float a = 0.5, r = 0.0; for (int i = 0; i < 5; i++) { r += a * n(p); p *= 2.03; a *= 0.5; } return r; }
      void main() {
        vec3 v = normalize(d);
        float y = v.y, s = max(dot(v, sun), 0.0);
        vec3 zen = vec3(0.03, 0.14, 0.55), hor = vec3(0.34, 0.56, 0.90);
        vec3 sky = mix(hor, zen, pow(max(y, 0.0), 0.35));
        // nubes: ruido proyectado sobre un techo plano, más finas hacia el horizonte
        vec2 cp = v.xz / max(y + 0.08, 0.02) * 1.6;
        float cl = smoothstep(0.52, 0.78, fbm(cp + 3.7)) * smoothstep(0.0, 0.25, y);
        sky = mix(sky, vec3(1.05, 1.03, 1.0) * (0.85 + 0.4 * s), cl * 0.85);
        sky += vec3(1.0, 0.85, 0.6) * (pow(s, 8.0) * 0.35 + pow(s, 64.0) * 0.9);     // halo alrededor del sol
        sky += vec3(1.0, 0.95, 0.85) * smoothstep(0.9993, 0.9997, s) * 50.0;        // disco del sol
        // horizonte: una franja de lomas y edificios en sombra (da el contraste oscuro de los reflejos)
        float az = atan(v.z, v.x);
        float ridge = 0.012 + 0.03 * fbm(vec2(az * 2.5, 1.3));
        vec3 hill = mix(vec3(0.10, 0.11, 0.10), vec3(0.20, 0.19, 0.16), fbm(vec2(az * 9.0, y * 30.0)));
        if (y >= 0.0 && y < ridge) sky = mix(hill, sky, smoothstep(ridge - 0.006, ridge, y));
        vec3 ground = mix(vec3(0.46, 0.40, 0.32), vec3(0.20, 0.18, 0.15), pow(min(-y * 3.0, 1.0), 0.6));
        ground *= 0.8 + 0.4 * fbm(v.xz / max(-y, 0.02) * 2.0);
        vec3 c = y >= 0.0 ? sky : mix(hill, ground, smoothstep(0.0, 0.05, -y));
        gl_FragColor = vec4(c, 1.0);
      }`,
  });
  scene.add(new THREE.Mesh(new THREE.SphereGeometry(50, 96, 48), mat));
  return scene;
}

// Entorno de los reflejos (y fondo opcional): «sky» o «studio»
// Cielo HDR de un mapa de CS2 (lo extrae el servidor de tu instalación). Exposición según su brillo medio y
// la luz del sol donde está el punto más brillante.
async function mapEnv(id) {
  if (S.envs["map:" + id]) return S.envs["map:" + id];
  const r = await fetch("/api/visor3d/cielo?id=" + encodeURIComponent(id)).then(x => x.json());
  if (!r.ok) throw new Error(r.error || "cielo");
  const tex = await new EXRLoader().setDataType(THREE.FloatType).loadAsync(FILE(r.file));
  tex.mapping = THREE.EquirectangularReflectionMapping;
  const { width: w, height: h, data } = tex.image;
  // Mitad de abajo: en el juego la tapa el suelo del mapa y en algunos cielos (Anubis) es un azul muy fuerte
  // que, reflejado, lava el metal. Se cambia por un suelo en sombra con el color del horizonte.
  const hz = [0, 0, 0], hr = Math.floor(h / 2) + 2;
  for (let x = 0; x < w; x++) for (let c = 0; c < 3; c++) hz[c] += data[(hr * w + x) * 4 + c] / w;
  const ground = [hz[0] * .32 + .02, hz[1] * .28 + .018, hz[2] * .22 + .015];
  for (let y = 0; y < h / 2; y++) {
    const k = Math.min(1, (h / 2 - y) / (h * .03));        // fundido justo bajo el horizonte
    for (let x = 0; x < w; x++) {
      const i = (y * w + x) * 4;
      for (let c = 0; c < 3; c++) data[i + c] = data[i + c] * (1 - k) + ground[c] * k;
    }
  }
  tex.needsUpdate = true;
  let sum = 0, best = -1, bi = 0, n = 0;
  for (let i = 0; i < w * h; i += 7) {
    const l = .2126 * data[i * 4] + .7152 * data[i * 4 + 1] + .0722 * data[i * 4 + 2];
    if (isFinite(l)) { sum += l; n++; if (l > best) { best = l; bi = i; } }
  }
  const u = (bi % w + .5) / w, v = (Math.floor(bi / w) + .5) / h, a = (u - .5) * 2 * Math.PI, el = (v - .5) * Math.PI;
  const sun = new THREE.Vector3(Math.cos(el) * Math.cos(a), Math.sin(el), Math.cos(el) * Math.sin(a));
  // Casi ningún cielo trae el sol pintado (en CS2 es una luz aparte): solo se usa si de verdad destaca
  const env = { tex: S.pmrem.fromEquirectangular(tex).texture, bg: tex, gain: Math.min(4, Math.max(.15, .45 / Math.max(1e-4, sum / n))),
                sun: best > 20 && sun.y > .05 ? sun : null };
  S.envs["map:" + id] = env;
  return env;
}

async function applyEnv() {
  if (!S) return;
  const e = st.env || "map:mirage";
  if (e.startsWith("map:")) {
    try {
      msg(t("Cargando el cielo del mapa…", "Loading the map sky…"));
      const m = await mapEnv(e.slice(4));
      if ((st.env || "map:mirage") !== e) return;
      S.scene.environment = m.tex;
      S.scene.background = st.bg !== false ? m.bg : null;
      S.scene.environmentIntensity = S.scene.backgroundIntensity = m.gain;
      S.renderer.toneMappingExposure = 1;
      S.keyDir = (m.sun || SUN).clone().multiplyScalar(40);
      S.key.color.set(0xfff1dc); S.key.intensity = 1.6; S.rim.intensity = 0;
      msg("");
      return;
    } catch (err) {
      msg("");
      console.warn("[visor3d] cielo", err);
    }
  }
  S.scene.environmentIntensity = S.scene.backgroundIntensity = 1;
  const sky = e !== "studio";
  if (!S.envs[sky ? "sky" : "studio"]) S.envs[sky ? "sky" : "studio"] = S.pmrem.fromScene(sky ? skyEnv() : studioEnv(), sky ? 0 : .04).texture;
  const tex = S.envs[sky ? "sky" : "studio"];
  S.scene.environment = tex;
  S.scene.background = sky && st.bg !== false ? tex : null;
  S.renderer.toneMappingExposure = sky ? .95 : 1.05;
  if (sky) {
    S.keyDir = SUN.clone().multiplyScalar(40); S.key.color.set(0xfff1dc); S.key.intensity = 2.2;
    S.rim.intensity = 0;
  } else {
    S.keyDir = new THREE.Vector3(20, 30, 25); S.key.color.set(0xffffff); S.key.intensity = 1.6;
    S.rim.intensity = .7;
  }
}

// El cielo, el sol y las luces van pegados a la cámara: al girar alrededor del arma el fondo se queda quieto
// y el sol siempre queda detrás del que mira, así los reflejos se ven por cualquier lado de la skin.
function followCamera() {
  const q = S.camera.quaternion;
  S.scene.environmentRotation.setFromQuaternion(q);
  S.scene.backgroundRotation.setFromQuaternion(q);
  if (S.keyDir) S.key.position.copy(S.keyDir).applyQuaternion(q);
  S.rim.position.copy(S.rimDir).applyQuaternion(q);
}

function initScene(canvas) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, preserveDrawingBuffer: true });
  renderer.setPixelRatio(Math.min(2, devicePixelRatio));
  renderer.toneMapping = THREE.NeutralToneMapping;   // ACES apaga y desvía los colores vivos; CS2 los deja intensos
  renderer.toneMappingExposure = 1.05;
  const scene = new THREE.Scene();
  const pmrem = new THREE.PMREMGenerator(renderer);
  const camera = new THREE.PerspectiveCamera(30, 1, .1, 1000);
  camera.position.set(0, 4, 60);
  const controls = new OrbitControls(camera, canvas);
  controls.enableDamping = true;
  // Ratón: izquierdo gira, central (y derecho) mueve en 3D, la rueda acerca hacia donde apunta el cursor.
  // Al mover, el punto de giro se va con la vista: luego se gira sobre lo que estás mirando.
  controls.mouseButtons = { LEFT: THREE.MOUSE.ROTATE, MIDDLE: THREE.MOUSE.PAN, RIGHT: THREE.MOUSE.PAN };
  controls.screenSpacePanning = true;
  controls.zoomToCursor = true;
  controls.zoomSpeed = 1.2;
  controls.addEventListener("start", () => { autoRot = false; syncAuto(); });
  canvas.addEventListener("mousedown", e => { if (e.button === 1) e.preventDefault(); });   // sin el autodesplazamiento de Windows
  // Doble clic sobre la skin: ese punto pasa a ser el centro de giro (para mirar de cerca una parte)
  const ray = new THREE.Raycaster(), ndc = new THREE.Vector2();
  canvas.addEventListener("dblclick", e => {
    const r = canvas.getBoundingClientRect();
    ndc.set((e.clientX - r.left) / r.width * 2 - 1, -(e.clientY - r.top) / r.height * 2 + 1);
    ray.setFromCamera(ndc, camera);
    const hit = ray.intersectObjects(S.group.children, true).find(h => h.object.visible);
    if (!hit) return;
    autoRot = false; syncAuto();
    const move = hit.point.clone().sub(controls.target);
    controls.target.add(move); camera.position.add(move);
  });
  const key = new THREE.DirectionalLight(0xffffff, 1.6); key.position.set(20, 30, 25); scene.add(key);
  const rim = new THREE.DirectionalLight(0xc9a8ff, .7); rim.position.set(-25, 10, -20); scene.add(rim);
  const group = new THREE.Group(); scene.add(group);
  S = { renderer, scene, camera, controls, group, canvas, pmrem, key, rim, envs: {}, rimDir: rim.position.clone() };
  applyEnv();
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
    if (S.kc) S.kc.rotation.z = Math.sin(performance.now() / 650) * .09;   // el llavero se balancea un poco
    if (fp) fpTick(); else controls.update();
    followCamera();
    renderer.render(scene, camera);
  };
  loop();
}

// Caja de lo que se ve, con los vértices ya movidos por los huesos: la boundingBox de una SkinnedMesh es la
// de la malla sin deformar y en las armas queda desplazada (el centro de giro caía en el vacío).
function skinnedBox(obj) {
  const box = new THREE.Box3(), v = new THREE.Vector3();
  obj.traverse(o => {
    if (!o.isMesh || !o.visible) return;
    const p = o.geometry.attributes.position, step = Math.max(1, Math.floor(p.count / 20000));
    if (o.isSkinnedMesh) o.skeleton.update();
    for (let i = 0; i < p.count; i += step) {
      v.fromBufferAttribute(p, i);
      if (o.isSkinnedMesh) o.applyBoneTransform(i, v);
      box.expandByPoint(v.applyMatrix4(o.matrixWorld));
    }
  });
  return box;
}

function frameModel(obj) {
  // Solo lo que se ve (el modelo trae la malla legacy y la HD superpuestas). Se mide con el grupo sin girar,
  // si no la caja sale en coordenadas giradas y el centro no coincide con el del modelo.
  const rot = S.group.rotation.y;
  S.group.rotation.y = 0;
  obj.position.set(0, 0, 0);
  S.group.updateMatrixWorld(true);
  const box = obj.userData.frameBox ? obj.userData.frameBox.clone() : skinnedBox(obj);   // guantes: la de sus huesos
  S.group.rotation.y = rot;
  if (box.isEmpty()) box.setFromObject(obj);
  const size = box.getSize(new THREE.Vector3()), c = box.getCenter(new THREE.Vector3());
  obj.position.sub(c);
  const r = Math.max(size.x, size.y, size.z) / 2;
  const fov = THREE.MathUtils.degToRad(S.camera.fov / 2), fit = Math.min(1, S.camera.aspect);
  const d = r / Math.tan(fov) / fit * 1.1;
  // De lado: la cámara mira perpendicular al eje largo del arma
  if (size.x >= size.z) S.camera.position.set(d * .08, d * .1, d);
  else S.camera.position.set(d, d * .1, -d * .08);
  S.camera.near = d / 1000; S.camera.far = d * 10; S.camera.updateProjectionMatrix();   // cerca: para acercarse mucho a una parte
  S.controls.minDistance = d / 60; S.controls.maxDistance = d * 4;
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
function vertexShader(inputs, glove) {
  const lines = inputs.map(i => {
    if (i.loc === 0) return glove ? `${i.name} = ${i.type}(vec4(t, t));` : `${i.name} = ${i.type}(vec4(1.0));`;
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

// WebGL deja 16 texturas por shader y el de los guantes usa más de 20: las que se repiten (las de tela,
// suciedad, daño…) se meten en arrays de texturas, una sRGB y otra lineal, y el shader las lee por capa.
// Se copian en la GPU (no con un canvas, que estropea el color donde el alfa es 0).
let packed = [];
function packArrays(frag, defs, uniforms) {
  packed.forEach(rt => rt.dispose()); packed = [];
  const r = S.renderer, names = Object.keys(defs).filter(n => new RegExp(`\\b${n}\\b`).test(frag));
  if (names.length <= r.capabilities.maxTextures) return frag;
  const ok = n => {
    const tx = uniforms[n].value;
    return (tx === white || (!tx.isDataTexture && tx.wrapS === THREE.RepeatWrapping && tx.wrapT === THREE.RepeatWrapping)) &&
      !/Point/i.test(defs[n].sampler || "") && !new RegExp(`textureSize\\(\\s*${n}\\b`).test(frag);
  };
  const groups = [names.filter(n => ok(n) && defs[n].srgb), names.filter(n => ok(n) && !defs[n].srgb)].filter(g => g.length);
  const copy = new THREE.RawShaderMaterial({ glslVersion: THREE.GLSL3, uniforms: { src: { value: null } },
    vertexShader: "in vec3 position; in vec2 uv; out vec2 v; void main() { v = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }",
    fragmentShader: "precision highp float; uniform sampler2D src; in vec2 v; out vec4 o; void main() { o = texture(src, v); }" });
  const scene = new THREE.Scene(), cam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
  const quad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), copy); quad.frustumCulled = false; scene.add(quad);
  const prev = r.getRenderTarget(), prevTM = r.toneMapping; r.toneMapping = THREE.NoToneMapping;
  let head = "precision highp sampler2DArray;\n";
  groups.forEach((g, gi) => {
    const N = Math.min(1024, Math.max(...g.map(n => uniforms[n].value.image?.width || 1)));
    const rt = new THREE.WebGLArrayRenderTarget(N, N, g.length, {
      colorSpace: defs[g[0]].srgb ? THREE.SRGBColorSpace : THREE.NoColorSpace, generateMipmaps: true,
      minFilter: THREE.LinearMipmapLinearFilter, magFilter: THREE.LinearFilter });
    rt.texture.wrapS = rt.texture.wrapT = THREE.RepeatWrapping; rt.texture.anisotropy = 8;
    g.forEach((n, li) => { copy.uniforms.src.value = uniforms[n].value; r.setRenderTarget(rt, li); r.render(scene, cam); });
    packed.push(rt);
    const A = `cs2_arr${gi}`;
    uniforms[A] = { value: rt.texture };
    head += `uniform sampler2DArray ${A};
vec4 cs2_t${gi}(float i, vec2 uv) { return texture(${A}, vec3(uv, i)); }
vec4 cs2_t${gi}(float i, vec2 uv, float b) { return texture(${A}, vec3(uv, i), b); }
vec4 cs2_l${gi}(float i, vec2 uv, float l) { return textureLod(${A}, vec3(uv, i), l); }
vec4 cs2_g${gi}(float i, vec2 uv, vec2 dx, vec2 dy) { return textureGrad(${A}, vec3(uv, i), dx, dy); }
`;
    g.forEach((n, li) => {
      delete uniforms[n];
      frag = frag.replace(new RegExp(`uniform\\s+sampler2D\\s+${n}\\s*;`), "")
        .replace(new RegExp(`\\btexture\\(\\s*${n}\\s*,`, "g"), `cs2_t${gi}(${li}.0,`)
        .replace(new RegExp(`\\btextureLod\\(\\s*${n}\\s*,`, "g"), `cs2_l${gi}(${li}.0,`)
        .replace(new RegExp(`\\btextureGrad\\(\\s*${n}\\s*,`, "g"), `cs2_g${gi}(${li}.0,`);
    });
  });
  r.setRenderTarget(prev); r.toneMapping = prevTM;
  copy.dispose(); quad.geometry.dispose();
  // Las declaraciones van justo tras las precisiones del principio (antes de cualquier uso)
  return frag.replace(/(precision highp sampler2D;\n)/, `$1${head}`);
}

let comp = null;   // { material, scene, cam, rts: {color, rough, …}, size }
const PASSES = [{ rt: "color", over: { F_ROUGHNESS_MODE: 0, F_SEPARATE_CHANNEL_INPUTS: 1 }, post: 3 },
  { rt: "rough", over: { F_ROUGHNESS_MODE: 1, F_SEPARATE_CHANNEL_INPUTS: 1 }, post: 2 }];
const vsUniforms = m => m.shader.vert ? (m.shader.vs_uniforms || []) : VS_UNIFORMS.map(name => ({ name, type: "vec4" }))
  .concat([{ name: "g_bOverlayUsesPatternUVs", type: "int" }, { name: "g_bOverlayUsesUniqueUVs", type: "int" }]);
const uval = type => type === "mat4" ? new THREE.Matrix4() : type === "mat3" ? new THREE.Matrix3() :
  /^i?vec/.test(type) ? new ({ 2: THREE.Vector2, 3: THREE.Vector3, 4: THREE.Vector4 })[type.slice(-1)]() : 0;
async function buildComposite(m) {
  const sh = m.shader;
  const uniforms = { cs2_post: { value: 0 }, cs2_ch: { value: new THREE.Vector2(0, 1) } };
  vsUniforms(m).concat(sh.uniforms).forEach(u => { uniforms[u.name] = { value: uval(u.type) }; });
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
      tx.wrapS = wu; tx.wrapT = wv; tx.anisotropy = 8;
      if (/Point/i.test(s)) { tx.minFilter = tx.magFilter = THREE.NearestFilter; tx.generateMipmaps = false; }
      tx.needsUpdate = true;
    }
    uniforms[n] = { value: tx };
  }));
  const frag = packArrays(sh.frag, sh.textures, uniforms);
  const noVer = src => src.replace(/^\s*#version[^\n]*\n/, "");   // three.js pone el #version (GLSL3) delante de sus #define
  const vert = sh.vert || vertexShader(sh.inputs, m.glove);
  const material = new THREE.RawShaderMaterial({ glslVersion: THREE.GLSL3, vertexShader: noVer(vert), fragmentShader: noVer(frag), uniforms, depthTest: false, depthWrite: false });
  const scene = new THREE.Scene(), cam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), material); mesh.frustumCulled = false; scene.add(mesh);
  const size = +(st.res || 2048);
  // Repeat: hay piezas (el cargador del AK, por ejemplo) con UV fuera de 0–1; con Clamp salían franjas del borde
  const opt = { type: THREE.UnsignedByteType, generateMipmaps: true, minFilter: THREE.LinearMipmapLinearFilter, magFilter: THREE.LinearFilter,
    anisotropy: 8, wrapS: THREE.RepeatWrapping, wrapT: THREE.RepeatWrapping };
  const rts = {};
  for (const p of m.passes || PASSES)    // el color va en sRGB; rugosidad, metal, normal y oclusión, tal cual
    rts[p.rt] = new THREE.WebGLRenderTarget(size, size, { ...opt, colorSpace: p.rt === "color" ? THREE.SRGBColorSpace : THREE.NoColorSpace });
  if (comp) { Object.values(comp.rts).forEach(r => r.dispose()); comp.material.dispose(); }
  comp = { material, scene, cam, rts, size };
}

function setUniform(u, type, v) {
  if (!u) return;
  // Matriz: las filas de CS2 van como columnas de GLSL (el shader hace vector * matriz)
  if (u.value && u.value.isMatrix4) u.value.fromArray(v.length === 16 ? v : mIdent());
  else if (u.value && u.value.isMatrix3) u.value.identity();
  else if (u.value && u.value.isVector4) u.value.set(v[0], v[1], v[2], v[3]);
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
  const U = comp.material.uniforms;
  for (const p of man.passes || PASSES) {
    const over = { ...base };
    for (const [k, v] of Object.entries(p.over || {})) over[k] = splat(v);
    const val = makeResolver(man, over, "ps"), valVs = makeResolver(man, over, "vs");
    vsUniforms(man).forEach(u => setUniform(U[u.name], u.type, valVs(u.name)));
    man.shader.uniforms.forEach(u => setUniform(U[u.name], u.type, val(u.name)));
    if (U.g_vViewport) U.g_vViewport.value.set(0, 0, 1, 1);      // el vertex shader de CS2 pinta la textura entera
    U.cs2_post.value = p.post;
    U.cs2_ch.value.set(...(p.ch || [0, 1]));
    r.setRenderTarget(comp.rts[p.rt]);
    r.render(comp.scene, comp.cam);
  }
  r.setRenderTarget(prevRT);
  r.toneMapping = prevTM;
  const f = S.finalMat, R = comp.rts;
  if (f) {
    f.map = R.color.texture;
    f.roughnessMap = R.rough.texture;
    f.metalnessMap = (R.metal || R.rough).texture;
    if (R.normal) f.normalMap = R.normal.texture;
    if (R.ao) f.aoMap = R.ao.texture;
    f.needsUpdate = true;
  }
}

// ---------------------------------------------------------------- modelo
// Los guantes vienen con los brazos abiertos (pose de primera persona): se juntan las manos, como en el
// icono del inventario, moviendo cada brazo entero desde su hueso de arriba.
function pairGloves(root) {
  root.updateMatrixWorld(true);
  const bones = {};
  root.traverse(o => { if (o.isBone) bones[o.name.toLowerCase()] = o; });
  const armL = bones.arm_upper_l, armR = bones.arm_upper_r, hL = bones.hand_l, hR = bones.hand_r;
  if (!armL || !armR || !hL || !hR) return;
  const P = o => o.getWorldPosition(new THREE.Vector3());
  const cL = P(hL), cR = P(hR), mid = cL.clone().add(cR).multiplyScalar(.5), dir = cR.clone().sub(cL).normalize();
  const tip = bones.finger_middle_2_l, len = tip ? P(tip).distanceTo(cL) : cL.distanceTo(cR) / 6;
  const move = (arm, from, to) => {
    const w = P(arm).add(to.clone().sub(from));
    arm.position.copy(arm.parent ? arm.parent.worldToLocal(w) : w);
  };
  move(armL, cL, mid.clone().addScaledVector(dir, -len * .5));
  move(armR, cR, mid.clone().addScaledVector(dir, len * .5));
  root.updateMatrixWorld(true);
  // Encuadre: por los huesos de las manos y los dedos (la caja de una malla con esqueleto no sigue a los huesos)
  const box = new THREE.Box3();
  for (const [n, b] of Object.entries(bones)) if (/^(hand|finger)_/.test(n)) box.expandByPoint(P(b));
  root.userData.frameBox = box.expandByScalar(len * .35);
  root.traverse(o => { if (o.isSkinnedMesh) o.frustumCulled = false; });   // su caja no sigue a los huesos
}

// Aspecto como en CS2: colores algo más saturados y el metal más pulido (refleja con más nitidez)
const LOOK = { sat: 1.22, metalGloss: .78, metalBoost: 2.2 };
function skinLook(mat) {
  mat.onBeforeCompile = sh => {
    sh.uniforms.uSat = { value: LOOK.sat };
    sh.uniforms.uMetalGloss = { value: LOOK.metalGloss };
    sh.uniforms.uMetalBoost = { value: LOOK.metalBoost };
    sh.fragmentShader = sh.fragmentShader
      .replace("void main() {", "uniform float uSat, uMetalGloss, uMetalBoost;\nvoid main() {")
      .replace("#include <map_fragment>", `#include <map_fragment>
        { float l = dot(diffuseColor.rgb, vec3(0.2126, 0.7152, 0.0722));
          diffuseColor.rgb = max(mix(vec3(l), diffuseColor.rgb, uSat), 0.0); }`)
      .replace("#include <metalnessmap_fragment>", `#include <metalnessmap_fragment>
        roughnessFactor *= mix(1.0, uMetalGloss, metalnessFactor);
        // En el metal el color es el tinte del reflejo y el que sale del compositor es muy oscuro (un 15-20 %):
        // con eso el Mármol desteñido o los Doppler quedaban apagados. Se aclara solo en las zonas metálicas.
        diffuseColor.rgb = min(diffuseColor.rgb * mix(1.0, uMetalBoost, metalnessFactor), vec3(1.0));`);
  };
  mat.customProgramCacheKey = () => "cs2look";
}

async function loadModel(m) {
  if (fp) fpExit();
  const gltf = await new GLTFLoader().loadAsync(FILE(m.model));
  const root = gltf.scene;
  // En repetición: piezas como el cargador tienen UV fuera de 0–1 y con «clamp» la AO salía en franjas negras.
  // Copia propia porque la caché la comparte el compositor, que pone el modo de cada sampler.
  const rep = tx => { if (!tx) return null; tx = tx.clone(); tx.wrapS = tx.wrapT = THREE.RepeatWrapping; tx.needsUpdate = true; return tx; };
  const [normal, ao] = (await Promise.all([m.final.g_tNormal ? loadTex(m.final.g_tNormal, false) : null, m.final.g_tAmbientOcclusion ? loadTex(m.final.g_tAmbientOcclusion, false) : null])).map(rep);
  const fin = new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 1, metalness: 1, envMapIntensity: 1.25 });
  skinLook(fin);
  if (normal) { fin.normalMap = normal; fin.normalScale = new THREE.Vector2(1, -1); }
  if (ao) { fin.aoMap = ao; fin.aoMapIntensity = 1; }
  const other = new THREE.MeshStandardMaterial({ color: 0x222226, roughness: .6, metalness: .2 });
  // GLTFLoader limpia los nombres (quita los puntos): se comparan igual de limpios, mirando también al padre
  const keep = m.show.map(n => THREE.PropertyBinding.sanitizeNodeName(n));
  const wanted = o => { for (let p = o; p; p = p.parent) if (keep.some(n => p.name === n || p.name.startsWith(n + "_"))) return true; return false; };
  const targets = m.targets || [m.target_material];
  if (m.glove) { fin.normalScale = new THREE.Vector2(1, -1); fin.side = THREE.DoubleSide; }
  // Lente de las miras (AWP, SSG, AUG…): cristal oscuro tratado que refleja; sin ella se veía a través del visor
  const glass = new THREE.MeshPhysicalMaterial({ color: 0x05080c, roughness: .04, metalness: 0, clearcoat: 1, clearcoatRoughness: .03,
    envMapIntensity: 1.6, sheen: 1, sheenColor: new THREE.Color(0x3a1a5a), sheenRoughness: .35, side: THREE.DoubleSide });
  const mats = m.mats || [];
  root.traverse(o => {
    if (!o.isMesh) return;
    const idx = o.material && /^m(\d+)$/.test(o.material.name) ? +o.material.name.slice(1) : -1;
    const name = (mats[idx] || "").toLowerCase();
    const isTarget = targets.includes(idx), isGlass = /shared_scope|lens|glass/.test(name);   // el tubo (p. ej. snip_ssg08_scope) es metal, no cristal
    // Las piezas con otro material del arma también se ven (no las pegatinas, que van aparte)
    o.visible = wanted(o) && (isTarget || (!m.glove && !!name && !/sticker/.test(name)));
    o.material = isTarget ? fin : isGlass ? glass : other;
    if (o.isSkinnedMesh) o.frustumCulled = false;      // su caja es la de la malla sin deformar
  });
  S.group.clear();
  S.group.rotation.set(0, 0, 0);
  S.group.add(root);
  if (m.glove) pairGloves(root);
  frameModel(root);
  S.finalMat = fin;
  S.decoSrc = null;
  applyDeco();
  sttRender(); buildStatTrak(); priceRender();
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
      <button class="v3-pick" id="v3Pick" title="${t("Buscar entre todas las skins (tecla /)", "Search all skins (/ key)")}">
        <span class="v3-pick-img" id="v3PickImg"></span>
        <span class="v3-pick-t"><small id="v3PickW"></small><b id="v3PickN"></b></span>
        <span class="v3-pick-s">🔍 ${t("Buscar skin, pegatina o llavero", "Search skin, sticker or charm")} <kbd>/</kbd></span>
      </button>
      <button class="btn ghost v3-invb" id="v3InvB">${t("Cargar de mi inventario de Steam", "Load from my Steam inventory")}</button>
      <div class="v3-invbox" id="v3InvBox" hidden></div>
      <div class="v3-l">${t("Float (desgaste)", "Float (wear)")} <b id="v3FV"></b><small id="v3FN"></small>
        <input id="v3F" type="range" min="0" max="1" step="0.0001"><div class="v3-chips" id="v3Chips"></div></div>
      <div class="v3-l">${t("Patrón (seed)", "Pattern (seed)")}
        <div class="v3-row"><input id="v3S" type="number" min="0" max="1000" step="1"><button class="btn ghost" id="v3Rand" title="${t("Patrón al azar", "Random pattern")}">🎲</button></div>
        <input id="v3SR" type="range" min="0" max="1000" step="1"></div>
      <div class="v3-row v3-tools">
        <button class="btn ghost" id="v3Rot"></button>
        <button class="btn ghost" id="v3Reset">${t("Vista por defecto", "Default view")}</button>
        <button class="btn ghost" id="v3Png">${t("Captura", "Screenshot")}</button>
        <button class="btn ghost" id="v3Fp">${t("Primera persona", "First person")}</button>
      </div>
      <label class="v3-l v3-res">${t("Luz y reflejos", "Lighting")}<select id="v3Env">${[["mirage", "Mirage"], ["dust2", "Dust II"], ["anubis", "Anubis"], ["inferno", "Inferno"], ["nuke", "Nuke"], ["overpass", "Overpass"], ["vertigo", "Vertigo"], ["train", "Train"], ["italy", "Italy"], ["office", "Office"]].map(([i, n]) => `<option value="map:${i}">${t("Cielo de", "Sky of")} ${n}</option>`).join("")}<option value="sky">${t("Cielo despejado con sol", "Clear sky with sun")}</option><option value="studio">${t("Estudio", "Studio")}</option></select></label>
      <label class="v3-check"><input type="checkbox" id="v3Bg"> ${t("Ver el cielo de fondo", "Show the sky as background")}</label>
      <div class="v3-st" id="v3St"></div>
      <div class="v3-price" id="v3Price"></div>
      <div class="v3-ed" id="v3Ed"></div>
      <label class="v3-l v3-res">${t("Calidad de la textura", "Texture quality")}<select id="v3Res"><option value="1024">1024</option><option value="2048">2048</option><option value="4096">4096</option></select></label>
    </aside>
    <section class="card v3-stage"><canvas id="v3C"></canvas><div class="v3-msg" id="v3Msg"></div><div class="v3-name" id="v3Name"></div>
      <button class="btn v3-insp" id="v3Insp" hidden>${t("Inspeccionar", "Inspect")} <kbd>F</kbd></button>
      <button class="v3-home" id="v3Home" title="${t("Volver a la vista por defecto (tecla Inicio)", "Back to the default view (Home key)")}">⟲ ${t("Vista por defecto", "Default view")}</button>
      <div class="v3-help">${t("Izquierdo: girar · Central: mover · Rueda: acercar · Doble clic: girar sobre ese punto", "Left: rotate · Middle: move · Wheel: zoom · Double-click: orbit that point")}</div></section>
  </div>
  <p class="aim-note">${t("Modelo, texturas y shader salen de tu propia instalación de CS2 (solo se leen) y se guardan en este PC. La skin se pinta con el shader original de CS2 («csgo_customweapon» y, en los guantes, «csgo_customglove»), descompilado y traducido a WebGL; el patrón se reparte con el seed igual que en el juego. La luz y el fondo no son los del inventario del juego.",
    "Model, textures and shader come from your own CS2 install (read only) and are stored on this PC. The skin is painted with CS2's original shader (“csgo_customweapon”, and “csgo_customglove” for gloves), decompiled and translated to WebGL; the pattern is placed with the seed just like the game. Lighting and background are not the in-game inventory ones.")}</p>`;
  initScene($("#v3C"));
  const ws = cat.weapons;
  if (!ws.some(w => w.id === st.weapon) && !extraMode()) st.weapon = (ws.find(w => w.id === "ak47") || ws[0]).id;
  $("#v3Res").value = String(st.res || 2048);
  st.float = st.float ?? .15; st.seed = st.seed ?? 661;
  $("#v3Pick").onclick = dlgOpen;
  fetch("/api/visor3d/skin_img?warm=1").catch(() => {});      // las vistas previas del buscador, por detrás
  const setF = f => { f = Math.min(man ? man.wmax : 1, Math.max(man ? man.wmin : 0, +f)); st.float = +f.toFixed(4); save(); syncF(); schedule(); priceRender(); };
  $("#v3F").oninput = e => setF(e.target.value);
  $("#v3Chips").onclick = e => { const b = e.target.closest("[data-f]"); if (b && b.dataset.f) setF(b.dataset.f); };
  const setS = s => { st.seed = Math.max(0, Math.min(1000, s | 0)); save(); $("#v3S").value = $("#v3SR").value = st.seed; schedule(); };
  $("#v3S").onchange = e => setS(e.target.value);
  $("#v3SR").oninput = e => setS(e.target.value);
  $("#v3Rand").onclick = () => setS(Math.floor(Math.random() * 1001));
  $("#v3Rot").onclick = () => { autoRot = !autoRot; syncAuto(); };
  const home = () => { if (S.group.children[0]) { S.group.rotation.set(0, 0, 0); frameModel(S.group.children[0]); } };
  $("#v3Reset").onclick = home;
  $("#v3Home").onclick = home;
  S.canvas.tabIndex = 0;      // la tecla Inicio funciona con el visor enfocado (tras hacer clic en él)
  S.canvas.addEventListener("keydown", e => { if (e.key === "Home") { e.preventDefault(); home(); } });
  $("#v3Png").onclick = () => {
    const a = document.createElement("a");
    a.href = S.renderer.domElement.toDataURL("image/png");
    a.download = `${(man?.weapon_name || "arma")} - ${(man?.name || "skin")} - ${st.float} - ${st.seed}.png`.replace(/[\\/:*?"<>|]/g, "");
    a.click();
  };
  $("#v3InvB").onclick = invOpen;
  $("#v3Fp").onclick = () => fp ? fpExit() : fpEnter();
  $("#v3Insp").onclick = fpInspect;
  S.canvas.addEventListener("keydown", e => { if (fp && (e.key === "f" || e.key === "F")) { e.preventDefault(); fpInspect(); } if (fp && e.key === "Escape") fpExit(); });
  $("#v3Res").onchange = async () => { st.res = +$("#v3Res").value; save(); if (man) { await buildComposite(man); paint(); } };
  $("#v3Env").value = st.env || "map:mirage";
  $("#v3Bg").checked = st.bg !== false;
  const syncBg = () => { $("#v3Bg").disabled = $("#v3Env").value === "studio"; };
  $("#v3Env").onchange = () => { st.env = $("#v3Env").value; save(); syncBg(); applyEnv(); };
  $("#v3Bg").onchange = () => { st.bg = $("#v3Bg").checked; save(); applyEnv(); };
  syncBg();
  $("#v3S").value = $("#v3SR").value = st.seed;
  syncAuto();
  edInit();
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
  syncMode();
  if (extraMode()) return listExtras(pick);
  pickSync();
  const w = cat.weapons.find(x => x.id === st.weapon);
  if (!w || !pick) return;
  choose(w.skins.some(s => s.kit === st.kit) ? st.kit : (w.skins.find(s => /asiimov|redline|case|oiled/i.test(s.kit)) || w.skins[0]).kit);
}

let hoverT = 0;
const prefetch = (weapon, kit) => post("/api/visor3d/preparar", { weapon, kit, prefetch: true }).catch(() => {});

async function choose(kit) {
  st.kit = kit; save();
  pickSync();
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
    // El mismo archivo de modelo no basta: las skins antiguas (p. ej. el Asiimov) usan la malla «legacy» del arma,
    // con otra disposición de UV, y las nuevas (el Desteñido) la HD. Si se reutilizaba, la skin salía a franjas.
    const sig = x => x && JSON.stringify([x.model, x.show, x.targets || x.target_material, x.final, !!x.glove]);
    const sameModel = sig(man) === sig(m);
    man = m;
    if (!sameModel) await loadModel(m);
    msg(t("Pintando la skin con el shader de CS2…", "Painting the skin with CS2's shader…"));
    await buildComposite(m);
    if (cur !== key) return;
    st.float = Math.min(m.wmax, Math.max(m.wmin, +st.float));
    syncF();
    priceRender();          // con el desgaste ya dentro del rango de esta skin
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

// ---------------------------------------------------------------- pegatinas y llaveros (editor)
// Todas las del juego (/api/visor3d/extras). Las pegatinas se proyectan sobre la superficie del arma como
// calcomanías (se recortan los triángulos que caen dentro de una caja orientada según la superficie); el llavero es
// su modelo 3D colgado del punto elegido. Se guardan por arma en este navegador.
const DECO_MAX = 5;
let extras = null, edTab = "sticker", edSel = -1, placing = false, gridN = 60, imgCache = new Map();
const decoOf = () => { st.deco = st.deco || {}; return st.deco[st.weapon] = st.deco[st.weapon] || { stickers: [], kc: null }; };
const decoAllowed = () => { const w = cat && cat.weapons.find(x => x.id === st.weapon); return !!w && !w.knife && !w.glove; };
const fold = x => String(x || "").toLowerCase().normalize("NFD").replace(/\p{M}/gu, "");
const modelRoot = () => S && S.group.children[0];

// Vértices visibles del arma en coordenadas del modelo (con los huesos aplicados), para proyectar pegatinas
function decoSource() {
  if (S.decoSrc) return S.decoSrc;
  const root = modelRoot(); if (!root) return [];
  root.updateMatrixWorld(true);
  const inv = root.matrixWorld.clone().invert(), v = new THREE.Vector3(), out = [];
  root.traverse(o => {
    if (!o.isMesh || !o.visible || o.userData.deco) return;
    const pa = o.geometry.attributes.position, idx = o.geometry.index;
    if (o.isSkinnedMesh) o.skeleton.update();
    const m = o.matrixWorld.clone().premultiply(inv), pos = new Float32Array(pa.count * 3);
    for (let i = 0; i < pa.count; i++) {
      v.fromBufferAttribute(pa, i);
      if (o.isSkinnedMesh) o.applyBoneTransform(i, v);
      v.applyMatrix4(m); pos[i * 3] = v.x; pos[i * 3 + 1] = v.y; pos[i * 3 + 2] = v.z;
    }
    // 2º juego de UV del modelo: la proyección lateral del arma donde CS2 coloca las pegatinas (StickerMarkup)
    const uv = o.geometry.attributes.uv1;
    out.push({ pos, index: idx ? idx.array : null, count: idx ? idx.count : pa.count, name: o.name,
               uv: o.material === S.finalMat && uv ? uv.array : null });
  });
  const box = new THREE.Box3();
  for (const s of out) for (let i = 0; i < s.pos.length; i += 3) box.expandByPoint(v.set(s.pos[i], s.pos[i + 1], s.pos[i + 2]));
  out.span = box.getSize(new THREE.Vector3()).length();
  return S.decoSrc = out;
}

// Tamaño de las pegatinas como en el juego: el modelo trae sus ranuras (StickerMarkup) con un «Scale» y la pegatina
// mide 1/Scale del espacio de pegatinas del arma (su 2º juego de UV). Para pasarlo a centímetros se mira cuánto mundo ocupa una unidad
// de UV alrededor del punto (área de los triángulos en el mundo frente a su área en UV).
function uvDensity(c, r) {
  let wA = 0, uA = 0;
  const a = new THREE.Vector3(), b = new THREE.Vector3(), d = new THREE.Vector3();
  for (const s of decoSource()) {
    if (!s.uv) continue;
    const { pos, index, count, uv } = s;
    for (let t3 = 0; t3 < count; t3 += 3) {
      const i0 = index ? index[t3] : t3, i1 = index ? index[t3 + 1] : t3 + 1, i2 = index ? index[t3 + 2] : t3 + 2;
      a.fromArray(pos, i0 * 3);
      if (a.distanceToSquared(c) > r * r) continue;
      b.fromArray(pos, i1 * 3).sub(a); d.fromArray(pos, i2 * 3).sub(a);
      const w = b.cross(d).length() / 2;
      const u = Math.abs((uv[i1 * 2] - uv[i0 * 2]) * (uv[i2 * 2 + 1] - uv[i0 * 2 + 1]) - (uv[i2 * 2] - uv[i0 * 2]) * (uv[i1 * 2 + 1] - uv[i0 * 2 + 1])) / 2;
      if (u > 1e-9 && w > 0) { wA += w; uA += u; }
    }
  }
  return uA > 0 ? Math.sqrt(wA / uA) : 0;   // metros por unidad de UV
}
function stickerSize(it) {
  const src = decoSource(), c = new THREE.Vector3().fromArray(it.p);
  const legacy = src.some(s => s.uv && /legacy/i.test(s.name));
  const sl = (S.slots || []).filter(x => x.legacy === legacy);
  const scale = sl.length ? sl.map(x => x.scale).sort((x, y) => x - y)[sl.length >> 1] : 0;
  let dens = 0;
  for (const r of [.03, .06, .12]) { dens = uvDensity(c, r * (src.span || 1)); if (dens) break; }
  return scale && dens ? dens / scale : (src.span || 1) * .055;
}

function decalGeometry(c, n, rot, size) {
  const src = decoSource();
  n = n.clone().normalize();
  const up = Math.abs(n.y) < .95 ? new THREE.Vector3(0, 1, 0) : new THREE.Vector3(1, 0, 0);
  const xa = new THREE.Vector3().crossVectors(up, n).normalize(), ya = new THREE.Vector3().crossVectors(n, xa);
  xa.applyAxisAngle(n, rot); ya.applyAxisAngle(n, rot);
  const depth = size * .45, lift = size * .004;
  const P = [], UV = [], a = new THREE.Vector3(), b = new THREE.Vector3(), d = new THREE.Vector3(), fn = new THREE.Vector3();
  const toLocal = (pos, i) => { a.set(pos[i * 3] - c.x, pos[i * 3 + 1] - c.y, pos[i * 3 + 2] - c.z); return [a.dot(xa) / size, a.dot(ya) / size, a.dot(n) / depth]; };
  const clip = (poly, ax, sgn) => {   // Sutherland–Hodgman contra el plano sgn·x[ax] <= .5
    const out = [];
    for (let i = 0; i < poly.length; i++) {
      const p = poly[i], q = poly[(i + 1) % poly.length], dp = sgn * p[ax] - .5, dq = sgn * q[ax] - .5;
      if (dp <= 0) out.push(p);
      if ((dp < 0) !== (dq < 0) && dp !== dq) { const tt = dp / (dp - dq); out.push(p.map((x, k) => x + (q[k] - x) * tt)); }
    }
    return out;
  };
  for (const s of src) {
    const { pos, index, count } = s;
    for (let t3 = 0; t3 < count; t3 += 3) {
      const i0 = index ? index[t3] : t3, i1 = index ? index[t3 + 1] : t3 + 1, i2 = index ? index[t3 + 2] : t3 + 2;
      const l0 = toLocal(pos, i0), l1 = toLocal(pos, i1), l2 = toLocal(pos, i2);
      let out = false;
      for (let k = 0; k < 3 && !out; k++) out = (l0[k] > .5 && l1[k] > .5 && l2[k] > .5) || (l0[k] < -.5 && l1[k] < -.5 && l2[k] < -.5);
      if (out) continue;
      a.fromArray(pos, i0 * 3); b.fromArray(pos, i1 * 3).sub(a); d.fromArray(pos, i2 * 3).sub(a);
      fn.crossVectors(b, d);
      if (fn.lengthSq() === 0 || fn.normalize().dot(n) < .2) continue;   // solo la cara que mira al proyector
      let poly = [l0, l1, l2];
      for (let k = 0; k < 3 && poly.length; k++) { poly = clip(poly, k, 1); if (poly.length) poly = clip(poly, k, -1); }
      for (let k = 1; k + 1 < poly.length; k++) for (const q of [poly[0], poly[k], poly[k + 1]]) {
        const w = c.clone().addScaledVector(xa, q[0] * size).addScaledVector(ya, q[1] * size).addScaledVector(n, q[2] * depth + lift);
        P.push(w.x, w.y, w.z); UV.push(q[0] + .5, q[1] + .5);
      }
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(P, 3));
  g.setAttribute("uv", new THREE.Float32BufferAttribute(UV, 2));
  g.computeVertexNormals();
  return g;
}

const texLoader = new THREE.TextureLoader();
function stickerTex(rel) {
  if (!imgCache.has(rel)) {
    const tx = texLoader.load(FILE(rel)); tx.colorSpace = THREE.SRGBColorSpace; tx.anisotropy = 8;
    imgCache.set(rel, tx);
  }
  return imgCache.get(rel);
}
// Material de la pegatina como el de CS2 (shader csgo_weapon_sticker, /api/visor3d/pegatina): textura de color, máscara de
// efectos (R: cuánto holo/metal/purpurina, G: desplazamiento del espectro, que dibuja las ondas de color) y el espectro
// del holo, que se recorre según el ángulo de la vista. Si no se puede leer, se usa el icono con un acabado neutro.
const stickerFx = new Map();
function stickerInfo(id) {
  if (!stickerFx.has(id)) stickerFx.set(id, fetch(`/api/visor3d/pegatina?id=${id}`).then(r => r.json()).catch(() => ({ ok: false })));
  return stickerFx.get(id);
}
const linTex = rel => { const tx = texLoader.load(FILE(rel)); tx.colorSpace = THREE.NoColorSpace; tx.anisotropy = 8; return tx; };
function stickerMat(it, fx) {
  const ok = fx && fx.ok && fx.color;
  const holo = ok && fx.holo && fx.mask && fx.spectrum, glit = ok && fx.glitter && !!fx.mask, metal = ok && fx.metal;
  const m = new THREE.MeshStandardMaterial({
    map: stickerTex(ok ? fx.color : it.img), transparent: true, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -4, polygonOffsetUnits: -4,
    metalness: 0, roughness: ok && fx.paper ? .55 : .42, envMapIntensity: 1.3 });
  m.userData.wear = { value: it.wear || 0 };
  const mask = ok && fx.mask ? linTex(fx.mask) : white;
  const spec = holo ? stickerTex(fx.spectrum) : white;
  const nrm = ok && fx.normal ? linTex(fx.normal) : white;
  const scr = ok && fx.scratches ? linTex(fx.scratches) : white;
  // purpurina: la textura de normales de los destellos se repite por la pegatina; el juego la lee con y sin filtrar
  let gn = white, gnp = white;
  if (glit && fx.glitnrm) {
    gn = linTex(fx.glitnrm); gn.wrapS = gn.wrapT = THREE.RepeatWrapping;
    gnp = gn.clone(); gnp.magFilter = gnp.minFilter = THREE.NearestFilter; gnp.generateMipmaps = false; gnp.needsUpdate = true;
  }
  if (holo) { spec.wrapS = THREE.RepeatWrapping; spec.wrapT = fx.clampv ? THREE.ClampToEdgeWrapping : THREE.RepeatWrapping; }
  const tint = ok && fx.tint ? fx.tint : [1, 1, 1], wb = ok && fx.wbias ? fx.wbias : [1, 1];
  m.onBeforeCompile = sh => {
    Object.assign(sh.uniforms, { uWear: m.userData.wear, tFxMask: { value: mask }, tSpec: { value: spec }, tNrm: { value: nrm },
      tScr: { value: scr }, tGlit: { value: gn }, tGlitP: { value: gnp },
      uHolo: { value: holo ? 1 : 0 }, uGlit: { value: glit && gn !== white ? 1 : 0 }, uMetal: { value: metal ? 1 : 0 },
      uNrm: { value: nrm === white ? 0 : 1 }, uBoost: { value: ok ? fx.boost || 1 : 1 },
      uFoil: { value: ok && fx.foil ? 1 : 0 }, uSelf: { value: ok && fx.selfillum ? 1 : 0 }, uPBR: { value: ok && fx.pbr ? 1 : 0 },
      uPaper: { value: ok && fx.paper ? 1 : 0 }, uKeepR: { value: ok && fx.keeprough ? 1 : 0 },
      uCBoost: { value: ok ? fx.cboost || 1 : 1 }, uGScale: { value: ok ? fx.glitscale || 1 : 1 },
      uScrW: { value: ok && fx.scrw != null ? fx.scrw : 1 }, uTint: { value: new THREE.Vector3(...tint) },
      uWB: { value: new THREE.Vector2(wb[0], wb[1]) }, uFx: { value: ok ? 1 : 0 } });
    sh.fragmentShader = `uniform float uWear, uHolo, uGlit, uMetal, uBoost, uNrm, uFoil, uSelf, uPBR, uPaper, uKeepR, uCBoost, uGScale, uScrW, uFx;
uniform vec3 uTint; uniform vec2 uWB;
uniform sampler2D tFxMask, tSpec, tNrm, tScr, tGlit, tGlitP;
vec4 fxm, nrt; float rawA; vec3 gT, gB;
const vec3 LW = vec3(.2125, .7154, .0721);
// normal octaédrica (como la decodifica CS2)
vec3 octN(vec2 e) { float a = e.x + e.y - 1.0039216, b = e.x - e.y; return normalize(vec3(a, b, 1.0 - abs(a) - abs(b))); }
// «niveles de albedo» de CS2: lleva el color a un rango físico (mínimo L.x, máximo L.z, curva L.y); base = negro de referencia
vec3 levels(vec3 c, vec3 L, float base, float boost) {
  float lum = dot(clamp(c * boost, 0.0, 1.0), LW);
  vec3 n = normalize(max(vec3(.0003), c)) * 1.06;
  vec3 x = max(n * base * 1.732 / length(n) / dot(n, LW), n * mix(L.x, L.z, clamp(pow(max(c.r, max(c.g, c.b)) * boost, L.y), 0.0, 1.0)));
  x = mix(x, min(vec3(L.z), x + lum), max(0.0, boost - 1.0) / 63.0);
  return mix(vec3(base), x, pow(smoothstep(.0003, base, lum), .5));
}
// destellos de la purpurina para una normal de la textura (fórmula del shader del juego)
vec3 sparkle(vec3 V, vec3 gn, vec3 N) {
  vec3 s = sin(reflect(V, normalize(gT * gn.x + gB * gn.y + N * gn.z)) * 12.0);
  vec3 h = max(vec3(0.0), s - vec3(.99)) * 100.0;
  return vec3(pow(dot(clamp(-s, 0.0, 1.0), LW), 4.0)) + vec3(dot(clamp(vec3(.15) - s, 0.0, 1.0), LW) * .25) + (h + pow(h.yzx, vec3(4.0))) * 3.0;
}
` + sh.fragmentShader.replace("#include <map_fragment>", `#include <map_fragment>
      fxm = texture2D(tFxMask, vMapUv);
      rawA = diffuseColor.a;
      // el alfa de la textura es solo la silueta: el juego la usa como saturate(A · 12,75), así que media pegatina con
      // alfa 0,1–0,8 (las firmas nuevas) se ve entera
      diffuseColor.a = clamp(rawA * 12.75, 0.0, 1.0);
      // ejes de la superficie (las calcomanías no traen tangentes): de las derivadas de la posición y de la UV
      {
        vec3 q0 = dFdx(-vViewPosition), q1 = dFdy(-vViewPosition), N0 = normalize(cross(dFdx(vViewPosition), dFdy(vViewPosition)));
        vec2 st0 = dFdx(vMapUv), st1 = dFdy(vMapUv);
        vec3 q1p = cross(q1, N0), q0p = cross(N0, q0);
        gT = q1p * st0.x + q0p * st1.x; gB = q1p * st0.y + q0p * st1.y;
        float det = max(dot(gT, gT), dot(gB, gB)), sc = det > 0.0 ? inversesqrt(det) : 0.0;
        gT *= sc; gB *= sc;
        // grosor: el juego repite la silueta un poco desplazada según la vista (al 70 %), y el borde parece tener canto
        if (uFx > 0.0) {
          vec3 V0 = normalize(vViewPosition);
          vec2 off = vec2(dot(V0, normalize(gT)), dot(V0, normalize(gB))) * .01;
          float a2 = clamp(texture2D(map, clamp(vMapUv - off, 0.0, 1.0)).a * 12.75, 0.0, 1.0) * .7;
          diffuseColor.a = max(diffuseColor.a, a2);
        }
      }`)
      .replace("#include <metalnessmap_fragment>", `#include <metalnessmap_fragment>
      metalnessFactor = uMetal;`)
      .replace("#include <normal_fragment_maps>", `#include <normal_fragment_maps>
      nrt = texture2D(tNrm, vMapUv);
      if (uNrm > 0.0) {   // relieve de la pegatina (g_tNormalRoughnessSticker0: normal en RG, rugosidad en B)
        vec3 tn = octN(nrt.xy); tn.y = -tn.y;
        if (dot(gT, gT) > 0.0) normal = normalize(mat3(gT, gB, normal) * tn);
        // rugosidad: el papel queda mate y el metal con brillo suave
        roughnessFactor = uMetal > 0.0 ? .28 : clamp(.6 * nrt.z * nrt.z, .12, 1.0);
      }`)
      .replace("#include <emissivemap_fragment>", `#include <emissivemap_fragment>
      if (uFx > 0.0) {
        vec3 V = normalize(vViewPosition);
        float ang = dot(normal, V);
        vec3 C = diffuseColor.rgb;
        // cuánto metal: 1 en las metálicas; la purpurina pone la mitad donde está (1 − A de la máscara);
        // las reflectantes («foil») usan esa misma zona como metal
        float g = 1.0 - fxm.a, M = uMetal;
        vec3 glc = vec3(0.0);
        if (uGlit > 0.0 && g > 0.0) {
          vec2 gu = vMapUv * 2.5 * uGScale;
          vec4 g1 = texture2D(tGlitP, gu), g2 = texture2D(tGlit, gu + 1.25 * uGScale);
          vec3 n1 = octN(g1.xy); n1 *= n1.z;
          vec3 n2 = octN(g2.xy);
          vec3 fit = uPBR > 0.0 ? levels(C, vec3(.045, .4, 1.15), .045, 1.0) : C;
          glc = max(sparkle(V, n1, normal) * g1.a, sparkle(V, n2, normal) * g2.a) * fit * uBoost * g;
          M = max(M, g * .5);
        }
        if (uFoil > 0.0) M = max(M, g);
        // color como el juego: niveles de albedo (los de metal donde hay metal: más claro, o el oscuro si el color es oscuro)
        float lum = dot(clamp(C * uCBoost, 0.0, 1.0), LW);
        vec3 tint = mix(vec3(1.0), uTint, M);
        if (uPBR > 0.0) {
          vec3 L = mix(vec3(.045, .4, 1.15), mix(vec3(.45, .4, 1.08), vec3(.1, .4, 1.08), smoothstep(.55, .0156, lum)), M);
          C = levels(C * tint, L, mix(.045, .1, M), uCBoost);
        } else if (uMetal > 0.0) C *= uTint;
        diffuseColor.rgb = C;
        if (uSelf > 0.0) totalEmissiveRadiance += C * nrt.a * 2.0;   // partes que brillan solas (A del mapa de relieve)
        // Holográfica (R de la máscara = cuánto holo; espectro en G + vista, fila B; niveles del holo; ahí deja de ser metal)
        if (uHolo > 0.0 && fxm.r > 0.0) {
          vec3 Ld = normalize(vec3(.35, .55, .75));
          // (1 − B: three.js carga las texturas giradas en vertical y el juego cuenta la fila desde arriba)
          vec3 c = texture2D(tSpec, vec2(fxm.g + ang + dot(V, Ld), 1.0 - fxm.b)).rgb;
          diffuseColor.rgb = mix(diffuseColor.rgb, levels(c, vec3(.05, .35, 1.15), .05, uBoost), fxm.r);
          M *= 1.0 - fxm.r;
        }
        metalnessFactor = M;
        // desgaste como el juego: la textura de arañazos decide qué se va antes; la tinta fina se va primero; el papel
        // rascado se aclara, y todo pierde algo de color y se vuelve mate
        if (uWear > 0.0) {
          float w = clamp(uWear, 0.0, 1.0);
          float s1 = 1.0 - min(uScrW, texture2D(tScr, vMapUv).r), s2 = mix(s1, s1 * .5, w);
          float bias = uPaper > 0.0 ? .5 : (uWB.y * (uWB.y > 0.0 ? .5 : .25) + .5) * .5;
          float e = clamp(w - pow(clamp((rawA - .0784) * 1.0851, 0.0, 1.0), uWB.x * uWB.x), 0.0, 1.0);
          if (uPaper > 0.0) { float c = clamp(e * 2.0, 0.0, 1.0) + uWB.y * w;
            diffuseColor.rgb = mix(vec3(mix(.7, .2 + .4 * s2, w)), diffuseColor.rgb, smoothstep(c, c + .1, s2)); }
          diffuseColor.rgb = mix(diffuseColor.rgb, diffuseColor.rgb * s2, w * .3);
          float f = clamp(e * (1.0 + bias) - bias, 0.0, 1.0);
          diffuseColor.a *= smoothstep(f, f + .1, s2);
          if (uMetal == 0.0 && uKeepR == 0.0) roughnessFactor = mix(roughnessFactor, .8, step(s2, smoothstep(0.0, .35, w)));
        }
        // los destellos los ilumina la luz difusa (en el juego se suman a la difusa): aquí, al color, compensando el metal
        diffuseColor.rgb += glc / max(.3, 1.0 - metalnessFactor);
      }`);
  };
  m.customProgramCacheKey = () => "st10";
  return m;
}

async function stickerImgs(kind, ids) {
  const need = ids.filter(i => !imgCache.has(kind + i));
  if (need.length) {
    const r = await fetch(`/api/visor3d/extras/img?kind=${kind}&ids=${need.join(",")}${EN ? "&lang=en" : ""}`).then(r => r.json()).catch(() => ({}));
    for (const i of need) imgCache.set(kind + i, r[i] || "");
  }
  return Object.fromEntries(ids.map(i => [i, imgCache.get(kind + i)]));
}

const buildSeq = new WeakMap();
async function buildSticker(it) {
  const root = modelRoot(); if (!root) return;
  const seq = (buildSeq.get(it) || 0) + 1;   // solo cuenta la última llamada (los controles la repiten mucho)
  buildSeq.set(it, seq);
  const fx = it.img && it.p ? await stickerInfo(it.id) : null;
  if (seq !== buildSeq.get(it) || modelRoot() !== root) return;
  const old = it.obj && it.obj.material;
  if (it.obj) { it.obj.geometry.dispose(); it.obj.parent && it.obj.parent.remove(it.obj); it.obj = null; }
  if (!it.img || !it.p || !decoOf().stickers.includes(it)) return;     // quitada mientras se preparaba
  const g = decalGeometry(new THREE.Vector3().fromArray(it.p), new THREE.Vector3().fromArray(it.n), (it.rot || 0) * Math.PI / 180, stickerSize(it));   // tamaño del juego (no se puede cambiar)
  const mesh = new THREE.Mesh(g, old || stickerMat(it, fx));
  mesh.userData.deco = true; mesh.userData.sticker = true; mesh.renderOrder = 2;
  root.add(mesh);
  Object.defineProperty(it, "obj", { value: mesh, writable: true, enumerable: false, configurable: true });
}

async function buildKeychain(kc) {
  const root = modelRoot();
  if (S.kc) { S.kc.parent && S.kc.parent.remove(S.kc); S.kc = null; }
  if (!root || !kc || !kc.p) return;
  const r = await fetch(`/api/visor3d/llavero?id=${kc.id}`).then(r => r.json()).catch(() => ({}));
  if (!r.ok) { msg(t("No se pudo cargar el llavero: ", "Could not load the charm: ") + (r.error || ""), true); setTimeout(() => msg(""), 3000); return; }
  const g = await new GLTFLoader().loadAsync(FILE(r.file));
  if (decoOf().kc !== kc || modelRoot() !== root) return;
  const o = g.scene;
  o.traverse(x => { if (x.isMesh) { x.userData.deco = true; x.frustumCulled = false; if (x.material) x.material.envMapIntensity = 1.1; } });
  o.position.fromArray(kc.p);
  if (S.kc) S.kc.parent && S.kc.parent.remove(S.kc);
  root.add(o); S.kc = o;
}

// ---------------------------------------------------------------- tu inventario de Steam
// Las armas de tu inventario público con sus datos exactos (el «certificado» que usa «Inspeccionar en el juego»):
// float, patrón, StatTrak, pegatinas en su ranura con su desplazamiento, giro y desgaste, y el llavero.
let invData = null;
const fmtEur = v => v.toLocaleString(EN ? "en-GB" : "es-ES", { style: "currency", currency: "EUR" });
async function invOpen() {
  const box = $("#v3InvBox"); if (!box) return;
  if (!box.hidden) { box.hidden = true; return; }
  box.hidden = false;
  if (!invData) {
    box.innerHTML = `<div class="muted">${t("Leyendo tu inventario de Steam…", "Reading your Steam inventory…")}</div>`;
    const r = await fetch("/api/visor3d/inventario" + (EN ? "?lang=en" : "")).then(r => r.json()).catch(e => ({ ok: false, error: String(e) }));
    if (!r.ok) { box.innerHTML = `<div class="muted">${esc(r.error || t("No se pudo leer el inventario", "Could not read the inventory"))}</div>`; return; }
    invData = r.items;
    // Las skins de tu inventario se van preparando por detrás (la cola atiende antes lo último pedido)
    for (const x of [...invData].reverse()) if (x.kit) prefetch(x.weapon, x.kit);
  }
  box.innerHTML = `<input id="v3InvQ" type="search" placeholder="${t("Buscar en tu inventario…", "Search your inventory…")}" autocomplete="off"><div class="v3-inv" id="v3InvL"></div>`;
  const draw = () => {
    const words = fold($("#v3InvQ").value).split(/\s+/).filter(Boolean);
    const items = invData.filter(x => words.every(w => fold(x.label + " " + (x.name || "")).includes(w)));
    $("#v3InvL").innerHTML = items.map(x => `<button class="v3-invit" data-i="${invData.indexOf(x)}" style="--rc:${x.color || "#888"}">
      ${x.icon ? `<img src="https://community.cloudflare.steamstatic.com/economy/image/${x.icon}/96fx72f" alt="" loading="lazy">` : "<i></i>"}
      <span><b>${esc(x.label)}</b>${x.name ? `<small>“${esc(x.name)}”</small>` : ""}
      <small>${x.wear != null ? `Float ${x.wear.toFixed(4)} · ${t("patrón", "pattern")} ${x.seed}` : ""}${x.stattrak != null ? ` · StatTrak ${x.stattrak}` : ""}${x.stickers.length ? ` · ${x.stickers.length} ${x.stickers.length === 1 ? t("pegatina", "sticker") : t("pegatinas", "stickers")}` : ""}${x.keychains.length ? ` · ${t("llavero", "charm")}` : ""}</small></span>
      <em>${x.eur != null ? fmtEur(x.eur) : ""}</em></button>`).join("") || `<div class="muted">${t("Nada", "Nothing")}</div>`;
  };
  $("#v3InvQ").oninput = draw; draw();
  $("#v3InvL").onclick = e => { const b = e.target.closest("[data-i]"); if (b) invLoad(invData[+b.dataset.i]); };
}
async function invLoad(x) {
  if (!extras) extras = await fetch("/api/visor3d/extras" + (EN ? "?lang=en" : "")).then(r => r.json()).catch(() => null);
  const sk = new Map((extras && extras.stickers || []).map(s => [s.id, s])), kcs = new Map((extras && extras.keychains || []).map(s => [s.id, s]));
  const imgs = x.stickers.length ? await stickerImgs("sticker", x.stickers.map(s => s.id)) : {};
  const kimg = x.keychains.length ? await stickerImgs("keychain", [x.keychains[0].id]) : {};
  if (fp) fpExit();
  const sameWeapon = st.weapon === x.weapon && !!modelRoot();
  st.weapon = x.weapon;
  if (x.kit) st.kit = x.kit;
  if (x.wear != null) st.float = +x.wear.toFixed(4);
  st.seed = x.seed | 0;
  st.statt = st.statt || {};
  if (x.stattrak != null) st.statt[x.weapon] = x.stattrak; else delete st.statt[x.weapon];
  st.deco = st.deco || {};
  st.deco[x.weapon] = {
    stickers: x.stickers.map(s => {
      const d = sk.get(s.id) || {};
      return { id: s.id, name: d.name || "?", mat: d.mat, color: d.color, img: imgs[s.id] || "", p: null, n: null,
               rot: s.rot || 0, wear: s.wear || 0, slot: s.slot, ox: s.ox || 0, oy: s.oy || 0 };
    }),
    kc: x.keychains.length ? (() => { const k = x.keychains[0], d = kcs.get(k.id) || {};
      return { id: k.id, name: d.name || "?", color: d.color, img: kimg[k.id] || "", p: null, at: [k.ox, k.oy, k.oz] }; })() : null };
  save();
  $("#v3InvBox").hidden = true;
  $("#v3S").value = $("#v3SR").value = st.seed;
  edSel = -1; placing = false;
  listSkins(true);
  if (sameWeapon) applyDeco();     // el mismo modelo no se vuelve a cargar: las pegatinas nuevas se ponen aquí
}
// Pegatina del inventario: su ranura (StickerMarkup del arma) más el desplazamiento del objeto, en la proyección
// lateral del arma (2º juego de UV; las ranuras cuentan desde el centro: UV − 0,5). Se busca el triángulo con esa UV.
function placeFromSlot(it) {
  const src = decoSource(), legacy = src.some(s => s.uv && /legacy/i.test(s.name));
  const sl = (S.slots || []).filter(x => x.legacy === legacy);
  const slot = sl.find(x => x.index === it.slot) || sl[it.slot];
  if (!slot) return false;
  const tu = slot.offset[0] + (it.ox || 0) + .5, tv = slot.offset[1] + (it.oy || 0) + .5;
  const A = new THREE.Vector3(), B = new THREE.Vector3(), C = new THREE.Vector3(), box = new THREE.Box3();
  for (const s of src) for (let i = 0; i < s.pos.length; i += 3) box.expandByPoint(A.set(s.pos[i], s.pos[i + 1], s.pos[i + 2]));
  const ctr = box.getCenter(new THREE.Vector3());
  for (const s of src) {
    if (!s.uv) continue;
    const U = s.uv, P = s.pos, I = s.index;
    for (let k = 0; k < s.count; k += 3) {
      const ia = I ? I[k] : k, ib = I ? I[k + 1] : k + 1, ic = I ? I[k + 2] : k + 2;
      const ax = U[ia * 2], ay = U[ia * 2 + 1], bx = U[ib * 2], by = U[ib * 2 + 1], cx = U[ic * 2], cy = U[ic * 2 + 1];
      const d = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy);
      if (Math.abs(d) < 1e-12) continue;
      const l1 = ((by - cy) * (tu - cx) + (cx - bx) * (tv - cy)) / d, l2 = ((cy - ay) * (tu - cx) + (ax - cx) * (tv - cy)) / d, l3 = 1 - l1 - l2;
      if (l1 < 0 || l2 < 0 || l3 < 0) continue;
      A.fromArray(P, ia * 3); B.fromArray(P, ib * 3); C.fromArray(P, ic * 3);
      const p = A.clone().multiplyScalar(l1).addScaledVector(B, l2).addScaledVector(C, l3);
      const n = B.clone().sub(A).cross(C.clone().sub(A)).normalize();
      if (n.dot(p.clone().sub(ctr)) < 0) n.negate();
      it.p = p.toArray(); it.n = n.toArray(); it.rot = (slot.rot || 0) + (it.rot || 0);
      delete it.slot;
      return true;
    }
  }
  return false;
}
// Llavero del inventario: su posición viene en pulgadas en el espacio del modelo (el de las zonas KeychainMarkup),
// con los ejes del juego: X adelante, Y a un lado, Z arriba → en el visor z, x, y
function placeKc(kc) {
  const [x, y, z] = kc.at;
  kc.p = [y * .0254, z * .0254, x * .0254]; delete kc.at;
  return true;
}

// ---------------------------------------------------------------- precio orientativo
let priceT = 0;
function priceRender() { clearTimeout(priceT); priceT = setTimeout(priceNow, 400); }
async function priceNow() {
  const box = $("#v3Price"); if (!box) return;
  const w = cat && cat.weapons.find(x => x.id === st.weapon);
  if (!w || extraMode()) { box.innerHTML = ""; box.dataset.key = ""; return; }
  const d = decoAllowed() ? decoOf() : { stickers: [], kc: null };
  const q = new URLSearchParams({ weapon: st.weapon, kit: st.kit || "", wear: st.float, st: sttVal() != null ? "1" : "0",
                                  stickers: d.stickers.map(s => s.id).join(",") });
  if (d.kc) q.set("kc", d.kc.id);
  const key = q.toString(); if (box.dataset.key === key) return; box.dataset.key = key;
  const head = `${t("Precio orientativo", "Estimated price")}`;
  box.innerHTML = `<div class="v3-l">${head}<small>${t("Buscando…", "Looking up…")}</small></div>`;
  const r = await fetch("/api/visor3d/precio?" + key).then(r => r.json()).catch(() => ({}));
  if (box.dataset.key !== key) return;
  if (!r.ok) { box.innerHTML = `<div class="v3-l">${head}<small>${esc(r.error || t("Sin conexión con CSFloat", "No connection to CSFloat"))}</small></div>`; return; }
  const row = (n, v) => `<div class="v3-pr"><span>${esc(n)}</span><b>${v != null ? fmtEur(v) : "—"}</b></div>`;
  const tot = r.total != null ? fmtEur(r.total) : t("sin precio", "no price");
  const why = r.no_st ? t("Esta skin no existe en StatTrak™: es el precio de la normal. ", "This skin has no StatTrak™ version: normal price shown. ")
    : r.item.eur == null ? t("Nadie la vende ahora en CSFloat con ese desgaste. ", "Nobody sells it on CSFloat with that wear right now. ") : "";
  box.innerHTML = `<div class="v3-l">${head} <b class="v3-prt">${tot}</b>
    <small>${why}${t("Lo más barato publicado en CSFloat. Las pegatinas y el llavero puestos casi nunca suman su precio entero.", "Cheapest CSFloat listing. Applied stickers and charms rarely add their full price.")}</small></div>
    ${row(r.item.name, r.item.eur)}${r.stickers.map(s => row(s.name, s.eur)).join("")}${r.keychain ? row(r.keychain.name, r.keychain.eur) : ""}`;
}

// ---------------------------------------------------------------- primera persona con la animación de inspeccionar
// El juego anima la inspección con un clip (grafo «viewmodel_inspects») que mueve dos esqueletos: el de los brazos
// (viewmodel) y el del arma, con los mismos nombres de hueso que sus modelos. Aquí se cargan el clip, unos brazos con
// guantes y se copia cada fotograma la posición de cada hueso del clip a los huesos del arma y de los brazos.
let fp = null;
const _fm = new THREE.Matrix4();
async function fpEnter() {
  const root = modelRoot(), w = cat && cat.weapons.find(x => x.id === st.weapon);
  if (!root || !w || w.glove || extraMode()) { { msg(t("La primera persona es para armas y cuchillos.", "First person is for weapons and knives."), true); setTimeout(() => msg(""), 3000); }; return; }
  msg(t("Preparando la primera persona…", "Preparing first person…"));
  const r = await fetch(`/api/visor3d/inspeccion?weapon=${encodeURIComponent(st.weapon)}`).then(r => r.json()).catch(() => ({}));
  if (!r.ok) { msg(t("No se pudo: ", "Could not: ") + (r.error || ""), true); setTimeout(() => msg(""), 3500); return; }
  const L = new GLTFLoader();
  const [cg, ag] = await Promise.all([L.loadAsync(FILE(r.clip)), L.loadAsync(FILE(r.arms))]);
  if (modelRoot() !== root || fp) { msg(""); return; }
  msg("");
  const rig = cg.scene, arms = ag.scene, by = {};
  rig.traverse(o => { by[o.name] = o; if (o.isMesh) o.visible = false; });
  // de los guantes solo la malla de primera persona («viewmodel»)
  arms.traverse(o => { if (o.isMesh) { o.visible = /viewmodel/i.test(o.name + " " + (o.parent ? o.parent.name : "")); o.frustumCulled = false; if (o.material) o.material.envMapIntensity = 1.1; } });
  const holder = new THREE.Group(); holder.add(rig, arms); S.scene.add(holder);
  const saved = new Map(); root.traverse(o => { if (o.isBone) saved.set(o, [o.position.clone(), o.quaternion.clone(), o.scale.clone()]); });
  const rot = S.group.rotation.y;
  S.group.rotation.y = 0; S.group.updateMatrixWorld(true);
  // lo que va suelto sobre el arma (pegatinas, llavero) pasa a ir pegado a su hueso para seguir la animación
  let wo = null; root.traverse(o => { if (!wo && o.isBone && o.name === "weapon_offset") wo = o; });
  const loose = root.children.filter(o => o.userData.deco || o === S.kc);
  if (wo) loose.forEach(o => wo.attach(o));
  const drive = [];
  const add = o => { if (o.isBone && by[o.name] && by[o.name] !== o) drive.push([o, by[o.name]]); };
  arms.traverse(add); root.traverse(add);
  const mixer = new THREE.AnimationMixer(rig), action = mixer.clipAction(cg.animations[0]);
  action.setLoop(THREE.LoopOnce, 1); action.clampWhenFinished = true; action.play(); action.paused = true;
  const rm = by.root_motion ? by.root_motion.quaternion.clone() : new THREE.Quaternion();
  const cam = S.camera;
  fp = { holder, root, saved, loose, drive, mixer, wpn: by.wpn, wroot: by.weapon, action, last: performance.now(), rot, auto: autoRot, bg: st.bg,
         cam: { fov: cam.fov, near: cam.near, far: cam.far, up: cam.up.clone(), pos: cam.position.clone(), tgt: S.controls.target.clone() } };
  autoRot = false; syncAuto();
  S.controls.enabled = false;
  // Cámara como la del juego: en el origen del viewmodel mirando hacia delante (+X en los ejes del juego), con el FOV
  // del arma (viewmodel_fov 68, horizontal en 4:3) y su desplazamiento por defecto (viewmodel_offset 1, 1, −1)
  const fwd = new THREE.Vector3(1, 0, 0).applyQuaternion(rm), up = new THREE.Vector3(0, 0, 1).applyQuaternion(rm), left = new THREE.Vector3(0, 1, 0).applyQuaternion(rm);
  const off = new THREE.Vector3().addScaledVector(left, 1).addScaledVector(fwd, -1).addScaledVector(up, 1).multiplyScalar(.0254);
  cam.fov = 2 * Math.atan(Math.tan(THREE.MathUtils.degToRad(34)) * .75) * 180 / Math.PI;
  cam.near = .005; cam.far = 200; cam.up.copy(up);
  cam.position.copy(off); cam.lookAt(off.clone().add(fwd)); cam.updateProjectionMatrix();
  st.bg = true; applyEnv();          // con el cielo del mapa de fondo, como en partida
  fpTick();
  $("#v3Fp").textContent = t("Salir de primera persona", "Exit first person");
  $("#v3Insp").hidden = false;
}
function fpTick() {
  if (!fp) return;
  const now = performance.now();
  fp.mixer.update(Math.min(.1, (now - fp.last) / 1000)); fp.last = now;
  fp.holder.updateMatrixWorld(true);
  // el arma va pegada al hueso «wpn» de los brazos (como el bonemerge del juego)
  if (fp.wpn && fp.wroot) {
    _fm.copy(fp.wroot.parent.matrixWorld).invert().multiply(fp.wpn.matrixWorld);
    _fm.decompose(fp.wroot.position, fp.wroot.quaternion, fp.wroot.scale);
    fp.wroot.updateMatrixWorld(true);
  }
  S.group.updateMatrixWorld(true);
  for (const [b, s] of fp.drive) {
    _fm.copy(b.parent.matrixWorld).invert().multiply(s.matrixWorld);
    _fm.decompose(b.position, b.quaternion, b.scale);
    b.updateMatrixWorld(true);
  }
}
function fpInspect() { if (!fp) return; fp.action.reset(); fp.action.paused = false; fp.action.play(); }
function fpExit() {
  if (!fp) return;
  const f = fp; fp = null;
  f.saved.forEach(([p, q, s], b) => { b.position.copy(p); b.quaternion.copy(q); b.scale.copy(s); });
  f.root.updateMatrixWorld(true);
  f.loose.forEach(o => f.root.attach(o));
  f.mixer.stopAllAction();
  S.scene.remove(f.holder);
  const cam = S.camera;
  cam.fov = f.cam.fov; cam.near = f.cam.near; cam.far = f.cam.far; cam.up.copy(f.cam.up);
  cam.position.copy(f.cam.pos); S.controls.target.copy(f.cam.tgt); cam.updateProjectionMatrix();
  S.controls.enabled = true; S.controls.update();
  S.group.rotation.y = f.rot; autoRot = f.auto; syncAuto();
  st.bg = f.bg; applyEnv();
  const b = $("#v3Fp"); if (b) b.textContent = t("Primera persona", "First person");
  const i = $("#v3Insp"); if (i) i.hidden = true;
}

// ---------------------------------------------------------------- contador StatTrak
// El juego cuelga el módulo del anclaje «stattrak» del arma («stattrak_legacy» en el modelo antiguo; los cuchillos
// tienen el suyo). La pantalla tiene 6 dígitos: el shader del juego desplaza la UV de cada uno en un atlas de 16
// casillas (0 = vacío, 1–10 = dígitos) y deja vacíos los ceros de la izquierda. Aquí se hace igual.
const sttVal = () => (st.statt || {})[st.weapon];
function sttDisplay(mt) {
  for (const k of ["map", "emissiveMap", "metalnessMap", "roughnessMap", "aoMap", "normalMap"])
    if (mt[k]) { mt[k].wrapS = mt[k].wrapT = THREE.RepeatWrapping; mt[k].needsUpdate = true; }
  mt.onBeforeCompile = sh => {
    sh.uniforms.uST = S.sttU;
    const set = ["MAP", "EMISSIVEMAP", "METALNESSMAP", "ROUGHNESSMAP", "AOMAP", "NORMALMAP"].map(k => {
      const v = { MAP: "vMapUv", EMISSIVEMAP: "vEmissiveMapUv", METALNESSMAP: "vMetalnessMapUv", ROUGHNESSMAP: "vRoughnessMapUv", AOMAP: "vAoMapUv", NORMALMAP: "vNormalMapUv" }[k];
      return `#ifdef USE_${k}\n    ${v}.x += du;\n#endif`;
    }).join("\n");
    sh.vertexShader = "uniform float uST;\n" + sh.vertexShader.replace("#include <uv_vertex>", `#include <uv_vertex>
  if (uv.y < 0.0) {
    float i = floor(uv.x) - 1.0, k = clamp(i, 0.0, 5.0);
    float q = floor(uST / pow(10.0, 5.0 - k) + 1e-3);
    float cell = (q > 0.0 || k > 4.5) ? 1.0 + floor(mod(q, 10.0) + .5) : 0.0;
    float du = (cell - i) * .0625;
${set}
  }`);
    // brillo propio de la pantalla: su color por la máscara (g_flSelfIllumBrightness = 1,2)
    sh.fragmentShader = sh.fragmentShader.replace("#include <emissivemap_fragment>", `#include <emissivemap_fragment>
      totalEmissiveRadiance *= diffuseColor.rgb * 1.2;`);
  };
  mt.customProgramCacheKey = () => "stt1";
}
const sttSeq = { n: 0 };
async function buildStatTrak() {
  const seq = ++sttSeq.n;
  if (S.stt) { S.stt.parent && S.stt.parent.remove(S.stt); S.stt = null; }
  const root = modelRoot(), w = cat && cat.weapons.find(x => x.id === st.weapon), val = sttVal();
  if (!root || !w || w.glove || val == null) return;
  S.sttU = S.sttU || { value: 0 }; S.sttU.value = val;
  const r = await fetch(`/api/visor3d/stattrak?weapon=${encodeURIComponent(st.weapon)}`).then(r => r.json()).catch(() => ({}));
  if (seq !== sttSeq.n || modelRoot() !== root) return;
  if (!r.ok) { msg(t("No se pudo poner el StatTrak: ", "Could not add the StatTrak: ") + (r.error || ""), true); setTimeout(() => msg(""), 3000); return; }
  let legacy = false; root.traverse(o => { if (o.isMesh && o.visible && /legacy/i.test(o.name)) legacy = true; });
  const a = (legacy && r.att.stattrak_legacy) || r.att.stattrak || r.att.stattrak_legacy;
  let bone = null; root.traverse(o => { if (!bone && o.isBone && o.name === a.bone) bone = o; });
  if (!bone) return;
  const g = await new GLTFLoader().loadAsync(FILE(r.file));
  if (seq !== sttSeq.n || modelRoot() !== root) return;
  const mod = g.scene;
  // el glTF viene girado a «Y arriba»; el hueso trabaja en los ejes del juego (X adelante, Z arriba), en metros
  mod.quaternion.set(-.5, -.5, -.5, .5).invert();
  mod.traverse(o => { if (o.isMesh) { o.frustumCulled = false; o.userData.deco = true; o.material.envMapIntensity = 1.1; if (/display/.test(o.material.name)) sttDisplay(o.material); } });
  const holder = new THREE.Group(), D = THREE.MathUtils.degToRad;
  holder.position.fromArray(a.o).multiplyScalar(.0254);
  holder.rotation.set(D(a.a[2]), D(a.a[0]), D(a.a[1]), "ZYX");   // pitch, yaw, roll del juego
  holder.add(mod); bone.add(holder); S.stt = holder;
}
function sttRender() {
  const box = $("#v3St"); if (!box) return;
  const w = cat && cat.weapons.find(x => x.id === st.weapon);
  if (!w || w.glove) { box.innerHTML = ""; return; }
  const v = sttVal();
  box.innerHTML = `<label class="v3-check"><input type="checkbox" id="v3StOn"${v != null ? " checked" : ""}> StatTrak™</label>
    ${v != null ? `<label class="v3-mini">${t("Bajas confirmadas", "Confirmed kills")}<input type="number" id="v3StN" min="0" max="999999" step="1" value="${v}"></label>` : ""}`;
  $("#v3StOn").onchange = e => {
    st.statt = st.statt || {};
    if (e.target.checked) st.statt[st.weapon] = 0; else delete st.statt[st.weapon];
    save(); sttRender(); buildStatTrak(); priceRender();
  };
  const n = $("#v3StN");
  if (n) {
    n.oninput = () => { const x = Math.max(0, Math.min(999999, Math.floor(+n.value || 0))); st.statt[st.weapon] = x; if (S.sttU) S.sttU.value = x; };
    n.onchange = () => { n.value = st.statt[st.weapon]; save(); };
  }
}

// Quita del modelo las pegatinas que ya no están en la lista del arma (p. ej. si la lista se cambió entera al cargar
// una skin del inventario o al elegir otra en el buscador): si no, se quedaban pegadas sin poder quitarlas.
function purgeStickers() {
  const root = modelRoot(); if (!root) return;
  const keep = new Set(decoOf().stickers.map(it => it.obj).filter(Boolean)), gone = [];
  root.traverse(o => { if (o.userData.sticker && !keep.has(o)) gone.push(o); });
  for (const o of gone) { o.parent && o.parent.remove(o); o.geometry && o.geometry.dispose(); }
}

async function applyDeco() {
  if (S.kc) { S.kc.parent && S.kc.parent.remove(S.kc); S.kc = null; }
  purgeStickers();
  if (!decoAllowed() || !modelRoot()) { edRender(); return; }
  const root = modelRoot(), w = st.weapon;
  const r = await fetch(`/api/visor3d/ranuras?weapon=${encodeURIComponent(w)}`).then(r => r.json()).catch(() => ({}));
  if (modelRoot() !== root) return;
  S.slots = r.ok ? r.slots : [];
  const d = decoOf();
  // lo que viene del inventario se coloca en su ranura / su punto del juego
  let placed = false;
  d.stickers.forEach(it => { if (it.slot != null && !it.p) placed = placeFromSlot(it) || placed; });
  if (d.kc && d.kc.at && !d.kc.p) placed = placeKc(d.kc) || placed;
  if (placed) save();
  d.stickers.forEach(buildSticker);
  buildKeychain(d.kc);
  edRender();
}
const decoSave = () => { save(); priceRender(); };   // «obj» (la malla) no es enumerable: no entra en el JSON

function edInit() {
  const c = S.canvas;
  let down = null;
  c.addEventListener("pointerdown", e => { if (e.button === 0) down = [e.clientX, e.clientY]; });
  c.addEventListener("pointerup", e => {
    if (!placing || !down || e.button !== 0 || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 5) return;
    const root = modelRoot(); if (!root) return;
    const r = c.getBoundingClientRect(), ray = new THREE.Raycaster();
    ray.setFromCamera(new THREE.Vector2((e.clientX - r.left) / r.width * 2 - 1, -(e.clientY - r.top) / r.height * 2 + 1), S.camera);
    const hit = ray.intersectObject(root, true).find(h => h.object.visible && !h.object.userData.deco);
    if (!hit) return;
    root.updateMatrixWorld(true);
    const inv = root.matrixWorld.clone().invert(), p = hit.point.clone().applyMatrix4(inv);
    const d = decoOf();
    if (edSel === "kc") { d.kc.p = p.toArray(); buildKeychain(d.kc); }
    else {
      const it = d.stickers[edSel]; if (!it) return;
      // normal de la superficie: la del triángulo ya deformado por los huesos (la de la cara sin deformar no sirve)
      const n = hit.face ? hit.face.normal.clone().transformDirection(hit.object.matrixWorld).transformDirection(inv) : ray.ray.direction.clone().negate();
      if (n.dot(ray.ray.direction.clone().transformDirection(inv)) > 0) n.negate();
      it.p = p.toArray(); it.n = n.toArray();
      buildSticker(it);
    }
    placing = false; autoRot = false; syncAuto(); decoSave(); edRender();
  });
  edRender();
}

async function edRender() {
  const box = $("#v3Ed"); if (!box) return;
  if (S && S.canvas) S.canvas.style.cursor = placing ? "crosshair" : "";
  if (!decoAllowed()) { box.innerHTML = `<div class="v3-l">${t("Pegatinas y llaveros", "Stickers and charms")}<small>${t("Los cuchillos y los guantes no llevan pegatinas ni llaveros (como en el juego).", "Knives and gloves can't have stickers or charms (like in the game).")}</small></div>`; return; }
  const d = decoOf();
  const sel = edSel === "kc" ? d.kc : d.stickers[edSel];
  const slot = (it, i) => `<button class="v3-slot${edSel === i ? " on" : ""}" data-s="${i}" title="${esc(it.name)}" style="--rc:${it.color || "#888"}">${it.img ? `<img src="${FILE(it.img)}" alt="">` : ""}</button>`;
  box.innerHTML = `<div class="v3-l">${t("Pegatinas y llaveros", "Stickers and charms")}<small>${t(`Hasta ${DECO_MAX} pegatinas y 1 llavero, como en el juego.`, `Up to ${DECO_MAX} stickers and 1 charm, like in the game.`)}</small></div>
    <div class="v3-slots">${d.stickers.map(slot).join("")}${Array.from({ length: DECO_MAX - d.stickers.length }, () => `<span class="v3-slot empty"></span>`).join("")}
      <span class="v3-sep"></span>${d.kc ? slot(d.kc, "kc") : `<span class="v3-slot empty kc" title="${t("Llavero", "Charm")}">🔗</span>`}</div>
    ${sel ? `<div class="v3-selbox"><b>${esc(sel.name)}</b>
      ${placing ? `<div class="v3-place">${t("Haz clic en el arma para colocarl", "Click the weapon to place it")}${EN ? "" : (edSel === "kc" ? "o" : "a")}</div>` : `<button class="btn sm ghost" id="v3Move">${t("Mover (clic en el arma)", "Move (click the weapon)")}</button>`}
      ${edSel === "kc" ? "" : `<label class="v3-mini">${t("Giro", "Rotation")}<input type="range" id="v3DR" min="-180" max="180" step="1" value="${sel.rot || 0}"></label>
      <label class="v3-mini">${t("Desgaste", "Wear")}<input type="range" id="v3DW" min="0" max=".9" step=".05" value="${sel.wear || 0}"></label>`}
      <button class="btn sm ghost danger" id="v3Del">${t("Quitar", "Remove")}</button></div>` : ""}
    <div class="v3-tabs"><button data-tab="sticker" class="${edTab === "sticker" ? "on" : ""}">${t("Pegatinas", "Stickers")}${extras ? ` <small>${extras.stickers.length.toLocaleString()}</small>` : ""}</button><button data-tab="keychain" class="${edTab === "keychain" ? "on" : ""}">${t("Llaveros", "Charms")}${extras ? ` <small>${extras.keychains.length}</small>` : ""}</button>
      ${d.stickers.length || d.kc ? `<button class="v3-clear" id="v3Clear" title="${t("Quitar todo de esta arma", "Remove everything from this weapon")}">${t("Vaciar", "Clear")}</button>` : ""}</div>
    <input id="v3EQ" type="search" placeholder="${edTab === "sticker" ? t("Buscar pegatina (jugador, equipo, torneo…)", "Search sticker (player, team, event…)") : t("Buscar llavero…", "Search charm…")}" autocomplete="off" value="${esc(box.dataset.q || "")}">
    <div class="v3-grid" id="v3Grid"><div class="muted">${t("Cargando…", "Loading…")}</div></div>`;
  box.querySelectorAll("[data-s]").forEach(b => b.onclick = () => { const v = b.dataset.s; edSel = v === "kc" ? "kc" : +v; placing = false; edRender(); });
  box.querySelectorAll("[data-tab]").forEach(b => b.onclick = () => { edTab = b.dataset.tab; gridN = 60; box.dataset.q = ""; edRender(); });
  const q = $("#v3EQ"); q.oninput = () => { box.dataset.q = q.value; gridN = 60; edGrid(); };
  const cl = $("#v3Clear"); if (cl) cl.onclick = () => { d.stickers.forEach(it => { it.img = null; buildSticker(it); }); d.stickers = []; d.kc = null; buildKeychain(null); purgeStickers(); edSel = -1; placing = false; decoSave(); edRender(); };
  if (sel) {
    const mv = $("#v3Move"); if (mv) mv.onclick = () => { placing = true; edRender(); };
    $("#v3Del").onclick = () => {
      if (edSel === "kc") { d.kc = null; buildKeychain(null); }
      else { const it = d.stickers[edSel]; it.img = null; buildSticker(it); d.stickers.splice(edSel, 1); purgeStickers(); }
      edSel = -1; placing = false; decoSave(); edRender();
    };
    const live = (id, key) => { const el = $(id); if (!el) return; el.oninput = () => { sel[key] = +el.value; if (key === "wear") { if (sel.obj) sel.obj.material.userData.wear.value = sel.wear; } else buildSticker(sel); }; el.onchange = decoSave; };
    live("#v3DR", "rot"); live("#v3DW", "wear");
  }
  if (!extras) {
    extras = await fetch("/api/visor3d/extras" + (EN ? "?lang=en" : "")).then(r => r.json()).catch(() => null);
    if (!extras || extras.error) { extras = null; const g = $("#v3Grid"); if (g) g.innerHTML = `<div class="muted">${t("No se pudieron leer las pegatinas de tu CS2.", "Could not read the stickers from your CS2.")}</div>`; return; }
    return edRender();
  }
  edGrid();
}

async function edGrid() {
  const g = $("#v3Grid"); if (!g || !extras) return;
  const list = edTab === "sticker" ? extras.stickers : extras.keychains, q = fold($("#v3EQ").value);
  const words = q.split(/\s+/).filter(Boolean);
  const items = words.length ? list.filter(x => { const n = fold(x.name + " " + (x.mat || x.model)); return words.every(w => n.includes(w)); }) : list;
  const page = items.slice(0, gridN);
  g.innerHTML = page.map(x => `<button class="v3-cell" data-id="${x.id}" title="${esc(x.name)}" style="--rc:${x.color}"><img alt="" loading="lazy"><span>${esc(x.name)}</span></button>`).join("") +
    (items.length > gridN ? `<button class="btn sm ghost v3-more" id="v3More">${t("Ver más", "Show more")} (${(items.length - gridN).toLocaleString()})</button>` : "") +
    (items.length ? "" : `<div class="muted">${t("Nada con ese nombre", "Nothing with that name")}</div>`);
  const more = $("#v3More"); if (more) more.onclick = () => { gridN += 60; edGrid(); };
  g.onclick = e => { const b = e.target.closest("[data-id]"); if (b) edAdd(list.find(x => x.id === +b.dataset.id)); };
  const imgs = await stickerImgs(edTab, page.map(x => x.id));
  page.forEach(x => { const im = g.querySelector(`[data-id="${x.id}"] img`); if (im && imgs[x.id]) im.src = FILE(imgs[x.id]); });
}

async function edAdd(x) {
  if (!x) return;
  const d = decoOf(), kind = edTab;
  const img = (await stickerImgs(kind, [x.id]))[x.id] || "";
  if (kind === "keychain") {
    const old = d.kc;
    d.kc = { id: x.id, name: x.name, color: x.color, img, p: old ? old.p : null };
    edSel = "kc";
    if (d.kc.p) buildKeychain(d.kc);
    placing = !d.kc.p;
  } else {
    if (d.stickers.length >= DECO_MAX) { toastV(t(`Ya hay ${DECO_MAX} pegatinas: quita una o cámbiala seleccionándola.`, `Already ${DECO_MAX} stickers: remove one first.`)); return; }
    d.stickers.push({ id: x.id, name: x.name, mat: x.mat, color: x.color, img, p: null, n: null, rot: 0, wear: 0 });
    edSel = d.stickers.length - 1; placing = true;
  }
  autoRot = false; syncAuto();
  decoSave(); edRender();
}
const toastV = m => (window.toast ? window.toast(m, 4000) : alert(m));

// ---------------------------------------------------------------- ver pegatinas y llaveros sueltos (sin arma)
const extraMode = () => String(st.weapon || "").startsWith("__");
function syncMode() {
  const ex = extraMode(), side = document.querySelector(".v3-side"); if (!side) return;
  for (const el of [$("#v3F"), $("#v3S"), $("#v3Res"), $("#v3Ed")]) { const b = el && (el.id === "v3Ed" ? el : el.closest(".v3-l")); if (b) b.hidden = ex; }
}
async function loadExtras() {
  if (!extras) {
    extras = await fetch("/api/visor3d/extras" + (EN ? "?lang=en" : "")).then(r => r.json()).catch(() => null);
    if (!extras || extras.error) extras = null;
  }
  return extras;
}
async function listExtras(pick) {
  if (!await loadExtras()) { msg(t("No se pudieron leer las pegatinas y llaveros.", "Could not read stickers and charms."), true); return; }
  const kind = st.weapon === "__stickers" ? "sticker" : "keychain", list = kind === "sticker" ? extras.stickers : extras.keychains;
  if (pick) showExtra(kind, list.find(x => x.id === st[kind + "Id"]) || list[0]);
}
async function showExtra(kind, x) {
  if (!x) return;
  st[kind + "Id"] = x.id; save();
  pickSync();
  const key = "x|" + kind + x.id; cur = key;
  man = null; comp = null; S.finalMat = null; S.decoSrc = null; S.kc = null; S.stt = null;
  msg(t("Cargando…", "Loading…"));
  let obj;
  try {
    if (kind === "sticker") {
      const [fx, imgs] = await Promise.all([stickerInfo(x.id), stickerImgs("sticker", [x.id])]);
      if (cur !== key) return;
      const it = { id: x.id, name: x.name, mat: x.mat, img: imgs[x.id] || "", wear: 0 };
      const geo = new THREE.PlaneGeometry(.08, .08);
      const front = new THREE.Mesh(geo, stickerMat(it, fx));
      // el dorso: papel con la silueta de la pegatina
      const back = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ map: front.material.map, color: 0x2a2a30, roughness: .8, transparent: true, alphaTest: .15 }));
      back.rotation.y = Math.PI;
      obj = new THREE.Group(); obj.add(front, back);
    } else {
      const r = await fetch(`/api/visor3d/llavero?id=${x.id}`).then(r => r.json()).catch(() => ({}));
      if (!r.ok) throw new Error(r.error || "error");
      obj = (await new GLTFLoader().loadAsync(FILE(r.file))).scene;
      obj.traverse(o => { if (o.isMesh) { o.frustumCulled = false; if (o.material) o.material.envMapIntensity = 1.1; } });
    }
  } catch (e) { if (cur === key) msg(t("No se pudo cargar: ", "Could not load: ") + e.message, true); return; }
  if (cur !== key) return;
  S.group.clear(); S.group.rotation.set(0, 0, 0); S.group.add(obj);
  frameModel(obj);
  msg("");
  $("#v3Name").innerHTML = `<b>${esc(x.name)}</b>`;
}

// ---------------------------------------------------------------- buscador de skins (ventana emergente)
// Todas las skins de todas las armas, cuchillos y guantes (y las pegatinas y llaveros) con su icono del inventario,
// que el servidor saca de tu CS2 por tandas según aparecen en pantalla.
const CATS = [["all", "Todas las skins", "All skins"], ["guns", "Armas", "Weapons"], ["knife", "Cuchillos", "Knives"],
  ["glove", "Guantes", "Gloves"], ["sticker", "Pegatinas", "Stickers"], ["keychain", "Llaveros", "Charms"]];
const PAGE = 120;
let dlg = null, dlgObs = null, dlgHoverT = 0, dlgT = 0;
const dq = { cat: "all", w: "", auto: false, n: 0, items: [] };
const skinImg = new Map();          // clave ("ak47:cu_ak47_asiimov", "sticker:74") -> ruta en la caché ("" = sin imagen)
const imgQueue = new Set();
let imgBusy = false;

function allSkins() {
  if (allSkins.src !== cat) {
    allSkins.src = cat;
    allSkins.c = cat.weapons.flatMap(w => w.skins.map(s => ({
      type: w.glove ? "glove" : w.knife ? "knife" : "guns", key: w.id + ":" + s.kit, weapon: w.id, kit: s.kit, wname: w.name,
      name: s.name, variant: s.variant || "", color: s.color,
      txt: fold(`${w.name} ${w.name.replace(/[^a-z0-9]/gi, "")} ${s.name} ${s.variant || ""} ${s.kit} ${(enNames && enNames.get(w.id + ":" + s.kit)) || ""}`) })));
  }
  return allSkins.c;
}
// En español también se encuentra por el nombre en inglés (el que se usa en mercados y vídeos: «Dragon Lore»)
let enNames = null;
async function loadEnNames() {
  if (EN || enNames) return;
  enNames = new Map();
  const c = await fetch("/api/visor3d/catalogo?lang=en").then(r => r.json()).catch(() => null);
  if (!c || !c.weapons) { enNames = null; return; }
  for (const w of c.weapons) for (const sk of w.skins) enNames.set(w.id + ":" + sk.kit, `${w.name} ${w.name.replace(/[^a-z0-9]/gi, "")} ${sk.name} ${sk.variant || ""}`);
  allSkins.src = null;
  if (dlg && dlg.open && $("#v3DQ").value.trim()) dlgRender();
}
function extraItems(kind) {
  const list = (extras && (kind === "sticker" ? extras.stickers : extras.keychains)) || [];
  if (!extraItems[kind] || extraItems[kind].src !== list) {
    extraItems[kind] = list.map(x => ({ type: kind, key: kind + ":" + x.id, id: x.id, src: x, name: x.name, color: x.color,
      wname: kind === "sticker" ? t("Pegatina", "Sticker") : t("Llavero", "Charm"), variant: "", txt: fold(x.name + " " + (x.mat || x.model || "")) }));
    extraItems[kind].src = list;
  }
  return extraItems[kind];
}
const imgKind = k => k.startsWith("sticker:") ? "sticker" : k.startsWith("keychain:") ? "keychain" : "skin";
function paintImg(key) {
  const rel = skinImg.get(key);
  document.querySelectorAll(`[data-img="${CSS.escape(key)}"]`).forEach(el => {
    el.innerHTML = rel ? `<img src="${FILE(rel)}" alt="" draggable="false">` : "";
    el.classList.toggle("none", !rel);
  });
}
function wantImg(key) {
  if (!key) return;
  if (skinImg.has(key)) { paintImg(key); return; }
  imgQueue.add(key); flushImgs();
}
async function flushImgs() {
  if (imgBusy) return;
  imgBusy = true;
  try {
    while (imgQueue.size) {
      const keys = [...imgQueue], k0 = imgKind(keys[0]);
      const batch = keys.filter(k => imgKind(k) === k0).slice(0, 24);      // tandas pequeñas: las visibles antes
      batch.forEach(k => imgQueue.delete(k));
      let res = {};
      if (k0 === "skin") res = await fetch("/api/visor3d/skin_img?keys=" + encodeURIComponent(batch.join(","))).then(r => r.json()).catch(() => ({}));
      else {
        const ids = batch.map(k => +k.split(":")[1]), r = await stickerImgs(k0, ids);
        for (const i of ids) res[k0 + ":" + i] = r[i];
      }
      for (const k of batch) { skinImg.set(k, (res && res[k]) || ""); paintImg(k); }
    }
  } finally { imgBusy = false; }
}

function pickSync() {
  if (!$("#v3Pick") || !cat) return;
  let w = "", n = "", key = "", color = "";
  if (extraMode()) {
    const kind = st.weapon === "__stickers" ? "sticker" : "keychain", x = extraItems(kind).find(x => x.id === st[kind + "Id"]);
    w = kind === "sticker" ? t("Pegatina", "Sticker") : t("Llavero", "Charm"); n = x ? x.name : ""; key = x ? x.key : ""; color = x && x.color;
  } else {
    const wp = cat.weapons.find(x => x.id === st.weapon), sk = wp && wp.skins.find(s => s.kit === st.kit);
    w = wp ? wp.name : ""; n = sk ? sk.name + (sk.variant ? " · " + sk.variant : "") : t("Elige una skin", "Choose a skin");
    key = sk ? wp.id + ":" + sk.kit : ""; color = sk && sk.color;
  }
  $("#v3PickW").textContent = w; $("#v3PickN").textContent = n;
  $("#v3Pick").style.setProperty("--rc", color || "#888");
  const box = $("#v3PickImg"); box.dataset.img = key; box.innerHTML = "";
  wantImg(key);
}

function dlgBuild() {
  dlg = document.createElement("dialog");
  dlg.className = "v3-dlg";
  dlg.innerHTML = `<div class="v3-dlg-in">
    <div class="v3-dlg-top">
      <input id="v3DQ" type="search" autocomplete="off" spellcheck="false"
        placeholder="${t("Busca por arma, skin o colección (p. ej. «ak asiimov», «doppler rubí», «karambit»)…", "Search by weapon, skin or collection (e.g. “ak asiimov”, “doppler ruby”, “karambit”)…")}">
      <select id="v3DW" title="${t("Arma", "Weapon")}"></select>
      <button class="v3-dlg-x" id="v3DX" title="${t("Cerrar (Esc)", "Close (Esc)")}">✕</button>
    </div>
    <div class="v3-dlg-cats" id="v3DC">${CATS.map(([id, es, en]) => `<button class="v3-chip" data-c="${id}">${t(es, en)}</button>`).join("")}</div>
    <div class="v3-dlg-info" id="v3DI"></div>
    <div class="v3-dlg-grid" id="v3DG"></div>
  </div>`;
  document.body.appendChild(dlg);
  const ws = cat.weapons, grp = (l, f) => `<optgroup label="${l}">${ws.filter(f).map(w => `<option value="${w.id}">${esc(w.name)} (${w.skins.length})</option>`).join("")}</optgroup>`;
  $("#v3DW").innerHTML = `<option value="">${t("Todas las armas", "All weapons")}</option>` +
    grp(t("Armas", "Weapons"), w => !w.knife && !w.glove) + grp(t("Cuchillos", "Knives"), w => w.knife) + grp(t("Guantes", "Gloves"), w => w.glove);
  dlg.addEventListener("click", e => { if (e.target === dlg) dlg.close(); });    // clic fuera de la ventana
  $("#v3DX").onclick = () => dlg.close();
  $("#v3DQ").oninput = () => {
    // si el filtro de arma lo puso la ventana al abrirse, escribir busca en todas
    if (dq.auto && $("#v3DQ").value.trim()) { dq.auto = false; dq.w = ""; $("#v3DW").value = ""; }
    clearTimeout(dlgT); dlgT = setTimeout(dlgRender, 110);
  };
  $("#v3DQ").onkeydown = e => {
    if (e.key === "Enter") { e.preventDefault(); clearTimeout(dlgT); dlgRender().then(() => dlgPick(dq.items[0])); }
    if (e.key === "ArrowDown") { e.preventDefault(); const b = $("#v3DG").querySelector(".v3-card"); if (b) b.focus(); }
  };
  $("#v3DW").onchange = () => {
    dq.w = $("#v3DW").value; dq.auto = false;
    const w = cat.weapons.find(x => x.id === dq.w);
    if (w && dq.cat !== "all") dq.cat = w.glove ? "glove" : w.knife ? "knife" : "guns";
    dlgRender();
  };
  $("#v3DC").onclick = e => {
    const b = e.target.closest("[data-c]"); if (!b) return;
    dq.cat = b.dataset.c; dq.auto = false;
    const w = cat.weapons.find(x => x.id === dq.w);
    if (w && !["all", w.glove ? "glove" : w.knife ? "knife" : "guns"].includes(dq.cat)) { dq.w = ""; $("#v3DW").value = ""; }
    dlgRender();
  };
  const grid = $("#v3DG");
  grid.onclick = e => {
    const b = e.target.closest("[data-key]");
    if (b) dlgPick(dq.items.find(x => x.key === b.dataset.key));
  };
  grid.onkeydown = e => {          // flechas entre las tarjetas
    const cards = [...grid.querySelectorAll(".v3-card")], i = cards.indexOf(document.activeElement); if (i < 0) return;
    const cols = Math.max(1, Math.round(grid.clientWidth / cards[0].offsetWidth));
    const j = { ArrowRight: i + 1, ArrowLeft: i - 1, ArrowDown: i + cols, ArrowUp: i - cols }[e.key];
    if (j == null) return;
    e.preventDefault();
    if (j < 0) { $("#v3DQ").focus(); return; }
    if (cards[j]) { cards[j].focus(); cards[j].scrollIntoView({ block: "nearest" }); }
  };
  grid.onpointerover = e => {      // el servidor la va preparando mientras decides
    const b = e.target.closest("[data-key]"); clearTimeout(dlgHoverT);
    if (!b) return;
    const x = dq.items.find(x => x.key === b.dataset.key);
    if (x && x.kit) dlgHoverT = setTimeout(() => prefetch(x.weapon, x.kit), 250);
  };
  grid.onscroll = () => { if (grid.scrollTop + grid.clientHeight > grid.scrollHeight - 600) dlgMore(); };
  dlgObs = new IntersectionObserver(es => {
    for (const en of es) if (en.isIntersecting) { dlgObs.unobserve(en.target); wantImg(en.target.dataset.img); }
  }, { root: grid, rootMargin: "300px" });
}
function dlgOpen() {
  if (!cat) return;
  if (!dlg) dlgBuild();
  const ex = extraMode();
  dq.cat = ex ? (st.weapon === "__stickers" ? "sticker" : "keychain") : "all";
  dq.w = ex ? "" : st.weapon; dq.auto = !ex;
  $("#v3DQ").value = ""; $("#v3DW").value = dq.w;
  dlg.showModal();
  $("#v3DQ").focus();
  loadEnNames();
  dlgRender();
}
async function dlgRender() {
  const grid = $("#v3DG"), info = $("#v3DI"), ex = dq.cat === "sticker" || dq.cat === "keychain";
  $("#v3DC").querySelectorAll("[data-c]").forEach(b => b.classList.toggle("on", b.dataset.c === dq.cat));
  $("#v3DW").hidden = ex;
  let list;
  if (ex) {
    if (!extras) {
      grid.innerHTML = `<div class="empty">${t("Leyendo las pegatinas y llaveros de tu CS2…", "Reading stickers and charms from your CS2…")}</div>`;
      const want = dq.cat;
      if (!await loadExtras()) { grid.innerHTML = `<div class="empty">${t("No se pudieron leer.", "Could not read them.")}</div>`; return; }
      if (want !== dq.cat || !dlg.open) return;
    }
    list = extraItems(dq.cat);
  } else list = allSkins().filter(x => (dq.cat === "all" || x.type === dq.cat) && (!dq.w || x.weapon === dq.w));
  const words = fold($("#v3DQ").value).split(/\s+/).filter(Boolean);
  if (words.length) list = list.filter(x => words.every(w => x.txt.includes(w)));
  dq.items = list; dq.n = 0;
  imgQueue.clear();
  dlgObs.disconnect();
  const narrow = dq.cat !== "all" || dq.w;
  grid.innerHTML = list.length ? "" : `<div class="empty">${t("Nada con esa búsqueda", "Nothing matches")}${narrow ? ` · <button class="lnk" id="v3DWide">${t("buscar en todas las skins", "search all skins")}</button>` : ""}</div>`;
  const wide = $("#v3DWide"); if (wide) wide.onclick = () => { dq.cat = "all"; dq.w = ""; dq.auto = false; $("#v3DW").value = ""; dlgRender(); };
  grid.scrollTop = 0;
  const wn = dq.w && (cat.weapons.find(x => x.id === dq.w) || {}).name;
  info.innerHTML = `${list.length.toLocaleString()} ${list.length === 1 ? t("resultado", "result") : t("resultados", "results")}` +
    (wn ? ` · ${t("solo", "only")} ${esc(wn)} <button class="lnk" id="v3DAll">${t("ver todas las armas", "show all weapons")}</button>` : "");
  const all = $("#v3DAll"); if (all) all.onclick = () => { dq.w = ""; dq.auto = false; $("#v3DW").value = ""; dlgRender(); };
  dlgMore();
}
function dlgMore() {
  if (dq.n >= dq.items.length) return;
  const curKey = extraMode() ? (st.weapon === "__stickers" ? "sticker:" : "keychain:") + st[(st.weapon === "__stickers" ? "sticker" : "keychain") + "Id"] : st.weapon + ":" + st.kit;
  const add = dq.items.slice(dq.n, dq.n + PAGE); dq.n += add.length;
  const grid = $("#v3DG");
  grid.insertAdjacentHTML("beforeend", add.map(x => `<button class="v3-card${x.key === curKey ? " on" : ""}" data-key="${esc(x.key)}" style="--rc:${x.color || "#888"}">
    <span class="v3-card-img" data-img="${esc(x.key)}"></span>
    <span class="v3-card-t"><small>${esc(x.wname)}</small><b>${esc(x.name)}</b>${x.variant ? `<i>${esc(x.variant)}</i>` : ""}<em class="v3-card-p" data-p="${esc(x.key)}">${priceTxt(x.key)}</em></span></button>`).join(""));
  wantPrices(add.map(x => x.key));
  [...grid.querySelectorAll(".v3-card-img:not([data-seen])")].forEach(el => {
    el.dataset.seen = "1";
    if (skinImg.has(el.dataset.img)) paintImg(el.dataset.img); else dlgObs.observe(el);
  });
}
// Precio orientativo «desde» de cada tarjeta (lo más barato en CSFloat con cualquier desgaste)
const priceOf = new Map();            // clave -> euros, null (sin precio) o undefined (aún no se sabe)
function priceTxt(key) {
  if (!priceOf.has(key)) return "";
  const v = priceOf.get(key);
  return v == null ? `<span class="muted">${t("sin precio", "no price")}</span>` : (imgKind(key) === "skin" ? t("desde ", "from ") : "") + fmtEur(v);
}
async function wantPrices(keys) {
  keys = keys.filter(k => !priceOf.has(k));
  if (!keys.length) return;
  keys.forEach(k => priceOf.set(k, undefined));
  const r = await post("/api/visor3d/precios", { keys }).catch(() => null);
  if (!r || !r.ok) { keys.forEach(k => priceOf.delete(k)); return; }     // sin conexión: se vuelve a intentar luego
  for (const k of keys) priceOf.set(k, r.prices[k] ?? null);
  for (const k of keys) document.querySelectorAll(`[data-p="${CSS.escape(k)}"]`).forEach(el => { el.innerHTML = priceTxt(k); });
}

// Pegatinas y llavero son de cada arma: al cambiar a otra skin (p. ej. tras cargar una de tu inventario) se quitan
function decoClear(weapon) {
  const d = st.deco && st.deco[weapon];
  if (!d || (!d.stickers.length && !d.kc)) return;
  st.deco[weapon] = { stickers: [], kc: null };
  edSel = -1; placing = false;
  save();
  if (weapon === st.weapon && modelRoot()) applyDeco();      // mismo modelo: se quitan ya (si no, al cargar el nuevo)
}

function dlgPick(x) {
  if (!x) return;
  dlg.close();
  if (fp) fpExit();
  if (x.kit && (x.weapon !== st.weapon || x.kit !== st.kit)) { decoClear(x.weapon); if (x.weapon === st.weapon) priceRender(); }
  if (x.type === "sticker" || x.type === "keychain") {
    st.weapon = x.type === "sticker" ? "__stickers" : "__keychains"; save(); syncMode();
    showExtra(x.type, x.src);
    return;
  }
  if (st.weapon !== x.weapon) { st.weapon = x.weapon; edSel = -1; placing = false; save(); syncMode(); edRender(); }
  choose(x.kit);
}
// Tecla «/»: abre el buscador (si no estás escribiendo en otro sitio)
document.addEventListener("keydown", e => {
  if (e.key !== "/" || e.ctrlKey || e.metaKey || e.altKey || document.body.dataset.view !== "visor3d" || !$("#v3Pick")) return;
  const a = document.activeElement;
  if (a && (/^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName) || a.isContentEditable) || (dlg && dlg.open)) return;
  e.preventDefault(); dlgOpen();
});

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
    <div class="v3-row"><button class="btn primary" id="v3Dl" ${d.state === "running" ? "disabled" : ""}>${d.state === "running"
      ? (d.step === "unzip" ? t("Descomprimiendo…", "Unpacking…")
        : t(`Descargando… ${d.pct}% (${d.mb || 0} de ${d.total_mb || s.cli_size_mb} MB)`, `Downloading… ${d.pct}% (${d.mb || 0} of ${d.total_mb || s.cli_size_mb} MB)`))
      : t("Descargar Source 2 Viewer CLI", "Download Source 2 Viewer CLI")}</button>
      <a class="btn ghost" href="https://github.com/ValveResourceFormat/ValveResourceFormat" target="_blank" rel="noopener">GitHub</a></div>
    ${d.state === "error" ? `<p class="aim-note bad">${esc(d.error)}</p>` : ""}</section>`;
  $("#v3Dl").onclick = async () => { await post("/api/visor3d/herramienta"); poll(); };
  if (d.state === "running") poll();
}
let polling = 0;
async function poll() {
  clearTimeout(polling);
  const s = await fetch("/api/visor3d").then(r => r.json()).catch(() => null);
  if (!s) { polling = setTimeout(poll, 2000); return; }      // un fallo suelto no deja el botón congelado
  if (!$("#visorBody") || document.body.dataset.view !== "visor3d") { if (s.download?.state === "running") polling = setTimeout(poll, 2000); return; }
  if (s.cli) { load(); return; }
  toolCard($("#visorBody"), s);
  if (s.download.state === "running") polling = setTimeout(poll, 800);
}

window.loadVisor3d = load;
// Depuración: una textura que ha pintado el shader ("color", "rough", "metal", "normal", "ao") como imagen
window.Visor3D = {
  get scene() { return S; },
  get comp() { return comp; },
  get man() { return man; },
  dump(which = "color", size = 512) {
    if (!comp || !comp.rts[which]) return null;
    const rt = comp.rts[which], n = comp.size, buf = new Uint8Array(n * n * 4);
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
