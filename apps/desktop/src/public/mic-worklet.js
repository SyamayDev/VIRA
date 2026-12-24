// Mengubah suara mikrofon menjadi PCM 16-bit dan mengirimnya per 512 sampel (32 ms pada 16 kHz).
class Mic extends AudioWorkletProcessor {
  constructor() {
    super();
    this.buf = new Int16Array(512);
    this.n = 0;
    this.sum = 0;
  }
  process(inputs) {
    const ch = inputs[0]?.[0];
    if (!ch) return true;
    for (let i = 0; i < ch.length; i++) {
      const s = Math.max(-1, Math.min(1, ch[i]));
      this.buf[this.n++] = s * 32767;
      this.sum += s * s;
      if (this.n === 512) {
        const out = this.buf.slice();
        this.port.postMessage({ pcm: out.buffer, level: Math.sqrt(this.sum / 512) }, [out.buffer]);
        this.n = 0;
        this.sum = 0;
      }
    }
    return true;
  }
}
registerProcessor("mic", Mic);
