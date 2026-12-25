export type Message = { type: string } & Record<string, any>;

/** Sambungan ke layanan inti. Menyambung ulang sendiri dan memakai token baru setiap layanan dinyalakan lagi. */
export class Connection {
  private ws: WebSocket | null = null;
  private info: { port: number; token: string } | null = null;
  private delay = 400;
  private timer = 0;
  connected = false;

  constructor(private role: "main" | "settings", private onMessage: (m: Message) => void, private onStatus: (ok: boolean, problem: string) => void) {
    window.vira.onCore((s) => this.apply(s));
    void window.vira.core().then((s: any) => this.apply(s));
  }

  private apply(s: { info: { port: number; token: string } | null; problem: string } | undefined): void {
    if (!s) return;
    const changed = s.info?.token !== this.info?.token;
    this.info = s.info;
    if (!s.info) this.onStatus(false, s.problem);
    else if (changed) this.open();
  }

  private open(): void {
    clearTimeout(this.timer);
    const old = this.ws;
    this.ws = null;
    this.connected = false;
    old?.close();
    if (!this.info) return;
    const ws = new WebSocket(`ws://127.0.0.1:${this.info.port}/ws`);
    this.ws = ws;
    ws.binaryType = "arraybuffer";
    ws.onopen = () => ws.send(JSON.stringify({ type: "hello", token: this.info?.token, role: this.role }));
    ws.onmessage = (e) => {
      if (!this.connected) {
        this.connected = true;
        this.delay = 400;
        this.onStatus(true, "");
      }
      try {
        this.onMessage(JSON.parse(e.data as string));
      } catch (err) {
        console.error("Pesan dari inti tidak bisa diproses", err);
      }
    };
    ws.onclose = () => {
      if (this.ws !== ws) return;
      this.connected = false;
      this.onStatus(false, "Menyambung ulang ke otak VIRA");
      this.timer = window.setTimeout(() => this.open(), (this.delay = Math.min(5000, this.delay * 1.6)));
    };
  }

  send(m: Message): boolean {
    if (this.ws?.readyState !== WebSocket.OPEN || !this.connected) return false;
    this.ws.send(JSON.stringify(m));
    return true;
  }

  audio(pcm: ArrayBuffer): void {
    if (this.connected && this.ws?.readyState === WebSocket.OPEN) this.ws.send(pcm);
  }
}
