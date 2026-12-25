import { createHash, randomUUID } from "node:crypto";
import { createReadStream, existsSync, mkdirSync, readdirSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import { copyFile, rename, rm, statfs, utimes } from "node:fs/promises";
import { join } from "node:path";
import { portrait, savePortrait } from "./portrait";
import { type CharacterInfo, inspect, mb, Refused } from "./vrm";

/** Satu karakter di daftar. mine berarti ditambahkan pengguna, jadi boleh diganti nama dan dihapus. */
export interface Character { id: string; name: string; url: string; mine: boolean; author: string }
export type Opened = { ok: true; token: string; url: string; info: CharacterInfo; already: string } | { ok: false; reason: string };
export type Done = { ok: true; id: string } | { ok: false; reason: string };

interface Note { name: string; author: string; added: number }
const OWN = /^saya-[0-9a-f]{16}\.vrm$/;
const cleanName = (v: unknown) => (typeof v === "string" ? v.replace(/[\p{Cc}\p{Cf}]/gu, " ").replace(/\s+/g, " ").trim().slice(0, 40) : "");

/**
 * Karakter bawaan ada di models\vrm, karakter milik pengguna di data\karakter, jadi memperbarui VIRA tidak menghapusnya.
 * Berkas pengguna hanya dibaca dan disalin. Aslinya tidak pernah diubah atau dipindahkan.
 */
export class Characters {
  private pending: { token: string; path: string; info: CharacterInfo; hash: string } | null = null;

  constructor(private shipped: string, private own: string, private trash: (path: string) => Promise<void>) {}

  list(): Character[] {
    const notes = this.notes();
    const mine = files(this.own).filter((f) => OWN.test(f)).map((id) => ({
      id, name: notes[id]?.name || "Karakter tanpa nama", url: `app://vira/karakter/${id}`, mine: true, author: notes[id]?.author ?? "", added: notes[id]?.added ?? 0,
    }));
    mine.sort((a, b) => a.added - b.added);
    return [
      ...mine.map(({ added: _, ...c }) => c),
      ...files(this.shipped).filter((f) => !OWN.test(f)).map((id) => ({ id, name: id.replace(/\.vrm$/i, "").replaceAll("_", " "), url: `app://vira/vrm/${encodeURIComponent(id)}`, mine: false, author: "" })),
    ];
  }

  private path(id: unknown): string | null {
    const c = this.list().find((x) => x.id === id);
    return c ? join(c.mine ? this.own : this.shipped, c.id) : null;
  }

  photo(id: unknown): string | null {
    const p = this.path(id);
    return p && portrait(p);
  }

  savePhoto(id: unknown, data: unknown): void {
    const p = this.path(id);
    if (p) savePortrait(p, data);
  }

  /** Berkas yang sedang dilihat dulu. Hanya yang sudah lolos pemeriksaan, dan hanya lewat kode acak yang baru dibuat. */
  preview(token: string): string | null {
    return this.pending && token === `${this.pending.token}.vrm` ? this.pending.path : null;
  }

  async open(path: unknown): Promise<Opened> {
    this.pending = null;
    if (typeof path !== "string" || !path) return { ok: false, reason: "Berkasnya tidak bisa dibuka. Coba lewat tombol pilih berkas." };
    try {
      const info = await inspect(path);
      const hash = await digest(path);
      const id = `saya-${hash.slice(0, 16)}.vrm`;
      const token = randomUUID();
      this.pending = { token, path, info, hash };
      return { ok: true, token, url: `app://vira/coba/${token}.vrm`, info, already: this.list().find((c) => c.id === id)?.name ?? "" };
    } catch (e) {
      return { ok: false, reason: why(e) };
    }
  }

  cancel(): void {
    this.pending = null;
  }

  async add(token: unknown, name: unknown, photo: unknown): Promise<Done> {
    const p = this.pending;
    if (!p || p.token !== token) return { ok: false, reason: "Berkasnya sudah ditutup. Pilih sekali lagi." };
    const id = `saya-${p.hash.slice(0, 16)}.vrm`;
    const to = join(this.own, id);
    const part = `${to}.${process.pid}.sementara`;
    try {
      mkdirSync(this.own, { recursive: true });
      if (!existsSync(to)) {
        const disk = await statfs(this.own);
        if (disk.bavail * disk.bsize < p.info.bytes + 200 * 1024 * 1024) throw new Refused(`Ruang di disk tidak cukup. Karakter ini butuh ${mb(p.info.bytes)}.`);
        await copyFile(p.path, part);
        // Dicocokkan lagi supaya yang tersimpan pasti sama dengan yang tadi diperiksa dan dilihat.
        if ((await digest(part)) !== p.hash) throw new Refused("Berkasnya berubah saat disalin. Pilih sekali lagi.");
        const now = new Date();
        await utimes(part, now, now);
        await rename(part, to);
      }
      const notes = this.notes();
      notes[id] = { name: this.free(cleanName(name) || p.info.title, id), author: p.info.author, added: notes[id]?.added ?? Date.now() };
      this.write(notes);
      savePortrait(to, photo);
      if (this.pending === p) this.pending = null;
      return { ok: true, id };
    } catch (e) {
      await rm(part, { force: true }).catch(() => undefined);
      return { ok: false, reason: why(e, "Karakternya tidak bisa disimpan.") };
    }
  }

  rename(id: unknown, name: unknown): Done {
    const c = this.list().find((x) => x.id === id && x.mine);
    const n = cleanName(name);
    if (!c || !n) return { ok: false, reason: "Namanya belum diisi." };
    try {
      const notes = this.notes();
      notes[c.id] = { name: this.free(n, c.id), author: c.author, added: notes[c.id]?.added ?? Date.now() };
      this.write(notes);
      return { ok: true, id: c.id };
    } catch (e) {
      return { ok: false, reason: why(e, "Namanya tidak bisa disimpan.") };
    }
  }

  /** Dipindahkan ke Recycle Bin, jadi masih bisa dikembalikan. Karakter bawaan tidak bisa dihapus dari sini. */
  async remove(id: unknown): Promise<Done> {
    const c = this.list().find((x) => x.id === id && x.mine);
    if (!c) return { ok: false, reason: "Karakter ini sudah tidak ada." };
    try {
      const file = join(this.own, c.id);
      await this.trash(file);
      await rm(file.replace(/\.vrm$/, ".jpg"), { force: true });
      const { [c.id]: _, ...rest } = this.notes();
      this.write(rest);
      return { ok: true, id: c.id };
    } catch (e) {
      return { ok: false, reason: why(e, "Karakternya tidak bisa dipindahkan ke Recycle Bin.") };
    }
  }

  /** Nama yang belum dipakai karakter lain, supaya dua kartu tidak tertukar. */
  private free(name: string, id: string): string {
    const taken = new Set(this.list().filter((c) => c.id !== id).map((c) => c.name.toLowerCase()));
    let n = name;
    for (let i = 2; taken.has(n.toLowerCase()); i++) n = `${name.slice(0, 36)} ${i}`;
    return n;
  }

  private notes(): Record<string, Note> {
    try {
      const j = JSON.parse(readFileSync(join(this.own, "daftar.json"), "utf8"));
      return Object.fromEntries(Object.entries(j ?? {}).filter(([k, v]: any) => OWN.test(k) && v && typeof v === "object").map(([k, v]: any) => [k, { name: cleanName(v.name), author: cleanName(v.author), added: Number(v.added) || 0 }]));
    } catch {
      return {}; // belum ada, atau rusak: berkas karakternya tetap muncul di daftar
    }
  }

  private write(notes: Record<string, Note>): void {
    const file = join(this.own, "daftar.json");
    writeFileSync(`${file}.sementara`, JSON.stringify(notes, null, 1));
    renameSync(`${file}.sementara`, file);
  }
}

const files = (folder: string) => {
  try {
    return readdirSync(folder).filter((f) => f.toLowerCase().endsWith(".vrm"));
  } catch {
    return [];
  }
};

function why(e: unknown, start = "Berkasnya tidak bisa dibaca."): string {
  if (e instanceof Refused) return e.message;
  console.error("Karakter:", (e as Error)?.message ?? e);
  const code = (e as NodeJS.ErrnoException)?.code ?? "";
  if (code === "ENOSPC") return `${start} Ruang di disk sudah habis.`;
  if (code === "EBUSY" || code === "EPERM" || code === "EACCES") return `${start} Berkasnya sedang dipakai program lain, atau foldernya tidak boleh ditulisi.`;
  return `${start} Coba sekali lagi.`;
}

async function digest(path: string): Promise<string> {
  const h = createHash("sha256");
  for await (const part of createReadStream(path, { highWaterMark: 1024 * 1024 })) h.update(part as Buffer);
  return h.digest("hex");
}
