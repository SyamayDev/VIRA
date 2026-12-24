import { useState } from "react";
import { Icon } from "../icons";
import { Toggle } from "./controls";
import { MicPicker } from "./MicPicker";
import type { Panel } from "./SettingsApp";

export function Welcome({ s, set, engines, preview, previewing, done }: Panel & { done: () => void }) {
  const [step, setStep] = useState(0);
  const [name, setName] = useState(s.user.nickname);
  const engine = engines.find((e) => e.id === s.speech.engine && e.installed);
  const next = () => {
    if (step === 0) set({ user: { nickname: name.trim() } });
    setStep(step + 1);
  };
  const steps = [
    <>
      <h1>Hai, aku VIRA.</h1>
      <p>Aku bakal nemenin kamu di desktop. Kamu mau dipanggil siapa?</p>
      <input className="text big" autoFocus value={name} maxLength={40} placeholder="Nama panggilan" aria-label="Nama panggilan" onChange={(e) => setName(e.target.value)} onKeyDown={(e) => e.key === "Enter" && next()} />
    </>,
    <>
      <h1>Pilih suaraku</h1>
      <p>Klik untuk mendengar contohnya. Nanti bisa diganti kapan saja.</p>
      <div className="picks">{engine?.voices.map((v) => <button key={v.id} className={`pick ${v.id === s.speech.voice ? "on" : ""}`} aria-pressed={v.id === s.speech.voice} onClick={() => { set({ speech: { voice: v.id } }); preview(engine.id, v.id, s.speech.speed); }}><Icon name="play" size={13} />{v.label}</button>)}{previewing && <span className="spin" />}</div>
      {!engine && <p className="note">Model suara belum diunduh, jadi untuk sementara aku menjawab dengan teks.</p>}
    </>,
    <>
      <h1>Boleh aku pakai mikrofon?</h1>
      <p>Mikrofon selalu mati sampai kamu menekan tombol bicara, dan tandanya terlihat selama menyala. Ucapanmu diproses di laptop ini dan rekamannya tidak disimpan.</p>
      <MicPicker value={s.speech.mic} save={(mic) => set({ speech: { mic } })} />
    </>,
    <>
      <h1>Terakhir, soal kebiasaan</h1>
      <Toggle label="Boleh menyapa dan mengajak ngobrol sesekali" hint="Paling banyak empat kali per jam, dan diam saat kamu main game atau layar penuh." value={s.companion.proactive_enabled} change={(v) => set({ companion: { proactive_enabled: v } })} />
      <Toggle label="Terbuka sendiri saat laptop menyala" value={s.window.launch_on_login} change={(v) => set({ window: { launch_on_login: v } })} />
      <Toggle label="Boleh tahu aplikasi yang sedang kamu buka" hint="Nama aplikasi dan judul jendelanya, hanya dicatat selama aku menyala dan tidak keluar dari laptop." value={s.privacy.activity_allowed} change={(v) => set({ privacy: { activity_allowed: v } })} />
      <Toggle label="Boleh mengingat hal yang kamu minta" hint="Misalnya nama kucingmu atau proyekmu. Tersimpan di laptop ini, bisa dilihat dan dihapus di Pengaturan, bagian Memori." value={s.privacy.memory_enabled} change={(v) => set({ privacy: { memory_enabled: v } })} />
      <Toggle label="Boleh meringkas obrolan untuk dilanjutkan besok" value={s.privacy.summaries_enabled} change={(v) => set({ privacy: { summaries_enabled: v } })} />
      <Toggle label="Boleh membuka aplikasi dan mengurus file saat diminta" hint="Tindakan berisiko selalu meminta izinmu lebih dulu." value={s.control.enabled} change={(v) => set({ control: { enabled: v } })} />
    </>,
  ];
  return (
    <div className="welcome">
      <div className="step" key={step}>{steps[step]}</div>
      <footer>
        <div className="progress" aria-label={`Langkah ${step + 1} dari ${steps.length}`}>{steps.map((_, i) => <i key={i} className={i <= step ? "on" : ""} />)}</div>
        {step > 0 && <button className="btn ghost" onClick={() => setStep(step - 1)}>Kembali</button>}
        {step < steps.length - 1 ? <button className="btn" onClick={next}>Lanjut</button> : <button className="btn" onClick={() => { done(); window.close(); }}>Mulai</button>}
      </footer>
    </div>
  );
}
