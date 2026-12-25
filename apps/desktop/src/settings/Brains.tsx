import { useEffect, useState } from "react";
import { Icon } from "../icons";
import type { ModelItem, ModelPull } from "../types";
import type { Panel } from "./SettingsApp";

const gb = (n: number) => `${n.toLocaleString("id-ID", { maximumFractionDigits: 1 })} GB`;
const FIT = { lancar: "Lancar di laptop ini", lambat: "Bisa jalan di laptop ini, tapi jawabannya terasa lambat", berat: "Terlalu berat untuk laptop ini" } as const;
const OTHER = "\u0000lain";

const title = (m: ModelItem) => `${m.label}, ${gb(m.gb)}${m.best ? ", paling cocok" : m.fit === "berat" ? ", terlalu berat" : m.fit === "lambat" ? ", agak lambat" : ""}`;

/** Pilihan otak VIRA. Yang sudah ada langsung dipakai begitu dipilih. Yang belum ada diunduh dulu, dan baru dimulai setelah tombolnya ditekan. */
export function Brains({ s, send, models, pull, trial, suggest }: Panel & { suggest?: boolean }) {
  const using = s.llm.model;
  const [pick, setPick] = useState(using);
  const [typed, setTyped] = useState("");
  useEffect(() => send({ type: "models" }), [send]);
  useEffect(() => setPick(using), [using]);
  // Di panduan awal, model yang belum ada diganti saran yang cocok dengan laptop ini. Unduhannya tetap menunggu tombol ditekan.
  useEffect(() => {
    if (!suggest || !models || models.items.some((i) => i.installed && i.name === using)) return;
    const best = models.items.find((i) => i.installed && i.tools && i.fit === "lancar") ?? models.items.find((i) => i.best);
    if (best) setPick(best.name);
  }, [suggest, !models]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!models) return <p className="row muted"><span className="spin" />Memeriksa laptop dan model yang ada</p>;

  const { machine: m, items } = models;
  const loading = !!pull && !pull.ok && !pull.error && !pull.cancelled;
  const now = items.find((i) => i.name === pick);
  const has = items.some((i) => i.installed && (i.name === using || i.name === `${using}:latest`));
  const go = (name: string) => send({ type: "model_use", name });
  const choose = (name: string) => {
    setPick(name);
    if (name !== using && items.find((i) => i.name === name)?.installed) go(name);
  };
  const group = (label: string, list: ModelItem[]) => list.length > 0 && <optgroup label={label}>{list.map((i) => <option key={i.name} value={i.name} disabled={!i.installed && i.fit === "berat"}>{title(i)}</option>)}</optgroup>;
  return (
    <div className="brains">
      <p className="muted small">Laptop ini: {m.gpu ? `${m.gpu.replace(/^NVIDIA (GeForce )?/, "")}, VRAM ${Math.round(m.vram)} GB` : "tanpa kartu grafis NVIDIA"}, RAM {Math.ceil(m.ram / 2) * 2} GB, ruang kosong {m.free} GB.</p>
      {!models.running && <p className="note" role="alert">Ollama, program yang menjalankan modelnya, belum menyala. Buka Ollama dari Start Menu. Kalau belum terpasang, <button className="link" onClick={() => void window.vira.openSite("ollama")}>pasang gratis dari ollama.com</button>, lalu <button className="link" onClick={() => send({ type: "models" })}>periksa lagi</button>.</p>}
      <label className="select">
        <select value={pick === OTHER || now ? pick : ""} disabled={loading} aria-label="Model AI" onChange={(e) => choose(e.target.value)}>
          {!now && pick !== OTHER && <option value="">{using} (belum ada di laptop ini)</option>}
          {group("Sudah ada di laptop ini", items.filter((i) => i.installed))}
          {group("Bisa diunduh gratis", items.filter((i) => !i.installed))}
          <option value={OTHER}>Model lain dari Ollama</option>
        </select>
      </label>
      {pick === OTHER && <form className="row" onSubmit={(e) => { e.preventDefault(); if (typed.trim()) go(typed.trim()); }}>
        <input className="text" autoFocus value={typed} maxLength={120} placeholder="Contoh: llama3.1:8b" aria-label="Nama model di Ollama" onChange={(e) => setTyped(e.target.value)} />
        <button className="btn" disabled={!typed.trim() || loading}>Unduh dan pakai</button>
      </form>}
      {pick === OTHER && <p className="muted small">Tulis namanya persis seperti di <button className="link" onClick={() => void window.vira.openSite("models")}>ollama.com/library</button>. Model di luar daftar belum pernah diuji dengan VIRA, dan sebagian hanya bisa mengobrol.</p>}
      {now && <div className="brain">
        <p>{now.about}</p>
        <ul>
          <li className={now.fit === "lancar" ? "ok" : "bad"}><Icon name={now.fit === "lancar" ? "check" : "alert"} size={15} />{FIT[now.fit]}</li>
          <li className={now.tools ? "ok" : "bad"}><Icon name={now.tools ? "check" : "alert"} size={15} />{now.tools ? "Bisa mengoperasikan laptop" : "Hanya bisa mengobrol, tidak bisa mengoperasikan laptop"}</li>
          <li className={now.sees ? "ok" : "bad"}><Icon name={now.sees ? "check" : "alert"} size={15} />{now.sees ? "Bisa melihat layar saat diminta" : "Tidak bisa melihat layar"}</li>
        </ul>
        {!now.installed && !loading && <button className="btn" onClick={() => go(now.name)}>Unduh dan pakai ({gb(now.gb)})</button>}
      </div>}
      {loading && <Loading pull={pull} cancel={() => send({ type: "model_cancel" })} />}
      {pull?.error && <p className="note" role="alert">{pull.error}</p>}
      {pull?.cancelled && <p className="muted" role="status">Unduhannya dibatalkan. Kalau dimulai lagi, dilanjutkan dari yang sudah ada.</p>}
      {has && !loading && <Trial {...{ trial, using }} again={() => send({ type: "model_try" })} />}
    </div>
  );
}

function Loading({ pull, cancel }: { pull: ModelPull; cancel: () => void }) {
  const share = pull.total ? Math.min(1, (pull.done ?? 0) / pull.total) : 0;
  return (
    <div className="load">
      <div className="row"><strong>{pull.checking ? "Memeriksa" : "Mengunduh"} {pull.name}</strong><span className="muted">{pull.checking ? "Memastikan berkasnya utuh" : pull.done ? `${gb(pull.done / 1e9)} dari ${gb(pull.total! / 1e9)}` : "Menyiapkan"}</span><button className="btn ghost" onClick={cancel}>Batal</button></div>
      <progress value={pull.checking ? undefined : share} aria-label={`Unduhan ${pull.name}`} />
      <p className="muted small">Boleh ditinggal. Unduhannya tetap berjalan selama VIRA terbuka, dan modelnya langsung dipakai begitu selesai.</p>
    </div>
  );
}

function Trial({ trial: t, using, again }: Pick<Panel, "trial"> & { using: string; again: () => void }) {
  if (t?.busy) return <p className="row muted" role="status"><span className="spin" />Mencoba {t.name}. Yang pertama kali bisa sampai satu menit.</p>;
  if (t?.error) return <p className="note" role="alert">{t.name} belum bisa dipakai: {t.error}. <button className="link" onClick={again}>Coba lagi</button></p>;
  if (!t || t.name !== using || !t.text) return <button className="btn ghost fit" onClick={again}>Coba sekarang</button>;
  return (
    <div className="trial" role="status">
      <p className="good"><Icon name="check" size={16} />Berhasil menjawab dalam {t.first!.toLocaleString("id-ID")} detik{t.speed! < 25 ? ", tapi menulisnya lambat. Model yang lebih kecil akan lebih enak diajak bicara." : "."}</p>
      <q>{t.text}</q>
      {!t.tools && <p className="muted small">Saat dicoba, model ini belum memakai alatnya, jadi permintaan seperti membuka aplikasi bisa meleset.</p>}
      <button className="link" onClick={again}>Coba lagi</button>
    </div>
  );
}
