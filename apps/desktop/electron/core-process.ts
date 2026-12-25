import { type ChildProcess, spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
import { existsSync } from "node:fs";
import { join } from "node:path";

export interface CoreInfo {
  port: number;
  token: string;
}

/** Menjalankan layanan inti Python dan menyalakannya lagi kalau mati mendadak. */
export class CoreProcess {
  private child: ChildProcess | null = null;
  private stopping = false;
  private failures: number[] = [];
  info: CoreInfo | null = null;
  problem = "";

  constructor(private root: string, private onChange: () => void, private devOrigin = "") {}

  start(): void {
    const python = join(this.root, ".venv", "Scripts", "python.exe");
    if (!existsSync(python)) {
      this.problem = "Lingkungan Python VIRA belum terpasang. Jalankan scripts\\setup.ps1 dulu.";
      this.onChange();
      return;
    }
    const token = randomBytes(32).toString("base64url");
    const child = spawn(python, ["-X", "utf8", "-m", "vira_core"], {
      cwd: join(this.root, "services", "core"),
      windowsHide: true,
      stdio: ["pipe", "pipe", "pipe"],
      env: { ...process.env, VIRA_STDIN: "1", VIRA_TOKEN: token, VIRA_UI_PID: String(process.pid), VIRA_ROOT: this.root, VIRA_DEV_ORIGIN: this.devOrigin },
    });
    this.child = child;
    child.stdin?.on("error", () => undefined); // salurannya ikut tertutup kalau layanan inti sudah berhenti
    let buffer = "";
    let errors = "";
    child.stdout?.on("data", (d: Buffer) => {
      buffer += d.toString();
      const m = /VIRA_READY (\{.*\})/.exec(buffer);
      if (m && !this.info) {
        this.info = { port: JSON.parse(m[1]!).port, token };
        this.problem = "";
        this.onChange();
      }
      if (buffer.length > 4000) buffer = buffer.slice(-1000);
    });
    child.stderr?.on("data", (d: Buffer) => (errors = (errors + d.toString()).slice(-1500)));
    child.on("exit", (code) => {
      if (this.child !== child) return;
      this.child = null;
      this.info = null;
      if (this.stopping) return;
      const now = Date.now();
      this.failures = [...this.failures.filter((t) => now - t < 120_000), now];
      console.error(`Layanan inti berhenti (kode ${code}). ${errors.split("\n").filter(Boolean).at(-1) ?? ""}`);
      if (this.failures.length > 5) {
        this.problem = "Layanan inti VIRA terus berhenti. Lihat data\\vira.log, lalu buka ulang VIRA.";
      } else {
        this.problem = "Menyambung ulang ke otak VIRA";
        setTimeout(() => !this.stopping && this.start(), 1000 * this.failures.length);
      }
      this.onChange();
    });
  }

  /**
   * Menutup saluran masuknya adalah tanda untuk berhenti. Layanan inti lalu menutup dirinya sendiri, dan boleh sedikit lebih lama dari
   * jendelanya kalau masih menulis ringkasan obrolan. Batas waktunya dijaga di server.py.
   */
  async stop(): Promise<void> {
    this.stopping = true;
    const child = this.child;
    if (!child) return;
    await new Promise<void>((done) => {
      const timer = setTimeout(done, 1500);
      child.once("exit", () => (clearTimeout(timer), done()));
      child.stdin?.end();
    });
  }
}
