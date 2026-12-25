import { type FormEvent, useCallback, useEffect, useRef, useState } from "react";
import type { Character, Opened } from "../../electron/characters";
import type { CharacterInfo } from "../../electron/vrm";
import { Avatar } from "../avatar/Avatar";
import { DEFAULT_MODEL } from "../avatar/default";
import { Icon } from "../icons";
import { Box } from "./controls";
import type { Panel } from "./SettingsApp";

type Ready = Extract<Opened, { ok: true }>;
type Adding = { step: "checking" } | { step: "refused"; reason: string } | { step: "look"; file: Ready };

/** Daftar karakter: milik pengguna lebih dulu, lalu yang bawaan. Berkas .vrm bisa dipilih lewat tombol atau diseret ke jendela. */
export function Cast({ s, set, guide }: Pick<Panel, "s" | "set"> & { guide?: boolean }) {
  const [all, setAll] = useState<Character[]>([]);
  const [adding, setAdding] = useState<Adding | null>(null);
  const [over, setOver] = useState(false);
  const [removing, setRemoving] = useState<Character | null>(null);
  const refresh = useCallback(() => void window.vira.models().then(setAll), []);
  useEffect(refresh, [refresh]);

  const check = useCallback(async (get: () => Promise<Opened | null>) => {
    setAdding({ step: "checking" });
    const r = await get().catch((): Opened => ({ ok: false, reason: "Berkasnya tidak bisa dibuka. Coba sekali lagi." }));
    setAdding(!r ? null : r.ok ? { step: "look", file: r } : { step: "refused", reason: r.reason });
  }, []);
  const pick = useCallback(() => void check(() => window.vira.pickCharacter()), [check]);
  const close = useCallback(() => {
    void window.vira.cancelCharacter();
    setAdding(null);
  }, []);

  // Seluruh jendela menerima berkas, supaya tidak perlu membidik. Selama kotak lain terbuka, berkas yang dilepas diabaikan.
  const busy = useRef(false);
  busy.current = !!adding || !!removing;
  useEffect(() => {
    let depth = 0;
    const hasFile = (e: DragEvent) => !!e.dataTransfer?.types.includes("Files");
    const enter = (e: DragEvent) => hasFile(e) && (depth++, setOver(!busy.current));
    const leave = (e: DragEvent) => hasFile(e) && (depth = Math.max(0, depth - 1)) === 0 && setOver(false);
    const hover = (e: DragEvent) => {
      if (!hasFile(e)) return;
      e.preventDefault();
      e.dataTransfer!.dropEffect = busy.current ? "none" : "copy";
    };
    const drop = (e: DragEvent) => {
      if (!hasFile(e)) return;
      e.preventDefault();
      depth = 0;
      setOver(false);
      const files = [...e.dataTransfer!.files];
      if (busy.current || !files.length) return;
      if (files.length > 1) return setAdding({ step: "refused", reason: "Tambahkan satu berkas dulu, supaya kamu bisa melihat karakternya satu per satu." });
      void check(() => window.vira.dropCharacter(files[0]!));
    };
    window.addEventListener("dragenter", enter);
    window.addEventListener("dragleave", leave);
    window.addEventListener("dragover", hover);
    window.addEventListener("drop", drop);
    return () => {
      window.removeEventListener("dragenter", enter);
      window.removeEventListener("dragleave", leave);
      window.removeEventListener("dragover", hover);
      window.removeEventListener("drop", drop);
    };
  }, [check]);

  const now = s.avatar.model;
  const use = (id: string) => id !== now && set({ avatar: { model: id } });
  const mine = all.filter((c) => c.mine);
  const card = (c: Character) => <Card key={c.id} c={c} on={c.id === now} pick={() => use(c.id)} renamed={refresh} remove={() => setRemoving(c)} />;
  return (
    <>
      {guide && <button className="pick add" onClick={pick}><Icon name="plus" size={15} />Pakai karakterku sendiri</button>}
      <p className="muted small">{guide ? "Berkas .vrm juga bisa diseret ke jendela ini." : "Klik Tambah, atau seret berkas .vrm ke jendela ini."} Belum punya? <button className="link" onClick={() => void window.vira.openSite("studio")}>Buat sendiri gratis di VRoid Studio</button> atau <button className="link" onClick={() => void window.vira.openSite("hub")}>cari di VRoid Hub</button>. Karakternya disimpan di laptop ini saja.</p>
      {(!guide || mine.length > 0) && <><h3>Karaktermu</h3><div className="cast">
        {mine.map(card)}
        {!guide && <button className="face add" aria-label="Tambah karakter" onClick={pick}><span className="blank"><Icon name="plus" size={34} /></span><span>Tambah</span></button>}
      </div></>}
      <h3>Karakter bawaan</h3>
      <div className="cast">{all.filter((c) => !c.mine).map(card)}</div>
      {over && <div className="drop" aria-hidden="true"><Icon name="plus" size={40} />Lepas di sini untuk menambahkan karakter</div>}
      {adding && <Add state={adding} pick={pick} close={close} saved={(id, wear) => { refresh(); setAdding(null); if (wear) use(id); }} />}
      {removing && <Remove c={removing} before={() => removing.id === now && set({ avatar: { model: DEFAULT_MODEL } })} close={() => { setRemoving(null); refresh(); }} />}
    </>
  );
}

function Card({ c, on, pick, renamed, remove }: { c: Character; on: boolean; pick: () => void; renamed: () => void; remove: () => void }) {
  const [src, setSrc] = useState<string | null>(null);
  const [name, setName] = useState<string | null>(null);
  useEffect(() => void window.vira.portrait(c.id).then(setSrc), [c.id]);
  const save = async () => {
    const next = name?.trim();
    setName(null);
    if (next && next !== c.name) {
      await window.vira.renameCharacter({ id: c.id, name: next });
      renamed();
    }
  };
  return (
    <div className="face-box">
      <button className={`face ${on ? "on" : ""}`} aria-pressed={on} onClick={pick}>
        {src ? <img src={src} alt="" /> : <span className="blank"><Icon name="person" size={30} /></span>}
        <span className={name === null ? "" : "gone"}>{c.name}</span>
      </button>
      {name !== null && <input className="text rename" autoFocus value={name} maxLength={40} aria-label={`Nama baru untuk ${c.name}`} onFocus={(e) => e.target.select()} onChange={(e) => setName(e.target.value)} onBlur={() => void save()}
        onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); if (e.key === "Escape") setName(null); }} />}
      {c.mine && name === null && <div className="face-tools">
        <button className="ic" aria-label={`Ganti nama ${c.name}`} title="Ganti nama" onClick={() => setName(c.name)}><Icon name="edit" size={15} /></button>
        <button className="ic" aria-label={`Hapus ${c.name}`} title="Hapus" onClick={remove}><Icon name="trash" size={15} /></button>
      </div>}
    </div>
  );
}

function Remove({ c, before, close }: { c: Character; before: () => void; close: () => void }) {
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const go = async () => {
    setBusy(true);
    before();
    const r = await window.vira.removeCharacter(c.id);
    if (r.ok) return close();
    setBusy(false);
    setProblem(r.reason);
  };
  return (
    <Box label={`Hapus ${c.name}`} close={close}>
      <h2>Hapus {c.name}?</h2>
      <p>Salinannya di VIRA dipindahkan ke Recycle Bin, jadi masih bisa dikembalikan. Berkas aslimu tidak disentuh.</p>
      {problem && <p className="note" role="alert">{problem}</p>}
      <div className="row end"><button className="btn ghost" onClick={close}>Batal</button><button className="btn danger" disabled={busy} onClick={() => void go()}>Hapus</button></div>
    </Box>
  );
}

function Add({ state, pick, close, saved }: { state: Adding; pick: () => void; close: () => void; saved: (id: string, wear: boolean) => void }) {
  if (state.step === "look") return <Look key={state.file.token} file={state.file} pick={pick} close={close} saved={saved} />;
  return (
    <Box label="Tambah karakter" close={close}>
      <h2>Tambah karakter</h2>
      {state.step === "checking" ? <p className="row muted" role="status"><span className="spin" />Memeriksa berkasnya</p> : <>
        <p role="alert">{state.reason}</p>
        <div className="row end"><button className="btn ghost" onClick={close}>Tutup</button><button className="btn" onClick={pick}>Pilih berkas lain</button></div>
      </>}
    </Box>
  );
}

const MOVES = [["Melambai", (a: Avatar) => a.play("wave")], ["Senang", (a: Avatar) => a.setExpression("senang", 4)], ["Kaget", (a: Avatar) => a.setExpression("kaget", 4)]] as const;

/** Karakternya dicoba betulan dengan mesin yang sama seperti jendela VIRA. Kalau di sini gagal, berkasnya tidak bisa ditambahkan. */
function Look({ file, pick, close, saved }: { file: Ready; pick: () => void; close: () => void; saved: (id: string, wear: boolean) => void }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const avatar = useRef<Avatar | null>(null);
  const talk = useRef(0);
  const [state, setState] = useState<"loading" | "ready" | "failed" | "saving">("loading");
  const [name, setName] = useState(file.already || file.info.title);
  const [agreed, setAgreed] = useState(false);
  const [problem, setProblem] = useState("");
  const { info } = file;
  const limited = info.allowed === "author" || info.allowed === "licensed";

  useEffect(() => {
    let gone = false;
    let a: Avatar | null = null;
    void (async () => {
      try {
        a = new Avatar(canvas.current!, { fps: 60, framing: "full", lookAtCursor: false, reduceMotion: false });
        avatar.current = a;
        a.mouthSource = () => {
          const t = (performance.now() - talk.current) / 1000;
          const level = t < 2.2 ? Math.abs(Math.sin(t * 11)) * 0.8 : 0;
          return { aa: level, ih: 0, ou: 0, ee: level * 0.3, oh: 0, level };
        };
        await a.loadModel(file.url);
        if (gone) return;
        a.play("wave");
        setState("ready");
      } catch (e) {
        console.error("Karakter gagal dicoba", e);
        if (!gone) setState("failed");
      }
    })();
    const ro = new ResizeObserver(() => a?.resize());
    ro.observe(canvas.current!);
    return () => {
      gone = true;
      ro.disconnect();
      a?.dispose();
      avatar.current = null;
    };
  }, [file.url]);

  const save = async (wear: boolean) => {
    setState("saving");
    setProblem("");
    const r = await window.vira.addCharacter({ token: file.token, name, photo: avatar.current?.portrait() ?? "" });
    if (r.ok) return saved(r.id, wear);
    setProblem(r.reason);
    setState("ready");
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (state === "ready" && name.trim() && (!limited || agreed)) void save(true);
  };
  const blocked = state !== "ready" || !name.trim() || (limited && !agreed);

  return (
    <Box label="Lihat karakter" close={close} wide>
      <div className="look">
        <div className="stand">
          <canvas ref={canvas} aria-label={`Karakter ${name}`} />
          {state === "loading" && <p className="row" role="status"><span className="spin" />Memuat karakternya</p>}
          {(state === "ready" || state === "saving") && <div className="tries">
            {MOVES.map(([label, go]) => <button key={label} type="button" onClick={() => avatar.current && go(avatar.current)}>{label}</button>)}
            <button type="button" onClick={() => (talk.current = performance.now())}>Bicara</button>
          </div>}
        </div>
        {state === "failed" ? <div className="about">
          <h2>Belum bisa dipakai</h2>
          <p role="alert">Berkasnya terbaca, tetapi karakternya gagal ditampilkan. Coba ekspor ulang dari aplikasi pembuatnya, atau pilih karakter lain.</p>
          <div className="row end"><button className="btn ghost" onClick={close}>Tutup</button><button className="btn" onClick={pick}>Pilih berkas lain</button></div>
        </div> : <form className="about" onSubmit={submit}>
          <h2>Karakter baru</h2>
          <label className="label" htmlFor="nama-karakter">Nama di daftar</label>
          <input id="nama-karakter" className="text" value={name} maxLength={40} onChange={(e) => setName(e.target.value)} />
          <Facts info={info} />
          <Warnings info={info} already={file.already} />
          {limited && <label className="agree"><input type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} /><span>{info.allowed === "author" ? "Aku pembuat karakter ini" : "Aku sudah diizinkan pembuatnya memakai karakter ini"}</span></label>}
          {problem && <p className="note" role="alert">{problem}</p>}
          <div className="row end">
            <button type="button" className="btn ghost" onClick={close}>Batal</button>
            <button type="button" className="btn ghost" disabled={blocked} onClick={() => void save(false)}>Simpan saja</button>
            <button type="submit" className="btn" disabled={blocked}>{state === "saving" ? "Menyimpan" : "Pakai karakter ini"}</button>
          </div>
        </form>}
      </div>
    </Box>
  );
}

const ALLOWED = { everyone: "Semua orang", author: "Hanya pembuatnya", licensed: "Hanya orang yang diberi izin", "": "Tidak ditulis pembuatnya" } as const;

function Facts({ info }: { info: CharacterInfo }) {
  const rows = [
    ["Pembuat", info.author || "Tidak ditulis"], ["Boleh dipakai", ALLOWED[info.allowed]],
    ...(info.commercial === null ? [] : [["Untuk usaha", info.commercial ? "Boleh" : "Tidak boleh"]]), ...(info.license ? [["Lisensi", info.license]] : []),
    ["Ukuran", `${(info.bytes / 1048576).toLocaleString("id-ID", { maximumFractionDigits: 1 })} MB, VRM ${info.version === "1" ? "1.0" : "0.x"}`],
  ];
  return <dl className="info">{rows.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>;
}

function Warnings({ info, already }: { info: CharacterInfo; already: string }) {
  const w = [
    already && `Karakter ini sudah ada di daftar dengan nama ${already}. Menyimpannya lagi hanya mengganti namanya.`,
    !info.mouth && "Karakter ini tidak punya gerak mulut, jadi mulutnya diam saat bicara.",
    !info.blink && "Karakter ini tidak bisa berkedip.",
    !info.emotions && "Karakter ini tidak punya ekspresi, jadi wajahnya tidak berubah saat senang atau sedih.",
    info.triangles > 200_000 && "Karakter ini cukup rumit. Kalau gerakannya tersendat, pilih 30 fps di bawah daftar karakter.",
    info.credit && "Pembuatnya minta namanya dicantumkan kalau kamu membagikan gambar atau video karakter ini.",
  ].filter(Boolean);
  return w.length ? <ul className="warns">{w.map((x) => <li key={String(x)}>{x}</li>)}</ul> : null;
}
