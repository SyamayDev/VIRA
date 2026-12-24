import { useEffect, useMemo, useRef, useState } from "react";
import { type Device, isVirtual, isWireless, microphones, order, pretty } from "../audio/devices";
import { Meter } from "../audio/Meter";
import { Mic, micError } from "../audio/mic";
import { Icon } from "../icons";

const HEARD = 0.012; // setara bicara pelan di depan laptop

/** Pilihan mikrofon dengan uji langsung. Suaranya hanya diukur di jendela ini, tidak direkam dan tidak dikirim ke mana pun. */
export function MicPicker({ value, save, onHeard }: { value: string; save: (label: string) => void; onHeard?: () => void }) {
  const [list, setList] = useState<Device[]>([]);
  const [auto, setAuto] = useState("");
  const [on, setOn] = useState(false);
  const [using, setUsing] = useState("");
  const [text, setText] = useState("");
  const [heard, setHeard] = useState(false);
  const [bad, setBad] = useState(false);
  const chosen = useRef(value);
  chosen.current = value;

  const mic = useMemo(() => new Mic({
    audio: () => {
      if (mic.level > HEARD) setHeard(true);
    },
    live: (d, moved) => {
      setUsing(pretty(d.label));
      if (moved) setText(`${moved} hening, jadi VIRA memakai mikrofon berikutnya.`);
    },
    silent: (d) => {
      setBad(true);
      setText(chosen.current ? `${pretty(d.label)} hening. Pilih mikrofon lain atau kembali ke Otomatis.` : "Semua mikrofon hening. Cek tombol bisu mikrofon di keyboard atau di headset, lalu coba lagi.");
      mic.stop();
      setOn(false);
    },
    lost: () => {
      setText("Mikrofon terputus.");
      setBad(true);
      setOn(false);
    },
  }), []); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const look = () => void navigator.mediaDevices.enumerateDevices().then((all) => {
      setList(microphones(all).sort((a, b) => Number(isVirtual(a.label)) - Number(isVirtual(b.label))));
      setAuto(order(all)[0]?.label ?? "");
    });
    look();
    navigator.mediaDevices.addEventListener("devicechange", look);
    return () => {
      navigator.mediaDevices.removeEventListener("devicechange", look);
      mic.stop();
    };
  }, [mic]);

  useEffect(() => {
    if (heard) onHeard?.();
  }, [heard]); // eslint-disable-line react-hooks/exhaustive-deps

  const test = async (label: string) => {
    setHeard(false);
    setText("");
    setBad(false);
    setUsing("");
    try {
      setOn(true);
      await mic.start(label);
      setUsing(pretty(mic.device?.label ?? ""));
    } catch (e) {
      setOn(false);
      setBad(true);
      setText(micError(e));
    }
  };
  const stop = () => {
    mic.stop();
    setOn(false);
  };
  const choose = (label: string) => {
    save(label);
    if (on) void test(label);
  };
  const missing = value && list.length > 0 && !list.some((d) => d.label === value);
  const note = (d: Device) => (isVirtual(d.label) ? "virtual" : isWireless(d.label) ? "Bluetooth" : "");

  return (
    <div className="mics">
      <label className="select">
        <select value={missing ? "" : value} aria-label="Mikrofon" onChange={(e) => choose(e.target.value)}>
          <option value="">Otomatis{auto && ` (${pretty(auto)})`}</option>
          {list.map((d) => <option key={d.id} value={d.label}>{pretty(d.label)}{note(d) && `, ${note(d)}`}</option>)}
        </select>
      </label>
      <div className="row">
        <button className={on ? "btn" : "btn ghost"} onClick={() => (on ? stop() : void test(value))}><Icon name="mic" size={16} />{on ? "Selesai" : "Coba mikrofon"}</button>
        {on && <Meter mic={mic} bars={9} />}
        {on && <span className={heard ? "good" : "muted"} role="status">{heard ? <><Icon name="check" size={16} />Suaramu terdengar{using && ` lewat ${using}`}</> : "Coba bilang: halo VIRA"}</span>}
      </div>
      {text && <p className={bad ? "note" : "muted"} role="status">{text}</p>}
      {missing && <p className="muted">{pretty(value)} sedang tidak tersambung, jadi VIRA memilih otomatis.</p>}
      {isWireless(value) && <p className="muted">Selama mikrofon Bluetooth dipakai, suara di headset itu turun ke mutu telepon.</p>}
    </div>
  );
}
