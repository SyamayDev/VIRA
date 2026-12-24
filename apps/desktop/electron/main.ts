import { app, BrowserWindow, globalShortcut, ipcMain, Menu, nativeImage, net, protocol, screen, session, shell, Tray } from "electron";
import { existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join, normalize, resolve, sep } from "node:path";
import { pathToFileURL } from "node:url";
import { Autostart, type Startup } from "./autostart";
import { CoreProcess } from "./core-process";
import { hold, type Place, settle } from "./place";
import { portrait, savePortrait } from "./portrait";

const DEV = process.env.ELECTRON_RENDERER_URL ?? "";
const ROOT = findRoot();
const DATA = process.env.VIRA_DATA || join(ROOT, "data");
const RENDERER = join(__dirname, "..", "renderer");
const VRM = join(process.env.VIRA_MODELS || join(ROOT, "models"), "vrm");
const WIDTH = 860;
const HEIGHT = 780;

function findRoot(): string {
  if (process.env.VIRA_ROOT) return process.env.VIRA_ROOT;
  let dir = app.isPackaged ? resolve(process.execPath, "..") : app.getAppPath();
  for (let i = 0; i < 6; i++) {
    if (existsSync(join(dir, "services", "core", "vira_core"))) return dir;
    dir = resolve(dir, "..");
  }
  return resolve(app.getAppPath(), "..", "..");
}

app.setName("VIRA");
app.setPath("userData", join(DATA, "electron"));
app.setAppUserModelId("id.vira.companion");
protocol.registerSchemesAsPrivileged([{ scheme: "app", privileges: { standard: true, secure: true, supportFetchAPI: true, stream: true } }]);
if (!app.requestSingleInstanceLock()) app.exit(0);

let companion: BrowserWindow | null = null;
let settings: BrowserWindow | null = null;
let tray: Tray | null = null;
let quitting = false;
let mirror = { mode: "normal", muted: false, onTop: true, talk: "Control+Alt+V", toggle: "Control+Alt+H", login: false, scale: 1 };
const core = new CoreProcess(ROOT, () => broadcast("core", coreState()), DEV);

const coreState = () => ({ info: core.info, problem: core.problem });
const windows = () => [companion, settings].filter((w): w is BrowserWindow => !!w && !w.isDestroyed());
const broadcast = (channel: string, value: unknown) => windows().forEach((w) => w.webContents.send(channel, value));

const CSP = [
  "default-src 'none'", `script-src 'self'${DEV ? " 'unsafe-inline' 'unsafe-eval'" : ""}`, "style-src 'self' 'unsafe-inline'", "font-src 'self' data:",
  "img-src 'self' blob: data:", "media-src blob: data:", "worker-src 'self' blob:",
  `connect-src 'self' app: blob: data: ws://127.0.0.1:*${DEV ? ` ${DEV} ${DEV.replace("http", "ws")}` : ""}`,
  "base-uri 'none'", "form-action 'none'", "frame-ancestors 'none'",
].join("; ");

/** app://vira/... untuk halaman dan app://vira/vrm/... untuk model karakter. Path di luar kedua folder itu ditolak. */
function serve(): void {
  protocol.handle("app", async (req) => {
    const url = new URL(req.url);
    const path = decodeURIComponent(url.pathname);
    const [base, rel] = path.startsWith("/vrm/") ? [VRM, path.slice(5)] : [RENDERER, path.slice(1)];
    const file = normalize(join(base, rel));
    if (url.host !== "vira" || !file.startsWith(base + sep) || !existsSync(file)) return new Response("Tidak ada", { status: 404 });
    const res = await net.fetch(pathToFileURL(file).toString());
    const headers = new Headers(res.headers);
    headers.set("Content-Security-Policy", CSP);
    headers.set("Access-Control-Allow-Origin", DEV ? "*" : "app://vira");
    return new Response(res.body, { status: res.status, headers });
  });
}

function lockDown(w: BrowserWindow): void {
  w.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  w.webContents.on("will-navigate", (e, url) => {
    if (!url.startsWith("app://vira/") && !(DEV && url.startsWith(DEV))) e.preventDefault();
  });
}

const page = (name: string) => (DEV ? `${DEV}/${name}.html` : `app://vira/${name}.html`);
const web = { preload: join(__dirname, "..", "preload", "preload.cjs"), contextIsolation: true, nodeIntegration: false, sandbox: true, backgroundThrottling: false };

const size = () => ({ width: Math.round(WIDTH * mirror.scale), height: Math.round(HEIGHT * mirror.scale) });
let side: Place["side"] = "right";

function corner(): Place {
  const a = screen.getPrimaryDisplay().workArea;
  const { width, height } = size();
  return { x: a.x + a.width - width, y: a.y + a.height - height, side: "right" };
}

/** Posisi terakhir, digeser seperlunya supaya karakternya pasti terlihat walau layarnya sudah berganti. */
function placement(): Place {
  let p: Place | null = null;
  try {
    const saved = JSON.parse(readFileSync(join(DATA, "window.json"), "utf8"));
    // Ukuran dari pengaturan baru datang setelah layanan inti siap. Tanpa ini posisinya bergeser setiap kali dibuka.
    if (saved.scale >= 0.5 && saved.scale <= 2) mirror.scale = saved.scale;
    if (Number.isFinite(saved.x) && Number.isFinite(saved.y)) p = { x: saved.x, y: saved.y, side: saved.side === "left" ? "left" : "right" };
  } catch {
    // belum pernah disimpan
  }
  p ??= corner();
  return settle(p, size(), mirror.scale, screen.getDisplayMatching({ x: Math.round(p.x), y: Math.round(p.y), ...size() }).workArea);
}

function put(p: Place): void {
  if (!companion || companion.isDestroyed()) return;
  companion.setBounds({ x: p.x, y: p.y, ...size() });
  side = p.side;
  companion.webContents.send("side", side);
  mkdirSync(DATA, { recursive: true });
  writeFileSync(join(DATA, "window.json"), JSON.stringify({ ...p, scale: mirror.scale }));
}

/** Menjemput VIRA kalau ia berada di luar layar. Dipanggil setiap kali VIRA ditampilkan. */
function reveal(): void {
  if (!companion || companion.isDestroyed()) return;
  const b = companion.getBounds();
  put(settle({ x: b.x, y: b.y, side }, size(), mirror.scale, screen.getDisplayMatching(b).workArea));
  companion.showInactive();
  buildTray();
}

function createCompanion(): void {
  const at = placement();
  side = at.side;
  const w = new BrowserWindow({
    x: at.x, y: at.y, ...size(), title: "VIRA",
    transparent: true, frame: false, resizable: false, maximizable: false, minimizable: false, fullscreenable: false, hasShadow: false,
    skipTaskbar: true, alwaysOnTop: true, show: false, backgroundColor: "#00000000", icon: join(__dirname, "../../resources/icon.ico"), webPreferences: { ...web, zoomFactor: mirror.scale },
  });
  companion = w;
  w.setAlwaysOnTop(true, "floating");
  w.setIgnoreMouseEvents(true, { forward: true });
  lockDown(w);
  w.once("ready-to-show", () => w.showInactive());
  w.on("close", (e) => {
    if (!quitting) {
      e.preventDefault();
      w.hide();
    }
  });
  w.webContents.on("render-process-gone", (_e, d) => {
    console.error("Tampilan VIRA berhenti:", d.reason);
    if (!quitting) setTimeout(() => w.isDestroyed() || w.reload(), 800);
  });
  void w.loadURL(page("companion"));
}

function openSettings(tab = ""): void {
  if (settings && !settings.isDestroyed()) {
    settings.show();
    settings.focus();
    if (tab) settings.webContents.send("tab", tab);
    return;
  }
  const w = new BrowserWindow({
    width: 980, height: 720, minWidth: 760, minHeight: 560, title: "Pengaturan VIRA", show: false, backgroundColor: "#171320", autoHideMenuBar: true,
    titleBarStyle: "hidden", titleBarOverlay: { color: "#171320", symbolColor: "#e9e2f5", height: 40 },
    icon: join(__dirname, "../../resources/icon.ico"), webPreferences: web,
  });
  settings = w;
  lockDown(w);
  w.once("ready-to-show", () => w.show());
  w.on("closed", () => (settings = null));
  void w.loadURL(page("settings") + (tab ? `#${tab}` : ""));
}

function toggleVisible(): void {
  if (!companion) return;
  if (!companion.isVisible()) return reveal();
  companion.hide();
  buildTray();
}

const act = (name: string, value?: unknown) => companion?.webContents.send("action", { name, value });

function buildTray(): void {
  if (!tray) {
    const icon = nativeImage.createFromPath(join(__dirname, "../../resources/icon.ico"));
    tray = new Tray(icon.isEmpty() ? nativeImage.createEmpty() : icon);
    tray.setToolTip("VIRA");
    tray.on("click", toggleVisible);
  }
  const mode = (value: string) => () => act("mode", mirror.mode === value ? "normal" : value);
  tray.setContextMenu(Menu.buildFromTemplate([
    { label: companion?.isVisible() ? "Sembunyikan VIRA" : "Tampilkan VIRA", click: toggleVisible },
    { label: "Bicara dengan VIRA", accelerator: mirror.talk, registerAccelerator: false, click: () => act("talk") },
    { label: "Buka obrolan", click: () => (reveal(), act("chat")) },
    { type: "separator" },
    { label: "Mode fokus", type: "checkbox", checked: mirror.mode === "focus", click: mode("focus") },
    { label: "Mode tenang", type: "checkbox", checked: mirror.mode === "quiet", click: mode("quiet") },
    { label: "Bisukan suara", type: "checkbox", checked: mirror.muted, click: () => act("mute", !mirror.muted) },
    { label: "Matikan mikrofon", click: () => act("mic_off") },
    { type: "separator" },
    { label: "Kembalikan posisi", click: resetPlace },
    { label: "Pengaturan", click: () => openSettings() },
    { label: "Keluar dari VIRA", click: () => app.quit() },
  ]));
}

function resetPlace(): void {
  put(corner());
  companion?.showInactive();
  buildTray();
}

function shortcuts(): void {
  globalShortcut.unregisterAll();
  const failed: string[] = [];
  const bind = (keys: string, fn: () => void) => {
    try {
      if (keys && !globalShortcut.register(keys, fn)) failed.push(keys);
    } catch {
      failed.push(keys);
    }
  };
  bind(mirror.talk, () => act("talk"));
  bind(mirror.toggle, toggleVisible);
  if (failed.length) act("notice", `Pintasan ${failed.join(" dan ")} dipakai program lain. Ganti di Pengaturan.`);
}

/** Pesan dari halaman hanya diterima kalau pengirimnya memang jendela VIRA. */
const STARTUP = join(app.getPath("appData"), "Microsoft", "Windows", "Start Menu", "Programs", "Startup");
let startup: Startup = "off";
const autostart = new Autostart({
  listed: () => app.getLoginItemSettings().openAtLogin,
  list: (on) => app.setLoginItemSettings({ openAtLogin: on }),
  shortcut: () => {
    try {
      return readdirSync(STARTUP).some((f) => {
        if (!/vira.*\.lnk$/i.test(f)) return false;
        return shell.readShortcutLink(join(STARTUP, f)).target.toLowerCase() === process.execPath.toLowerCase();
      });
    } catch {
      return false;
    }
  },
});

function handle(channel: string, fn: (w: BrowserWindow, value: any) => unknown): void {
  ipcMain.handle(channel, (e, value) => {
    const w = BrowserWindow.fromWebContents(e.sender);
    const url = e.senderFrame?.url ?? "";
    if (!w || (w !== companion && w !== settings) || !(url.startsWith("app://vira/") || (DEV && url.startsWith(DEV)))) return undefined;
    return fn(w, value);
  });
}

let drag: { dx: number; dy: number; timer: NodeJS.Timeout } | null = null;

function registerIpc(): void {
  handle("core", () => coreState());
  handle("side", () => side);
  handle("reset-place", () => resetPlace());
  const models = () => (existsSync(VRM) ? readdirSync(VRM).filter((f) => f.toLowerCase().endsWith(".vrm")) : []);
  handle("models", models);
  handle("portrait", (_w, name: string) => (models().includes(name) ? portrait(join(VRM, name)) : null));
  handle("save-portrait", (w, v: { model: string; photo: string }) => w === companion && models().includes(v?.model) && savePortrait(join(VRM, v.model), v.photo));
  handle("click-through", (w, on: boolean) => w === companion && w.setIgnoreMouseEvents(on === true, { forward: true }));
  handle("drag", (w, on: boolean) => {
    if (w !== companion) return;
    if (drag) clearInterval(drag.timer);
    drag = null;
    if (on !== true) return reveal();
    const c = screen.getCursorScreenPoint();
    const b = w.getBounds();
    drag = {
      dx: c.x - b.x, dy: c.y - b.y,
      timer: setInterval(() => {
        if (!drag || w.isDestroyed()) return;
        const p = screen.getCursorScreenPoint();
        // Ditahan di layar tempat kursor berada, jadi VIRA tidak bisa hilang tetapi tetap bisa pindah monitor.
        const at = hold({ x: p.x - drag.dx, y: p.y - drag.dy, side }, size(), mirror.scale, screen.getDisplayNearestPoint(p).workArea);
        w.setBounds({ x: at.x, y: at.y, width: b.width, height: b.height });
      }, 12),
    };
  });
  handle("cursor", (w) => {
    const c = screen.getCursorScreenPoint();
    const b = w.getBounds();
    return { x: (c.x - b.x) / b.width, y: (c.y - b.y) / b.height };
  });
  handle("open-settings", (_w, tab: string) => openSettings(/^[a-z]+$/.test(String(tab)) ? tab : ""));
  handle("show-file", (_w, path: string) => typeof path === "string" && existsSync(path) && shell.showItemInFolder(normalize(path)));
  handle("preview-image", (_w, path: string) => {
    if (typeof path !== "string" || !/\.png$/i.test(path) || !existsSync(path)) return "";
    return nativeImage.createFromPath(normalize(path)).resize({ width: 520, quality: "good" }).toDataURL();
  });
  handle("protect", (w, on: boolean) => w === companion && w.setContentProtection(on === true));
  handle("startup", () => (process.env.VIRA_DATA ? startup : (startup = autostart.state(mirror.login))));
  handle("open-startup", () => shell.openPath(STARTUP));
  handle("quit", () => app.quit());
  handle("sync", (_w, s: any) => {
    const next = {
      mode: String(s?.companion?.mode ?? "normal"), muted: !!s?.speech?.muted, onTop: s?.window?.always_on_top !== false,
      talk: String(s?.window?.hotkey_talk ?? ""), toggle: String(s?.window?.hotkey_toggle ?? ""), login: !!s?.window?.launch_on_login,
      scale: Math.min(2, Math.max(0.5, Number(s?.avatar?.scale) || 1)),
    };
    const old = mirror;
    mirror = next;
    if (companion && next.onTop !== companion.isAlwaysOnTop()) companion.setAlwaysOnTop(next.onTop, "floating");
    if (companion && next.scale !== old.scale) {
      const b = companion.getBounds();
      const { width, height } = size();
      companion.webContents.setZoomFactor(next.scale);
      put(settle({ x: side === "right" ? b.x + b.width - width : b.x, y: b.y + b.height - height, side }, size(), next.scale, screen.getDisplayMatching(b).workArea));
    }
    if (next.talk !== old.talk || next.toggle !== old.toggle || !globalShortcut.isRegistered(next.talk)) shortcuts();
    // Baru berlaku setelah panduan awal selesai, jadi pengguna sudah melihat pilihannya. Uji otomatis memakai VIRA_DATA dan tidak menyentuh Windows.
    if (app.isPackaged && s?.user?.onboarded && !process.env.VIRA_DATA) {
      const before = startup;
      startup = autostart.apply(next.login);
      if (startup === "blocked" && before !== "blocked") companion?.webContents.send("action", { name: "notice", value: "Laptop ini menolak VIRA masuk ke daftar startup. Cara memasangnya sendiri ada di Pengaturan, bagian Umum." });
    }
    buildTray();
  });
}

app.on("second-instance", () => {
  reveal();
});
app.on("window-all-closed", () => undefined);
app.on("before-quit", () => (quitting = true));
app.on("will-quit", (e) => {
  globalShortcut.unregisterAll();
  if (!stopped) {
    e.preventDefault();
    void core.stop().finally(() => ((stopped = true), app.quit()));
  }
});
let stopped = false;

void app.whenReady().then(() => {
  serve();
  const allowed = (permission: string, url: string) => permission === "media" && (url.startsWith("app://vira") || (!!DEV && url.startsWith(DEV)));
  session.defaultSession.setPermissionRequestHandler((wc, permission, done, details) => {
    const types = (details as { mediaTypes?: string[] }).mediaTypes ?? [];
    done(allowed(permission, wc.getURL()) && !types.includes("video"));
  });
  session.defaultSession.setPermissionCheckHandler((_wc, permission, origin) => allowed(permission, origin));
  registerIpc();
  core.start();
  createCompanion();
  buildTray();
  screen.on("display-removed", () => put(placement()));
  screen.on("display-metrics-changed", () => put(placement()));
});
