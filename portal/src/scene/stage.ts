import {
  BufferAttribute,
  BufferGeometry,
  Color,
  DoubleSide,
  Group,
  HalfFloatType,
  LinearFilter,
  MathUtils,
  Mesh,
  MeshBasicMaterial,
  NeutralToneMapping,
  PerspectiveCamera,
  PlaneGeometry,
  PMREMGenerator,
  PointLight,
  Points,
  Raycaster,
  Scene,
  ShaderMaterial,
  SphereGeometry,
  SRGBColorSpace,
  Vector2,
  Vector3,
  Vector4,
  WebGLRenderer,
  WebGLRenderTarget,
} from "three";
import { EffectComposer } from "three/addons/postprocessing/EffectComposer.js";
import { OutputPass } from "three/addons/postprocessing/OutputPass.js";
import { RenderPass } from "three/addons/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/addons/postprocessing/UnrealBloomPass.js";
import type { Status } from "../domain";
import {
  FILM_LAYER,
  GLASS_LAYER,
  Instrument,
  instrumentCount,
} from "./instruments";
import { palettes } from "./palette";
import type { Palette, Theme } from "./palette";

export type StageView = {
  /** Visible steps in order, with the state that the catalog or the demo reports. */
  steps: { index: number; status: Status }[];
  /** The step being inspected, as an index of the full journey. */
  selected: number;
  layout: "line" | "ring";
  theme: Theme;
  /** Where the center sits, as a fraction of the viewport. */
  shift: [number, number];
  /** Distance factor. Larger is further away. */
  distance: number;
  /** Reduced motion or paused by the reader: every change is shown at once, then nothing moves. */
  still: boolean;
};

const { damp, clamp, lerp } = MathUtils;
const FLOOR = -1.34;
const RINGS = 220;
const SIDES = 8;
const PIXELS = 4.1e6;

/** Khronos PBR neutral tone mapping, and the scene color that it turns into a given screen color. */
function neutral([r, g, b]: number[]) {
  const low = Math.min(r, g, b);
  const offset = low < 0.08 ? low - 6.25 * low * low : 0.04;
  const c = [r - offset, g - offset, b - offset];
  const peak = Math.max(...c);
  const start = 0.8 - 0.04;
  if (peak < start) return c;
  const d = 1 - start;
  const next = 1 - (d * d) / (peak + d - start);
  const mix = 1 - 1 / (0.15 * (peak - next) + 1);
  return c.map((v) => lerp((v * next) / peak, next, mix));
}
function beforeToneMapping(screen: string) {
  const want = new Color(screen);
  const target = [want.r, want.g, want.b];
  let guess = target.slice();
  for (let i = 0; i < 60; i++) {
    const got = neutral(guess);
    guess = guess.map((v, k) => Math.max(0, v + (target[k] - got[k]) * 0.6));
  }
  return new Color(guess[0], guess[1], guess[2]);
}

const backdropCode = `
  uniform vec3 edge;
  uniform vec3 glow;
  uniform vec2 center;
  uniform float aspect;
  uniform float reach;
  float grain(vec2 p) {
    return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453);
  }
  vec3 backdrop(vec2 uv) {
    vec2 d = (uv - center) * vec2(aspect, 1.35);
    float light = exp(-dot(d, d) * reach);
    return mix(edge, glow, light) * (1.0 + (grain(uv * 913.0) - 0.5) * 0.035);
  }`;
const screenVertex = `
  varying vec4 clip;
  void main() {
    clip = vec4(position.xy, 1.0, 1.0);
    gl_Position = clip;
  }`;

export class Stage {
  private readonly renderer: WebGLRenderer;
  private readonly scene = new Scene();
  private readonly world = new Group();
  private readonly camera = new PerspectiveCamera(27, 1, 0.5, 60);
  private readonly instruments: Instrument[];
  private readonly places = Array.from({ length: instrumentCount }, () => ({
    order: 0,
    presence: 0,
    target: 0,
    wanted: 0,
  }));
  private readonly lamp = new PointLight(0xffffff, 0, 7, 1.8);
  private readonly mirror = new WebGLRenderTarget(16, 16, {
    type: HalfFloatType,
    minFilter: LinearFilter,
    magFilter: LinearFilter,
  });
  private readonly backdrop: ShaderMaterial;
  private readonly floor: Mesh<PlaneGeometry, ShaderMaterial>;
  private readonly back: Mesh<PlaneGeometry, ShaderMaterial>;
  private readonly fibre: Mesh<BufferGeometry, ShaderMaterial>;
  private readonly dust: Points<BufferGeometry, ShaderMaterial>;
  private composer: EffectComposer | null = null;
  private bloom: UnrealBloomPass | null = null;
  private environment: WebGLRenderTarget | null = null;
  private readonly ray = new Raycaster();
  private readonly target = new Vector3();
  private readonly pointer = new Vector2();
  private readonly lean = new Vector2();
  private view: StageView | null = null;
  private palette: Palette = palettes.dark;
  private focus = 0;
  private ring = 0;
  private readonly shift = new Vector2();
  private distance = 1;
  private time = 0;
  private born = 0;
  private last = 0;
  private frame = 0;
  private running = false;
  private shown = true;
  private quality = 2;
  private slow = 0;
  private counted = 0;
  private width = 1;
  private height = 1;
  private disposed = false;

  constructor(canvas: HTMLCanvasElement) {
    this.renderer = new WebGLRenderer({
      canvas,
      antialias: true,
      powerPreference: "high-performance",
    });
    this.renderer.outputColorSpace = SRGBColorSpace;
    this.renderer.toneMapping = NeutralToneMapping;
    if (window.matchMedia("(pointer: coarse)").matches) this.quality = 1;

    this.instruments = this.places.map(
      (_, index) => new Instrument(index, this.palette),
    );
    for (const instrument of this.instruments) this.world.add(instrument.root);
    this.scene.add(this.world, this.lamp);

    this.backdrop = new ShaderMaterial({
      depthTest: false,
      depthWrite: false,
      uniforms: {
        edge: { value: new Color() },
        glow: { value: new Color() },
        center: { value: new Vector2(0.5, 0.5) },
        aspect: { value: 1 },
        reach: { value: 2.4 },
      },
      vertexShader: screenVertex,
      fragmentShader: `
        varying vec4 clip;
        ${backdropCode}
        void main() {
          gl_FragColor = vec4(backdrop(clip.xy * 0.5 + 0.5), 1.0);
          #include <tonemapping_fragment>
          #include <colorspace_fragment>
        }`,
    });
    this.back = new Mesh(new PlaneGeometry(2, 2), this.backdrop);
    this.back.frustumCulled = false;
    this.back.renderOrder = -10;
    this.scene.add(this.back);

    const spots = Array.from({ length: instrumentCount }, () => new Vector4());
    this.floor = new Mesh(
      new PlaneGeometry(70, 40),
      new ShaderMaterial({
        uniforms: {
          ...this.backdrop.uniforms,
          reflection: { value: this.mirror.texture },
          strength: { value: 0 },
          spots: { value: spots },
          spotColors: { value: spots.map(() => new Color()) },
          glowing: { value: 1 },
        },
        vertexShader: `
          varying vec4 clip;
          varying vec3 place;
          void main() {
            vec4 world = modelMatrix * vec4(position, 1.0);
            place = world.xyz;
            clip = projectionMatrix * viewMatrix * world;
            gl_Position = clip;
          }`,
        fragmentShader: `
          varying vec4 clip;
          varying vec3 place;
          uniform sampler2D reflection;
          uniform float strength;
          uniform float glowing;
          uniform vec4 spots[${instrumentCount}];
          uniform vec3 spotColors[${instrumentCount}];
          ${backdropCode}
          void main() {
            vec2 uv = clip.xy / clip.w * 0.5 + 0.5;
            vec3 base = backdrop(uv);
            vec3 color = base;
            for (int i = 0; i < ${instrumentCount}; i++) {
              vec2 away = (place.xz - spots[i].xy) * vec2(1.0, 1.35);
              float near = exp(-dot(away, away) / max(spots[i].z, 0.001));
              color += spotColors[i] * near * spots[i].w * glowing;
              color *= 1.0 - near * 0.34 * spots[i].z * (1.0 - glowing);
            }
            if (strength > 0.0) {
              float depth = max(place.z + 1.2, 0.0);
              float spread = 0.0025 + depth * 0.0035;
              vec3 sum = vec3(0.0);
              float turn = grain(uv * 517.0) * 6.2831;
              for (int i = 0; i < 14; i++) {
                float a = turn + float(i) * 2.39996;
                float r = sqrt((float(i) + 0.5) / 14.0) * spread;
                vec3 s = texture2D(reflection, uv + vec2(cos(a) / aspect, sin(a)) * r).rgb;
                sum += min(s, vec3(4.0));
              }
              vec3 seen = sum / 14.0;
              float fade = strength * exp(-depth * 0.42);
              color += (seen - edge) * fade;
            }
            gl_FragColor = vec4(max(color, vec3(0.0)), 1.0);
            #include <tonemapping_fragment>
            #include <colorspace_fragment>
          }`,
      }),
    );
    this.floor.rotation.x = -Math.PI / 2;
    this.floor.position.y = FLOOR;
    this.scene.add(this.floor);

    this.fibre = this.buildFibre();
    this.world.add(this.fibre);
    this.dust = this.buildDust();
    this.world.add(this.dust);

    this.camera.layers.enable(GLASS_LAYER);
    this.applyPalette();
    this.applyQuality();
    this.resize();
  }

  private buildFibre() {
    const geometry = new BufferGeometry();
    const along = new Float32Array(RINGS * SIDES);
    const index: number[] = [];
    for (let i = 0; i < RINGS; i++)
      for (let k = 0; k < SIDES; k++) {
        along[i * SIDES + k] = i / (RINGS - 1);
        if (i < RINGS - 1) {
          const a = i * SIDES + k,
            b = i * SIDES + ((k + 1) % SIDES);
          index.push(a, b, a + SIDES, b, b + SIDES, a + SIDES);
        }
      }
    geometry.setAttribute(
      "position",
      new BufferAttribute(new Float32Array(RINGS * SIDES * 3), 3),
    );
    geometry.setAttribute("along", new BufferAttribute(along, 1));
    geometry.setIndex(index);
    const mesh = new Mesh(
      geometry,
      new ShaderMaterial({
        side: DoubleSide,
        uniforms: {
          last: { value: 1 },
          time: { value: 0 },
          reveal: { value: 0 },
          dim: { value: new Color() },
          travel: { value: new Color() },
          levels: { value: new Float32Array(instrumentCount) },
          going: { value: new Float32Array(instrumentCount) },
          boost: { value: 1 },
        },
        vertexShader: `
          attribute float along;
          varying float at;
          void main() {
            at = along;
            gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
          }`,
        fragmentShader: `
          varying float at;
          uniform float last;
          uniform float time;
          uniform float reveal;
          uniform float boost;
          uniform vec3 dim;
          uniform vec3 travel;
          uniform float levels[${instrumentCount}];
          uniform float going[${instrumentCount}];
          void main() {
            if (at > reveal) discard;
            float t = at * last;
            int next = int(min(floor(t) + 1.0, last));
            float part = fract(t);
            float done = levels[next];
            float moving = going[next];
            float wave = 0.0;
            for (int i = 0; i < 3; i++) {
              float head = fract(time * 0.32 + float(i) / 3.0);
              float gap = part - head;
              wave += smoothstep(-0.2, 0.0, gap) * (1.0 - smoothstep(0.0, 0.012, gap));
            }
            vec3 color = mix(dim, travel * (0.5 + 0.9 * boost), done * (1.0 - moving));
            color = mix(color, travel * (0.32 + wave * (0.7 + 3.4 * boost)), moving);
            gl_FragColor = vec4(color, 1.0);
            #include <tonemapping_fragment>
            #include <colorspace_fragment>
          }`,
      }),
    );
    mesh.frustumCulled = false;
    return mesh;
  }

  private buildDust() {
    const count = 150;
    const place = new Float32Array(count * 3);
    let seed = 7;
    const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
    for (let i = 0; i < count; i++) {
      place[i * 3] = (random() - 0.5) * 17;
      place[i * 3 + 1] = FLOOR + 0.2 + random() * 5;
      place[i * 3 + 2] = -6 + random() * 11;
    }
    const geometry = new BufferGeometry();
    geometry.setAttribute("position", new BufferAttribute(place, 3));
    const points = new Points(
      geometry,
      new ShaderMaterial({
        transparent: true,
        depthWrite: false,
        uniforms: {
          ink: { value: new Color() },
          time: { value: 0 },
          size: { value: 1 },
        },
        vertexShader: `
          uniform float time;
          uniform float size;
          varying float fade;
          void main() {
            vec3 p = position;
            p.y += sin(time * 0.18 + position.x * 1.7) * 0.16;
            p.x += sin(time * 0.11 + position.z * 1.3) * 0.2;
            vec4 view = modelViewMatrix * vec4(p, 1.0);
            fade = 0.35 + 0.65 * fract(position.x * 13.7);
            gl_PointSize = size * (0.6 + fade) * 16.0 / -view.z;
            gl_Position = projectionMatrix * view;
          }`,
        fragmentShader: `
          uniform vec3 ink;
          varying float fade;
          void main() {
            float d = length(gl_PointCoord - 0.5);
            gl_FragColor = vec4(ink, smoothstep(0.5, 0.0, d) * 0.32 * fade);
            #include <tonemapping_fragment>
            #include <colorspace_fragment>
          }`,
      }),
    );
    points.frustumCulled = false;
    return points;
  }

  /** A photo studio made of light panels. Metal and glass only look real when they have something to reflect. */
  private light() {
    const dark = this.palette.glowing;
    const room = new Scene();
    room.background = new Color(dark ? 0x05070c : 0xaab2c0);
    const panel = (
      size: [number, number],
      at: [number, number, number],
      color: string,
      power: number,
    ) => {
      const mesh = new Mesh(
        new PlaneGeometry(...size),
        new MeshBasicMaterial({
          color: new Color(color).multiplyScalar(power),
          side: DoubleSide,
        }),
      );
      mesh.position.set(...at);
      mesh.lookAt(0, 0, 0);
      room.add(mesh);
    };
    panel([9, 4.5], [-3, 7, 4.5], "#ffffff", dark ? 3.2 : 8);
    panel(
      [7, 7],
      [2, 2.5, 10],
      dark ? "#b9c4e2" : "#ffffff",
      dark ? 0.62 : 1.4,
    );
    panel([1.5, 10], [8, 1.5, 2.5], "#ffffff", dark ? 4.4 : 10);
    panel(
      [0.8, 10],
      [-8.5, 0.5, -1.5],
      dark ? "#8fa3ff" : "#ffffff",
      dark ? 4.6 : 10,
    );
    panel([10, 0.7], [0, 3.4, -8], "#c6d4ff", dark ? 3 : 8);
    panel([3, 5], [5.5, -1, 8], "#8b9cc9", dark ? 0.5 : 2.4);
    panel([9, 9], [0, -8, 0], dark ? "#131a2c" : "#ffffff", dark ? 1 : 1.5);
    const generator = new PMREMGenerator(this.renderer);
    const next = generator.fromScene(room, 0.025);
    generator.dispose();
    room.traverse((item) => {
      if (item instanceof Mesh) {
        item.geometry.dispose();
        (item.material as MeshBasicMaterial).dispose();
      }
    });
    this.environment?.dispose();
    this.environment = next;
    this.scene.environment = next.texture;
    this.scene.environmentIntensity = dark ? 1.2 : 0.85;
  }

  private applyPalette() {
    const palette = this.palette;
    const edge = beforeToneMapping(palette.edge);
    this.backdrop.uniforms.edge.value.copy(edge);
    this.backdrop.uniforms.glow.value.copy(beforeToneMapping(palette.glow));
    this.renderer.setClearColor(edge, 1);
    this.floor.material.uniforms.glowing.value = palette.glowing ? 1 : 0;
    this.fibre.material.uniforms.dim.value.set(palette.fibre);
    this.fibre.material.uniforms.travel.value.set(palette.status.active);
    this.fibre.material.uniforms.boost.value = palette.glowing ? 1 : 0;
    this.dust.material.uniforms.ink.value.set(palette.outline);
    for (const instrument of this.instruments) instrument.paint(palette);
    if (this.bloom) this.bloom.enabled = palette.glowing;
    this.light();
  }

  /** 2: glass, reflection and bloom. 1: the same at a lower resolution. 0: plain and light on the GPU. */
  private applyQuality() {
    const rich = this.quality > 0;
    this.camera.layers.disableAll();
    this.camera.layers.enable(0);
    this.camera.layers.enable(rich ? GLASS_LAYER : FILM_LAYER);
    this.floor.material.uniforms.strength.value = rich
      ? this.palette.glowing
        ? 0.62
        : 0.3
      : 0;
    if (rich && !this.composer) {
      this.composer = new EffectComposer(
        this.renderer,
        new WebGLRenderTarget(16, 16, { type: HalfFloatType, samples: 4 }),
      );
      this.composer.addPass(new RenderPass(this.scene, this.camera));
      this.bloom = new UnrealBloomPass(new Vector2(16, 16), 0.2, 0.55, 1.9);
      this.bloom.enabled = this.palette.glowing;
      this.composer.addPass(this.bloom);
      this.composer.addPass(new OutputPass());
    } else if (!rich && this.composer) {
      this.composer.dispose();
      this.composer = null;
      this.bloom = null;
    }
  }

  resize() {
    const canvas = this.renderer.domElement;
    const box = canvas.parentElement?.getBoundingClientRect();
    if (!box?.width || !box.height) return;
    this.width = box.width;
    this.height = box.height;
    // Edges are smoothed four times, so a fixed pixel budget looks sharp and stays fluid on large screens.
    const ratio = Math.min(
      window.devicePixelRatio || 1,
      [1, 1.2, 1.5][this.quality],
      Math.max(0.75, Math.sqrt(PIXELS / (box.width * box.height))),
    );
    this.renderer.setPixelRatio(ratio);
    this.renderer.setSize(box.width, box.height, false);
    this.composer?.setPixelRatio(ratio);
    this.composer?.setSize(box.width, box.height);
    this.mirror.setSize(
      Math.round((box.width * ratio) / 2),
      Math.round((box.height * ratio) / 2),
    );
    this.dust.material.uniforms.size.value = ratio * 1.6;
    this.camera.aspect = box.width / box.height;
    this.wake();
  }

  update(view: StageView) {
    const first = !this.view;
    const themed = !this.view || this.view.theme !== view.theme;
    this.view = view;
    if (themed) {
      this.palette = palettes[view.theme];
      this.applyPalette();
      this.floor.material.uniforms.strength.value =
        this.quality > 0 ? (this.palette.glowing ? 0.62 : 0.3) : 0;
    }
    this.places.forEach((place, index) => {
      const order = view.steps.findIndex((step) => step.index === index);
      place.wanted = order < 0 ? 0 : 1;
      if (order >= 0) {
        if (place.presence < 0.02) place.order = order;
        place.target = order;
        this.instruments[index].show(view.steps[order].status);
      }
    });
    if (first) {
      this.focus = this.aim();
      this.ring = view.layout === "ring" ? 1 : 0;
      this.shift.set(...view.shift);
      this.distance = view.distance;
      this.places.forEach((place) => {
        place.order = place.target;
      });
    }
    this.wake();
  }

  private aim() {
    const steps = this.view?.steps ?? [];
    return Math.max(
      0,
      steps.findIndex((step) => step.index === this.view?.selected),
    );
  }

  /** Fades with the page, and stops drawing once it cannot be seen. */
  setShown(shown: boolean) {
    this.shown = shown;
    if (shown) this.wake();
  }
  point(x: number, y: number) {
    this.pointer.set(
      clamp((x / this.width) * 2 - 1, -1, 1),
      clamp(1 - (y / this.height) * 2, -1, 1),
    );
  }
  drag(distance: number) {
    const view = this.view;
    if (!view || view.still) return;
    const instrument = this.instruments[view.selected];
    if (instrument) instrument.turn = clamp(distance * 0.0035, -0.09, 0.09);
  }
  /** The step under the pointer, or null. */
  pick(x: number, y: number) {
    this.point(x, y);
    this.ray.setFromCamera(this.pointer, this.camera);
    let nearest: { index: number; distance: number } | null = null;
    this.instruments.forEach((instrument, index) => {
      if (this.places[index].presence < 0.5) return;
      const radius = 1.05 * instrument.root.scale.x;
      const distance = this.ray.ray.distanceToPoint(instrument.root.position);
      const away = this.ray.ray.origin.distanceTo(instrument.root.position);
      if (distance < radius && (!nearest || away < nearest.distance))
        nearest = { index, distance: away };
    });
    return (nearest as { index: number } | null)?.index ?? null;
  }

  private pose(order: number, out: Vector3) {
    const d = order - this.focus;
    const a = Math.abs(d);
    const count = Math.max(1, this.view?.steps.length ?? 1);
    out.set(
      (d * 3.02) / (1 + 0.1 * a),
      0.07 * Math.sin(d * 1.7) + 0.1 * a,
      -1.25 * Math.pow(a, 1.15),
    );
    if (this.ring > 0.001) {
      const angle = Math.PI / 2 - (d / count) * Math.PI * 2 - this.time * 0.06;
      const radius = 1.15 + count * 0.24;
      ringPose.set(
        Math.cos(angle) * radius,
        0.25 - Math.sin(angle) * 0.85,
        Math.sin(angle) * radius * 0.95 - 0.6,
      );
      out.lerp(ringPose, this.ring);
    }
    return out;
  }

  private wake() {
    if (this.running || this.disposed || !this.view || !this.shown) return;
    this.running = true;
    this.last = performance.now();
    this.counted = 0;
    this.slow = 0;
    this.frame = requestAnimationFrame(this.loop);
  }

  private readonly loop = (now: number) => {
    if (this.disposed || !this.view) return;
    const still = this.view.still;
    const passed = Math.min(0.05, Math.max(0.001, (now - this.last) / 1000));
    this.measure(now - this.last);
    this.last = now;
    if (still) {
      // Jump to the final arrangement and draw it once.
      for (let i = 0; i < 40; i++) this.step(0.2, true);
      this.draw();
      this.running = false;
      return;
    }
    this.step(passed, false);
    this.draw();
    if (this.shown) this.frame = requestAnimationFrame(this.loop);
    else this.running = false;
  };

  private measure(milliseconds: number) {
    if (this.view?.still || document.hidden || milliseconds > 400) return;
    this.counted++;
    if (this.counted < 20) return;
    this.slow = lerp(this.slow || milliseconds, milliseconds, 0.05);
    if (this.counted > 90 && this.slow > 22 && this.quality > 0) {
      this.quality--;
      this.counted = 0;
      this.slow = 0;
      this.applyQuality();
      this.resize();
    }
  }

  private step(dt: number, settle: boolean) {
    const view = this.view!;
    if (!settle) this.time += dt;
    this.born = Math.min(1, this.born + dt / (settle ? 0.2 : 2.1));
    const arrive = 1 - Math.pow(1 - this.born, 4);
    this.focus = damp(this.focus, this.aim(), 3.6, dt);
    this.ring = damp(this.ring, view.layout === "ring" ? 1 : 0, 2.8, dt);
    this.shift.x = damp(this.shift.x, view.shift[0], 2.8, dt);
    this.shift.y = damp(this.shift.y, view.shift[1], 2.8, dt);
    this.distance = damp(this.distance, view.distance, 2.8, dt);
    this.lean.x = damp(this.lean.x, settle ? 0 : this.pointer.x, 2.2, dt);
    this.lean.y = damp(this.lean.y, settle ? 0 : this.pointer.y, 2.2, dt);

    const uniforms = this.floor.material.uniforms;
    const levels = this.fibre.material.uniforms.levels.value as Float32Array;
    const going = this.fibre.material.uniforms.going.value as Float32Array;
    this.instruments.forEach((instrument, index) => {
      const place = this.places[index];
      place.order = damp(place.order, place.target, 3.6, dt);
      place.presence = damp(place.presence, place.wanted, 4, dt);
      const near = Math.exp(-Math.pow(place.order - this.focus, 2) * 1.3);
      const root = instrument.root;
      this.pose(place.order, root.position);
      const late = clamp(arrive * 1.5 - place.order * 0.09, 0, 1);
      root.position.y +=
        (1 - late) * -1.1 + Math.sin(this.time * 0.7 + index * 1.9) * 0.035;
      root.position.z -= (1 - late) * 5;
      const size = lerp(0.74 + 0.42 * near, 0.6 + 0.16 * near, this.ring);
      root.scale.setScalar(Math.max(0.0001, size * place.presence * late));
      root.visible = place.presence > 0.01;
      instrument.tick(this.time, settle ? 0.12 : dt, near);
      const spot = uniforms.spots.value[index] as Vector4;
      spot.set(
        root.position.x,
        root.position.z,
        0.95 * root.scale.x,
        instrument.lightLevel * 0.02 * place.presence * late,
      );
      uniforms.spotColors.value[index].copy(instrument.lightColor);
      const order = view.steps.findIndex((step) => step.index === index);
      if (order >= 0) {
        const status = view.steps[order].status;
        levels[order] = status === "complete" || status === "active" ? 1 : 0;
        going[order] = status === "active" ? 1 : 0;
        if (index === view.selected) {
          this.lamp.position.copy(root.position);
          this.lamp.color.copy(instrument.lightColor);
          this.lamp.intensity = this.palette.glowing
            ? instrument.lightLevel * 0.55
            : 0;
        }
      }
    });

    const count = view.steps.length;
    this.fibre.visible = count > 1;
    this.fibre.material.uniforms.last.value = Math.max(1, count - 1);
    this.fibre.material.uniforms.time.value = this.time;
    this.fibre.material.uniforms.reveal.value = clamp(
      arrive * 1.25 - 0.2,
      0,
      1,
    );
    this.dust.material.uniforms.time.value = this.time;
    if (count > 1) this.drawFibre(count - 1);

    this.scene.environmentRotation.y = this.time * 0.07 + this.lean.x * 0.25;
    this.placeCamera(arrive);
  }

  private placeCamera(arrive: number) {
    const aspect = this.camera.aspect;
    const narrow = clamp(1.45 / aspect, 1, 2.1);
    const away =
      12.6 * this.distance * lerp(1, narrow, 0.42) + (1 - arrive) * 3.5;
    this.camera.position.set(
      this.lean.x * 0.75,
      1.25 + this.lean.y * 0.35 + (1 - arrive) * 0.9,
      away,
    );
    this.camera.lookAt(this.target.set(0, 0.02, -0.4));
    const x = Math.round(-this.shift.x * this.width);
    const y = Math.round(-this.shift.y * this.height);
    this.camera.setViewOffset(
      this.width,
      this.height,
      x,
      y,
      this.width,
      this.height,
    );
    this.camera.updateMatrixWorld();
    this.backdrop.uniforms.aspect.value = aspect;
    this.backdrop.uniforms.center.value.set(
      0.5 + this.shift.x,
      0.5 - this.shift.y - 0.02,
    );
  }

  private drawFibre(last: number) {
    const attribute = this.fibre.geometry.getAttribute(
      "position",
    ) as BufferAttribute;
    const array = attribute.array as Float32Array;
    this.pose(-0.001, before);
    for (let i = 0; i < RINGS; i++) {
      const t = (i / (RINGS - 1)) * last;
      this.pose(t, here);
      this.pose(t + 0.01, ahead);
      ahead.sub(here).normalize();
      side.crossVectors(ahead, up).normalize();
      lift.crossVectors(side, ahead);
      for (let k = 0; k < SIDES; k++) {
        const angle = (k / SIDES) * Math.PI * 2;
        const u = Math.cos(angle) * 0.0125,
          v = Math.sin(angle) * 0.0125;
        const at = (i * SIDES + k) * 3;
        array[at] = here.x + side.x * u + lift.x * v;
        array[at + 1] = here.y + side.y * u + lift.y * v;
        array[at + 2] = here.z + side.z * u + lift.z * v;
      }
    }
    attribute.needsUpdate = true;
  }

  private draw() {
    if (this.quality > 0) {
      // The mirrored world is drawn from the same camera, so the floor can read it at its own pixel.
      this.world.scale.y = -1;
      this.world.position.y = 2 * FLOOR;
      this.floor.visible = this.back.visible = false;
      this.camera.layers.disable(GLASS_LAYER);
      this.camera.layers.enable(FILM_LAYER);
      this.renderer.setRenderTarget(this.mirror);
      this.renderer.clear();
      this.renderer.render(this.scene, this.camera);
      this.renderer.setRenderTarget(null);
      this.camera.layers.enable(GLASS_LAYER);
      this.camera.layers.disable(FILM_LAYER);
      this.floor.visible = this.back.visible = true;
      this.world.scale.y = 1;
      this.world.position.y = 0;
    }
    if (this.composer) this.composer.render();
    else this.renderer.render(this.scene, this.camera);
  }

  dispose() {
    this.disposed = true;
    cancelAnimationFrame(this.frame);
    for (const instrument of this.instruments) instrument.dispose();
    for (const item of [this.floor, this.back, this.fibre, this.dust]) {
      item.geometry.dispose();
      item.material.dispose();
    }
    this.composer?.dispose();
    this.environment?.dispose();
    this.mirror.dispose();
    this.renderer.dispose();
  }
}
const up = new Vector3(0, 1, 0);
const here = new Vector3(),
  ahead = new Vector3(),
  before = new Vector3(),
  side = new Vector3(),
  lift = new Vector3(),
  ringPose = new Vector3();
