import type { VRM } from "@pixiv/three-vrm";
import { type Mesh, type Object3D, type SkinnedMesh, type Texture, Vector3 } from "three";

/** crown: ujung atas rambut, telinga, atau topi. floor: telapak kaki. tall: jarak keduanya. */
export interface Bounds { crown: number; floor: number; tall: number }

/** Titik yang diperiksa per bagian. Karakter yang sangat rumit cukup diwakili sebagian titiknya. */
const POINTS = 60_000;

/**
 * Ujung atas dihitung dari kulit yang menempel di kepala saja, supaya sayap, senjata, atau aksesori melayang tidak membuat
 * karakternya tampak kecil di jendela. Begitu juga ekor atau jubah yang menjulur ke bawah kaki.
 */
export function measure(vrm: VRM): Bounds {
  const headBone = vrm.humanoid.getRawBoneNode("head")!;
  const ofHead = new Set<Object3D>();
  headBone.traverse((o) => ofHead.add(o));
  const head = headBone.getWorldPosition(new Vector3()).y;
  const feet = (["leftFoot", "rightFoot"] as const).map((b) => vrm.humanoid.getRawBoneNode(b)?.getWorldPosition(new Vector3()).y ?? Infinity);
  const v = new Vector3();
  let [top, crown, low] = [-Infinity, -Infinity, Infinity];
  vrm.scene.traverse((o) => {
    const mesh = o as Mesh;
    const at = mesh.isMesh && mesh.geometry.getAttribute("position");
    if (!at) return;
    const skin = (mesh as SkinnedMesh).isSkinnedMesh ? (mesh as SkinnedMesh) : null;
    const index = skin?.geometry.getAttribute("skinIndex");
    const weight = skin?.geometry.getAttribute("skinWeight");
    const isHead = skin?.skeleton.bones.map((b) => ofHead.has(b));
    const step = Math.max(1, Math.ceil(at.count / POINTS));
    for (let i = 0; i < at.count; i += step) {
      const y = mesh.getVertexPosition(i, v).applyMatrix4(mesh.matrixWorld).y;
      if (!Number.isFinite(y)) continue;
      top = Math.max(top, y);
      low = Math.min(low, y);
      let share = isHead ? 0 : ofHead.has(mesh) ? 1 : 0;
      if (isHead && index && weight) for (let k = 0; k < 4; k++) if (isHead[index.getComponent(i, k)]) share += weight.getComponent(i, k);
      if (share > 0.5) crown = Math.max(crown, y);
    }
  });
  if (!Number.isFinite(top)) throw new Error("Karakter ini tidak punya bentuk yang bisa ditampilkan");
  if (!Number.isFinite(crown)) crown = top;
  const foot = Math.min(...feet);
  // Sepatu setebal apa pun jarang lebih dari seperlima jarak mata kaki ke kepala.
  const floor = Number.isFinite(foot) ? Math.max(low, foot - (head - foot) * 0.2) : low;
  return { crown, floor, tall: Math.max(0.001, crown - floor) };
}

const LIMIT = 2048;

/** Tekstur raksasa dikecilkan. Jendela VIRA tidak sampai seribu titik, sedangkan tekstur 8K memakan memori kartu grafis yang dipakai otaknya. */
export async function slim(root: Object3D): Promise<void> {
  const big = new Map<object, Texture[]>();
  root.traverse((o) => {
    const mesh = o as Mesh;
    if (!mesh.isMesh) return;
    for (const m of [mesh.material].flat()) {
      const uniforms = Object.values((m as unknown as { uniforms?: Record<string, { value: unknown }> }).uniforms ?? {}).map((u) => u?.value);
      for (const t of [...Object.values(m), ...uniforms] as Texture[]) {
        const image = t?.isTexture && (t.image as ImageBitmap | undefined);
        if (!image || !(image instanceof ImageBitmap) || Math.max(image.width, image.height) <= LIMIT) continue;
        const same = big.get(image) ?? [];
        if (!same.includes(t)) big.set(image, [...same, t]);
      }
    }
  });
  for (const [image, textures] of big as Map<ImageBitmap, Texture[]>) {
    const k = LIMIT / Math.max(image.width, image.height);
    const small = await createImageBitmap(image, {
      resizeWidth: Math.max(1, Math.round(image.width * k)), resizeHeight: Math.max(1, Math.round(image.height * k)), resizeQuality: "high", premultiplyAlpha: "none", colorSpaceConversion: "none",
    }).catch(() => null);
    if (!small) continue;
    for (const t of textures) {
      t.image = small;
      t.needsUpdate = true;
    }
    image.close();
  }
}
