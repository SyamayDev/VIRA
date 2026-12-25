import { type FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { decode, LEAST, MOST, pack, peaks, RATE, SampleError } from "../audio/sample";
import { Icon } from "../icons";
import type { MyVoice, VoiceStep } from "../types";
import { Box } from "./controls";
import type { Panel } from "./SettingsApp";

const LIKE = {
  tinggi: "Suaranya sangat mirip dengan contohnya.",
  sedang: "Suaranya cukup mirip dengan contohnya.",
  rendah: "Suaranya kurang mirip. Rekaman yang lebih jernih, tanpa musik dan hanya satu orang, biasanya memperbaikinya.",
} as const;

/** Suara dari rekaman pengguna sendiri. Dipelajari di laptop ini, bisa dipakai seperti suara bawaan, dan bisa dihapus. */
export function MyVoices(p: Panel) {
  const { s, set, send, preview, voices } = p;
  const [adding, setAdding] = useState(false);
  const [naming, setNaming] = useState<MyVoice | null>(null);
  const [removing, setRemoving] = useState<MyVoice | null>(null);
  useEffect(() => send({ type: "my_voices" }), [send]);
  const now = s.speech.engine === "tiru" ? s.speech.voice : "";
  const use = (id: string) => { set({ speech: { engine: "tiru", voice: id } }); preview("tiru", id, s.speech.speed); };
  return (
    <>
      <div className="picks">
        {voices?.items.map((v) => (
          <span key={v.id} className={`pick own ${v.id === now ? "on" : ""}`}>
            <button aria-pressed={v.id === now} onClick={() => use(v.id)}><Icon name="play" size={13} />{v.name}</button>
            <button className="ic" aria-label={`Ganti nama ${v.name}`} title="Ganti nama" onClick={() => setNaming(v)}><Icon name="edit" size={14} /></button>
            <button className="ic" aria-label={`Hapus ${v.name}`} title="Hapus" onClick={() => setRemoving(v)}><Icon name="trash" size={14} /></button>
          </span>
        ))}
        <button className="pick add" disabled={!voices?.possible} onClick={() => setAdding(true)}><Icon name="plus" size={15} />Tambah dari rekaman</button>
      </div>
      {voices && !voices.possible && <p className="muted small">Fitur ini membutuhkan suara Libra, yang belum terpasang.</p>}
      {adding && <Add {...p} close={() => { send({ type: "voice_cancel" }); setAdding(false); }} />}
      {naming && <Rename v={naming} close={() => setNaming(null)} save={(name) => { send({ type: "voice_rename", id: naming.id, name }); setNaming(null); }} />}
      {removing && <Box label={`Hapus suara ${removing.name}`} close={() => setRemoving(null)}>
        <h2>Hapus suara {removing.name}?</h2>
        <p>Hasil belajarnya dihapus dari laptop ini dan tidak bisa dikembalikan. Rekaman aslimu tidak disentuh, jadi suaranya bisa dipelajari lagi.</p>
        <div className="row end"><button className="btn ghost" onClick={() => setRemoving(null)}>Batal</button><button className="btn danger" onClick={() => { send({ type: "voice_remove", id: removing.id }); setRemoving(null); }}>Hapus</button></div>
      </Box>}
    </>
  );
}

function Rename({ v, close, save }: { v: MyVoice; close: () => void; save: (name: string) => void }) {
  const [name, setName] = useState(v.name);
  return (
    <Box label="Ganti nama suara" close={close}>
      <form onSubmit={(e) => { e.preventDefault(); if (name.trim()) save(name.trim()); }}>
        <h2>Ganti nama suara</h2>
        <input className="text" autoFocus value={name} maxLength={40} aria-label="Nama suara" onFocus={(e) => e.target.select()} onChange={(e) => setName(e.target.value)} />
        <div className="row end"><button type="button" className="btn ghost" onClick={close}>Batal</button><button className="btn" disabled={!name.trim()}>Simpan</button></div>
      </form>
    </Box>
  );
}

type Stage = "pick" | "reading" | "checking" | "ready" | "learning" | "done";

function Add({ s, send, set, preview, previewing, voices, step, close }: Panel & { close: () => void }) {
  const [stage, setStage] = useState<Stage>("pick");
  const [problem, setProblem] = useState("");
  const [sound, setSound] = useState<Float32Array | null>(null);
  const [name, setName] = useState("");
  const [found, setFound] = useState<VoiceStep | null>(null);
  const [allowed, setAllowed] = useState(false);
  const [range, setRange] = useState<[number, number]>([0, 0]);
  const [checked, setChecked] = useState<[number, number]>([0, 0]);
  const [over, setOver] = useState(false);
  const [learned, setLearned] = useState<VoiceStep | null>(null);
  const seen = useRef(step);
  const input = useRef<HTMLInputElement>(null);
  const player = useRef<HTMLAudioElement | null>(null);
  useEffect(() => () => player.current?.pause(), []);

  useEffect(() => {
    if (!step || step === seen.current) return; // laporan lama, dari sebelum kotak ini dibuka
    seen.current = step;
    if (step.error) {
      if (stage !== "checking" && stage !== "learning") return;
      setProblem(step.error);
      setStage((now) => (now === "learning" ? "ready" : "pick"));
    } else if (step.checked) {
      setFound(step);
      setStage("ready");
    } else if (step.learned) {
      setLearned(step);
      setStage("done");
      set({ speech: { engine: "tiru", voice: step.learned } });
      preview("tiru", step.learned, s.speech.speed);
    }
  }, [step]); // eslint-disable-line react-hooks/exhaustive-deps

  const check = (x: Float32Array, a: number, b: number) => {
    setProblem("");
    setFound(null);
    setChecked([a, b]);
    setStage("checking");
    const parts = pack(x.subarray(Math.round(a * RATE), Math.round(b * RATE)));
    const id = crypto.randomUUID();
    parts.forEach((data, i) => send({ type: "voice_sample", id, i, n: parts.length, data }));
  };
  const open = async (file: File | undefined) => {
    if (!file) return;
    setProblem("");
    setStage("reading");
    try {
      const x = await decode(file);
      const end = Math.min(x.length / RATE, MOST);
      setSound(x);
      setRange([0, end]);
      if (!name) setName(file.name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " ").trim().slice(0, 40));
      check(x, 0, end);
    } catch (e) {
      setProblem(e instanceof SampleError ? e.message : "Berkasnya tidak bisa dibuka. Coba sekali lagi.");
      setStage("pick");
    }
  };
  const listen = () => {
    player.current?.pause();
    player.current = new Audio(`data:audio/wav;base64,${found?.wav}`);
    player.current.volume = Math.max(0.2, s.speech.volume);
    void player.current.play();
  };
  const learn = (e: FormEvent) => {
    e.preventDefault();
    player.current?.pause();
    setProblem("");
    setStage("learning");
    send({ type: "voice_learn", name: name.trim(), allowed });
  };

  if (!voices?.ready) return <Install {...{ voices, step, send, close }} />;
  const busy = stage === "reading" || stage === "checking" || stage === "learning";
  const total = sound ? sound.length / RATE : 0;
  return (
    <Box label="Tambah suara" close={close} wide={false}>
      <div className="teach">
        <h2>{stage === "done" ? `${name} siap dipakai` : "Tambah suara dari rekaman"}</h2>
        {stage === "pick" && <>
          <p>Paling bagus: satu orang bicara dengan jelas selama 10 detik sampai 1 menit. Kalau ada musiknya, suaranya dipisahkan dulu.</p>
          <button className={`zone ${over ? "over" : ""}`} onClick={() => input.current?.click()} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
            onDrop={(e) => { e.preventDefault(); setOver(false); void open(e.dataTransfer.files[0]); }}><Icon name="waves" size={30} /><strong>Pilih rekaman, atau seret ke sini</strong><span className="muted">MP3, WAV, M4A, OGG, FLAC, atau video MP4</span></button>
          <input ref={input} type="file" hidden accept="audio/*,video/mp4,video/webm,.mp3,.wav,.m4a,.ogg,.flac,.aac,.opus" aria-label="Berkas rekaman" onChange={(e) => { void open(e.target.files?.[0]); e.target.value = ""; }} />
        </>}
        {sound && stage !== "pick" && stage !== "done" && <Wave sound={sound} range={checked} parts={found?.parts} />}
        {busy && <Progress step={stage === "reading" ? null : step} text={stage === "reading" ? "Membaca rekamannya" : ""} />}
        {stage === "learning" && <p className="muted small">Biasanya selesai dalam setengah sampai dua menit.</p>}
        {stage === "ready" && found && sound && <form className="teach" onSubmit={learn}>
          <div className="row"><button type="button" className="btn ghost" onClick={listen}><Icon name="play" size={13} />Dengarkan yang akan ditiru</button><span className="muted">{found.seconds!.toLocaleString("id-ID")} detik{found.cleaned ? ", musiknya sudah dipisahkan" : ""}</span></div>
          {!!found.notes?.length && <ul className="warns">{found.notes.map((n) => <li key={n}>{n}</li>)}</ul>}
          <details>
            <summary>Ambil dari bagian lain</summary>
            <div className="cut">
              <label>Mulai<input type="range" min={0} max={total} step={0.5} value={range[0]} onChange={(e) => setRange(([, b]) => { const a = Math.min(+e.target.value, total - LEAST); return [a, Math.min(total, Math.min(a + MOST, Math.max(b, a + LEAST)))]; })} /><output>{clock(range[0])}</output></label>
              <label>Selesai<input type="range" min={0} max={total} step={0.5} value={range[1]} onChange={(e) => setRange(([a]) => { const b = Math.max(+e.target.value, LEAST); return [Math.max(0, Math.max(b - MOST, Math.min(a, b - LEAST))), b]; })} /><output>{clock(range[1])}</output></label>
              <button type="button" className="btn ghost" onClick={() => check(sound, ...range)}>Periksa bagian ini</button>
            </div>
          </details>
          <label className="label" htmlFor="nama-suara">Nama suara</label>
          <input id="nama-suara" className="text" value={name} maxLength={40} onChange={(e) => setName(e.target.value)} />
          <label className="agree"><input type="checkbox" checked={allowed} onChange={(e) => setAllowed(e.target.checked)} /><span>Ini suaraku, atau aku punya izin memakainya<small>Suara tokoh anime adalah milik pengisi suaranya. Hasilnya untuk dirimu sendiri, jangan disebarkan atau dipakai mengaku sebagai orang lain.</small></span></label>
          <div className="row end"><button type="button" className="btn ghost" onClick={() => { setStage("pick"); setSound(null); }}>Ganti rekaman</button><button className="btn" disabled={!allowed || !name.trim()}>Pelajari suara ini</button></div>
        </form>}
        {stage === "done" && <>
          <p className="good"><Icon name="check" size={16} />{LIKE[learned?.like ?? "sedang"]}</p>
          <p>{s.companion.name} sekarang bicara dengan suara ini, dan tetap berbahasa Indonesia. Jawaban pertamanya terdengar satu sampai tiga detik lebih lambat daripada suara bawaan.</p>
          <div className="row end">{previewing && <span className="spin" />}<button className="btn ghost" onClick={() => preview("tiru", learned!.learned!, s.speech.speed)}><Icon name="play" size={13} />Dengarkan</button><button className="btn" onClick={close}>Selesai</button></div>
        </>}
        {problem && <p className="note" role="alert">{problem}</p>}
        {(busy || stage === "pick") && <div className="row end"><button className="btn ghost" onClick={close}>Batal</button></div>}
      </div>
    </Box>
  );
}

const clock = (n: number) => `${Math.floor(n / 60)}:${String(Math.floor(n % 60)).padStart(2, "0")}`;

function Progress({ step, text }: { step: VoiceStep | null; text: string }) {
  const share = step?.total ? step.done! / step.total : 0;
  return <div className="load"><p className="row" role="status"><span className="spin" />{text || step?.text || "Memeriksa rekamannya"}</p>{share > 0 && <progress value={share} aria-label="Kemajuan" />}</div>;
}

/** Bagian yang diambil diberi warna, jadi terlihat dari mana suaranya ditiru. */
function Wave({ sound, range, parts }: { sound: Float32Array; range: [number, number]; parts?: [number, number][] }) {
  const bars = useMemo(() => peaks(sound, 130), [sound]);
  const total = sound.length / RATE;
  const used = (i: number) => {
    const a = (i / bars.length) * total - range[0];
    const b = ((i + 1) / bars.length) * total - range[0];
    return parts?.some(([x, y]) => b > x && a < y);
  };
  return <svg className="wave" viewBox="0 0 130 30" preserveAspectRatio="none" role="img" aria-label="Gelombang rekaman, bagian yang dipakai berwarna">{bars.map((v, i) => <rect key={i} x={i + 0.15} width={0.7} y={15 - v * 14} height={Math.max(0.6, v * 28)} className={used(i) ? "on" : ""} />)}</svg>;
}

function Install({ voices, step, send, close }: Pick<Panel, "voices" | "step" | "send"> & { close: () => void }) {
  const [on, setOn] = useState(!!voices?.busy);
  const seen = useRef(step);
  const fresh = step !== seen.current ? step : null;
  useEffect(() => { if (fresh?.error || fresh?.cancelled) setOn(false); }, [fresh]);
  const mb = (n: number) => `${Math.round(n / 1e6)}`;
  return (
    <Box label="Siapkan tiru suara" close={close}>
      <h2>Siapkan dulu alat peniru suaranya</h2>
      <p>Diunduh sekali saja, sekitar {voices?.mb ?? 850} MB. Setelah itu semuanya bekerja di laptop ini tanpa internet, dan rekamanmu tidak dikirim ke mana pun.</p>
      {on && <div className="load"><p className="row" role="status"><span className="spin" />{fresh?.text ?? "Menyiapkan"}{fresh?.total && fresh.text === "Mengunduh" ? ` ${mb(fresh.done!)} dari ${mb(fresh.total)} MB` : ""}</p><progress value={fresh?.total ? Math.min(1, fresh.done! / fresh.total) : 0} aria-label="Unduhan" /></div>}
      {fresh?.error && <p className="note" role="alert">{fresh.error}</p>}
      <div className="row end"><button className="btn ghost" onClick={close}>Batal</button>{!on && <button className="btn" onClick={() => { setOn(true); send({ type: "voice_install" }); }}>Unduh</button>}</div>
    </Box>
  );
}
