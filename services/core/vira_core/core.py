"""Pusat VIRA: menghubungkan antarmuka, percakapan, suara, dan perilaku."""

from __future__ import annotations

import asyncio
import base64
import difflib
import logging
import random
import re
import subprocess
import time
import uuid
from collections.abc import Callable
from pathlib import Path

import numpy as np
from pydantic import ValidationError

from . import companion, diagnostics, models, tools, vram
from .activity import last_absence, power_events, words
from .brain import FALLBACK_LINES, Brain, Callbacks, get_api_key, greeting_prompt, set_api_key
from .companion import ProactivePolicy, State, StateMachine
from .connectivity import Connectivity
from .llm import LLMError, Ollama
from .memory import Memory, SecretRefused
from .mimic.studio import Studio
from .settings import SettingsStore
from .stt import RATE, Segmenter, Vad, Whisper, rms
from .textnorm import SentenceSplitter, guess_emotion
from .tts import Speaker, TTSError

log = logging.getLogger("vira.core")
Lines = asyncio.Queue[tuple[str, str] | None]  # kalimat dan perasaannya, lalu None sebagai penutup
PTT_PAUSE = 1.5  # detik hening setelah bicara, lalu tombol bicara selesai sendiri
PTT_PATIENCE = 10.0  # detik menunggu ucapan pertama
CHAT_OVER = 5 * 60  # detik tanpa obrolan, lalu obrolannya dianggap selesai dan boleh diringkas
LONG_AWAY = 20 * 3600  # lebih lama dari semalam, jadi pantas ditanyakan
DEAF = "Aku belum dengar suaramu. Coba lebih dekat ke mikrofon, atau cek mikrofonnya di Pengaturan, bagian Suara."
_STOP = re.compile(r"^\W*((oke|ok|eh|udah|sudah|iya)\W+)*(stop|setop|berhenti|diam|cukup|udah|sudah|udahan)(\W+(dulu|ya|deh|aja|bicara|ngomong))*\W*$", re.IGNORECASE)


class Core:
    def __init__(self) -> None:
        self.store = SettingsStore()
        self.memory = Memory()
        self.net = Connectivity(lambda: self.store.value.control.network_mode)
        self.net.listeners.append(lambda online: self.emit("online", online=online))
        self.whisper = Whisper(self.store.value.speech.stt_device)
        vram.booking = self.whisper.booking
        self.speaker = Speaker()
        self.sm = StateMachine(lambda s: self.emit("state", state=s.value))
        self.policy = ProactivePolicy(lambda: self.store.value.companion)
        self.ctx = tools.Ctx(self.store, self.memory, self.net, self.ask_confirm, self.emit, self.look, self.release_gpu, ask=lambda p, n=300: self.brain.ask_text(p, n))
        self.brain = Brain(self.store, self.ctx)
        self.send: Callable[[dict], None] | None = None
        self.timings: dict[str, float] = {}
        self._task: asyncio.Task | None = None
        self._confirms: dict[str, asyncio.Future] = {}
        self.puller = models.Puller(self.emit)
        mimic = self.speaker.engines["tiru"]
        self.studio = Studio(self.emit, mimic.changer, mimic.shelf, mimic.libra, self.whisper)
        self._previewing: asyncio.Task | None = None
        self._bg: set[asyncio.Task] = set()
        self._playing = False
        self._saying = ""
        self._mic = ""  # "", "ptt", atau "hands_free"
        self._ptt: list[np.ndarray] = []
        self._spoke = False  # sudah ada ucapan sejak tombol bicara ditekan
        self._seg: Segmenter | None = None
        self._screen_ready: asyncio.Event = asyncio.Event()
        self._summing: asyncio.Task | None = None
        self._talked = 0.0  # terakhir kali pengguna mengajak bicara
        self._dancing = False

    # komunikasi
    def emit(self, type_: str, **data) -> None:
        if self.send:
            self.send({"type": type_, **data})

    def attach(self, send: Callable[[dict], None]) -> None:
        """Jendela karakter baru tersambung. Musik dilaporkan ulang, karena jendela yang baru belum tahu."""
        self.send, self._dancing = send, False

    def spawn(self, coro) -> asyncio.Task:
        t = asyncio.create_task(coro)
        self._bg.add(t)
        t.add_done_callback(self._bg.discard)
        t.add_done_callback(lambda x: None if x.cancelled() or not x.exception() else log.error(
            "Tugas latar gagal: %s", type(x.exception()).__name__, exc_info=x.exception()))
        return t

    async def start(self) -> None:
        await self.net.check()
        self.spawn(self.net.run())
        self.spawn(self._life())
        self.spawn(self._warm())

    async def _warm(self) -> None:
        """Siapkan model di latar belakang supaya jawaban pertama tidak lama."""
        p = await self.brain.local()
        if (await p.status())["status"] == "offline" and p.base.startswith(("http://127.0.0.1:11434", "http://localhost:11434")):
            await asyncio.to_thread(_start_ollama)
            for _ in range(20):
                await asyncio.sleep(0.5)
                if (await p.status())["status"] != "offline":
                    break
            p = await self.brain.local()
        self.emit("llm", **await p.status())
        # Pendengaran dimuat sebelum otak supaya kebagian tempat di GPU. Di CPU, mengenali satu kalimat butuh beberapa detik.
        if self.whisper.installed():
            await asyncio.to_thread(self.whisper.load)
        s = self.store.value.speech
        jobs = []
        if self.speaker.pick(s.engine, False):
            jobs.append(self.speaker.warm(s.engine, s.voice))
        if (await p.status())["status"] == "ready":
            jobs.append(self.brain.rehearse())
        for r in await asyncio.gather(*jobs, return_exceptions=True):
            if isinstance(r, Exception):
                log.warning("Pemanasan gagal: %s", type(r).__name__)
        self.emit("llm", **await p.status())
        self.emit("ready")

    async def shutdown(self) -> None:
        await self.stop()
        await self.studio.cancel()  # kalau tidak, program pengunduhnya tertinggal setelah VIRA ditutup
        await self._summarize()
        await self._release()
        for t in list(self._bg):
            t.cancel()
        self.memory.close()

    async def _release(self) -> None:
        """Kartu grafis langsung lega begitu VIRA ditutup. Tanpa ini, Ollama menahan modelnya sampai setengah jam kemudian."""
        async def go() -> None:
            await (await self.brain.local()).unload(wait=False)

        try:
            await asyncio.wait_for(go(), 5)
        except Exception as e:
            log.info("Model tidak sempat dilepas: %s", type(e).__name__)

    async def _summarize(self) -> None:
        """Hanya kalau pengguna mengizinkan. Dipanggil setelah obrolan sepi dan saat VIRA ditutup, karena laptop sering langsung dimatikan."""
        p = self.store.value.privacy
        if not (p.summaries_enabled and p.memory_enabled):
            return
        try:
            if text := await asyncio.wait_for(self.brain.summarize(), 15):
                self.memory.add_summary(text)
                self.emit("memory_changed")
        except Exception as e:
            log.warning("Ringkasan dilewati: %s", type(e).__name__)

    # percakapan
    async def stop(self) -> None:
        for f in self._confirms.values():
            if not f.done():
                f.set_result(False)
        if self._previewing:
            self._previewing.cancel()
        t, self._task = self._task, None
        if t and not t.done():
            t.cancel()
            await asyncio.gather(t, return_exceptions=True)
        self._playing = False
        self._saying = ""
        self.emit("speech_stop")
        if self.sm.state in (State.THINKING, State.SPEAKING):
            self.sm.to(State.IDLE)

    async def say_to(self, text: str, *, source: str = "text") -> None:
        text = text.strip()[:6000]
        if not text:
            return
        busy = self._playing or bool(self._task and not self._task.done())
        await self.stop()
        self.policy.user_activity()
        if source == "voice" and busy and wants_silence(text, self.store.value.companion.name):  # "udah, cukup" saat VIRA bicara berarti minta diam
            return
        if self._summing:
            self._summing.cancel()  # jawaban untuk pengguna didahulukan, ringkasannya dicoba lagi nanti
        self._talked = time.monotonic()
        self.emit("user_message", text=text, source=source)
        self._task = self.spawn(self._turn(text, hidden=False))

    async def _turn(self, text: str, *, hidden: bool, speak: bool = True) -> str:
        turn_id = uuid.uuid4().hex[:8]
        self.sm.to(State.THINKING)
        t0 = time.perf_counter()
        first: dict[str, float] = {}
        s = self.store.value.speech
        voice_on = speak and not s.muted and self.store.value.companion.mode != "quiet"
        lines: Lines = asyncio.Queue()
        split = SentenceSplitter()

        felt: list[str] = []

        def on_emotion(name: str) -> None:
            felt.append(name)
            self.emit("emotion", name=name)

        def on_text(delta: str) -> None:
            first.setdefault("teks_pertama", time.perf_counter() - t0)
            self.emit("delta", id=turn_id, text=delta)
            for sentence in split.feed(delta):
                if not felt:
                    on_emotion(guess_emotion(sentence))
                lines.put_nowait((sentence, felt[-1]))

        def boundary() -> None:
            if rest := split.flush():
                if not felt:
                    on_emotion(guess_emotion(rest))
                lines.put_nowait((rest, felt[-1]))

        speech = asyncio.create_task(self._speak(lines, turn_id, voice_on, t0, first))
        answer = ""
        try:
            answer = await self.brain.reply(
                text, Callbacks(on_text, on_emotion, boundary), hidden=hidden)
            boundary()
            lines.put_nowait(None)
            self.emit("message_done", id=turn_id, text=answer)
            await speech
            if not hidden and self.store.value.privacy.save_history:
                self.memory.add_history("user", text)
                self.memory.add_history("assistant", answer)
        finally:
            speech.cancel()
            self.timings.update({k: round(v, 2) for k, v in first.items()})
            if not self._playing and self.sm.state in (State.THINKING, State.SPEAKING):
                self.sm.to(State.IDLE)
        return answer

    async def _speak(self, lines: Lines, turn_id: str, enabled: bool, t0: float, first: dict[str, float]) -> None:
        """Membacakan kalimat satu per satu. Satu kalimat bisa datang dalam beberapa potongan suara yang disambung pemutarnya.

        Kalimat berikutnya sudah mulai dibuat selagi kalimat ini diselesaikan. Tanpa itu, suara dari rekaman punya jeda panjang antar kalimat."""
        ready, room, jobs, seq, end = asyncio.Queue(), asyncio.Semaphore(2), [], 0, 0.0

        def quiet() -> bool:  # bisa saja baru dibisukan di tengah jawaban
            return not enabled or self.store.value.speech.muted

        async def make(line: str, mood: str, quick: bool, out: asyncio.Queue) -> None:
            s = self.store.value.speech
            try:
                async for piece in self.speaker.stream(line, s.engine, s.voice, s.speed, self.net.online, mood, quick=quick, sweet=s.sweetness):
                    out.put_nowait(piece)
                out.put_nowait(None)
            except Exception as e:
                out.put_nowait(e)

        async def prepare() -> None:
            while (item := await lines.get()) is not None:
                await room.acquire()
                if quiet():
                    room.release()
                    continue
                out: asyncio.Queue = asyncio.Queue()
                jobs.append(asyncio.create_task(make(*item, not jobs, out)))
                ready.put_nowait((item[0], out, jobs[-1]))
            ready.put_nowait(None)

        feeder = asyncio.create_task(prepare())
        try:
            while (item := await ready.get()) is not None:
                line, out, job = item
                text = line
                while not quiet() and (piece := await out.get()) is not None:
                    if isinstance(piece, TTSError):
                        self.emit("notice", level="warn", text=f"{piece}. Jawabannya aku tulis saja ya.")
                        enabled = False
                        break
                    if isinstance(piece, Exception):
                        log.error("Suara gagal: %s", type(piece).__name__)
                        break
                    now = time.perf_counter()
                    first.setdefault("suara_pertama", now - t0)
                    self._playing = True
                    self.sm.to(State.SPEAKING)
                    parts = [(text, *piece)]
                    if text:
                        self._saying = (self._saying + " " + line)[-600:]
                        if seq and not job.done() and (hush := self.speaker.pause(self.store.value.speech.engine, line, max(0.0, end - now))):
                            parts.insert(0, ("", *hush))
                    for said, wav, seconds in parts:
                        self.emit("speech", id=turn_id, seq=seq, text=said, seconds=round(seconds, 2), wav=base64.b64encode(wav).decode())
                        seq, end = seq + 1, max(end, now) + seconds
                    text = ""
                job.cancel()
                room.release()
        finally:
            for j in (feeder, *jobs):
                j.cancel()

    def playback_finished(self) -> None:
        self._playing = False
        self._saying = ""
        if self.sm.state == State.SPEAKING and (self._task is None or self._task.done()):
            self.sm.to(State.IDLE)

    # mikrofon
    async def mic_start(self, mode: str) -> None:
        if not self.whisper.installed():
            self.emit("notice", level="warn", text="Model pendengaran belum diunduh. Lihat Pengaturan, bagian Kesehatan.")
            self.emit("mic", mode="")
            return
        self._mic = mode if mode in ("ptt", "hands_free") else ""
        self._ptt, self._spoke = [], False
        if self._mic:
            self._seg = self._seg or Segmenter(await asyncio.to_thread(Vad))
            self._seg.reset(PTT_PAUSE if self._mic == "ptt" else None)
            log.info("Mikrofon dinyalakan: %s", self._mic)
            self.spawn(asyncio.to_thread(self.whisper.promote))
        if self._mic == "ptt":
            await self.stop()
            self.policy.user_activity()
            self.sm.to(State.LISTENING)
        self.emit("mic", mode=self._mic)

    async def mic_stop(self, cancel: bool = False) -> None:
        mode, self._mic = self._mic, ""
        audio, self._ptt = self._ptt, []
        self.emit("mic", mode="")
        if self.sm.state == State.LISTENING:
            self.sm.to(State.IDLE)
        if mode:
            log.info("Mikrofon dimatikan: %s%s", mode, ", dibatalkan" if cancel else "")
        if mode == "ptt" and not cancel and audio:
            # Dikerjakan di luar aliran pesan supaya tombol lain, misalnya berhenti, tetap dilayani.
            self.spawn(self._heard(np.concatenate(audio), spoke=self._spoke))

    async def mic_audio(self, data: bytes) -> None:
        if not self._mic or len(data) % 2:
            return
        x = np.frombuffer(data, "<i2").astype(np.float32) / 32768
        if self._mic == "ptt":
            await self._listen(x)
            return
        speech = self.store.value.speech
        if self._playing and not speech.barge_in:
            return
        for kind, audio in self._seg.feed(x, strict=self._playing):
            if kind == "start":
                self.emit("hearing", active=True)
                if self.sm.state == State.IDLE:
                    self.sm.to(State.LISTENING)
            elif audio is not None:
                self.emit("hearing", active=False)
                if self.sm.state == State.LISTENING:
                    self.sm.to(State.IDLE)
                self.spawn(self._heard(audio, hands_free=True))

    async def _listen(self, x: np.ndarray) -> None:
        """Tombol bicara cukup ditekan sekali. VIRA menjawab sendiri setelah ucapannya selesai."""
        self._ptt.append(x)
        total = sum(map(len, self._ptt)) / RATE
        for kind, _ in self._seg.feed(x):
            self.emit("hearing", active=kind == "start")
            if kind == "start":
                self._spoke = True
            else:
                await self.mic_stop()
                return
        if total > 60:
            await self.mic_stop()
        elif total > PTT_PATIENCE and not self._spoke:
            await self.mic_stop(cancel=True)
            self.emit("notice", level="info", text=DEAF)

    async def _heard(self, audio: np.ndarray, hands_free: bool = False, spoke: bool = False) -> None:
        level = rms(audio)
        if len(audio) < RATE * 0.3 or (level < 0.0015 and not spoke):
            log.info("Tidak ada ucapan: %.1f detik, tingkat suara %.4f", len(audio) / RATE, level)
            if not hands_free:
                self.emit("notice", level="info", text=DEAF)
            return
        s = self.store.value
        spoken = self._saying
        self.emit("transcribing", active=True)
        try:
            tr = await asyncio.to_thread(self.whisper.transcribe, audio, s.speech.language, f"Percakapan santai dengan {s.companion.name}. {s.user.nickname}".strip())
        except Exception as e:
            log.error("Pengenalan suara gagal: %s", type(e).__name__)
            self.emit("notice", level="error", text="Pendengaranku lagi bermasalah. Coba ketik dulu ya.")
            return
        finally:
            self.emit("transcribing", active=False)
        self.timings["kenali_suara"] = round(tr.took, 2)
        # Isi ucapannya sengaja tidak dicatat.
        log.info("Ucapan %.1f detik, tingkat suara %.4f, dikenali dalam %.2f detik di %s: %s", tr.seconds, level, tr.took, self.whisper.device,
                 f"{len(tr.text.split())} kata" if tr.text else "tidak ada kata")
        if not tr.text or (hands_free and not tr.confident):
            if not hands_free:
                self.emit("notice", level="info", text="Aku belum nangkep. Coba ulangi ya.")
            return
        if hands_free and spoken and is_echo(tr.text, spoken):
            return
        await self.say_to(tr.text, source="voice")

    # konfirmasi: hanya tombol di layar yang bisa menyetujui
    async def ask_confirm(self, c: tools.Confirm) -> bool | None:
        cid = uuid.uuid4().hex
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        self._confirms[cid] = fut
        self.emit("confirm", id=cid, title=c.title, detail=c.detail)
        try:
            return bool(await asyncio.wait_for(fut, 120))
        except TimeoutError:
            return None
        finally:
            self._confirms.pop(cid, None)
            self.emit("confirm_closed", id=cid)

    def confirm_reply(self, cid: str, approved: bool) -> None:
        fut = self._confirms.get(cid)
        if fut and not fut.done():
            fut.set_result(approved)

    # penglihatan dan GPU
    async def look(self, question: str, area: str) -> str:
        if not self.store.value.privacy.screen_allowed:
            raise tools.base.ToolError("Izin melihat layar sedang dimatikan di pengaturan")
        self._screen_ready.clear()
        self.emit("screen_capture", active=True)
        try:
            await asyncio.wait_for(self._screen_ready.wait(), 0.6)
        except TimeoutError:
            pass
        try:
            img = await asyncio.to_thread(tools.screen.grab, area, self.ctx.last_window)
        finally:
            self.emit("screen_capture", active=False)
        return await self.brain.ask_image(question, await asyncio.to_thread(tools.screen.to_jpeg, img))

    async def release_gpu(self) -> None:
        await (await self.brain.local()).unload()
        await asyncio.to_thread(self.whisper.unload)
        await asyncio.sleep(1.0)

    # perilaku proaktif
    async def _life(self) -> None:
        while True:
            await asyncio.sleep(5)
            try:
                await self._beat()
            except Exception as e:  # satu kegagalan tidak boleh mematikan pengingat dan sapaan sampai VIRA dibuka ulang
                log.error("Denyut VIRA gagal: %s", type(e).__name__, exc_info=e)

    async def _beat(self) -> None:
        aware = self.store.value.privacy.activity_allowed
        p = await asyncio.to_thread(companion.read_presence, aware)
        if aware:
            self.ctx.activity.update(p.idle_seconds, p.app, p.name, p.title)
        elif self.ctx.activity.app:
            self.ctx.activity.clear()
        self._track_window()
        if self.send is None:  # belum ada yang bisa menampilkan, jadi pengingatnya ditunda dan tidak hilang
            return
        await self._feel_music(p.fullscreen)
        for r in self.memory.due_reminders(time.time()):
            self.emit("reminder", text=r["text"])
            self._announce(f"Eh, pengingat nih: {r['text']}.", "semangat")
        if self._busy():
            return
        if len(self.brain.fresh) >= 4 and time.monotonic() - self._talked > CHAT_OVER and (self._summing is None or self._summing.done()):
            self._talked = time.monotonic()  # kalau gagal, dicoba lagi setelah jeda yang sama
            self._summing = self.spawn(self._summarize())
        kind = self.policy.next_event(self.sm.state, p, self.ctx.activity if aware else None)
        if kind and self.store.value.user.onboarded:
            self.policy.spoken(kind)
            await self._proactive(kind)

    def _busy(self) -> bool:
        return self._mic == "ptt" or self.sm.state != State.IDLE or bool(self._task and not self._task.done())

    async def _feel_music(self, fullscreen: bool) -> None:
        """VIRA bergoyang pelan saat ada musik, kecuali sedang diminta tenang atau ada aplikasi layar penuh."""
        c, was = self.store.value.companion, self._dancing
        self._dancing = c.dance and c.mode == "normal" and not fullscreen and await self.ctx.music.check()
        if self._dancing != was:
            self.emit("music", on=self._dancing)

    def _track_window(self) -> None:
        ws = {w["hwnd"] for w in tools.apps.windows()}
        import win32gui

        h = win32gui.GetForegroundWindow()
        if h in ws:
            self.ctx.last_window = h

    async def _proactive(self, kind: str) -> None:
        ready = (await (await self.brain.local()).status())["status"] == "ready"
        fact = await self._fact(kind) if ready else ""
        if self._busy():  # selama data tadi dibaca, pengguna sudah mengajak bicara lebih dulu
            return
        if not ready:
            self._announce(random.choice(FALLBACK_LINES[kind]), "senang")
            return
        self._task = self.spawn(self._turn(greeting_prompt(kind, remembers=self.store.value.privacy.memory_enabled and bool(self.memory.facts()), fact=fact), hidden=True))

    async def _fact(self, kind: str) -> str:
        """Data nyata untuk kalimat proaktif. Kosong kalau tidak ada catatannya, dan VIRA tidak menyinggungnya."""
        a = self.ctx.activity
        if kind == "greeting" and self.store.value.privacy.activity_allowed:
            try:
                gone = last_absence(await asyncio.to_thread(power_events), time.time())
            except Exception as e:
                log.warning("Catatan daya Windows tidak terbaca: %s", type(e).__name__)
                return ""
            return words(gone[1] - gone[0]) if gone and gone[1] - gone[0] >= LONG_AWAY else ""
        if kind == "back":
            away, a.away = a.away, 0.0
            return words(away)
        if kind in ("app", "long"):
            now = a.doing()
            a.mentioned.add(now.app if kind == "app" else f"lama:{now.app}")
            if kind == "long":
                return f"{now.app} selama {words(now.seconds)}"
            return now.app + (f', judul jendelanya "{now.title}"' if now.title and not self.store.value.llm.remote(self.net.online) else "")
        return ""

    def _announce(self, text: str, emotion: str) -> None:
        """Kalimat tetap tanpa model bahasa, misalnya pengingat."""
        self.emit("emotion", name=emotion)
        self.emit("message_done", id=uuid.uuid4().hex[:8], text=text)
        s = self.store.value
        if s.speech.muted or s.companion.mode == "quiet" or self._busy():
            return
        q: Lines = asyncio.Queue()
        q.put_nowait((text, emotion))
        q.put_nowait(None)

        async def speak() -> None:
            try:
                await self._speak(q, uuid.uuid4().hex[:8], True, time.perf_counter(), {})
            finally:
                if not self._playing and self.sm.state in (State.THINKING, State.SPEAKING):
                    self.sm.to(State.IDLE)

        self.sm.to(State.THINKING)
        self._task = self.spawn(speak())  # dicatat sebagai giliran, supaya bisa dihentikan dan tidak bertumpuk dengan jawaban

    async def poke(self, area: str) -> None:
        self.policy.user_activity()
        if self._busy():
            return
        lines = {
            "kepala": [("malu", "Eh, kok dielus sih."), ("senang", "Hehe, enak juga."), ("usil", "Rambutku jadi berantakan, tanggung jawab ya.")],
            "badan": [("kaget", "Eh! Kaget tau."), ("usil", "Apa colek-colek? Kangen ya?"), ("bingung", "Hm? Ada apa?")],
        }
        emotion, text = random.choice(lines.get(area, lines["badan"]))
        self._announce(text, emotion)

    # permintaan dari antarmuka
    def snapshot(self) -> dict:
        return {"settings": self.store.value.model_dump(), "online": self.net.online, "state": self.sm.state.value,
                "engines": self.speaker.describe(), "has_api_key": bool(get_api_key()),
                "recovered": self.store.recovered or self.memory.recovered}

    async def handle(self, m: dict) -> None:
        kind = m.get("type")
        if kind == "chat":
            await self.say_to(str(m.get("text", "")))
        elif kind == "stop":
            await self.stop()
        elif kind == "mic_start":
            await self.mic_start(str(m.get("mode", "")))
        elif kind == "mic_stop":
            await self.mic_stop(bool(m.get("cancel")))
        elif kind == "mic_live":
            log.info("Mikrofon yang bersuara: %s", str(m.get("device", ""))[:100])
        elif kind == "playback_finished":
            self.playback_finished()
        elif kind == "confirm_reply":
            self.confirm_reply(str(m.get("id")), m.get("approved") is True)
        elif kind == "poke":
            await self.poke(str(m.get("area", "")))
        elif kind == "screen_ready":
            self._screen_ready.set()
        elif kind == "settings_patch":
            await self._patch(m.get("patch"))
        elif kind == "api_key":
            await asyncio.to_thread(set_api_key, str(m.get("value", "")).strip())
            self.emit("snapshot", **self.snapshot())
        elif kind == "clear_conversation":
            await self.stop()
            self.brain.history.clear()
            self.brain.fresh.clear()
            self.memory.clear("history")
            self.emit("conversation_cleared")
        elif kind == "memory_list":
            self._send_memory()
        elif kind == "memory_add":
            self._memory_edit(lambda: self.memory.add_fact(str(m.get("text", "")), str(m.get("category", "lainnya"))))
        elif kind == "memory_update":
            self._memory_edit(lambda: self.memory.update_fact(int(m["id"]), str(m.get("text", ""))))
        elif kind == "memory_delete":
            target = {"fact": self.memory.delete_fact, "summary": self.memory.delete_summary, "reminder": self.memory.delete_reminder}
            self._memory_edit(lambda: target[m.get("kind", "fact")](int(m["id"])))
        elif kind == "memory_clear":
            self._memory_edit(lambda: self.memory.clear("all"))
        elif kind == "voice_preview":
            if self._previewing:
                self._previewing.cancel()  # contoh suara sebelumnya tidak boleh bercampur dengan yang baru
            self._previewing = self.spawn(self._preview(str(m.get("engine")), str(m.get("voice")), float(m.get("speed", 1.0))))
        elif kind == "models":
            await self._send_models()
        elif kind == "model_use":
            await self._use_model(str(m.get("name", "")).strip())
        elif kind == "model_cancel":
            if self.puller.busy:
                self.puller.task.cancel()
        elif kind == "model_try":
            self.spawn(self._try_model())
        elif kind == "my_voices":
            self._send_voices()
        elif kind == "voice_install":
            self.studio.start(self._then_voices(self.studio.install()))
        elif kind == "voice_sample":
            if not self.studio.busy and self.studio.receive(str(m.get("id"))[:40], int(m["i"]), int(m["n"]), str(m["data"])):
                self.studio.start(self.studio.check())
        elif kind == "voice_learn":
            # Tanpa centang izin, suaranya tidak dipelajari, dari mana pun permintaannya datang.
            if m.get("allowed") is True:
                self.studio.start(self._then_voices(self.studio.learn(str(m.get("name", "")))))
        elif kind == "voice_cancel":
            await self.studio.cancel()
        elif kind == "voice_rename":
            await asyncio.to_thread(self.studio.shelf.rename, str(m.get("id")), str(m.get("name", "")))
            self._send_voices()
        elif kind == "voice_remove":
            await self._remove_voice(str(m.get("id")))
        elif kind == "diagnostics":
            self.emit("diagnostics", **await diagnostics.collect(self))
        else:
            log.warning("Pesan tidak dikenal: %s", str(kind)[:40])

    # suara milik pengguna
    def _send_voices(self) -> None:
        self.emit("my_voices", **self.studio.state())
        self.emit("snapshot", **self.snapshot())

    async def _then_voices(self, work) -> None:
        await work
        self._send_voices()

    async def _remove_voice(self, id: str) -> None:
        s = self.store.value.speech
        if s.engine == "tiru" and s.voice == id:
            await self.stop()
            self.store.patch({"speech": {"engine": "libra", "voice": "mayla"}})
        try:
            await asyncio.to_thread(self.studio.shelf.remove, id)
        except OSError:
            self.emit("notice", level="warn", text="Suara itu belum bisa dihapus karena sedang dipakai. Coba lagi sebentar.")
        self._send_voices()

    # pilihan model AI
    async def _send_models(self) -> None:
        local = await self.brain.local()
        self.emit("models", **await models.describe(local), using=local.model, pull=self.puller.state if self.puller.busy else {})

    async def _use_model(self, name: str) -> None:
        """Memakai model pilihan pengguna. Yang belum ada diunduh dulu, dan model lama tetap dipakai sampai unduhannya selesai."""
        if not models.NAME.fullmatch(name) or len(name) > 120:
            self.emit("notice", level="warn", text="Nama modelnya belum benar. Contohnya: gemma4:12b")
            return
        if self.puller.busy:
            self.emit("notice", level="info", text="Masih ada model yang sedang diunduh. Tunggu sampai selesai, atau batalkan dulu.")
            return
        base = self.store.value.llm.base_url
        try:
            have = (await Ollama(base, name, 2048, 0).status())["status"]
        except LLMError:
            have = "offline"
        if have == "offline":
            await asyncio.to_thread(_start_ollama)
            for _ in range(20):
                await asyncio.sleep(0.5)
                if (have := (await Ollama(base, name, 2048, 0).status())["status"]) != "offline":
                    break
        if have == "ready":
            await self._switch_model(name)
            return
        self.puller.task = self.spawn(self._fetch_model(base, name))

    async def _fetch_model(self, base: str, name: str) -> None:
        if await self.puller.run(base, name):
            await self._switch_model(name)
        await self._send_models()

    async def _switch_model(self, name: str) -> None:
        old = await self.brain.local()
        self.store.patch({"llm": {"model": name, "provider": "ollama"}})
        if old.model != name:
            await old.unload()  # dua model sekaligus tidak muat di kebanyakan kartu grafis
        self.emit("snapshot", **self.snapshot())
        self.emit("llm", **await (await self.brain.local()).status())
        await self._send_models()
        self.spawn(self._try_model())

    async def _try_model(self) -> None:
        """Hasil uji sungguhan ditampilkan apa adanya, supaya pengguna tahu modelnya kuat atau tidak di laptop ini."""
        p = await self.brain.local()
        self.emit("model_trial", name=p.model, busy=True)
        try:
            self.emit("model_trial", name=p.model, **await models.trial(p))
            await self.brain.rehearse()
        except LLMError as e:
            if e.code in ("garbled", "error") and not self.puller.busy:
                await p.unload()  # berkas yang sedang dipakai tidak bisa dibuang
                try:
                    if await asyncio.to_thread(models.discard, p.model):
                        self.emit("model_trial", name=p.model, error="Berkas model ini ternyata rusak, biasanya karena laptop mati saat mengunduh. Bagian yang rusak sedang kuunduh ulang.")
                        self.puller.task = self.spawn(self._fetch_model(p.base, p.model))
                        return
                except OSError as err:
                    log.warning("Berkas model yang rusak tidak bisa dibuang: %s", type(err).__name__)
            self.emit("model_trial", name=p.model, error=e.message)

    def _send_memory(self) -> None:
        self.emit("memory", facts=self.memory.facts(), summaries=self.memory.summaries(20), reminders=self.memory.reminders())

    def _memory_edit(self, action: Callable) -> None:
        try:
            action()
        except (SecretRefused, ValueError) as e:
            self.emit("notice", level="warn", text=str(e))
        self._send_memory()

    async def _patch(self, patch) -> None:
        try:
            old = self.store.value
            new = self.store.patch(patch if isinstance(patch, dict) else {})
        except ValidationError as e:
            where = ".".join(str(x) for x in e.errors()[0]["loc"])
            self.emit("notice", level="warn", text=f"Nilai pengaturan tidak sah: {where}")
            self.emit("snapshot", **self.snapshot())
            return
        if new.speech.stt_device != old.speech.stt_device:
            await asyncio.to_thread(self.whisper.unload)
            self.whisper.want = new.speech.stt_device
        if old.speech.engine == "tiru" != new.speech.engine and not self.studio.busy:
            await asyncio.to_thread(self.studio.changer.unload)  # memorinya sekitar 1 GB
        if new.control.network_mode != old.control.network_mode:
            await self.net.check()
        if new.companion.mode != "normal" and new.companion.mode != old.companion.mode:
            await self.stop()
        self.emit("snapshot", **self.snapshot())

    async def _preview(self, engine: str, voice: str, speed: float) -> None:
        name = self.store.value.user.nickname
        text = f"Halo{' ' + name if name else ''}! Aku {self.store.value.companion.name}. Kalau pakai suara ini, gimana menurutmu? Cocok nggak?"
        try:
            first = True
            async for wav, _ in self.speaker.stream(text, engine, voice, max(0.6, min(1.6, speed)), self.net.online, "senang", sweet=self.store.value.speech.sweetness):
                self.emit("preview", first=first, wav=base64.b64encode(wav).decode())
                first = False
        except TTSError as e:
            self.emit("notice", level="warn", text=str(e))


def wants_silence(text: str, name: str) -> bool:
    """"Udah, cukup, Vira" berarti minta diam. Nama asistennya boleh disebut di depan atau di belakang."""
    return bool(_STOP.match(re.sub(rf"\b({re.escape(name)}|vira)\b", " ", text, flags=re.I)))


def is_echo(heard: str, spoken: str) -> bool:
    """Benar kalau yang terdengar sebenarnya suara VIRA sendiri dari speaker."""
    a = re.findall(r"\w+", heard.lower())
    b = re.findall(r"\w+", spoken.lower())
    if len(a) < 3:
        return False
    match = sum(m.size for m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks())
    return match / len(a) > 0.65


def _start_ollama() -> None:
    """Menyalakan Ollama. Saat pemasangnya sedang bekerja, VIRA menunggu: berkas yang sedang dipakai membuat pembaruan Ollama gagal."""
    import os
    import shutil

    import psutil

    if any((p.info["name"] or "").lower().startswith("ollamasetup") for p in psutil.process_iter(["name"])):
        log.info("Ollama sedang diperbarui, jadi tidak dinyalakan dulu")
        return
    exe = shutil.which("ollama") or str(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe")
    if Path(exe).exists():
        subprocess.Popen([exe, "serve"], creationflags=0x08000000 | 0x00000200, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
