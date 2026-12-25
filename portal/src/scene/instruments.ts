import {
  AdditiveBlending,
  BoxGeometry,
  CapsuleGeometry,
  Color,
  CylinderGeometry,
  Group,
  InstancedMesh,
  MathUtils,
  Mesh,
  MeshBasicMaterial,
  MeshPhysicalMaterial,
  NormalBlending,
  Object3D,
  ShaderMaterial,
  SphereGeometry,
  TorusGeometry,
} from "three";
import type { BufferGeometry, Material } from "three";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";
import type { Status } from "../domain";
import type { Palette } from "./palette";

/** Real glass is only drawn for the main camera. Reflections and slow machines get the film twin. */
export const GLASS_LAYER = 1;
export const FILM_LAYER = 2;

type Role = "metal" | "dark" | "glass" | "light";
type Part = { mesh: Mesh; role: Role; film: boolean; solid: Material };
type Motion = (time: number, energy: number, broken: number) => void;

const look: Record<
  Status,
  { shine: number; rough: number; light: number; energy: number }
> = {
  complete: { shine: 1, rough: 0.2, light: 1.7, energy: 0.4 },
  active: { shine: 1, rough: 0.16, light: 4.6, energy: 1 },
  waiting: { shine: 0.42, rough: 0.38, light: 0.12, energy: 0.14 },
  failed: { shine: 0.8, rough: 0.3, light: 3.4, energy: 0 },
  unknown: { shine: 0.2, rough: 0.5, light: 0, energy: 0.14 },
};

/** Only the silhouette is drawn, for a step whose result is not established. */
function outline() {
  return new ShaderMaterial({
    transparent: true,
    depthWrite: false,
    uniforms: {
      ink: { value: new Color() },
      strength: { value: 0.5 },
      fill: { value: 0.025 },
      sharpness: { value: 2.4 },
    },
    vertexShader: `
      varying float rim;
      void main() {
        vec4 view = modelViewMatrix * vec4(position, 1.0);
        #ifdef USE_INSTANCING
          view = modelViewMatrix * instanceMatrix * vec4(position, 1.0);
        #endif
        vec3 n = normalize(normalMatrix * normal);
        rim = 1.0 - abs(dot(n, normalize(-view.xyz)));
        gl_Position = projectionMatrix * view;
      }`,
    fragmentShader: `
      uniform vec3 ink;
      uniform float strength;
      uniform float fill;
      uniform float sharpness;
      varying float rim;
      void main() {
        gl_FragColor = vec4(ink, pow(rim, sharpness) * strength + fill);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }`,
  });
}

export class Instrument {
  /** Placed by the stage. */
  readonly root = new Group();
  private readonly body = new Group();
  private readonly parts: Part[] = [];
  private readonly metal = new MeshPhysicalMaterial({
    metalness: 1,
    clearcoat: 0.5,
    clearcoatRoughness: 0.12,
  });
  private readonly dark = new MeshPhysicalMaterial({
    metalness: 0.7,
    roughness: 0.34,
    clearcoat: 1,
    clearcoatRoughness: 0.08,
  });
  private readonly glass = new MeshPhysicalMaterial({
    transmission: 1,
    roughness: 0.11,
    thickness: 0.3,
    ior: 1.38,
    iridescence: 1,
    iridescenceIOR: 1.34,
    iridescenceThicknessMinimum: 140,
    iridescenceThicknessMaximum: 520,
    attenuationDistance: 2.6,
  });
  private readonly film = new MeshPhysicalMaterial({
    transparent: true,
    opacity: 0.3,
    roughness: 0.05,
    metalness: 0.1,
    iridescence: 1,
    iridescenceIOR: 1.34,
    iridescenceThicknessMinimum: 140,
    iridescenceThicknessMaximum: 520,
  });
  private readonly light = new MeshBasicMaterial();
  private readonly ghost = outline();
  private readonly motion: Motion;
  private readonly signal = new Color();
  private readonly metalInk = new Color();
  private readonly darkInk = new Color();
  private state: Status = "unknown";
  private palette!: Palette;
  private shine = 0;
  private glow = 0;
  private energy = 0.14;
  private broken = 0;
  private clock = 0;
  private settle = 0;
  /** Extra turn from dragging, decays on its own. */
  turn = 0;

  constructor(index: number, palette: Palette) {
    this.root.add(this.body);
    this.motion = builders[index](this);
    this.clock = index * 1.7;
    this.paint(palette);
    this.apply();
  }

  /** Adds one part. Glass gets a cheaper twin on another layer. */
  add(
    geometry: BufferGeometry,
    role: Role,
    parent: Object3D = this.body,
    count = 0,
  ) {
    const solid = this[role];
    const mesh = count
      ? new InstancedMesh(geometry, solid, count)
      : new Mesh(geometry, solid);
    parent.add(mesh);
    this.parts.push({ mesh, role, film: false, solid });
    if (role === "glass") {
      mesh.layers.set(GLASS_LAYER);
      const twin = new Mesh(geometry, this.film);
      twin.layers.set(FILM_LAYER);
      mesh.add(twin);
      this.parts.push({ mesh: twin, role, film: true, solid: this.film });
    }
    return mesh;
  }
  group(parent: Object3D = this.body) {
    const group = new Group();
    parent.add(group);
    return group;
  }
  get pose() {
    return this.body;
  }
  get lightColor() {
    return this.signal;
  }
  get lightLevel() {
    return this.glow;
  }

  paint(palette: Palette) {
    this.palette = palette;
    this.metalInk.set(palette.metal);
    this.darkInk.set(palette.dark);
    this.glass.attenuationColor.set(palette.glassTint);
    this.glass.color.set(palette.glass);
    this.film.color.set(palette.film);
    this.ghost.uniforms.ink.value.set(palette.outline);
    this.ghost.uniforms.strength.value = palette.outlineStrength;
    this.ghost.uniforms.fill.value = palette.outlineFill;
    this.ghost.uniforms.sharpness.value = palette.outlineSharpness;
    this.ghost.blending = palette.glowing ? AdditiveBlending : NormalBlending;
    this.signal.set(palette.status[this.state]);
  }
  show(state: Status) {
    if (state === this.state) return;
    this.state = state;
    this.settle = 1;
    this.apply();
  }
  private apply() {
    const hidden = this.state === "unknown";
    for (const part of this.parts) {
      part.mesh.material = hidden ? this.ghost : part.solid;
      part.mesh.visible = !(hidden && (part.role === "light" || part.film));
      if (part.role === "glass" && !part.film)
        part.mesh.layers.set(hidden ? 0 : GLASS_LAYER);
    }
  }

  tick(time: number, dt: number, focus: number) {
    const target = look[this.state];
    const follow = 1 - Math.exp(-dt * 3.4);
    this.shine += (target.shine - this.shine) * follow;
    this.glow += (target.light - this.glow) * follow;
    this.energy += (target.energy - this.energy) * follow;
    this.broken += ((this.state === "failed" ? 1 : 0) - this.broken) * follow;
    this.settle *= Math.exp(-dt * 5);
    this.turn *= Math.exp(-dt * 1.6);
    this.clock += dt * (0.25 + this.energy * 0.75);
    this.signal.lerp(
      paintColor.set(this.palette.status[this.state]),
      Math.min(1, follow * 1.6),
    );
    const floor = this.palette.dimmest;
    this.metal.color
      .copy(this.metalInk)
      .multiplyScalar(floor + (1 - floor) * this.shine);
    this.metal.roughness = target.rough;
    this.dark.color.copy(this.darkInk).multiplyScalar(0.5 + 0.5 * this.shine);
    const breath =
      this.state === "active" ? 0.82 + 0.18 * Math.sin(time * 2.6) : 1;
    this.light.color
      .copy(this.signal)
      .multiplyScalar(
        this.palette.glowing ? Math.max(this.glow * breath, 0.1) : 1,
      );
    this.motion(this.clock, this.energy, this.broken);
    this.body.rotation.y +=
      this.turn + (0.12 + 0.1 * focus) * dt * (1 - this.broken);
    this.root.scale.multiplyScalar(1 - 0.08 * this.settle);
  }

  dispose() {
    for (const part of this.parts) {
      part.mesh.geometry.dispose();
      if (part.mesh instanceof InstancedMesh) part.mesh.dispose();
    }
    for (const material of [
      this.metal,
      this.dark,
      this.glass,
      this.film,
      this.light,
      this.ghost,
    ])
      material.dispose();
  }
}
const paintColor = new Color();
const { lerp } = MathUtils;
const slot = new Object3D();

/** One instrument per step, in the order of the journey. */
const builders: ((it: Instrument) => Motion)[] = [
  // 1 · Request accepted: a gate whose blades open for a valid request.
  (it) => {
    it.pose.rotation.set(0.1, -0.5, 0);
    it.add(new TorusGeometry(1, 0.13, 40, 120), "metal");
    it.add(new TorusGeometry(0.82, 0.022, 16, 120), "light");
    it.add(new TorusGeometry(1.2, 0.018, 12, 120), "dark");
    const blades = Array.from({ length: 7 }, (_, i) => {
      const arm = it.group();
      arm.rotation.z = (i / 7) * Math.PI * 2;
      const blade = it.add(
        new RoundedBoxGeometry(0.86, 0.34, 0.035, 3, 0.016),
        i % 2 ? "dark" : "metal",
        arm,
      );
      blade.position.set(0.1, 0.52, -0.09 + i * 0.026);
      return blade;
    });
    const lens = it.add(new SphereGeometry(0.42, 48, 32), "glass");
    lens.scale.z = 0.3;
    lens.position.z = 0.12;
    return (t, energy, broken) => {
      const open = 0.16 + 0.12 * energy + 0.05 * Math.sin(t * 1.4) * energy;
      blades.forEach((blade, i) => {
        blade.rotation.z = 0.42 + open + (i === 2 ? broken * 0.7 : 0);
        blade.position.y = 0.5 + open * 0.3;
      });
    };
  },
  // 2 · Coordinate work: a gyroscope that keeps its axis when it is disturbed.
  (it) => {
    const outer = it.group(),
      middle = it.group(outer),
      inner = it.group(middle);
    it.add(new TorusGeometry(1.08, 0.05, 28, 140), "metal", outer);
    it.add(new TorusGeometry(0.86, 0.042, 24, 120), "dark", middle);
    it.add(new TorusGeometry(0.65, 0.036, 24, 100), "metal", inner);
    for (const [parent, radius, axis] of [
      [middle, 0.97, "x"],
      [inner, 0.755, "y"],
    ] as const)
      for (const side of [-1, 1]) {
        const pin = it.add(new SphereGeometry(0.062, 20, 16), "metal", parent);
        pin.position[axis] = side * radius;
      }
    it.add(new SphereGeometry(0.36, 56, 40), "glass");
    it.add(new SphereGeometry(0.055, 32, 24), "light");
    return (t, _energy, broken) => {
      outer.rotation.set(0.35, 0, 0.3);
      middle.rotation.x = t * 0.7 + broken * 0.9;
      inner.rotation.y = t * 1.05;
    };
  },
  // 3 · Provision infrastructure: foundations that settle into place.
  (it) => {
    it.pose.rotation.set(0.42, 0.78, 0);
    const roles: Role[] = ["dark", "glass", "metal", "glass"];
    const slabs = roles.map((role) =>
      it.add(new RoundedBoxGeometry(1.52, 0.2, 1.52, 5, 0.075), role),
    );
    const plate = it.add(
      new RoundedBoxGeometry(1.2, 0.03, 1.2, 3, 0.014),
      "light",
    );
    const posts = [-1, 1].flatMap((x) =>
      [-1, 1].map((z) => {
        const post = it.add(new CylinderGeometry(0.03, 0.03, 1.4, 16), "metal");
        post.position.set(x * 0.56, 0, z * 0.56);
        return post;
      }),
    );
    return (t, energy, broken) => {
      const gap = 0.36 + 0.05 * energy * Math.sin(t * 1.6);
      slabs.forEach((slab, i) => {
        slab.position.y = (i - 1.5) * gap;
        slab.position.x = i === 2 ? broken * 0.3 : 0;
        slab.rotation.y = i === 3 ? broken * 0.35 : 0;
      });
      plate.position.y = 0.5 * (slabs[1].position.y + slabs[2].position.y);
      posts.forEach((post) => (post.scale.y = gap / 0.36));
    };
  },
  // 4 · Publish and promote: a sealed package made of its layers.
  (it) => {
    it.pose.rotation.set(0.5, 0.6, 0);
    const cells: { mesh: Mesh; x: number; y: number; z: number }[] = [];
    for (let i = 0; i < 8; i++) {
      const role: Role =
        i === 6 || i === 1 ? "glass" : i % 3 ? "dark" : "metal";
      cells.push({
        mesh: it.add(new RoundedBoxGeometry(0.62, 0.62, 0.62, 5, 0.1), role),
        x: i & 1 ? 1 : -1,
        y: i & 2 ? 1 : -1,
        z: i & 4 ? 1 : -1,
      });
    }
    it.add(new SphereGeometry(0.12, 32, 24), "light");
    return (t, energy, broken) => {
      const gap = 0.345 + 0.035 * energy * (1 + Math.sin(t * 1.8));
      cells.forEach(({ mesh, x, y, z }, i) => {
        const push = i === 7 ? broken * 0.35 : 0;
        mesh.position.set(x * (gap + push), y * (gap + push), z * gap);
        mesh.rotation.z = i === 7 ? broken * 0.5 : 0;
      });
    };
  },
  // 5 · Reconcile workload: a helm that brings every part back to its place.
  (it) => {
    it.pose.rotation.set(0.38, -0.35, 0);
    const wheel = it.group();
    const hub = it.add(
      new CylinderGeometry(0.33, 0.33, 0.3, 7),
      "metal",
      wheel,
    );
    hub.rotation.x = Math.PI / 2;
    const core = it.add(
      new CylinderGeometry(0.1, 0.1, 0.33, 7),
      "light",
      wheel,
    );
    core.rotation.x = Math.PI / 2;
    it.add(new TorusGeometry(0.88, 0.022, 12, 120), "dark", wheel);
    const pods = Array.from({ length: 7 }, (_, i) => {
      const arm = it.group(wheel);
      arm.rotation.z = (i / 7) * Math.PI * 2;
      const spoke = it.add(
        new CylinderGeometry(0.022, 0.022, 0.5, 12),
        "metal",
        arm,
      );
      spoke.position.y = 0.55;
      const pod = it.add(
        new CapsuleGeometry(0.14, 0.17, 8, 24),
        i === 1 || i === 4 ? "glass" : i % 2 ? "dark" : "metal",
        arm,
      );
      pod.position.y = 0.95;
      return pod;
    });
    return (t, energy, broken) => {
      wheel.rotation.z = t * 0.32;
      pods.forEach((pod, i) => {
        const drift = Math.max(0, Math.sin(t * 1.1 + i * 0.9)) * 0.1 * energy;
        pod.position.y = 0.95 + drift + (i === 3 ? broken * 0.4 : 0);
        pod.position.z = i === 5 ? broken * 0.4 : 0;
      });
    };
  },
  // 6 · Verify outcome: a lens inside a graduated ring.
  (it) => {
    it.pose.rotation.set(0.16, 0.45, 0);
    it.add(new SphereGeometry(0.72, 72, 56), "glass");
    const ring = it.group();
    it.add(new TorusGeometry(1.06, 0.055, 28, 140), "metal", ring);
    const ticks = it.add(
      new BoxGeometry(0.009, 0.07, 0.012),
      "dark",
      ring,
      60,
    ) as unknown as InstancedMesh;
    for (let i = 0; i < 60; i++) {
      const angle = (i / 60) * Math.PI * 2;
      slot.position.set(Math.cos(angle) * 0.95, Math.sin(angle) * 0.95, 0);
      slot.rotation.set(0, 0, angle - Math.PI / 2);
      slot.scale.set(1, i % 5 ? 0.6 : 1.25, 1);
      slot.updateMatrix();
      ticks.setMatrixAt(i, slot.matrix);
    }
    const target = it.group();
    it.add(new TorusGeometry(0.27, 0.02, 16, 80), "light", target);
    it.add(new SphereGeometry(0.075, 24, 18), "light", target);
    return (t, energy, broken) => {
      ring.rotation.set(0.12 + broken * 0.5, 0, t * 0.22);
      target.rotation.set(0, -it.pose.rotation.y, 0);
      target.scale.setScalar(lerp(1, 1 + 0.12 * Math.sin(t * 2), energy));
    };
  },
];
export const instrumentCount = builders.length;
