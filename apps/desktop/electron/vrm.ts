import { open } from "node:fs/promises";
import { basename, extname } from "node:path";

/** Isi berkas karakter yang perlu diketahui sebelum dipakai. Semuanya dibaca dari berkasnya, tidak ada yang ditebak. */
export interface CharacterInfo {
  title: string;
  author: string;
  version: "0" | "1";
  /** Siapa yang diizinkan pembuatnya memakai karakter ini. Kosong berarti tidak ditulis. */
  allowed: "everyone" | "author" | "licensed" | "";
  commercial: boolean | null;
  license: string;
  credit: boolean;
  bytes: number;
  triangles: number;
  mouth: boolean;
  blink: boolean;
  emotions: boolean;
}

/** Penolakan dengan alasan yang bisa langsung dibaca pengguna. */
export class Refused extends Error {}

export const MAX_BYTES = 300 * 1024 * 1024;
export const MAX_TRIANGLES = 1_500_000;
const MAX_JSON = 64 * 1024 * 1024;
const BONES = ["hips", "spine", "head", ...["left", "right"].flatMap((s) => ["UpperArm", "LowerArm", "Hand", "UpperLeg", "LowerLeg", "Foot"].map((b) => s + b))];
const PACKED: Record<string, string> = { KHR_draco_mesh_compression: "Draco", EXT_meshopt_compression: "Meshopt", KHR_meshopt_compression: "Meshopt", KHR_texture_basisu: "Basis" };

const OTHER: Record<string, string> = {
  ".vroid": "Ini berkas proyek VRoid Studio. Buka di VRoid Studio, pilih Export, lalu Export as VRM. Hasil ekspornya yang ditambahkan ke sini.",
  ".zip": "Ini berkas ZIP. Ekstrak dulu, lalu pilih berkas .vrm di dalamnya.",
  ".rar": "Ini berkas RAR. Ekstrak dulu, lalu pilih berkas .vrm di dalamnya.",
  ".7z": "Ini berkas 7z. Ekstrak dulu, lalu pilih berkas .vrm di dalamnya.",
  ".vrma": "Ini berkas gerakan, bukan karakter. Yang dibutuhkan berkas .vrm.",
};
const MODEL = [".glb", ".gltf", ".fbx", ".pmx", ".pmd", ".obj", ".blend", ".unitypackage", ".vrc", ".vsf", ".vsfavatar", ".model3", ".moc3"];

const text = (v: unknown, max = 80) => (typeof v === "string" ? v.replace(/[\p{Cc}\p{Cf}]/gu, " ").replace(/\s+/g, " ").trim().slice(0, max) : "");
const list = (v: unknown): any[] => (Array.isArray(v) ? v : []);

/** Membaca daftar isi berkas VRM dan menolak yang tidak akan bisa dipakai VIRA. */
export async function inspect(path: string): Promise<CharacterInfo> {
  const kind = extname(path).toLowerCase();
  if (OTHER[kind]) throw new Refused(OTHER[kind]);
  if (MODEL.includes(kind)) throw new Refused(`Berkas ${kind} belum bisa dipakai. Karakternya harus berformat VRM, yaitu berkas berakhiran .vrm.`);
  if (kind !== ".vrm") throw new Refused("Pilih berkas karakter berakhiran .vrm.");
  const file = await open(path, "r").catch(() => {
    throw new Refused("Berkasnya tidak bisa dibuka. Pastikan berkasnya masih ada dan tidak sedang dipakai program lain.");
  });
  try {
    const { size } = await file.stat();
    if (!size) throw new Refused("Berkas ini kosong. Coba unduh ulang.");
    if (size > MAX_BYTES) throw new Refused(`Berkas ini ${mb(size)}, terlalu besar. Paling besar ${mb(MAX_BYTES)}. Kecilkan dulu teksturnya di aplikasi pembuatnya.`);
    const read = async (at: number, length: number) => {
      const b = Buffer.alloc(length);
      const { bytesRead } = await file.read(b, 0, length, at);
      return b.subarray(0, bytesRead);
    };
    const head = await read(0, 20);
    if (head.toString("latin1", 0, 4) !== "glTF" || head.length < 20) throw new Refused("Isi berkas ini bukan karakter VRM, walau namanya berakhiran .vrm.");
    if (head.readUInt32LE(8) > size) throw new Refused("Berkas ini terpotong, kemungkinan unduhannya belum selesai. Coba unduh ulang.");
    const length = head.readUInt32LE(12);
    const broken = new Refused("Berkas ini rusak sehingga isinya tidak bisa dibaca. Coba unduh ulang atau ekspor ulang.");
    if (head.readUInt32LE(4) !== 2 || head.toString("latin1", 16, 20) !== "JSON" || length > MAX_JSON || 20 + length > size) throw broken;
    let j: any;
    try {
      j = JSON.parse((await read(20, length)).toString("utf8"));
    } catch {
      throw broken;
    }
    return describe(j, size, basename(path, extname(path)));
  } finally {
    await file.close();
  }
}

function describe(j: any, bytes: number, name: string): CharacterInfo {
  const one = j?.extensions?.VRMC_vrm;
  const zero = j?.extensions?.VRM;
  if (!one && !zero) throw new Refused("Ini model 3D biasa, bukan karakter VRM. Ubah dulu menjadi VRM, misalnya lewat VRoid Studio atau Blender dengan pengaya VRM.");

  const bones = new Set<string>(one ? Object.entries(one.humanoid?.humanBones ?? {}).filter(([, v]: any) => Number.isInteger(v?.node)).map(([k]) => k)
    : list(zero.humanoid?.humanBones).filter((b) => Number.isInteger(b?.node) && b.node >= 0).map((b) => String(b.bone)));
  const missing = BONES.filter((b) => !bones.has(b));
  if (missing.length) throw new Refused(`Kerangka karakter ini belum lengkap, jadi tidak bisa digerakkan. Yang kurang: ${missing.slice(0, 4).map(BONE).join(", ")}${missing.length > 4 ? `, dan ${missing.length - 4} lagi` : ""}.`);

  const outside = [...list(j.buffers), ...list(j.images)].some((x) => typeof x?.uri === "string" && !x.uri.startsWith("data:"));
  if (outside) throw new Refused("Karakter ini mengambil sebagian isinya dari berkas atau alamat lain. Ekspor ulang menjadi satu berkas .vrm yang utuh.");
  const packed = list(j.extensionsRequired).map((x) => PACKED[x]).find(Boolean);
  if (packed) throw new Refused(`Karakter ini dimampatkan dengan ${packed}, yang belum didukung VIRA. Ekspor ulang tanpa pemampatan.`);

  let triangles = 0;
  for (const m of list(j.meshes)) for (const p of list(m?.primitives)) {
    const count = Number(j.accessors?.[p?.indices ?? p?.attributes?.POSITION]?.count) || 0;
    if ((p?.mode ?? 4) === 4) triangles += Math.floor(count / 3);
  }
  if (!triangles) throw new Refused("Karakter ini tidak punya bentuk yang bisa ditampilkan.");
  if (triangles > MAX_TRIANGLES) throw new Refused(`Karakter ini terlalu rumit, ${count(triangles)} segitiga. Paling banyak ${count(MAX_TRIANGLES)}. Sederhanakan dulu di aplikasi pembuatnya.`);

  // Ekspresi hanya dihitung kalau benar-benar mengubah sesuatu, karena banyak berkas menuliskan namanya tanpa isi.
  const moves = new Set<string>();
  const binds = (e: any) => [e?.morphTargetBinds, e?.materialColorBinds, e?.textureTransformBinds, e?.binds, e?.materialValues].some((b) => list(b).length > 0);
  if (one) for (const [k, e] of Object.entries(one.expressions?.preset ?? {})) binds(e) && moves.add(k);
  else for (const g of list(zero.blendShapeMaster?.blendShapeGroups)) binds(g) && moves.add(String(g.presetName ?? "").toLowerCase());
  const has = (...names: string[]) => names.some((n) => moves.has(n));

  const m = (one ?? zero).meta ?? {};
  const allowed = String((one ? m.avatarPermission : m.allowedUserName) ?? "").toLowerCase();
  const author = one ? list(m.authors).map((a) => text(a, 40)).filter(Boolean).slice(0, 3).join(", ") : text(m.author);
  return {
    title: text(text(one ? m.name : m.title).replaceAll("_", " "), 40) || text(name.replaceAll("_", " "), 40) || "Karakter baru",
    author, version: one ? "1" : "0",
    allowed: allowed === "everyone" ? "everyone" : allowed === "onlyauthor" ? "author" : /licensed/.test(allowed) ? "licensed" : "",
    commercial: one ? (m.commercialUsage ? m.commercialUsage !== "personalNonProfit" : null) : m.commercialUssageName ? m.commercialUssageName === "Allow" : null,
    license: one ? (/vrm\.dev\/licenses\/1\.0/.test(m.licenseUrl ?? "") ? "VRM Public License 1.0" : text(m.licenseUrl)) : text(m.licenseName).replaceAll("_", " ").replace(/^Other$/i, "Lisensi sendiri"),
    credit: one ? m.creditNotation === "required" : /^CC_BY/i.test(m.licenseName ?? ""),
    bytes, triangles,
    mouth: has("aa", "a") || bones.has("jaw"), blink: has("blink") || (has("blinkleft", "blink_l") && has("blinkright", "blink_r")) || (moves.has("blinkLeft") && moves.has("blinkRight")),
    emotions: has("happy", "joy", "sad", "sorrow", "angry", "relaxed", "fun", "surprised"),
  };
}

const PART: Record<string, string> = { hips: "pinggul", spine: "tulang punggung", head: "kepala", UpperArm: "lengan atas", LowerArm: "lengan bawah", Hand: "tangan", UpperLeg: "paha", LowerLeg: "betis", Foot: "kaki" };
const BONE = (b: string) => PART[b] ?? `${PART[b.replace(/^(left|right)/, "")]} ${b.startsWith("left") ? "kiri" : "kanan"}`;
const count = (n: number) => n.toLocaleString("id-ID");
export const mb = (n: number) => `${Math.max(0.1, n / 1024 / 1024).toLocaleString("id-ID", { maximumFractionDigits: n > 10 * 1024 * 1024 ? 0 : 1 })} MB`;
