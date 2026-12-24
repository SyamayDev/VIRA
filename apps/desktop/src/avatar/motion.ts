import type { VRMHumanBoneName } from "@pixiv/three-vrm";
import type { Reach, Side } from "./arms";

export type Emotion = "netral" | "senang" | "semangat" | "usil" | "malu" | "bingung" | "kaget" | "sedih" | "khawatir" | "ngantuk" | "ngambek";
export type Activity = "idle" | "listening" | "thinking" | "speaking" | "error";
export type Gesture = "wave" | "nod" | "shake" | "hop" | "tilt" | "think" | "giggle" | "stretch" | "present" | "shy" | "cheer" | "yay" | "peace" | "sulk" | "touched" | "point" | "lean" | "look" | "sway";
export type Euler = [number, number, number];
export type Pose = Partial<Record<VRMHumanBoneName, Euler>>;

/** Sudut ditulis untuk VRM 1.0 (menghadap +Z). Model VRM 0.x dibalik saat dipasang ke tulang. */
export const REST: Pose = {
  leftUpperArm: [0.08, 0.05, -1.24], rightUpperArm: [0.08, -0.05, 1.24],
  leftLowerArm: [0, -0.28, -0.1], rightLowerArm: [0, 0.28, 0.1],
  leftHand: [0, 0, -0.08], rightHand: [0, 0, 0.08],
  leftUpperLeg: [0, 0, 0.02], rightUpperLeg: [0, 0, -0.02],
};

/** Beberapa gerakan untuk setiap perasaan, dipilih bergantian supaya reaksinya tidak selalu sama. */
export const EMOTIONS: Record<Emotion, { face: Record<string, number>; pose: Pose; gestures?: Gesture[] }> = {
  netral: { face: { relaxed: 0.15 }, pose: {} },
  senang: { face: { happy: 0.75 }, pose: { head: [-0.04, 0, 0.07], chest: [-0.03, 0, 0] }, gestures: ["nod", "sway", "peace", "tilt"] },
  semangat: { face: { happy: 0.9 }, pose: { head: [-0.09, 0, 0], chest: [-0.07, 0, 0] }, gestures: ["cheer", "yay", "hop"] },
  usil: { face: { relaxed: 0.6, happy: 0.35 }, pose: { head: [0.05, 0.12, -0.16], spine: [0, 0.06, 0] }, gestures: ["giggle", "lean", "peace"] },
  malu: { face: { relaxed: 0.55, happy: 0.2, sad: 0.12 }, pose: { head: [0.15, -0.16, 0.1], spine: [0.04, 0.05, 0] }, gestures: ["shy"] },
  bingung: { face: { surprised: 0.15, sad: 0.12 }, pose: { head: [0.02, 0.05, 0.22], neck: [0, 0, 0.05] }, gestures: ["think", "tilt"] },
  kaget: { face: { surprised: 0.95 }, pose: { head: [-0.13, 0, 0], chest: [-0.09, 0, 0] }, gestures: ["hop", "touched"] },
  sedih: { face: { sad: 0.8 }, pose: { head: [0.2, 0.05, 0.06], chest: [0.07, 0, 0], spine: [0.04, 0, 0] }, gestures: ["touched"] },
  khawatir: { face: { sad: 0.45, surprised: 0.1 }, pose: { head: [0.08, 0, 0.13], chest: [0.03, 0, 0] }, gestures: ["touched", "tilt"] },
  ngantuk: { face: { relaxed: 0.5, blink: 0.45 }, pose: { head: [0.16, 0, 0.12], spine: [0.05, 0, 0] }, gestures: ["stretch"] },
  ngambek: { face: { angry: 0.5, sad: 0.15 }, pose: { head: [0.02, 0.2, 0.07], chest: [-0.04, 0, 0] }, gestures: ["sulk"] },
};

export const ACTIVITY: Record<Activity, Pose> = {
  idle: {},
  listening: { head: [0.03, 0.03, 0.09], chest: [0.04, 0, 0] },
  thinking: { head: [-0.08, 0.2, 0.08], neck: [0, 0.05, 0] },
  speaking: {},
  error: { head: [0.08, 0, 0.12] },
};

const bump = (t: number) => Math.sin(Math.PI * t);
/** Naik cepat, tahan, turun perlahan. */
const hold = (t: number, rise = 0.18, fall = 0.25) => smooth(Math.min(1, t / rise)) * smooth(Math.min(1, (1 - t) / fall));
export const smooth = (x: number) => x * x * (3 - 2 * x);

export interface Fingers { side: Side; only: string[] }
const POINTING: Fingers = { side: "right", only: ["Middle", "Ring", "Little"] };
export type Arms2 = Partial<Record<Side, Reach>>;
/** `at` ditambahkan di atas pose berjalan. `arms` memindahkan tangan ke sasaran, dan pegasnya yang membuat gerakan masuk dan keluarnya halus. */
export const GESTURES: Record<Gesture, { seconds: number; at: (t: number) => Pose & { y?: number }; arms?: Arms2; fingers?: Fingers }> = {
  wave: {
    seconds: 2.7, arms: { right: "lambai" },
    at: (t) => {
      const k = hold(t, 0.2, 0.25);
      const w = Math.sin(t * 27);
      return { rightLowerArm: [0, 0, w * 0.13 * k], rightHand: [0, w * 0.1 * k, w * 0.2 * k], head: [0, 0, 0.1 * k], chest: [0, -0.05 * k, 0], hips: [0, 0, -0.03 * k] };
    },
  },
  nod: { seconds: 0.85, at: (t) => ({ head: [Math.sin(t * Math.PI * 3) * 0.11 * (1 - t), 0, 0] }) },
  shake: { seconds: 1, at: (t) => ({ head: [0, Math.sin(t * Math.PI * 4) * 0.2 * (1 - t), 0] }) },
  hop: { seconds: 0.55, at: (t) => ({ y: bump(t) * 0.035, leftUpperArm: [0, 0, 0.16 * bump(t)], rightUpperArm: [0, 0, -0.16 * bump(t)] }) },
  tilt: { seconds: 1.8, at: (t) => ({ head: [0, 0, 0.12 * hold(t)], neck: [0, 0, 0.04 * hold(t)] }) },
  think: {
    seconds: 2.8,
    at: (t) => {
      const k = hold(t);
      // Tangan ke dagu. Sudutnya dihitung supaya buku jari berhenti tepat di bawah dagu.
      const curl: Pose = {};
      for (const f of ["Middle", "Ring", "Little"] as const) {
        curl[`right${f}Proximal`] = [0, 0, 0.9 * k];
        curl[`right${f}Intermediate`] = [0, 0, 1.1 * k];
      }
      curl.rightIndexProximal = [0, 0, 0.35 * k];
      curl.rightIndexIntermediate = [0, 0, 0.6 * k];
      return { rightUpperArm: [-0.65 * k, -0.16 * k, 0.19 * k], rightLowerArm: [-0.03 * k, 2.19 * k, 0.3 * k], rightHand: [-0.01 * k, 0.58 * k, -0.1 * k], head: [0.03 * k, -0.08 * k, 0.03 * k], ...curl };
    },
  },
  giggle: {
    seconds: 1.9, arms: { right: "mulut" },
    at: (t) => ({ chest: [Math.sin(t * 62) * 0.02 * hold(t), 0, 0], head: [0.07 * hold(t), 0, Math.sin(t * 31) * 0.02 * hold(t)], leftShoulder: [0, 0, 0.09 * bump(t)], rightShoulder: [0, 0, -0.09 * bump(t)] }),
  },
  shy: {
    seconds: 3, arms: { left: "pipi", right: "pipi" },
    at: (t) => ({ hips: [0, Math.sin(t * 15) * 0.05 * hold(t), 0], spine: [0, Math.sin(t * 15) * 0.05 * hold(t), 0], head: [0.05 * hold(t), 0, Math.sin(t * 15) * 0.06 * hold(t)] }),
  },
  cheer: {
    seconds: 1.9, arms: { left: "semangat", right: "semangat" },
    at: (t) => ({ y: Math.abs(Math.sin(t * Math.PI * 4)) * 0.022 * hold(t), head: [-0.05 * hold(t), 0, 0], leftUpperArm: [0, 0, Math.sin(t * Math.PI * 8) * 0.07 * hold(t)], rightUpperArm: [0, 0, -Math.sin(t * Math.PI * 8) * 0.07 * hold(t)] }),
  },
  yay: { seconds: 1.7, arms: { left: "sorak", right: "sorak" }, at: (t) => ({ y: bump(Math.min(1, t * 1.8)) * 0.04, chest: [-0.08 * hold(t), 0, 0], head: [-0.06 * hold(t), 0, 0] }) },
  peace: {
    seconds: 2.4, arms: { right: "damai" }, fingers: { side: "right", only: ["Ring", "Little"] },
    at: (t) => ({ head: [0, 0, -0.16 * hold(t)], spine: [0, 0, -0.05 * hold(t)], hips: [0, 0, 0.05 * hold(t)] }),
  },
  sulk: {
    seconds: 3.2, arms: { left: "pinggang", right: "pinggang" },
    at: (t) => ({ head: [-0.03 * hold(t), 0.2 * hold(t), 0.03 * hold(t)], chest: [-0.06 * hold(t), 0.05 * hold(t), 0], leftShoulder: [0, 0, 0.07 * hold(t)], rightShoulder: [0, 0, -0.07 * hold(t)] }),
  },
  touched: { seconds: 2.8, arms: { left: "dada", right: "dada" }, at: (t) => ({ head: [0.03 * hold(t), 0, 0.08 * hold(t)], spine: [0.03 * hold(t), 0, 0] }) },
  point: { seconds: 2.2, arms: { right: "tunjuk" }, fingers: POINTING, at: (t) => ({ head: [-0.02 * hold(t), 0, -0.07 * hold(t)], chest: [0, 0.05 * hold(t), 0] }) },
  lean: {
    seconds: 3.4, arms: { left: "belakang", right: "belakang" },
    at: (t) => {
      const k = hold(t, 0.22, 0.25);
      return { hips: [0.1 * k, 0, 0], spine: [0.13 * k, 0, 0.03 * k], neck: [-0.08 * k, 0, 0], head: [-0.14 * k, 0, (0.12 + Math.sin(t * 12) * 0.04) * k] };
    },
  },
  look: {
    seconds: 3.6,
    at: (t) => {
      const k = Math.sin(t * Math.PI * 2) * hold(t, 0.12, 0.12);
      return { head: [0, k * 0.36, k * 0.04], neck: [0, k * 0.12, 0], chest: [0, k * 0.1, 0] };
    },
  },
  sway: {
    seconds: 3.4, arms: { left: "belakang", right: "belakang" },
    at: (t) => {
      const k = Math.sin(t * Math.PI * 4) * hold(t, 0.2, 0.2);
      return { hips: [0, k * 0.12, k * 0.04], spine: [0, k * 0.05, -k * 0.05], chest: [0, k * 0.04, -k * 0.03], head: [0, -k * 0.05, k * 0.1] };
    },
  },
  stretch: {
    seconds: 3.4, arms: { left: "depan", right: "depan" },
    at: (t) => {
      const k = hold(t, 0.3, 0.3);
      return { chest: [-0.14 * k, 0, 0], spine: [-0.04 * k, 0, 0.05 * k], head: [-0.13 * k, 0, 0.06 * k], leftShoulder: [0, 0, 0.12 * k], rightShoulder: [0, 0, -0.12 * k] };
    },
  },
  present: { seconds: 2, arms: { left: "buka" }, at: (t) => ({ head: [0, 0.1 * hold(t), 0.05 * hold(t)], chest: [0, 0.05 * hold(t), 0] }) },
};

/** Gaya berdiri yang berganti sendiri setiap belasan detik. side memindahkan berat badan ke kiri (1) atau kanan (-1). */
export const STANCES: { arms: Arms2; side: number; pose?: Pose }[] = [
  { arms: {}, side: 0.7 },
  { arms: { left: "depan", right: "depan" }, side: 0.25, pose: { chest: [0.01, 0, 0] } },
  { arms: { left: "belakang", right: "belakang" }, side: -0.6, pose: { chest: [-0.04, 0, 0] } },
  { arms: { right: "pinggang" }, side: -1, pose: { head: [0, 0, 0.03] } },
  { arms: {}, side: -0.8 },
  { arms: { left: "pinggang" }, side: 1, pose: { head: [0, 0, -0.03] } },
];

/** Berat badan bertumpu di satu kaki: pinggul miring, badan mengimbangi, dan kaki tetap menapak. */
export function weightShift(side: number): Pose {
  return {
    hips: [0, side * 0.04, side * 0.05], spine: [0, -side * 0.02, -side * 0.055], chest: [0, -side * 0.02, -side * 0.02], head: [0, 0, side * 0.03],
    leftUpperLeg: [0, 0, -side * 0.05], rightUpperLeg: [0, 0, -side * 0.05],
  };
}

/** Gerakan tangan saat bicara. Dipilih acak dan berganti mengikuti irama ucapan. */
export const BEATS: { arms: Arms2; pose?: Pose; fingers?: Fingers }[] = [
  { arms: { right: "jelaskan" }, pose: { chest: [0, 0.05, 0], head: [0, 0, -0.04] } },
  { arms: { left: "jelaskan" }, pose: { chest: [0, -0.05, 0], head: [0, 0, 0.05] } },
  { arms: { left: "jelaskan", right: "jelaskan" }, pose: { spine: [0.02, 0, 0] } },
  { arms: { left: "buka", right: "buka" }, pose: { chest: [-0.03, 0, 0], head: [-0.03, 0, 0.03] } },
  { arms: { right: "buka" }, pose: { chest: [0, 0.06, 0], head: [0, 0.05, -0.06] } },
  { arms: { right: "dada" }, pose: { head: [0.02, 0, 0.07] } },
  { arms: { right: "tunjuk" }, fingers: POINTING, pose: { head: [-0.02, 0, -0.05] } },
  { arms: { left: "depan", right: "depan" }, pose: { head: [0.03, 0, 0.06] } },
];
/** Perasaan yang lebih tenang memakai gerakan yang lebih kecil. */
export const SOFT_BEATS = [5, 7];

/** Gerak kecil yang tidak berulang persis, dari beberapa gelombang dengan periode berbeda. */
export function drift(t: number, seed: number): number {
  return Math.sin(t * 0.37 + seed) * 0.5 + Math.sin(t * 0.83 + seed * 2.1) * 0.3 + Math.sin(t * 1.71 + seed * 3.7) * 0.2;
}

export function idlePose(t: number, calm: number): Pose {
  const breath = Math.sin(t * 1.65);
  return {
    hips: [0, drift(t, 1) * 0.03 * calm, drift(t, 2) * 0.018 * calm],
    spine: [breath * 0.012, drift(t, 3) * 0.02 * calm, -drift(t, 2) * 0.014 * calm],
    chest: [-breath * 0.018, 0, drift(t, 4) * 0.012 * calm],
    neck: [0, drift(t, 5) * 0.04 * calm, 0],
    head: [drift(t, 6) * 0.03 * calm, drift(t, 7) * 0.05 * calm, drift(t, 8) * 0.035 * calm],
    leftShoulder: [0, 0, breath * 0.012], rightShoulder: [0, 0, -breath * 0.012],
    leftUpperArm: [drift(t, 9) * 0.02 * calm, 0, breath * 0.012], rightUpperArm: [drift(t, 10) * 0.02 * calm, 0, -breath * 0.012],
    leftLowerArm: [0, drift(t, 11) * 0.05 * calm, 0], rightLowerArm: [0, -drift(t, 12) * 0.05 * calm, 0],
  };
}

/** Anggukan dan ayunan kecil saat bicara, mengikuti keras lemahnya suara. */
export function talkPose(t: number, level: number): Pose {
  const l = Math.min(1, level * 1.4);
  return {
    head: [Math.sin(t * 5.2) * 0.03 * l + 0.03 * l, Math.sin(t * 1.3) * 0.06 * l, Math.sin(t * 1.9) * 0.045 * l],
    neck: [Math.sin(t * 5.2 - 0.5) * 0.015 * l, 0, 0], chest: [Math.sin(t * 2.3) * 0.014 * l, Math.sin(t * 1.1) * 0.03 * l, 0],
    leftLowerArm: [0, Math.sin(t * 4.1) * 0.1 * l, 0], rightLowerArm: [0, Math.sin(t * 4.4 + 1) * 0.1 * l, 0],
    leftHand: [0, 0, Math.sin(t * 4.8) * 0.12 * l], rightHand: [0, 0, Math.sin(t * 5.1 + 2) * 0.12 * l],
  };
}

/** Pegas untuk setiap tulang: badan bergerak lebih dulu dan tenang, kepala dan tangan menyusul dengan sedikit ayunan. Ini yang membuat gerakannya tidak kaku. */
export function spring(bone: string, folding = false): { speed: number; damping: number } {
  if (/Proximal|Intermediate|Distal/.test(bone)) return { speed: 13, damping: 1 };
  if (/Hand/.test(bone)) return { speed: 9.5, damping: 0.68 };
  // Siku menekuk dulu baru lengan naik, dan sebaliknya saat turun. Tanpa ini tangan mengayun lebar seperti baling-baling.
  if (/LowerArm/.test(bone)) return folding ? { speed: 13, damping: 0.9 } : { speed: 3.6, damping: 0.95 };
  if (/UpperArm/.test(bone)) return folding ? { speed: 5.5, damping: 0.85 } : { speed: 8, damping: 1 };
  if (/Shoulder/.test(bone)) return { speed: 7.5, damping: 0.85 };
  if (bone === "head") return { speed: 8, damping: 0.62 };
  if (bone === "neck") return { speed: 7, damping: 0.75 };
  if (/Leg|Foot/.test(bone)) return { speed: 5, damping: 1 };
  return { speed: 5, damping: 0.85 };
}

/** Bergoyang pelan mengikuti ketukan tetap sekitar 100 per menit. Kaki tetap di tempat. */
export function dancePose(t: number, k: number): Pose {
  const beat = t * Math.PI * 1.67;
  const side = Math.sin(beat / 2);
  const bob = Math.abs(Math.sin(beat / 2));
  return {
    hips: [0, side * 0.07 * k, side * 0.05 * k], spine: [0, -side * 0.05 * k, -side * 0.07 * k], chest: [bob * 0.03 * k, 0, -side * 0.04 * k],
    neck: [bob * 0.05 * k, 0, side * 0.03 * k], head: [bob * 0.05 * k, 0, side * 0.09 * k],
    leftUpperArm: [-0.12 * k, 0, (0.14 + side * 0.07) * k], rightUpperArm: [-0.12 * k, 0, (-0.14 + side * 0.07) * k],
    leftLowerArm: [0, (-1.15 - side * 0.2) * k, -0.25 * k], rightLowerArm: [0, (1.15 - side * 0.2) * k, 0.25 * k],
    leftUpperLeg: [0, 0, -side * 0.05 * k], rightUpperLeg: [0, 0, -side * 0.05 * k],
  };
}

const FINGERS = ["Index", "Middle", "Ring", "Little"] as const;
export function fingers(): Pose {
  const out: Pose = {};
  FINGERS.forEach((f, i) => {
    const curl = 0.2 + i * 0.07;
    for (const [seg, k] of [["Proximal", 1], ["Intermediate", 1.25], ["Distal", 0.7]] as const) {
      out[`left${f}${seg}` as VRMHumanBoneName] = [0, 0, -curl * k];
      out[`right${f}${seg}` as VRMHumanBoneName] = [0, 0, curl * k];
    }
  });
  out.leftThumbProximal = [0, 0.25, 0];
  out.rightThumbProximal = [0, -0.25, 0];
  return out;
}

export function addPose(target: Map<string, Euler>, pose: Pose, weight = 1): void {
  for (const [bone, e] of Object.entries(pose)) {
    if (!Array.isArray(e)) continue;
    const cur = target.get(bone) ?? [0, 0, 0];
    target.set(bone, [cur[0] + e[0] * weight, cur[1] + e[1] * weight, cur[2] + e[2] * weight]);
  }
}
