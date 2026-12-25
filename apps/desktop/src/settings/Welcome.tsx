import { useState } from "react";
import { Brains } from "./Brains";
import { Cast } from "./Characters";
import { Toggle } from "./controls";
import { MicPicker } from "./MicPicker";
import { MyVoices } from "./MyVoices";
import { type Panel, Voices } from "./SettingsApp";

export function Welcome({ done, ...p }: Panel & { done: () => void }) {
  const { s, set, engines, pull } = p;
  const [step, setStep] = useState(0);
  const [name, setName] = useState(s.user.nickname);
  const [mine, setMine] = useState(s.companion.name === "VIRA" ? "" : s.companion.name);
  const speaks = engines.some((e) => e.id !== "tiru" && !e.online && e.installed);
  const loading = !!pull && !pull.ok && !pull.error && !pull.cancelled;
  const next = () => {
    if (step === 0) set({ user: { nickname: name.trim() }, companion: { name: mine.trim() || "VIRA" } });
    setStep(step + 1);
  };
  const steps = [
    <>
      <h1>Hai, aku VIRA.</h1>
      <p>Aku bakal nemenin kamu di desktop. Kenalan dulu, yuk.</p>
      <label className="label" htmlFor="nama-kamu">Kamu mau dipanggil siapa?</label>
      <input id="nama-kamu" className="text big" autoFocus value={name} maxLength={40} placeholder="Nama panggilan" onChange={(e) => setName(e.target.value)} onKeyDown={(e) => e.key === "Enter" && next()} />
      <label className="label" htmlFor="nama-aku">Aku mau kamu beri nama apa?<small>Boleh dikosongkan, nanti namaku tetap VIRA. Bisa diganti kapan saja di Pengaturan.</small></label>
      <input id="nama-aku" className="text big" value={mine} maxLength={24} placeholder="VIRA" onChange={(e) => setMine(e.target.value)} onKeyDown={(e) => e.key === "Enter" && next()} />
    </>,
    <>
      <h1>Pilih penampilanku</h1>
      <p>Klik salah satu, dan aku langsung berganti di pojok layar. Bisa juga pakai karakter 3D milikmu sendiri.</p>
      <div className="looks small-cast"><Cast s={s} set={set} guide /></div>
    </>,
    <>
      <h1>Pilih suaraku</h1>
      <p>Klik untuk mendengar contohnya. Nanti bisa diganti kapan saja.</p>
      <Voices {...p} />
      <div className="label"><span>Atau pakai suaramu sendiri</span><small>Beri rekaman seseorang bicara, misalnya MP3, dan aku belajar bicara dengan suara itu.</small></div>
      <MyVoices {...p} />
      {!speaks && <p className="note">Model suara belum diunduh, jadi untuk sementara aku menjawab dengan teks.</p>}
    </>,
    <>
      <h1>Pilih otakku</h1>
      <p>Ini model AI yang bekerja di laptopmu, gratis dan tanpa internet. Yang bertanda paling cocok sudah disesuaikan dengan laptop ini.</p>
      <div className="looks"><Brains {...p} suggest /></div>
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
        {loading && <span className="muted" role="status">{pull.checking ? "Memeriksa otak" : "Mengunduh otak"} {pull.total ? `${Math.round(((pull.done ?? 0) / pull.total) * 100)}%` : ""}</span>}
        {step > 0 && <button className="btn ghost" onClick={() => setStep(step - 1)}>Kembali</button>}
        {step < steps.length - 1 ? <button className="btn" onClick={next}>Lanjut</button> : <button className="btn" onClick={() => { done(); window.close(); }}>Mulai</button>}
      </footer>
    </div>
  );
}
