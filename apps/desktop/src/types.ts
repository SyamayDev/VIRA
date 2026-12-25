import type { ViraApi } from "../electron/preload";

declare global {
  interface Window {
    vira: ViraApi;
  }
}

export interface Settings {
  user: { nickname: string; onboarded: boolean };
  llm: {
    provider: "ollama" | "openai_compatible"; base_url: string; model: string; fallback_model: string; temperature: number;
    context_length: number; max_tokens: number; keep_alive_minutes: number; online_enabled: boolean; online_base_url: string; online_model: string;
  };
  speech: {
    engine: string; voice: string; speed: number; sweetness: number; volume: number; muted: boolean; lip_sync: boolean;
    mic: string; stt_device: "auto" | "cpu" | "cuda"; language: "id" | "en" | "auto"; barge_in: boolean;
  };
  avatar: { model: string; scale: number; fps: 30 | 60; framing: "half" | "full"; look_at_cursor: boolean; reduce_motion: boolean };
  companion: {
    name: string;
    proactive_enabled: boolean; greet_once_per_session: boolean; idle_prompt_minutes: number; cooldown_minutes: number; max_per_hour: number;
    mode: "normal" | "focus" | "quiet"; quiet_when_fullscreen: boolean; dance: boolean; quiet_apps: string[];
  };
  privacy: { memory_enabled: boolean; summaries_enabled: boolean; save_history: boolean; screen_allowed: boolean; activity_allowed: boolean };
  control: { enabled: boolean; careful: boolean; max_steps: number; network_mode: "auto" | "offline" };
  window: { always_on_top: boolean; hotkey_talk: string; hotkey_toggle: string; launch_on_login: boolean };
}
export type Patch = { [K in keyof Settings]?: Partial<Settings[K]> };

export interface EngineInfo { id: string; label: string; online: boolean; installed: boolean; voices: { id: string; label: string }[] }
export interface Fact { id: number; text: string; category: string; updated: number }
export interface MemoryData { facts: Fact[]; summaries: { id: number; text: string; created: number }[]; reminders: { id: number; text: string; due: number }[] }
export interface Diagnostics { version: string; system: string; items: { name: string; ok: boolean; detail: string; help: string }[]; timings: Record<string, number> }
export interface MyVoice { id: string; name: string; base: string; like: "tinggi" | "sedang" | "rendah"; made: number }
export interface MyVoiceList { ready: boolean; possible: boolean; mb: number; busy: boolean; items: MyVoice[] }
export interface VoiceStep {
  text?: string; done?: number; total?: number; error?: string; cancelled?: boolean; installed?: boolean;
  checked?: boolean; parts?: [number, number][]; seconds?: number; notes?: string[]; cleaned?: boolean; wav?: string;
  learned?: string; like?: MyVoice["like"];
}
export interface ModelItem {
  name: string; label: string; gb: number; about: string; sees: boolean; tools: boolean; tested: boolean; installed: boolean;
  fit: "lancar" | "lambat" | "berat"; best: boolean;
}
export interface ModelList { running: boolean; machine: { ram: number; gpu: string; vram: number; free: number }; items: ModelItem[]; using: string }
export interface ModelPull { name: string; done?: number; total?: number; checking?: boolean; ok?: boolean; error?: string; cancelled?: boolean }
export interface ModelTrial { name: string; busy?: boolean; error?: string; text?: string; load?: number; first?: number; speed?: number; tools?: boolean; sees?: boolean }
export interface ConfirmRequest { id: string; title: string; detail: string }
export type CoreState = "idle" | "listening" | "thinking" | "speaking" | "error";
export type ToolStatus = "running" | "waiting" | "done" | "denied" | "failed" | "offline";
export type Item =
  | { kind: "user" | "vira"; id: string; text: string; live?: boolean }
  | { kind: "tool"; id: string; label: string; name: string; status: ToolStatus; detail?: string }
  | { kind: "plan"; id: string; steps: { text: string; done: boolean }[] }
  | { kind: "image"; id: string; path: string }
  | { kind: "notice"; id: string; text: string };
