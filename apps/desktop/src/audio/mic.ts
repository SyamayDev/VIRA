import { type Device, isWireless, order, pretty } from "./devices";

/** Suara dari mikrofon sungguhan selalu punya desis kecil. Nol terus-menerus berarti perangkatnya hening atau dibisukan. */
const DEAD = 1e-6;
const PROVEN = "mikrofon-terbukti";

export interface MicEvents {
  audio?: (pcm: ArrayBuffer) => void;
  /** Mikrofon yang dipakai sudah pasti bersuara. moved diisi kalau sebelumnya mencoba mikrofon lain yang hening. */
  live?: (device: Device, moved: string) => void;
  /** Semua mikrofon yang boleh dicoba ternyata hening. */
  silent?: (device: Device) => void;
  lost?: () => void;
}

/** Mikrofon hanya terbuka selama dipakai. Begitu berhenti, perangkatnya dilepas dan lampu indikator Windows mati. */
export class Mic {
  private stream: MediaStream | null = null;
  private ctx: AudioContext | null = null;
  private ticket = 0;
  private timer = 0;
  private peak = 0;
  device: Device | null = null;
  level = 0;

  constructor(private on: MicEvents) {}

  get active(): boolean {
    return !!this.stream;
  }

  /** chosen adalah nama mikrofon dari Pengaturan. Kosong berarti VIRA mencari sendiri yang bersuara. */
  async start(chosen = ""): Promise<void> {
    this.stop();
    const ticket = this.ticket;
    const all = await navigator.mediaDevices.enumerateDevices();
    const list = order(all, chosen, localStorage.getItem(PROVEN) ?? "");
    if (!list.length) list.push({ id: "default", label: "" }); // nama perangkat belum boleh dibaca
    let problem: unknown = new DOMException("", "NotFoundError");
    for (let i = 0; i < list.length; i++) {
      try {
        await this.open(list, i, ticket, "");
        return;
      } catch (e) {
        problem = e;
      }
      if (ticket !== this.ticket) return;
    }
    throw problem;
  }

  private async open(list: Device[], i: number, ticket: number, from: string): Promise<void> {
    const device = list[i]!;
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: { deviceId: device.id === "default" ? undefined : { exact: device.id }, echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
    });
    // Tanpa pengeras suara, supaya mendengar tetap bisa saat pengerasnya dicabut atau bermasalah.
    const ctx = new AudioContext({ sampleRate: 16000, sinkId: { type: "none" } } as AudioContextOptions);
    const drop = () => {
      stream.getTracks().forEach((t) => t.stop());
      void ctx.close();
    };
    try {
      await ctx.audioWorklet.addModule("./mic-worklet.js");
      if (ctx.state === "suspended") await ctx.resume();
    } catch (e) {
      drop();
      throw e;
    }
    if (ticket !== this.ticket) return drop();
    this.release();
    const node = new AudioWorkletNode(ctx, "mic", { numberOfOutputs: 0 });
    node.port.onmessage = (e: MessageEvent<{ pcm: ArrayBuffer; level: number }>) => {
      if (this.ctx !== ctx) return;
      this.level = e.data.level;
      this.peak = Math.max(this.peak, e.data.level);
      this.on.audio?.(e.data.pcm);
    };
    ctx.createMediaStreamSource(stream).connect(node);
    stream.getAudioTracks()[0]!.onended = () => this.next(list, i, ticket, true);
    this.stream = stream;
    this.ctx = ctx;
    this.device = device;
    this.peak = 0;
    this.timer = window.setTimeout(() => this.judge(list, i, ticket, from), isWireless(device.label) ? 3500 : 1200);
  }

  private judge(list: Device[], i: number, ticket: number, from: string): void {
    if (ticket !== this.ticket) return;
    if (this.peak <= DEAD) return this.next(list, i, ticket, false);
    const device = list[i]!;
    if (device.label) localStorage.setItem(PROVEN, device.label);
    this.on.live?.(device, from);
  }

  /** Pindah ke mikrofon berikutnya karena yang ini hening atau dicabut. */
  private next(list: Device[], i: number, ticket: number, gone: boolean): void {
    if (ticket !== this.ticket) return;
    const from = list[i]!;
    void (async () => {
      for (let k = i + 1; k < list.length; k++) {
        try {
          return await this.open(list, k, ticket, pretty(from.label));
        } catch {
          if (ticket !== this.ticket) return;
        }
      }
      if (gone) {
        this.stop();
        this.on.lost?.();
      } else this.on.silent?.(from);
    })();
  }

  private release(): void {
    clearTimeout(this.timer);
    this.level = 0;
    this.stream?.getTracks().forEach((t) => {
      t.onended = null;
      t.stop();
    });
    void this.ctx?.close();
    this.stream = null;
    this.ctx = null;
    this.device = null;
  }

  stop(): void {
    this.ticket++;
    this.release();
  }
}

export function micError(e: unknown): string {
  const name = e instanceof DOMException ? e.name : "";
  if (name === "NotAllowedError") return "Windows belum mengizinkan mikrofon. Buka Pengaturan Windows, Privasi, Mikrofon, lalu izinkan aplikasi desktop.";
  if (name === "NotFoundError" || name === "OverconstrainedError") return "Tidak ada mikrofon yang terdeteksi.";
  if (name === "NotReadableError") return "Mikrofon sedang dipakai program lain.";
  return "Mikrofon tidak bisa dibuka.";
}
