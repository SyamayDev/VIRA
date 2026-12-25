import { contextBridge, ipcRenderer, webUtils } from "electron";
import type { Character, Done, Opened } from "./characters";

const on = (channel: string) => (cb: (value: any) => void) => {
  const fn = (_e: unknown, value: unknown) => cb(value);
  ipcRenderer.on(channel, fn);
  return () => void ipcRenderer.removeListener(channel, fn);
};

const api = {
  core: () => ipcRenderer.invoke("core"),
  onCore: on("core"),
  onAction: on("action"),
  onSide: on("side"),
  onTab: on("tab"),
  side: () => ipcRenderer.invoke("side"),
  resetPlace: () => ipcRenderer.invoke("reset-place"),
  models: (): Promise<Character[]> => ipcRenderer.invoke("models"),
  portrait: (id: string): Promise<string | null> => ipcRenderer.invoke("portrait", id),
  pickCharacter: (): Promise<Opened | null> => ipcRenderer.invoke("character-pick"),
  dropCharacter: (file: File): Promise<Opened> => ipcRenderer.invoke("character-open", webUtils.getPathForFile(file)),
  cancelCharacter: () => ipcRenderer.invoke("character-cancel"),
  addCharacter: (value: { token: string; name: string; photo: string }): Promise<Done> => ipcRenderer.invoke("character-add", value),
  renameCharacter: (value: { id: string; name: string }): Promise<Done> => ipcRenderer.invoke("character-rename", value),
  removeCharacter: (id: string): Promise<Done> => ipcRenderer.invoke("character-remove", id),
  openSite: (name: "studio" | "hub" | "ollama" | "models") => ipcRenderer.invoke("open-site", name),
  savePortrait: (value: { model: string; photo: string }) => ipcRenderer.invoke("save-portrait", value),
  clickThrough: (value: boolean) => ipcRenderer.invoke("click-through", value),
  drag: (value: boolean) => ipcRenderer.invoke("drag", value),
  cursor: () => ipcRenderer.invoke("cursor"),
  openSettings: (tab?: string) => ipcRenderer.invoke("open-settings", tab ?? ""),
  showFile: (path: string) => ipcRenderer.invoke("show-file", path),
  previewImage: (path: string) => ipcRenderer.invoke("preview-image", path),
  protect: (value: boolean) => ipcRenderer.invoke("protect", value),
  sync: (settings: unknown) => ipcRenderer.invoke("sync", settings),
  startup: (): Promise<"on" | "off" | "blocked" | "manual"> => ipcRenderer.invoke("startup"),
  openStartup: () => ipcRenderer.invoke("open-startup"),
  quit: () => ipcRenderer.invoke("quit"),
};

export type ViraApi = typeof api;
contextBridge.exposeInMainWorld("vira", api);
