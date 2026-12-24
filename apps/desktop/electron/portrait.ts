import { closeSync, openSync, readFileSync, readSync, statSync, writeFileSync } from "node:fs";

const photoOf = (file: string) => file.replace(/\.vrm$/i, ".jpg");
const JPEG = "data:image/jpeg;base64,";

/** Foto yang dibuat VIRA sendiri saat karakternya tampil. Dianggap basi kalau berkas karakternya lebih baru. */
function photo(file: string): string | null {
  try {
    const p = photoOf(file);
    return statSync(p).mtimeMs >= statSync(file).mtimeMs ? JPEG + readFileSync(p).toString("base64") : null;
  } catch {
    return null;
  }
}

export function savePortrait(file: string, data: unknown): void {
  if (typeof data !== "string" || !data.startsWith(JPEG) || data.length > 400_000 || photo(file)) return;
  const b = Buffer.from(data.slice(JPEG.length), "base64");
  if (b[0] !== 0xff || b[1] !== 0xd8) return;
  try {
    writeFileSync(photoOf(file), b);
  } catch {
    // folder model tidak bisa ditulisi: daftar karakter memakai gambar bawaan berkasnya
  }
}

/** Gambar kecil yang tersimpan di dalam berkas VRM. Hanya bagian yang perlu yang dibaca, karena berkasnya belasan megabita. */
export function portrait(file: string): string | null {
  const own = photo(file);
  if (own) return own;
  const fd = openSync(file, "r");
  try {
    const read = (at: number, size: number) => {
      const b = Buffer.alloc(size);
      return b.subarray(0, readSync(fd, b, 0, size, at));
    };
    const head = read(0, 20);
    if (head.toString("latin1", 0, 4) !== "glTF") return null;
    const length = head.readUInt32LE(12);
    if (length > 32 * 1024 * 1024) return null;
    const j = JSON.parse(read(20, length).toString("utf8"));
    const old = j.extensions?.VRM?.meta?.texture;
    const image = j.extensions?.VRMC_vrm?.meta?.thumbnailImage ?? (old >= 0 ? j.textures?.[old]?.source : undefined);
    const { bufferView, mimeType } = j.images?.[image] ?? {};
    const view = j.bufferViews?.[bufferView];
    if (!view || view.byteLength > 8 * 1024 * 1024 || !/^image\/(png|jpeg)$/.test(mimeType)) return null;
    return `data:${mimeType};base64,${read(28 + length + (view.byteOffset ?? 0), view.byteLength).toString("base64")}`;
  } catch {
    return null;
  } finally {
    closeSync(fd);
  }
}
