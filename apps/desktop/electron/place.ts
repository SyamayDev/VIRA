export interface Box { x: number; y: number; width: number; height: number }
export type Side = "left" | "right";
export interface Place { x: number; y: number; side: Side }

/** Lebar kanvas karakter di dalam jendela (lihat .avatar di companion.css). Sisanya ruang untuk balon dan obrolan. */
const BODY = 450;

const clamp = (v: number, lo: number, hi: number) => Math.min(Math.max(v, lo), Math.max(lo, hi));
const offset = (side: Side, width: number, scale: number) => (side === "right" ? width - (BODY * scale) / 2 : (BODY * scale) / 2);

/** Titik tengah karakter di layar. Ini yang dilihat pengguna, bukan tepi jendelanya yang transparan. */
export const middle = (p: Place, width: number, scale: number) => p.x + offset(p.side, width, scale);

/** Menahan karakter di dalam layar tanpa memindahkan sisinya. Dipakai selama digeser. */
export function hold(p: Place, size: { width: number; height: number }, scale: number, area: Box): Place {
  const half = (BODY * scale) / 2;
  const c = clamp(middle(p, size.width, scale), area.x + half, area.x + area.width - half);
  // Jendela yang lebih tinggi dari layar dipasang rata bawah, supaya wajah dan tombolnya tetap terlihat.
  const low = area.y + area.height - size.height;
  return { x: Math.round(c - offset(p.side, size.width, scale)), y: Math.round(clamp(p.y, Math.min(area.y, low), low)), side: p.side };
}

/** Posisi akhir: karakter tetap di tempatnya, sedangkan balon dan obrolan pindah ke sisi yang masih punya ruang. */
export function settle(p: Place, size: { width: number; height: number }, scale: number, area: Box): Place {
  const at = hold(p, size, scale, area);
  const c = middle(at, size.width, scale);
  const spare = size.width - (BODY * scale) / 2;
  const left = c - spare >= area.x;
  const right = c + spare <= area.x + area.width;
  const side: Side = left && right ? (c > area.x + area.width * 0.42 ? "right" : "left") : left ? "right" : right ? "left" : c > area.x + area.width / 2 ? "right" : "left";
  return { x: Math.round(c - offset(side, size.width, scale)), y: at.y, side };
}
