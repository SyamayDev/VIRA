/** Membaca rekaman contoh di jendela ini saja. Berkasnya tidak dikirim ke mana pun selain ke inti VIRA di laptop yang sama. */
export const RATE = 24000;
export const LEAST = 3;
export const MOST = 6 * 60;
const TOO_LONG = 30 * 60;

export class SampleError extends Error {}

const lengthOf = (file: File) => new Promise<number>((done) => {
  const url = URL.createObjectURL(file);
  const a = new Audio();
  const end = (n: number) => { URL.revokeObjectURL(url); done(Number.isFinite(n) ? n : 0); };
  a.preload = "metadata";
  a.onloadedmetadata = () => end(a.duration);
  a.onerror = () => end(0);
  a.src = url;
  setTimeout(() => end(0), 4000);
});

/** Semua bentuk yang dikenal Chromium: MP3, WAV, M4A, OGG, FLAC, dan suara di dalam video MP4 atau WebM. */
export async function decode(file: File): Promise<Float32Array> {
  if (file.size > 400 * 1048576) throw new SampleError("Berkasnya terlalu besar. Pilih rekaman yang lebih pendek, paling besar 400 MB.");
  if ((await lengthOf(file)) > TOO_LONG) throw new SampleError("Rekamannya lebih dari 30 menit. Potong dulu, cukup bagian yang berisi suaranya.");
  let b: AudioBuffer;
  try {
    b = await new OfflineAudioContext(1, 1, RATE).decodeAudioData(await file.arrayBuffer());
  } catch {
    throw new SampleError("Berkas ini tidak bisa dibaca sebagai suara. Pakai MP3, WAV, M4A, OGG, FLAC, atau video MP4.");
  }
  const out = new Float32Array(b.length);
  for (let c = 0; c < b.numberOfChannels; c++) {
    const x = b.getChannelData(c);
    for (let i = 0; i < x.length; i++) out[i]! += x[i]! / b.numberOfChannels;
  }
  if (out.length < RATE * LEAST) throw new SampleError(`Rekamannya terlalu pendek. Butuh paling sedikit ${LEAST} detik, dan paling bagus 10 detik atau lebih.`);
  return out;
}

/** Dipotong-potong karena satu pesan ke inti dibatasi 1 MB. */
export function pack(x: Float32Array, size = 300_000): string[] {
  const out: string[] = [];
  for (let at = 0; at < x.length; at += size) {
    const part = Int16Array.from(x.subarray(at, at + size), (v) => Math.max(-1, Math.min(1, v)) * 32767);
    const bytes = new Uint8Array(part.buffer);
    let s = "";
    for (let i = 0; i < bytes.length; i += 32768) s += String.fromCharCode(...bytes.subarray(i, i + 32768));
    out.push(btoa(s));
  }
  return out;
}

/** Tinggi gelombang untuk digambar, satu angka per batang. */
export function peaks(x: Float32Array, bars: number): number[] {
  const step = x.length / bars;
  const p = Array.from({ length: bars }, (_, i) => {
    let m = 0;
    for (let k = Math.floor(i * step); k < Math.floor((i + 1) * step); k += 4) m = Math.max(m, Math.abs(x[k]!));
    return m;
  });
  const top = Math.max(...p, 0.01);
  return p.map((v) => v / top);
}
