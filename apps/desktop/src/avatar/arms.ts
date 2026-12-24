import { Euler as ThreeEuler, Quaternion, Vector3 } from "three";
import type { Euler, Pose } from "./motion";

/**
 * Pose lengan yang dihitung untuk tubuh setiap karakter, supaya tangan benar-benar sampai di pipi, pinggang, atau dagu
 * walau panjang lengannya berbeda. Semua sudut dan posisi memakai arah VRM 1.0: menghadap +Z, tangan kiri di +X.
 */
export interface Body { shoulder: Vector3; elbow: Vector3; wrist: Vector3; knuckle: Vector3; head: Vector3; hips: Vector3 }

type Spot = [number, number, number];
/** Posisi pergelangan dari sebuah patokan, arah jari, dan arah telapak. elbow adalah arah siku dari bahu, kalau perlu. Ditulis untuk tangan kiri. */
interface Target { from: "head" | "shoulder" | "hips"; at: Spot; point: Spot; palm: Spot; curl?: number; elbow?: Spot }

const OPEN = 0.12;
const FIST = 1.35;

export const TARGETS = {
  pipi: { from: "head", at: [0.092, -0.105, 0.075], point: [0.02, 1, -0.05], palm: [-1, 0.1, -0.3], curl: 0.16 },
  mulut: { from: "head", at: [0.075, -0.075, 0.135], point: [-0.75, 0.65, -0.05], palm: [-0.1, -0.1, -1], curl: 0.25 },
  depan: { from: "hips", at: [0.075, 0.03, 0.165], point: [-0.75, -0.6, 0.1], palm: [-0.2, -0.1, -1], curl: 0.3 },
  belakang: { from: "hips", at: [0.09, 0.03, -0.15], point: [-0.8, -0.5, -0.1], palm: [0, 0, -1], curl: 0.3 },
  pinggang: { from: "hips", at: [0.19, 0.125, 0.03], point: [-0.6, -0.45, 0.6], palm: [-0.7, -0.5, -0.5], curl: 0.35, elbow: [0.75, -0.6, -0.25] },
  dada: { from: "shoulder", at: [-0.01, -0.13, 0.17], point: [-0.95, 0.25, -0.05], palm: [-0.05, 0, -1], curl: 0.15 },
  semangat: { from: "shoulder", at: [0.085, -0.03, 0.17], point: [-0.1, 1, 0.05], palm: [-0.6, 0, -0.8], curl: FIST },
  sorak: { from: "shoulder", at: [0.09, 0.3, 0.06], point: [0.1, 1, 0.05], palm: [-0.4, 0, 0.9], curl: FIST },
  lambai: { from: "head", at: [0.185, -0.03, 0.1], point: [0.08, 1, 0.05], palm: [0, 0, 1], curl: OPEN },
  damai: { from: "head", at: [0.165, -0.06, 0.13], point: [-0.12, 1, 0.05], palm: [-0.1, 0, 1], curl: OPEN },
  buka: { from: "shoulder", at: [0.13, -0.2, 0.2], point: [0.55, 0.3, 0.8], palm: [-0.2, 0.95, -0.2], curl: OPEN },
  jelaskan: { from: "shoulder", at: [0.06, -0.13, 0.23], point: [0.15, 0.75, 0.6], palm: [-0.75, 0.35, 0.2], curl: 0.22 },
  tunjuk: { from: "shoulder", at: [0.1, 0.0, 0.17], point: [-0.05, 1, 0.1], palm: [-0.45, 0, 0.9], curl: OPEN },
} satisfies Record<string, Target>;
export type Reach = keyof typeof TARGETS;
export type Side = "left" | "right";
export type Arms = Record<Reach, Pose>;

const START = [0.08, 0.05, -1.24, 0, -0.5, 0, 0, 0];
const LIMITS: [number, number][] = [[-1.7, 1.7], [-1.7, 1.3], [-1.55, 1.2], [-1.5, 1.5], [-2.55, 0], [-0.3, 0.3], [-0.5, 0.5], [-1.15, 1.15]];
const STEP = 0.002;

/** Mencari sudut lengan kiri yang paling dekat dengan sasaran, dengan batas sendi manusia. */
export function solve(body: Body, t: Target): { pose: Pose; miss: number } {
  const u = body.wrist.distanceTo(body.shoulder) / 0.433;
  const o1 = body.elbow.clone().sub(body.shoulder);
  const o2 = body.wrist.clone().sub(body.elbow);
  const o3 = body.knuckle.clone().sub(body.wrist).normalize();
  const goal = body[t.from].clone().setX(t.from === "shoulder" ? body.shoulder.x : 0).add(new Vector3(...t.at).multiplyScalar(u));
  const point = new Vector3(...t.point).normalize();
  const palm = new Vector3(...t.palm).normalize();
  const bend = t.elbow && new Vector3(...t.elbow).normalize().multiplyScalar(o1.length()).add(body.shoulder);
  const e = new ThreeEuler();
  const [q, r, s] = [new Quaternion(), new Quaternion(), new Quaternion()];
  const [elbow, wrist, dir, face] = [new Vector3(), new Vector3(), new Vector3(), new Vector3()];
  const place = (x: number[]) => {
    q.setFromEuler(e.set(x[0]!, x[1]!, x[2]!, "XYZ"));
    r.setFromEuler(e.set(x[3]!, x[4]!, 0, "XYZ")).premultiply(q);
    s.setFromEuler(e.set(x[5]!, x[6]!, x[7]!, "XYZ")).premultiply(r);
    elbow.copy(o1).applyQuaternion(q).add(body.shoulder);
    wrist.copy(o2).applyQuaternion(r).add(elbow);
    dir.copy(o3).applyQuaternion(s);
    face.set(0, -1, 0).applyQuaternion(s);
  };
  const cost = (x: number[]) => {
    place(x);
    let c = (wrist.distanceToSquared(goal) / (u * u)) * 400 + dir.distanceToSquared(point) * 0.7 + face.distanceToSquared(palm) * 0.35;
    // Siku tidak menembus badan, dan tidak terangkat lebih tinggi dari bahu kecuali memang harus.
    c += Math.max(0, body.shoulder.x * 1.05 - elbow.x) ** 2 * 300 + Math.max(0, elbow.y - body.shoulder.y + 0.02) ** 2 * 60;
    if (bend) c += (elbow.distanceToSquared(bend) / (u * u)) * 12;
    for (let i = 0; i < 8; i++) c += (x[i]! - START[i]!) ** 2 * 0.012;
    return c;
  };
  let best: number[] = START;
  let low = Infinity;
  for (const lift of [0, 0.7]) {
    const x = START.map((v, i) => (i === 0 ? v - lift : i === 4 ? v - lift * 1.6 : v));
    const pace = x.map(() => 0.25);
    let now = cost(x);
    for (let round = 0; round < 160; round++) {
      for (let i = 0; i < 8; i++) {
        const old = x[i]!;
        let moved = false;
        for (const way of [1, -1]) {
          x[i] = Math.min(LIMITS[i]![1], Math.max(LIMITS[i]![0], old + pace[i]! * way));
          const c = cost(x);
          if (c < now - 1e-9) {
            now = c;
            moved = true;
            break;
          }
          x[i] = old;
        }
        pace[i] = moved ? Math.min(0.4, pace[i]! * 1.3) : Math.max(STEP, pace[i]! * 0.55);
      }
      if (pace.every((p) => p <= STEP)) break;
    }
    if (now < low) [low, best] = [now, [...x]];
  }
  place(best);
  const [a, b, c, d, f, g, h, i] = best as [number, number, number, number, number, number, number, number];
  return { pose: { leftUpperArm: [a, b, c], leftLowerArm: [d, f, 0], leftHand: [g, h, i], ...curl("left", t.curl ?? 0.2) }, miss: wrist.distanceTo(goal) / u };
}

/** Jari menekuk bersama. Angka kecil berarti telapak terbuka. */
export function curl(side: Side, k: number, only?: readonly string[]): Pose {
  const out: Record<string, Euler> = {};
  const z = side === "left" ? -1 : 1;
  for (const [n, f] of ["Index", "Middle", "Ring", "Little"].entries()) {
    const bend = only && !only.includes(f) ? OPEN : k * (1 + n * 0.04);
    out[`${side}${f}Proximal`] = [0, 0, z * bend];
    out[`${side}${f}Intermediate`] = [0, 0, z * bend * 1.15];
    out[`${side}${f}Distal`] = [0, 0, z * bend * 0.7];
  }
  const thumb = !only && k > 1 ? 0.55 : only ? 0.6 : 0.25;
  out[`${side}ThumbProximal`] = [0, -z * thumb, 0];
  return out as Pose;
}

/** Cermin kiri dan kanan. */
export function mirror(p: Pose): Pose {
  return Object.fromEntries(Object.entries(p).map(([bone, e]) => [bone.startsWith("left") ? `right${bone.slice(4)}` : bone.startsWith("right") ? `left${bone.slice(5)}` : bone, [e[0], -e[1], -e[2]]]));
}

export function solveAll(body: Body): Arms {
  return Object.fromEntries(Object.entries(TARGETS).map(([name, t]) => [name, solve(body, t).pose])) as Arms;
}
