import { type ReactNode, useEffect, useId, useRef, useState } from "react";

export function Section({ title, intro, children }: { title: string; intro?: string; children: ReactNode }) {
  return <section className="section"><h2>{title}</h2>{intro && <p className="intro">{intro}</p>}{children}</section>;
}

export function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return <div className="field" role="group" aria-label={label}><div className="label"><span>{label}</span>{hint && <small>{hint}</small>}</div>{children}</div>;
}

export const Note = ({ children }: { children: ReactNode }) => <p className="note">{children}</p>;

export function Toggle({ label, hint, value, change }: { label: string; hint?: string; value: boolean; change: (v: boolean) => void }) {
  const id = useId();
  return (
    <div className="field line">
      <label className="label" htmlFor={id}><span>{label}</span>{hint && <small>{hint}</small>}</label>
      <button id={id} role="switch" aria-checked={value} className="switch" onClick={() => change(!value)}><i /></button>
    </div>
  );
}

export function Range({ label, hint, value, min, max, step, text, save }: { label: string; hint?: string; value: number; min: number; max: number; step: number; text: (v: number) => string; save: (v: number) => void }) {
  const id = useId();
  const [v, setV] = useState(value);
  useEffect(() => setV(value), [value]);
  const commit = () => v !== value && save(v);
  return (
    <div className="field line">
      <label className="label" htmlFor={id}><span>{label}</span>{hint && <small>{hint}</small>}</label>
      <div className="range"><input id={id} type="range" min={min} max={max} step={step} value={v} onChange={(e) => setV(Number(e.target.value))} onPointerUp={commit} onKeyUp={commit} onBlur={commit} /><output>{text(v)}</output></div>
    </div>
  );
}

export function Segments<T extends string>({ value, options, change }: { value: T; options: [T, string][]; change: (v: T) => void }) {
  return <div className="segments">{options.map(([id, label]) => <button key={id} aria-pressed={id === value} className={id === value ? "on" : ""} onClick={() => id !== value && change(id)}>{label}</button>)}</div>;
}

export function TextInput({ value, max, placeholder, save }: { value: string; max: number; placeholder?: string; save: (v: string) => void }) {
  const [v, setV] = useState(value);
  useEffect(() => setV(value), [value]);
  const commit = () => v.trim() !== value && save(v.trim());
  return <input className="text" value={v} maxLength={max} placeholder={placeholder} onChange={(e) => setV(e.target.value)} onBlur={commit} onKeyDown={(e) => e.key === "Enter" && commit()} />;
}

/** Kotak di tengah layar. Memakai <dialog> bawaan supaya tombol Esc dan urutan Tab bekerja sendiri. */
export function Box({ label, close, wide, children }: { label: string; close: () => void; wide?: boolean; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current!;
    d.showModal();
    return () => d.close();
  }, []);
  return <dialog ref={ref} className={`box ${wide ? "wide" : ""}`} aria-label={label} onCancel={(e) => { e.preventDefault(); close(); }}>{children}</dialog>;
}
