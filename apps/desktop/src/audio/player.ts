import type { Mouth } from "../avatar/Avatar";

const QUIET: Mouth = { aa: 0, ih: 0, ou: 0, ee: 0, oh: 0, level: 0 };

export function decodeBase64(s: string): ArrayBuffer {
  const bin = atob(s);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out.buffer;
}

/** Memutar potongan suara berurutan, disambung tepat per sampel tanpa tumpang tindih, dan menghitung bentuk mulut dari suara yang sedang keluar. */
export class Player {
  private ctx = new AudioContext({ latencyHint: "interactive" });
  private gain = this.ctx.createGain();
  private duck = this.ctx.createGain();
  private analyser = this.ctx.createAnalyser();
  private freq = new Uint8Array(0);
  private wave = new Float32Array(0);
  /** Potongan yang sedang dan akan diputar. Yang pertama adalah yang sekarang terdengar. */
  private queue: { src: AudioBufferSourceNode; text: string }[] = [];
  private endAt = 0;
  private generation = 0;
  private decoding: Promise<void> = Promise.resolve();
  private pending = 0;
  onStart: ((text: string) => void) | null = null;
  onIdle: (() => void) | null = null;

  constructor() {
    this.analyser.fftSize = 1024;
    this.analyser.smoothingTimeConstant = 0.35;
    this.freq = new Uint8Array(this.analyser.frequencyBinCount);
    this.wave = new Float32Array(this.analyser.fftSize);
    this.analyser.connect(this.duck).connect(this.gain).connect(this.ctx.destination);
  }

  get playing(): boolean {
    return this.pending > 0 || this.queue.length > 0;
  }

  setVolume(v: number): void {
    this.gain.gain.setTargetAtTime(v, this.ctx.currentTime, 0.03);
  }

  /** Mengecilkan suara saat ada yang menyela, sebelum dipastikan itu memang ucapan dan bukan gema. */
  setDucked(on: boolean): void {
    this.duck.gain.setTargetAtTime(on ? 0.18 : 1, this.ctx.currentTime, 0.05);
  }

  add(wav: string, text: string): void {
    const g = this.generation;
    this.pending++;
    this.decoding = this.decoding.then(async () => {
      try {
        if (this.ctx.state === "suspended") await this.ctx.resume();
        const buffer = await this.ctx.decodeAudioData(decodeBase64(wav));
        if (g === this.generation) this.schedule(buffer, text);
      } catch (e) {
        console.error("Suara tidak bisa diputar", e);
      } finally {
        if (g === this.generation && --this.pending === 0 && !this.queue.length) this.onIdle?.();
      }
    });
  }

  private schedule(buffer: AudioBuffer, text: string): void {
    const src = this.ctx.createBufferSource();
    src.buffer = buffer;
    src.connect(this.analyser);
    src.onended = () => {
      if (this.queue[0]?.src !== src) return;
      this.queue.shift();
      if (this.queue.length) this.announce();
      else if (this.pending === 0) this.onIdle?.();
    };
    const at = Math.max(this.ctx.currentTime, this.endAt);
    src.start(at);
    this.endAt = at + buffer.duration;
    this.queue.push({ src, text });
    if (this.queue.length === 1) this.announce();
  }

  /** Potongan lanjutan dari kalimat yang sama datang tanpa teks. */
  private announce(): void {
    const text = this.queue[0]?.text;
    if (text) this.onStart?.(text);
  }

  stop(): void {
    this.generation++;
    this.pending = 0;
    this.endAt = 0;
    const old = this.queue;
    this.queue = [];
    for (const { src } of old) {
      try {
        src.stop();
      } catch {
        // sudah berhenti
      }
    }
    this.setDucked(false);
  }

  /** Perkiraan bentuk vokal dari pita frekuensi. Ini pendekatan, bukan pengenalan fonem. */
  mouth(): Mouth {
    if (!this.queue.length) return QUIET;
    this.analyser.getFloatTimeDomainData(this.wave);
    let sum = 0;
    for (const s of this.wave) sum += s * s;
    const rms = Math.sqrt(sum / this.wave.length);
    const level = Math.min(1, Math.max(0, rms - 0.012) * 6.5);
    if (level < 0.02) return QUIET;
    this.analyser.getByteFrequencyData(this.freq);
    const hz = this.ctx.sampleRate / this.analyser.fftSize;
    const band = (a: number, b: number) => {
      let s = 0;
      const i0 = Math.floor(a / hz);
      const i1 = Math.max(i0 + 1, Math.floor(b / hz));
      for (let i = i0; i < i1; i++) s += this.freq[i] ?? 0;
      return s / (i1 - i0) / 255;
    };
    const low = band(250, 550);
    const mid = band(650, 1200);
    const high = band(1900, 3000);
    const total = low + mid + high + 0.001;
    const open = level * 0.95;
    return {
      aa: open * Math.min(1, (mid / total) * 2.2),
      oh: open * Math.max(0, (low + mid - high) / total - 0.45) * 1.1,
      ou: open * Math.max(0, (low / total - 0.42) * 2.2),
      ih: open * Math.max(0, (high / total - 0.26) * 1.6),
      ee: open * Math.max(0, (high / total - 0.3) * 1.5),
      level,
    };
  }
}
