import { useCallback, useEffect, useRef, useState } from "react";
import { Meter } from "../audio/Meter";
import { Avatar } from "../avatar/Avatar";
import { DEFAULT_MODEL } from "../avatar/default";
import { Icon } from "../icons";
import { type Hooks, useVira } from "../state/useVira";
import type { Item } from "../types";

const LABEL = { idle: "", listening: "Mendengarkan", thinking: "Berpikir", speaking: "Bicara", error: "Ada kendala" } as const;

/** Jawaban VIRA diminta tanpa markdown. Kalau tetap muncul, tandanya dibuang supaya enak dibaca. */
const plain = (t: string) => t.replace(/\*\*|`{1,3}/g, "").replace(/^#{1,4} /gm, "").replace(/^\s*[*-] /gm, "• ");

export function Companion() {
  const canvas = useRef<HTMLCanvasElement>(null);
  const avatar = useRef<Avatar | null>(null);
  const hooks = useRef<Hooks | null>(null);
  const v = useVira(hooks);
  const [chat, setChat] = useState(false);
  const [near, setNear] = useState(false);
  const [side, setSide] = useState<"left" | "right">("right");
  const [avatarProblem, setAvatarProblem] = useState("");
  const s = v.settings;
  const name = s?.companion.name ?? "VIRA";
  const latest = useRef({ v, chat });
  latest.current = { v, chat };

  // karakter
  useEffect(() => {
    const a = new Avatar(canvas.current!, { fps: 60, framing: "half", lookAtCursor: true, reduceMotion: false });
    avatar.current = a;
    a.mouthSource = () => latest.current.v.player.mouth();
    hooks.current = { emotion: (n) => a.setExpression(n), activity: (x) => a.setActivity(x), gesture: (g) => a.play(g), music: (on) => a.setMusic(on) };
    (window as unknown as { __avatar: Avatar }).__avatar = a;
    const ro = new ResizeObserver(() => a.resize());
    ro.observe(canvas.current!);
    return () => {
      ro.disconnect();
      a.dispose();
    };
  }, []);

  const model = s?.avatar.model;
  const shown = useRef("");
  useEffect(() => {
    if (!model || model === shown.current) return;
    let stale = false;
    let first = !avatar.current?.ready;
    let photo: ReturnType<typeof setTimeout> | undefined;
    void (async () => {
      const all = await window.vira.models();
      if (stale) return;
      if (!all.length) return setAvatarProblem("Model karakter belum diunduh. Jalankan scripts\\setup.ps1.");
      // Pilihan pengguna, lalu karakter bawaan, lalu yang mana saja, supaya VIRA selalu punya tubuh.
      const wanted = all.find((c) => c.id === model);
      const order = [...new Set([wanted, all.find((c) => c.id === DEFAULT_MODEL), ...all.filter((c) => !c.mine)])].filter((c) => !!c).slice(0, 3);
      for (const c of order) {
        try {
          await avatar.current!.loadModel(c.url);
        } catch (e) {
          console.error("Karakter gagal dimuat", c.id, e);
          if (stale) return;
          continue;
        }
        if (stale) return;
        shown.current = c.id;
        setAvatarProblem("");
        if (c !== wanted) {
          latest.current.v.notify(wanted ? `Karakter ${wanted.name} tidak bisa dibuka, jadi aku pakai penampilan bawaan dulu.` : "Berkas karakter yang kamu pilih sudah tidak ada, jadi aku pakai penampilan bawaan dulu.");
          latest.current.v.patch({ avatar: { model: c.id } });
        }
        if (first) avatar.current!.play("wave");
        photo = setTimeout(() => {
          const data = avatar.current?.portrait();
          if (data) void window.vira.savePortrait({ model: c.id, photo: data });
        }, first ? 6000 : 1500);
        first = false;
        return;
      }
      shown.current = "";
      setAvatarProblem("Karakternya tidak bisa dibuka. Pilih karakter lain di Pengaturan.");
    })();
    return () => {
      stale = true;
      clearTimeout(photo);
    };
  }, [model]);

  useEffect(() => {
    if (!s) return;
    avatar.current?.setOptions({ fps: s.avatar.fps, framing: s.avatar.framing, lookAtCursor: s.avatar.look_at_cursor, reduceMotion: s.avatar.reduce_motion });
    if (avatar.current) avatar.current.mouthSource = s.speech.lip_sync ? () => latest.current.v.player.mouth() : null;
    document.body.classList.toggle("still", s.avatar.reduce_motion);
  }, [s]);

  useEffect(() => {
    void window.vira.side().then(setSide);
    return window.vira.onSide(setSide);
  }, []);

  // klik menembus bagian yang transparan
  useEffect(() => {
    let through = true;
    let overUi = false;
    let solid = false;
    let leave = 0;
    const apply = () => {
      const hot = overUi || solid;
      if (through === hot) void window.vira.clickThrough((through = !hot));
      clearTimeout(leave);
      if (hot) setNear(true);
      else leave = window.setTimeout(() => setNear(false), 700);
    };
    avatar.current!.onSolid = (x) => {
      solid = x;
      apply();
    };
    const move = (e: MouseEvent) => {
      const el = document.elementFromPoint(e.clientX, e.clientY);
      overUi = !!el?.closest("[data-hit]");
      const r = canvas.current!.getBoundingClientRect();
      const inside = !overUi && e.clientX >= r.left && e.clientX < r.right && e.clientY >= r.top && e.clientY < r.bottom;
      avatar.current!.setProbe(inside ? { x: e.clientX - r.left, y: e.clientY - r.top } : null);
      apply();
    };
    const out = () => {
      overUi = false;
      avatar.current?.setProbe(null);
      apply();
    };
    window.addEventListener("mousemove", move);
    document.documentElement.addEventListener("mouseleave", out);
    const gaze = window.setInterval(async () => {
      const c = await window.vira.cursor();
      if (c) avatar.current?.setGaze(c.x, c.y);
    }, 90);
    return () => {
      window.removeEventListener("mousemove", move);
      document.documentElement.removeEventListener("mouseleave", out);
      clearInterval(gaze);
    };
  }, []);

  // perintah dari tray dan pintasan
  useEffect(() => window.vira.onAction(({ name, value }: { name: string; value?: any }) => {
    const { v } = latest.current;
    if (name === "talk") v.talk();
    if (name === "chat") setChat(true);
    if (name === "mode") v.patch({ companion: { mode: value } });
    if (name === "mute") v.patch({ speech: { muted: value } });
    if (name === "mic_off") v.stopMic(true);
    if (name === "notice") v.notify(value);
  }), []);

  // geser untuk memindahkan, klik untuk menyapa
  const down = useCallback((e: React.PointerEvent) => {
    if (e.button !== 0) return;
    const start = { x: e.screenX, y: e.screenY };
    let dragging = false;
    const move = (m: PointerEvent) => {
      if (!dragging && Math.hypot(m.screenX - start.x, m.screenY - start.y) > 6) {
        dragging = true;
        void window.vira.drag(true);
      }
    };
    const up = (u: PointerEvent) => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", up);
      if (dragging) void window.vira.drag(false);
      else if (u.type === "pointerup") {
        const area = avatar.current!.area(u.clientY);
        avatar.current!.play(area === "kepala" ? "tilt" : "hop");
        latest.current.v.send({ type: "poke", area });
      }
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", up);
  }, []);

  const mode = s?.companion.mode ?? "normal";
  const busy = v.state === "thinking" || v.state === "speaking";
  const status = !v.connected ? v.problem : v.transcribing ? "Mencerna ucapanmu" : v.hearing ? "Aku dengerin" : v.micMode === "ptt" ? "Ngomong aja, aku dengerin"
    : LABEL[v.state] || (v.micMode ? "Mikrofon nyala, ngomong aja" : "");
  const dock = near || chat || !!v.micMode || !v.connected;

  return (
    <div className={`stage ${side}`}>
      <canvas ref={canvas} className="avatar" onPointerDown={down} onDoubleClick={() => setChat((c) => !c)} aria-label={`${name}. Klik dua kali untuk membuka obrolan.`} />
      <div className="column">
        {v.toast && <div className="toast" data-hit role="status">{v.toast}<button className="icon tiny" onClick={() => v.notify("")} aria-label="Tutup pesan"><Icon name="close" size={14} /></button></div>}
        {avatarProblem && <div className="toast" data-hit role="alert">{avatarProblem}</div>}
        {v.confirms[0] && (
          <section className="card confirm" data-hit role="alertdialog" aria-labelledby="confirm-title">
            <h2 id="confirm-title"><Icon name="shield" size={18} />{v.confirms[0].title}</h2>
            {v.confirms[0].detail && <pre>{v.confirms[0].detail}</pre>}
            <div className="row end">
              <button className="btn ghost" onClick={() => v.answer(v.confirms[0]!.id, false)}>Jangan</button>
              <button className="btn" onClick={() => v.answer(v.confirms[0]!.id, true)}>Ya, lanjutkan</button>
            </div>
          </section>
        )}
        {chat
          ? <Chat items={v.items} busy={busy} connected={v.connected} say={v.say} stop={v.stop} close={() => setChat(false)} />
          : v.bubble && <div className="bubble" data-hit onClick={() => setChat(true)} title="Buka obrolan"><Scroll text={v.bubble.text} /></div>}
        {!chat && <ActiveTool items={v.items} busy={busy} />}
      </div>
      <div className={`dock ${dock ? "open" : ""}`} data-hit={dock || undefined}>
        {status && <div className={`status ${v.connected ? v.state : "error"}`} role="status">{v.micMode && !v.transcribing ? <Meter mic={v.mic} /> : <i />}{status}</div>}
        <div className="buttons" role="toolbar" aria-label={`Kendali ${name}`}>
          <Btn icon="mic" label={v.micMode === "ptt" ? "Selesai bicara" : `Bicara (${pretty(s?.window.hotkey_talk)})`} on={v.micMode === "ptt"} click={v.talk} />
          <Btn icon="waves" label={v.micMode === "hands_free" ? "Matikan mode ngobrol" : "Mode ngobrol, tanpa tekan tombol"} on={v.micMode === "hands_free"} click={v.handsFree} />
          <Btn icon="chat" label={chat ? "Tutup obrolan" : "Ketik obrolan"} on={chat} click={() => setChat((c) => !c)} />
          {busy && <Btn icon="stop" label="Berhenti" click={v.stop} />}
          <Btn icon={s?.speech.muted ? "mute" : "volume"} label={s?.speech.muted ? "Nyalakan suara" : "Bisukan suara"} click={() => v.patch({ speech: { muted: !s?.speech.muted } })} />
          <Btn icon="moon" label={mode === "normal" ? "Mode fokus" : `Keluar dari mode ${mode === "focus" ? "fokus" : "tenang"}`} on={mode !== "normal"} click={() => v.patch({ companion: { mode: mode === "normal" ? "focus" : "normal" } })} />
          <Btn icon="gear" label="Pengaturan" click={() => void window.vira.openSettings()} />
        </div>
        <div className={`net ${v.online ? "on" : ""}`}><Icon name={v.online ? "online" : "offline"} size={14} />{v.online ? "Online" : "Offline"}</div>
      </div>
      {v.micMode && !dock && <div className="mic-live" role="status"><Icon name="mic" size={14} />Mikrofon nyala<Meter mic={v.mic} /></div>}
    </div>
  );
}

const pretty = (k = "") => k.replaceAll("Control", "Ctrl").replaceAll("+", " + ");

function Btn({ icon, label, on, click }: { icon: string; label: string; on?: boolean; click: () => void }) {
  return <button className={`icon ${on ? "on" : ""}`} onClick={click} aria-label={label} aria-pressed={on} data-tip={label}><Icon name={icon} /></button>;
}

function Scroll({ text }: { text: string }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (ref.current) ref.current.scrollTop = ref.current.scrollHeight;
  }, [text]);
  return <div ref={ref} className="bubble-text">{text}</div>;
}

const TOOL_TEXT = { running: "", waiting: "menunggu izinmu", done: "selesai", denied: "dibatalkan", failed: "gagal", offline: "butuh internet" } as const;

function ToolRow({ item }: { item: Extract<Item, { kind: "tool" }> }) {
  return (
    <div className={`tool ${item.status}`}>
      {item.status === "running" ? <span className="spin" /> : <Icon name={{ waiting: "shield", done: "check", denied: "close", failed: "alert", offline: "offline" }[item.status]} size={14} />}
      <span>{item.label}{TOOL_TEXT[item.status] && `, ${TOOL_TEXT[item.status]}`}</span>
    </div>
  );
}

function PlanCard({ steps, live }: { steps: { text: string; done: boolean }[]; live: boolean }) {
  const now = live ? steps.findIndex((s) => !s.done) : -1;
  return (
    <ol className="plan" aria-label={`Rencana, ${steps.filter((s) => s.done).length} dari ${steps.length} langkah selesai`}>
      {steps.map((s, i) => (
        <li key={i} className={s.done ? "done" : i === now ? "now" : ""} aria-current={i === now ? "step" : undefined}>
          {s.done ? <Icon name="check" size={14} /> : i === now ? <span className="spin" /> : <i />}
          <span>{s.text}</span>
        </li>
      ))}
    </ol>
  );
}

function ActiveTool({ items, busy }: { items: Item[]; busy: boolean }) {
  const last = items.at(-1);
  const plan = busy ? items.slice(items.findLastIndex((i) => i.kind === "user") + 1).find((i) => i.kind === "plan") : undefined;
  if (plan?.kind === "plan") return <div className="active-tool"><PlanCard steps={plan.steps} live /></div>;
  const tool = last?.kind === "tool" || (last?.kind === "vira" && last.live) ? items.findLast((i) => i.kind === "tool") : undefined;
  if (tool?.kind !== "tool" || !["running", "waiting"].includes(tool.status)) return null;
  return <div className="active-tool"><ToolRow item={tool} /></div>;
}

function ImageItem({ path }: { path: string }) {
  const [src, setSrc] = useState("");
  useEffect(() => void window.vira.previewImage(path).then(setSrc), [path]);
  return (
    <button className="picture" onClick={() => void window.vira.showFile(path)} title="Tampilkan di folder">
      {src && <img src={src} alt="Gambar buatan AI" />}
      <span><Icon name="folder" size={14} />{path.split("\\").at(-1)}</span>
    </button>
  );
}

function Chat(p: { items: Item[]; busy: boolean; connected: boolean; say: (t: string) => boolean; stop: () => void; close: () => void }) {
  const [text, setText] = useState("");
  const list = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const pinned = useRef(true);
  useEffect(() => input.current?.focus(), []);
  useEffect(() => {
    if (pinned.current) list.current?.scrollTo({ top: list.current.scrollHeight });
  }, [p.items]);
  const submit = () => {
    if (text.trim() && p.say(text)) {
      setText("");
      pinned.current = true;
    }
  };
  return (
    <section className="card chat" data-hit aria-label="Obrolan">
      <header><strong>Obrolan</strong><button className="icon small" onClick={p.close} aria-label="Tutup obrolan"><Icon name="close" size={16} /></button></header>
      <div className="messages" ref={list} aria-live="polite" onScroll={(e) => {
        const t = e.currentTarget;
        pinned.current = t.scrollHeight - t.scrollTop - t.clientHeight < 40;
      }}>
        {!p.items.length && <p className="empty">Ketik apa saja. Contohnya: buka YouTube, buat folder Liburan di Desktop, atau cerita soal harimu.</p>}
        {p.items.map((i) => i.kind === "tool" ? <ToolRow key={i.id} item={i} />
          : i.kind === "image" ? <ImageItem key={i.id} path={i.path} />
          : i.kind === "plan" ? <PlanCard key={i.id} steps={i.steps} live={p.busy} />
          : i.kind === "notice" ? <p key={i.id} className="empty">{i.text}</p>
          : (i.text || i.live) && <div key={i.id} className={`msg ${i.kind}`}>{plain(i.text) || <span className="dots"><i /><i /><i /></span>}</div>)}
        {p.busy && p.items.at(-1)?.kind === "user" && <div className="msg vira"><span className="dots"><i /><i /><i /></span></div>}
      </div>
      <div className="composer">
        <textarea ref={input} rows={1} value={text} placeholder={p.connected ? "Tulis pesan" : "Menyambung"} aria-label="Pesan" onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              submit();
            }
            if (e.key === "Escape") p.close();
          }} />
        {p.busy
          ? <button className="icon on" onClick={p.stop} aria-label="Berhenti menjawab"><Icon name="stop" /></button>
          : <button className="icon on" onClick={submit} disabled={!text.trim() || !p.connected} aria-label="Kirim"><Icon name="send" /></button>}
      </div>
    </section>
  );
}
