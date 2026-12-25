import { useCallback, useEffect, useRef, useState } from "react";
import { isVirtual, order, pretty, systemDefault } from "../audio/devices";
import { Icon } from "../icons";
import { Brains } from "./Brains";
import { Cast } from "./Characters";
import { Connection, type Message } from "../state/connection";
import type { Diagnostics, EngineInfo, MemoryData, ModelList, ModelPull, ModelTrial, MyVoiceList, Patch, Settings, VoiceStep } from "../types";
import { Field, Note, Range, Section, Segments, TextInput, Toggle } from "./controls";
import { MicPicker } from "./MicPicker";
import { MyVoices } from "./MyVoices";
import { Welcome } from "./Welcome";

const TABS = [
  ["umum", "Umum", "person"], ["karakter", "Karakter", "heart"], ["suara", "Suara", "volume"], ["obrolan", "Obrolan proaktif", "chat"],
  ["otak", "Otak", "brain"], ["privasi", "Kendali dan privasi", "shield"], ["memori", "Memori", "book"], ["kesehatan", "Kesehatan", "pulse"],
] as const;
type Tab = (typeof TABS)[number][0];

export interface Panel {
  s: Settings;
  set: (p: Patch) => void;
  send: (m: Message) => void;
  engines: EngineInfo[];
  hasKey: boolean;
  online: boolean;
  preview: (engine: string, voice: string, speed: number) => void;
  previewing: boolean;
  models: ModelList | null;
  pull: ModelPull | null;
  trial: ModelTrial | null;
  voices: MyVoiceList | null;
  step: VoiceStep | null;
}

export function SettingsApp() {
  const [tab, setTab] = useState<Tab | "mulai">((location.hash.slice(1) as Tab) || "umum");
  const [s, setS] = useState<Settings | null>(null);
  const [engines, setEngines] = useState<EngineInfo[]>([]);
  const [hasKey, setHasKey] = useState(false);
  const [online, setOnline] = useState(false);
  const [memory, setMemory] = useState<MemoryData>({ facts: [], summaries: [], reminders: [] });
  const [diag, setDiag] = useState<Diagnostics | null>(null);
  const [problem, setProblem] = useState("Menyambung ke VIRA");
  const [toast, setToast] = useState("");
  const [previewing, setPreviewing] = useState(false);
  const [models, setModels] = useState<ModelList | null>(null);
  const [pull, setPull] = useState<ModelPull | null>(null);
  const [trial, setTrial] = useState<ModelTrial | null>(null);
  const [voices, setVoices] = useState<MyVoiceList | null>(null);
  const [step, setStep] = useState<VoiceStep | null>(null);
  const conn = useRef<Connection | null>(null);

  useEffect(() => {
    const onMessage = (m: Message) => {
      if (m.type === "snapshot") {
        setS(m.settings);
        setEngines(m.engines);
        setHasKey(m.has_api_key);
        setOnline(m.online);
      } else if (m.type === "online") setOnline(m.online);
      else if (m.type === "memory") setMemory(m as unknown as MemoryData);
      else if (m.type === "memory_changed") conn.current?.send({ type: "memory_list" });
      else if (m.type === "diagnostics") setDiag(m as unknown as Diagnostics);
      else if (m.type === "models") {
        setModels(m as unknown as ModelList);
        if (m.pull?.name) setPull(m.pull);
      } else if (m.type === "model_pull") setPull(m as unknown as ModelPull);
      else if (m.type === "model_trial") setTrial(m as unknown as ModelTrial);
      else if (m.type === "my_voices") setVoices(m as unknown as MyVoiceList);
      else if (m.type === "voice_step") setStep(m as unknown as VoiceStep);
      else if (m.type === "notice") {
        setToast(m.text);
        setPreviewing(false);
      } else if (m.type === "preview") setPreviewing(false); // yang membunyikan jendela karakter, supaya bibirnya ikut bergerak
    };
    conn.current = new Connection("settings", onMessage, (ok, why) => {
      setProblem(ok ? "" : why);
      if (!ok) setStep((old) => old && { error: "Sambungan ke otak VIRA terputus. Tunggu sebentar, lalu coba lagi." });
    });
    return window.vira.onTab((t: Tab) => setTab(t));
  }, []);

  useEffect(() => {
    if (problem) return;
    if (tab === "memori") conn.current?.send({ type: "memory_list" });
    if (tab === "kesehatan") conn.current?.send({ type: "diagnostics" });
  }, [tab, problem]);

  useEffect(() => {
    if (!toast) return;
    const t = window.setTimeout(() => setToast(""), 6000);
    return () => clearTimeout(t);
  }, [toast]);

  const send = useCallback((m: Message) => void conn.current?.send(m), []);
  if (!s) return <div className="blank"><span className="spin" />{problem}</div>;

  const panel: Panel = {
    s, send, engines, hasKey, online, previewing, models, pull, trial, voices, step,
    set: (p) => {
      // Tampilan langsung berubah, lalu layanan inti mengirim nilai yang sudah divalidasi.
      setS((old) => old && (Object.fromEntries(Object.entries(old).map(([k, v]) => [k, { ...v, ...(p as Record<string, object>)[k] }])) as unknown as Settings));
      send({ type: "settings_patch", patch: p });
    },
    preview: (engine, voice, speed) => {
      setPreviewing(true);
      send({ type: "voice_preview", engine, voice, speed });
    },
  };

  if (tab === "mulai") return <><div className="drag" /><Welcome {...panel} done={() => { panel.set({ user: { onboarded: true } }); setTab("umum"); }} />{toast && <Toast text={toast} />}</>;
  return (
    <div className="shell">
      <div className="drag" />
      <nav aria-label="Bagian pengaturan">
        <h1>Pengaturan</h1>
        {TABS.map(([id, label, icon]) => (
          <button key={id} className={tab === id ? "on" : ""} aria-current={tab === id} onClick={() => setTab(id)}><Icon name={icon} size={18} />{label}</button>
        ))}
        <p className="conn">{problem ? <><span className="spin" />{problem}</> : <><Icon name={online ? "online" : "offline"} size={14} />{online ? "Online" : "Offline, fitur lokal tetap jalan"}</>}</p>
      </nav>
      <main key={tab}>
        {tab === "umum" && <General {...panel} />}
        {tab === "karakter" && <Character {...panel} />}
        {tab === "suara" && <VoiceTab {...panel} />}
        {tab === "obrolan" && <Proactive {...panel} />}
        {tab === "otak" && <BrainTab {...panel} />}
        {tab === "privasi" && <Privacy {...panel} />}
        {tab === "memori" && <MemoryTab {...panel} data={memory} />}
        {tab === "kesehatan" && <Health data={diag} mic={s.speech.mic} refresh={() => (setDiag(null), send({ type: "diagnostics" }))} />}
      </main>
      {toast && <Toast text={toast} />}
    </div>
  );
}

const Toast = ({ text }: { text: string }) => <div className="s-toast" role="status">{text}</div>;

/** Hanya muncul kalau keadaan di Windows tidak sama dengan pilihan pengguna. */
function StartupNote({ want }: { want: boolean }) {
  const [state, setState] = useState("");
  useEffect(() => {
    const look = () => void window.vira.startup().then(setState);
    const first = setTimeout(look, 900);
    window.addEventListener("focus", look);
    return () => { clearTimeout(first); window.removeEventListener("focus", look); };
  }, [want]);
  if (state === "blocked" && want) return (
    <div className="note">
      <p>Windows atau program keamanan di laptop ini menolak VIRA masuk ke daftar startup. Kamu bisa memasangnya sendiri: klik kanan ikon VIRA di desktop, pilih Salin, buka folder Startup, lalu Tempel.</p>
      <button className="btn ghost" onClick={() => void window.vira.openStartup()}>Buka folder Startup</button>
    </div>
  );
  if (state === "manual" && !want) return <div className="note"><p>Masih ada pintasan VIRA di folder Startup yang kamu pasang sendiri. Hapus pintasan itu kalau VIRA tidak perlu terbuka saat laptop menyala.</p><button className="btn ghost" onClick={() => void window.vira.openStartup()}>Buka folder Startup</button></div>;
  return null;
}

function General({ s, set }: Panel) {
  const n = s.companion.name;
  return (
    <Section title="Umum">
      <Field label={`Posisi ${n}`} hint={`Klik kalau ${n} tidak terlihat atau berada di tempat yang mengganggu.`}><button className="btn ghost fit" onClick={() => void window.vira.resetPlace()}>Kembalikan ke pojok kanan bawah</button></Field>
      <Field label="Nama asistenmu" hint="Dipakai saat memperkenalkan diri dan saat kamu memanggilnya. Nama aplikasinya tetap VIRA."><TextInput value={n} max={24} placeholder="VIRA" save={(v) => set({ companion: { name: v || "VIRA" } })} /></Field>
      <Field label="Nama panggilanmu" hint={`${n} memanggilmu dengan nama ini.`}><TextInput value={s.user.nickname} max={40} placeholder="Contoh: Dina" save={(v) => set({ user: { nickname: v } })} /></Field>
      <Toggle label="Selalu di atas jendela lain" value={s.window.always_on_top} change={(v) => set({ window: { always_on_top: v } })} />
      <Toggle label="Buka VIRA saat laptop menyala" value={s.window.launch_on_login} change={(v) => set({ window: { launch_on_login: v } })} />
      <StartupNote want={s.window.launch_on_login} />
      <Field label="Pintasan bicara" hint="Tekan sekali untuk mulai, sekali lagi untuk selesai."><Shortcut value={s.window.hotkey_talk} save={(v) => set({ window: { hotkey_talk: v } })} /></Field>
      <Field label="Pintasan tampilkan atau sembunyikan"><Shortcut value={s.window.hotkey_toggle} save={(v) => set({ window: { hotkey_toggle: v } })} /></Field>
      <div className="row end"><button className="btn ghost" onClick={() => void window.vira.quit()}>Keluar dari VIRA</button></div>
    </Section>
  );
}

function Shortcut({ value, save }: { value: string; save: (v: string) => void }) {
  const [rec, setRec] = useState(false);
  return (
    <button className={`key ${rec ? "rec" : ""}`} onClick={() => setRec(true)} onBlur={() => setRec(false)}
      onKeyDown={(e) => {
        if (!rec) return;
        e.preventDefault();
        if (e.key === "Escape") return setRec(false);
        const k = e.code.startsWith("Key") ? e.code.slice(3) : e.code.startsWith("Digit") ? e.code.slice(5) : /^F\d+$/.test(e.code) ? e.code : e.code === "Space" ? "Space" : "";
        const mods = [e.ctrlKey && "Control", e.altKey && "Alt", e.shiftKey && "Shift"].filter(Boolean);
        if (!k || !mods.length) return;
        save([...mods, k].join("+"));
        setRec(false);
      }}>
      {rec ? "Tekan kombinasi tombol" : value.replaceAll("Control", "Ctrl").replaceAll("+", " + ")}
    </button>
  );
}

function Character({ s, set }: Panel) {
  const n = s.companion.name;
  const a = s.avatar;
  return (
    <Section title="Karakter">
      <Cast s={s} set={set} />
      <h3>Tampilan</h3>
      <Field label="Tampilan badan"><Segments value={a.framing} options={[["half", "Setengah badan"], ["full", "Seluruh badan"]]} change={(v) => set({ avatar: { framing: v } })} /></Field>
      <Range label="Ukuran" value={a.scale} min={0.6} max={1.5} step={0.05} text={(v) => `${Math.round(v * 100)}%`} save={(v) => set({ avatar: { scale: v } })} />
      <Toggle label="Mata mengikuti kursor" value={a.look_at_cursor} change={(v) => set({ avatar: { look_at_cursor: v } })} />
      <Toggle label="Bergoyang saat ada musik" hint={`Untuk pemutar musik seperti Spotify, dan lagu yang diputar ${n} di YouTube. Judul lagu tidak dibaca kecuali kamu bertanya.`} value={s.companion.dance} change={(v) => set({ companion: { dance: v } })} />
      <Toggle label="Kurangi gerakan" value={a.reduce_motion} change={(v) => set({ avatar: { reduce_motion: v } })} />
      <Field label="Kehalusan gerak" hint="30 fps lebih hemat baterai."><Segments value={String(a.fps)} options={[["30", "30 fps"], ["60", "60 fps"]]} change={(v) => set({ avatar: { fps: Number(v) as 30 | 60 } })} /></Field>
    </Section>
  );
}

/** Suara bawaan. Kalau yang dipakai suara milik pengguna, yang ditawarkan di sini suara Libra. */
export function Voices({ s, set, engines, preview, previewing }: Panel) {
  const v = s.speech;
  const engine = engines.find((e) => e.id === (v.engine === "tiru" ? "libra" : v.engine));
  return (
    <div className="picks">{engine?.voices.map((x) => {
      const on = v.engine === engine.id && x.id === v.voice;
      return <button key={x.id} className={`pick ${on ? "on" : ""}`} aria-pressed={on} onClick={() => { set({ speech: { engine: engine.id, voice: x.id } }); preview(engine.id, x.id, v.speed); }}><Icon name="play" size={13} />{x.label}</button>;
    })}{previewing && <span className="spin" />}</div>
  );
}

function VoiceTab(p: Panel) {
  const { s, set, engines, preview } = p;
  const v = s.speech;
  const n = s.companion.name;
  const mine = v.engine === "tiru";
  const choices = engines.filter((e) => e.installed && e.id !== "tiru");
  return (
    <Section title="Suara">
      <Field label="Suara bawaan"><Voices {...p} /></Field>
      <Field label="Suaramu sendiri" hint={`Beri rekaman suara, dan ${n} belajar bicara dengan suara itu. Semuanya diproses di laptop ini.`}><MyVoices {...p} /></Field>
      {!mine && choices.length > 1 && <Field label="Mesin suara bawaan"><Segments value={v.engine} options={choices.map((e) => [e.id, e.label])}
        change={(id) => set({ speech: { engine: id, voice: engines.find((e) => e.id === id)?.voices[0]?.id ?? "" } })} /></Field>}
      {engines.find((e) => e.id === v.engine)?.online && <Note>Suara ini membutuhkan internet dan mengirim teks jawaban {n} ke Microsoft. Saat offline, {n} kembali ke suara lokal.</Note>}
      {!mine && <Range label="Nada imut" hint="Makin tinggi makin imut, tapi makin terdengar seperti buatan." value={v.sweetness} min={0} max={4} step={0.5} text={(x) => (x ? `+${x}` : "asli")} save={(x) => { set({ speech: { sweetness: x } }); preview(v.engine, v.voice, v.speed); }} />}
      <Range label="Kecepatan bicara" value={v.speed} min={0.7} max={1.5} step={0.05} text={(n) => `${n.toFixed(2)}x`} save={(n) => set({ speech: { speed: n } })} />
      <Range label={`Volume ${n}`} value={v.volume} min={0} max={1} step={0.05} text={(n) => `${Math.round(n * 100)}%`} save={(n) => set({ speech: { volume: n } })} />
      <Toggle label="Bisukan suara" hint="Jawaban tetap tampil sebagai teks." value={v.muted} change={(x) => set({ speech: { muted: x } })} />
      <Toggle label="Gerak bibir mengikuti suara" value={v.lip_sync} change={(x) => set({ speech: { lip_sync: x } })} />
      <h3>Pendengaran</h3>
      <Field label="Mikrofon" hint="Otomatis melewati mikrofon virtual dan yang hening."><MicPicker value={v.mic} save={(mic) => set({ speech: { mic } })} /></Field>
      <Toggle label="Boleh disela" hint={`Di mode ngobrol, ${n} berhenti bicara saat kamu mulai bicara.`} value={v.barge_in} change={(x) => set({ speech: { barge_in: x } })} />
      <Field label="Bahasa yang didengar"><Segments value={v.language} options={[["id", "Indonesia"], ["en", "Inggris"], ["auto", "Otomatis"]]} change={(x) => set({ speech: { language: x } })} /></Field>
      <Field label="Pengenalan ucapan berjalan di" hint="Otomatis memakai GPU hanya kalau VRAM masih lega."><Segments value={v.stt_device} options={[["auto", "Otomatis"], ["cpu", "CPU"], ["cuda", "GPU"]]} change={(x) => set({ speech: { stt_device: x } })} /></Field>
    </Section>
  );
}

const CHATTY: Record<string, { idle_prompt_minutes: number; cooldown_minutes: number; max_per_hour: number }> = {
  kalem: { idle_prompt_minutes: 45, cooldown_minutes: 30, max_per_hour: 1 },
  biasa: { idle_prompt_minutes: 25, cooldown_minutes: 20, max_per_hour: 2 },
  bawel: { idle_prompt_minutes: 12, cooldown_minutes: 10, max_per_hour: 4 },
};

function Proactive({ s, set }: Panel) {
  const n = s.companion.name;
  const c = s.companion;
  const level = Object.keys(CHATTY).find((k) => Object.entries(CHATTY[k]!).every(([key, v]) => c[key as "max_per_hour"] === v)) ?? "sendiri";
  return (
    <Section title="Obrolan proaktif" intro={`Mengatur kapan ${n} boleh bicara duluan. Pengingat yang kamu pasang tetap muncul.`}>
      <Toggle label={`${n} boleh memulai obrolan`} value={c.proactive_enabled} change={(v) => set({ companion: { proactive_enabled: v } })} />
      <fieldset disabled={!c.proactive_enabled}>
        <Toggle label="Menyapa sekali saat dibuka" value={c.greet_once_per_session} change={(v) => set({ companion: { greet_once_per_session: v } })} />
        <Field label="Seberapa bawel"><Segments value={level} options={[["kalem", "Kalem"], ["biasa", "Biasa"], ["bawel", "Bawel"], ...(level === "sendiri" ? [["sendiri", "Atur sendiri"] as [string, string]] : [])]} change={(v) => set({ companion: CHATTY[v] ?? {} })} /></Field>
        <Range label="Mengajak ngobrol setelah sepi" value={c.idle_prompt_minutes} min={3} max={120} step={1} text={(v) => `${v} menit`} save={(v) => set({ companion: { idle_prompt_minutes: v } })} />
        <Range label="Jeda minimum" value={c.cooldown_minutes} min={3} max={120} step={1} text={(v) => `${v} menit`} save={(v) => set({ companion: { cooldown_minutes: v } })} />
        <Range label="Paling banyak per jam" value={c.max_per_hour} min={0} max={12} step={1} text={(v) => `${v} kali`} save={(v) => set({ companion: { max_per_hour: v } })} />
      </fieldset>
      <Field label="Mode sekarang" hint="Fokus: tidak memulai obrolan. Tenang: juga tidak bersuara."><Segments value={c.mode} options={[["normal", "Biasa"], ["focus", "Fokus"], ["quiet", "Tenang"]]} change={(v) => set({ companion: { mode: v } })} /></Field>
      <Toggle label="Diam saat layar penuh, game, atau presentasi" value={c.quiet_when_fullscreen} change={(v) => set({ companion: { quiet_when_fullscreen: v } })} />
      <Field label="Diam saat aplikasi ini dibuka" hint="Nama program dipisah koma."><TextInput value={c.quiet_apps.join(", ")} max={400} save={(v) => set({ companion: { quiet_apps: v.split(",").map((x) => x.trim()).filter(Boolean) } })} /></Field>
    </Section>
  );
}

function BrainTab(p: Panel) {
  const { s, set, send, hasKey } = p;
  const l = s.llm;
  const n = s.companion.name;
  const [key, setKey] = useState("");
  return (
    <Section title="Otak">
      <Field label="Model AI" hint="Bekerja di laptop ini, baik online maupun offline. Obrolanmu tidak dikirim ke mana pun."><Brains {...p} /></Field>
      <Range label="Kreativitas" value={l.temperature} min={0} max={1.3} step={0.1} text={(v) => v.toFixed(1)} save={(v) => set({ llm: { temperature: v } })} />
      <Range label="Panjang jawaban paling banyak" value={l.max_tokens} min={200} max={2000} step={100} text={(v) => `${v} token`} save={(v) => set({ llm: { max_tokens: v } })} />
      <Toggle label="Pakai otak online saat ada internet" hint={`Opsional. Isi obrolan dikirim ke layanan yang kamu isi di bawah, dan layanannya mungkin berbayar. Saat offline, ${n} kembali ke model lokal.`} value={l.online_enabled} change={(v) => set({ llm: { online_enabled: v } })} />
      {l.online_enabled && <>
        <Field label="Alamat API" hint="Layanan yang kompatibel dengan format OpenAI."><TextInput value={l.online_base_url} max={200} placeholder="https://.../v1" save={(v) => set({ llm: { online_base_url: v } })} /></Field>
        <Field label="Nama model online"><TextInput value={l.online_model} max={100} save={(v) => set({ llm: { online_model: v } })} /></Field>
        <Field label="Kunci API" hint={hasKey ? "Tersimpan di Windows Credential Manager." : "Disimpan di Windows Credential Manager, bukan di file."}>
          <div className="row">
            <input className="text" type="password" autoComplete="off" value={key} placeholder={hasKey ? "••••••••" : ""} onChange={(e) => setKey(e.target.value)} aria-label="Kunci API" />
            <button className="btn ghost" disabled={!key} onClick={() => { send({ type: "api_key", value: key }); setKey(""); }}>Simpan</button>
            {hasKey && <button className="btn danger" onClick={() => send({ type: "api_key", value: "" })}>Hapus</button>}
          </div>
        </Field>
      </>}
    </Section>
  );
}

function Privacy({ s, set, send }: Panel) {
  const n = s.companion.name;
  return (
    <Section title="Kendali dan privasi" intro="Menghapus, menimpa file, menjalankan perintah, dan mengunduh selalu meminta izinmu lewat tombol di layar.">
      <Toggle label={`${n} boleh mengoperasikan laptop`} value={s.control.enabled} change={(v) => set({ control: { enabled: v } })} />
      <Toggle label="Mode hati-hati" hint="Minta izin juga untuk mengetik, menekan tombol, dan memindahkan file." value={s.control.careful} change={(v) => set({ control: { careful: v } })} />
      <Toggle label={`${n} boleh melihat layar saat diminta`} hint="Gambar layar hanya diproses di laptop dan tidak disimpan." value={s.privacy.screen_allowed} change={(v) => set({ privacy: { screen_allowed: v } })} />
      <Toggle label={`${n} tahu aplikasi yang sedang dibuka`} hint={`Nama aplikasi, judul jendela, dan lama memakainya, supaya ${n} bisa nyambung saat ngobrol. Catatannya hanya ada selama ${n} menyala. Judul jendela pribadi, kata sandi, dan bank tidak dicatat.`} value={s.privacy.activity_allowed} change={(v) => set({ privacy: { activity_allowed: v } })} />
      <Toggle label="Paksa mode offline" hint={`${n} berperilaku seolah tidak ada internet.`} value={s.control.network_mode === "offline"} change={(v) => set({ control: { network_mode: v ? "offline" : "auto" } })} />
      <Toggle label="Simpan riwayat obrolan" hint="Hanya di laptop ini, paling banyak 400 pesan." value={s.privacy.save_history} change={(v) => set({ privacy: { save_history: v } })} />
      <div className="row end"><button className="btn ghost" onClick={() => send({ type: "clear_conversation" })}>Bersihkan obrolan</button></div>
    </Section>
  );
}

function MemoryTab({ s, set, send, data }: Panel & { data: MemoryData }) {
  const n = s.companion.name;
  const [text, setText] = useState("");
  const [editing, setEditing] = useState<{ id: number; text: string } | null>(null);
  const [sure, setSure] = useState(false);
  const add = () => {
    if (!text.trim()) return;
    send({ type: "memory_add", text });
    setText("");
  };
  return (
    <Section title="Memori" intro={`Semua yang ${n} ingat tentangmu, disimpan di laptop ini. Kata sandi, PIN, dan nomor kartu ditolak otomatis.`}>
      <Toggle label={`${n} boleh mengingat fakta`} value={s.privacy.memory_enabled} change={(v) => set({ privacy: { memory_enabled: v } })} />
      <Toggle label="Buat ringkasan singkat setiap selesai ngobrol" hint={`Supaya ${n} bisa menindaklanjuti obrolan kemarin.`} value={s.privacy.summaries_enabled} change={(v) => set({ privacy: { summaries_enabled: v } })} />
      <div className="row"><input className="text" value={text} placeholder="Tambah hal yang perlu diingat" aria-label="Memori baru" onChange={(e) => setText(e.target.value)} onKeyDown={(e) => e.key === "Enter" && add()} /><button className="btn" disabled={!text.trim()} onClick={add}>Tambah</button></div>
      <ul className="facts">
        {!data.facts.length && <li className="muted">Belum ada yang diingat. Coba bilang ke {n}: ingat ya, aku suka kopi susu.</li>}
        {data.facts.map((f) => (
          <li key={f.id}>
            {editing?.id === f.id
              ? <input className="text" autoFocus value={editing.text} aria-label="Ubah memori" onChange={(e) => setEditing({ id: f.id, text: e.target.value })}
                  onKeyDown={(e) => { if (e.key === "Enter") { send({ type: "memory_update", id: f.id, text: editing.text }); setEditing(null); } if (e.key === "Escape") setEditing(null); }}
                  onBlur={() => setEditing(null)} />
              : <span>{f.text}<small>{f.category}</small></span>}
            <button className="ic" aria-label="Ubah" onClick={() => setEditing({ id: f.id, text: f.text })}><Icon name="edit" size={16} /></button>
            <button className="ic" aria-label="Hapus" onClick={() => send({ type: "memory_delete", id: f.id })}><Icon name="trash" size={16} /></button>
          </li>
        ))}
      </ul>
      {!!data.reminders.length && <><h3>Pengingat</h3><ul className="facts">{data.reminders.map((r) => <li key={r.id}><span>{r.text}<small>{new Date(r.due * 1000).toLocaleString("id-ID", { dateStyle: "medium", timeStyle: "short" })}</small></span><button className="ic" aria-label="Hapus pengingat" onClick={() => send({ type: "memory_delete", kind: "reminder", id: r.id })}><Icon name="trash" size={16} /></button></li>)}</ul></>}
      {!!data.summaries.length && <><h3>Ringkasan obrolan</h3><ul className="facts">{data.summaries.map((r) => <li key={r.id}><span>{r.text}</span><button className="ic" aria-label="Hapus ringkasan" onClick={() => send({ type: "memory_delete", kind: "summary", id: r.id })}><Icon name="trash" size={16} /></button></li>)}</ul></>}
      <div className="row end">
        {sure ? <><span className="muted">Hapus semua memori, pengingat, dan riwayat? Ini tidak bisa dibatalkan.</span><button className="btn ghost" onClick={() => setSure(false)}>Batal</button><button className="btn danger" onClick={() => { send({ type: "memory_clear" }); setSure(false); }}>Hapus semua</button></>
          : <button className="btn danger" onClick={() => setSure(true)}>Hapus semua memori</button>}
      </div>
    </Section>
  );
}

function Health({ data, mic, refresh }: { data: Diagnostics | null; mic: string; refresh: () => void }) {
  const [ear, setEar] = useState<Diagnostics["items"][number] | null>(null);
  useEffect(() => void navigator.mediaDevices.enumerateDevices().then((all) => {
    const first = order(all, mic)[0];
    const std = systemDefault(all);
    setEar(!first ? { name: "Mikrofon", ok: false, detail: "tidak ada yang terdeteksi", help: "" } : {
      name: "Mikrofon", ok: !isVirtual(first.label), detail: pretty(first.label),
      help: isVirtual(first.label) ? "Ini mikrofon virtual yang biasanya hening. Pilih yang lain di bagian Suara."
        : std && isVirtual(std.label) ? `Bawaan Windows adalah ${pretty(std.label)}, mikrofon virtual yang biasanya hening, jadi VIRA melewatinya.` : "",
    });
  }), [mic, data]);
  return (
    <Section title="Kesehatan">
      {!data ? <div className="row muted"><span className="spin" />Memeriksa</div> : <>
        <ul className="health">{[...data.items.slice(0, 2), ...(ear ? [ear] : []), ...data.items.slice(2)].map((i) => <li key={i.name}><span className={i.ok ? "ok" : "bad"}><Icon name={i.ok ? "check" : "alert"} size={16} /></span><div><strong>{i.name}</strong><p>{i.detail}</p>{i.help && <p className="help">{i.help}</p>}</div></li>)}</ul>
        {!!Object.keys(data.timings).length && <p className="muted">Respons terakhir: {[["kenali_suara", "mengenali ucapan"], ["teks_pertama", "teks pertama"], ["suara_pertama", "suara pertama"]].filter(([k]) => data.timings[k!] !== undefined).map(([k, l]) => `${l} ${String(data.timings[k!]).replace(".", ",")} detik`).join(", ")}</p>}
        <p className="muted">VIRA {data.version}. {data.system}</p>
        <div className="row end"><button className="btn ghost" onClick={refresh}>Periksa lagi</button></div>
      </>}
    </Section>
  );
}
