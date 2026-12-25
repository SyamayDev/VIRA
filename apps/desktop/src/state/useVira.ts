import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { pretty } from "../audio/devices";
import { Mic, micError } from "../audio/mic";
import { Player } from "../audio/player";
import type { ConfirmRequest, CoreState, Item, Patch, Settings, ToolStatus } from "../types";
import { Connection, type Message } from "./connection";

export interface Hooks {
  emotion: (name: string) => void;
  activity: (state: CoreState) => void;
  gesture: (name: "wave" | "present" | "shake" | "nod") => void;
  music: (on: boolean) => void;
}

const MAX_ITEMS = 120;
let counter = 0;
const uid = () => `i${++counter}`;

/** Semua keadaan jendela pendamping: sambungan, obrolan, suara, dan mikrofon. */
export function useVira(hooks: React.RefObject<Hooks | null>) {
  const [settings, setSettings] = useState<Settings | null>(null);
  const [connected, setConnected] = useState(false);
  const [problem, setProblem] = useState("Membangunkan VIRA");
  const [online, setOnline] = useState(false);
  const [state, setState] = useState<CoreState>("idle");
  const [items, setItems] = useState<Item[]>([]);
  const [bubble, setBubble] = useState<{ text: string; live: boolean } | null>(null);
  const [confirms, setConfirms] = useState<ConfirmRequest[]>([]);
  const [micMode, setMicMode] = useState<"" | "ptt" | "hands_free">("");
  const [hearing, setHearing] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [toast, setToast] = useState("");

  const live = useRef<{ id: string; text: string } | null>(null);
  const micRef = useRef(micMode);
  const settingsRef = useRef(settings);
  const greeted = useRef(false);
  const fade = useRef(0);
  settingsRef.current = settings;
  micRef.current = micMode;

  const player = useMemo(() => new Player(), []);
  const conn = useRef<Connection | null>(null);
  const send = useCallback((m: Message) => conn.current?.send(m) ?? false, []);
  const notify = useCallback((text: string) => setToast(text), []);

  const stopMic = useCallback((cancel = false) => {
    mic.stop();
    player.setDucked(false); // mikrofon bisa dimatikan tepat saat suara VIRA sedang dikecilkan karena disela
    if (micRef.current) send({ type: "mic_stop", cancel });
    setMicMode("");
    setHearing(false);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const mic = useMemo(() => {
    const fail = (text: string) => {
      stopMic(true);
      setToast(text);
    };
    return new Mic({
      audio: (pcm) => conn.current?.audio(pcm),
      live: (d, moved) => {
        send({ type: "mic_live", device: d.label });
        if (moved) setToast(`${moved} hening, jadi aku mendengar lewat ${pretty(d.label)}.`);
      },
      silent: (d) => fail(settingsRef.current?.speech.mic ? `${pretty(d.label)} hening. Pilih mikrofon lain di Pengaturan, bagian Suara.` : "Semua mikrofonmu hening. Cek tombol bisu mikrofon di keyboard atau headset, lalu coba lagi."),
      lost: () => fail("Mikrofon terputus."),
    });
  }, [send, stopMic]);

  const startMic = useCallback(async (mode: "ptt" | "hands_free") => {
    if (!conn.current?.connected) return notify(`${settingsRef.current?.companion.name ?? "VIRA"} belum siap, tunggu sebentar ya.`);
    try {
      await mic.start(settingsRef.current?.speech.mic);
      if (!mic.active) return;
      send({ type: "mic_start", mode });
      setMicMode(mode);
    } catch (e) {
      notify(micError(e));
    }
  }, [mic, notify, send]);

  /** Tombol bicara: tekan sekali untuk mulai, sekali lagi untuk selesai. */
  const talk = useCallback(() => {
    if (micRef.current === "ptt") return stopMic();
    if (micRef.current === "hands_free") stopMic(true);
    void startMic("ptt");
  }, [startMic, stopMic]);

  const handsFree = useCallback(() => {
    if (micRef.current) {
      const was = micRef.current;
      stopMic(true);
      if (was === "hands_free") return;
    }
    void startMic("hands_free");
  }, [startMic, stopMic]);

  const showBubble = useCallback((text: string, isLive: boolean) => {
    clearTimeout(fade.current);
    setBubble(text.trim() ? { text, live: isLive } : null);
  }, []);
  const fadeBubble = useCallback((ms: number) => {
    clearTimeout(fade.current);
    fade.current = window.setTimeout(() => setBubble(null), ms);
  }, []);

  const push = useCallback((item: Item) => setItems((old) => [...old, item].slice(-MAX_ITEMS)), []);
  const patch = useCallback((p: Patch) => send({ type: "settings_patch", patch: p }), [send]);

  useEffect(() => {
    const onMessage = (m: Message) => {
      switch (m.type) {
        case "snapshot": {
          const s = m.settings as Settings;
          setSettings(s);
          setOnline(m.online);
          setState(m.state);
          player.setVolume(s.speech.volume);
          if (s.speech.muted && player.playing) { // contoh suara di Pengaturan tetap terdengar meski suara sedang dibisukan
            player.stop();
            send({ type: "playback_finished" }); // tanpa ini VIRA mengira dirinya masih bicara
          }
          void window.vira.sync(s);
          if (m.recovered && !greeted.current) setToast("Berkas pengaturan sempat rusak, jadi sebagian kembali ke bawaan. Salinannya disimpan di folder data.");
          if (!greeted.current && !s.user.onboarded) void window.vira.openSettings("mulai");
          greeted.current = true;
          break;
        }
        case "online": setOnline(m.online); break;
        case "state":
          setState(m.state);
          hooks.current?.activity(m.state);
          break;
        case "user_message":
          live.current = null;
          push({ kind: "user", id: uid(), text: m.text });
          showBubble("", false);
          break;
        case "delta": {
          if (live.current?.id !== m.id) {
            live.current = { id: m.id, text: "" };
            push({ kind: "vira", id: m.id, text: "", live: true });
          }
          const text = (live.current!.text += m.text);
          setItems((old) => old.map((i) => (i.kind === "vira" && i.id === m.id ? { ...i, text } : i)));
          showBubble(text, true);
          break;
        }
        case "message_done": {
          const known = live.current?.id === m.id;
          if (known) live.current = null; // pengingat bisa datang di tengah jawaban lain yang masih ditulis
          if (known) setItems((old) => old.map((i) => (i.kind === "vira" && i.id === m.id ? { ...i, text: m.text || i.text, live: false } : i)));
          else if (m.text) push({ kind: "vira", id: m.id, text: m.text });
          if (m.text) {
            showBubble(m.text, false);
            fadeBubble(6000 + m.text.length * 55);
          }
          break;
        }
        case "emotion": hooks.current?.emotion(m.name); break;
        case "music": hooks.current?.music(m.on); break;
        case "tool":
          setItems((old) => {
            const i = old.findLastIndex((x) => x.kind === "tool" && x.name === m.name && (x.status === "running" || x.status === "waiting"));
            const next = { kind: "tool" as const, id: i >= 0 ? old[i]!.id : uid(), name: m.name, status: m.status as ToolStatus, detail: m.detail, label: "" };
            next.label = i >= 0 && m.status === "failed" ? (old[i] as { label: string }).label : m.label;
            return i >= 0 ? old.with(i, next) : [...old, next].slice(-MAX_ITEMS);
          });
          if (m.status === "done") hooks.current?.gesture("nod");
          if (m.status === "offline") hooks.current?.gesture("shake");
          break;
        case "plan":
          // Satu kartu rencana untuk satu permintaan, diperbarui di tempatnya setiap ada langkah yang selesai.
          setItems((old) => {
            const i = old.findLastIndex((x) => x.kind === "plan" || x.kind === "user");
            return old[i]?.kind === "plan" ? old.with(i, { ...old[i], steps: m.steps } as Item) : [...old, { kind: "plan" as const, id: uid(), steps: m.steps }].slice(-MAX_ITEMS);
          });
          break;
        case "image":
          push({ kind: "image", id: uid(), path: m.path });
          hooks.current?.gesture("present");
          break;
        case "speech":
          if (!settingsRef.current?.speech.muted) player.add(m.wav, m.text);
          else send({ type: "playback_finished" });
          break;
        case "preview": if (m.first) player.stop(); player.add(m.wav, ""); break;
        case "speech_stop": player.stop(); fadeBubble(2500); break;
        case "hearing": setHearing(m.active); if (player.playing || !m.active) player.setDucked(m.active); break;
        case "transcribing": setTranscribing(m.active); break;
        case "mic": if (!m.mode && micRef.current) { mic.stop(); player.setDucked(false); setMicMode(""); } break;
        case "confirm": setConfirms((c) => [...c, m as unknown as ConfirmRequest]); break;
        case "confirm_closed": setConfirms((c) => c.filter((x) => x.id !== m.id)); break;
        case "conversation_cleared": setItems([]); setBubble(null); break;
        case "reminder": push({ kind: "notice", id: uid(), text: `Pengingat: ${m.text}` }); break;
        case "notice": setToast(m.text); break;
        case "screen_capture":
          void window.vira.protect(m.active).then(() => {
            if (m.active) requestAnimationFrame(() => requestAnimationFrame(() => send({ type: "screen_ready" })));
          });
          break;
      }
    };
    conn.current = new Connection("main", onMessage, (ok, why) => {
      setConnected(ok);
      setProblem(why);
      if (!ok) {
        mic.stop();
        player.stop();
        setMicMode("");
        setConfirms([]);
        setState("idle");
      }
    });
    player.onIdle = () => {
      send({ type: "playback_finished" });
      fadeBubble(5000);
    };
    return () => mic.stop();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!toast) return;
    const t = window.setTimeout(() => setToast(""), 7000);
    return () => clearTimeout(t);
  }, [toast]);

  return {
    settings, connected, problem, online, state, items, bubble, confirms, micMode, hearing, transcribing, toast, player, mic,
    send, patch, talk, handsFree, stopMic, notify,
    say: (text: string) => send({ type: "chat", text }),
    stop: () => { player.stop(); send({ type: "stop" }); },
    answer: (id: string, approved: boolean) => {
      setConfirms((c) => c.filter((x) => x.id !== id));
      send({ type: "confirm_reply", id, approved });
    },
  };
}
