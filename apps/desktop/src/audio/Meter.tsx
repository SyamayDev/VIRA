import { useEffect, useRef } from "react";
import type { Mic } from "./mic";

/** Batang yang bergerak mengikuti suara, supaya terlihat apakah mikrofonnya benar-benar mendengar. */
export function Meter({ mic, bars = 5 }: { mic: Mic; bars?: number }) {
  const ref = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    let v = 0;
    const t = window.setInterval(() => {
      const target = Math.min(1, Math.max(0, (20 * Math.log10(mic.level + 1e-7) + 58) / 40)); // -58 dB kosong, -18 dB penuh
      v = target > v ? target : v * 0.8;
      ref.current?.childNodes.forEach((b, i) => {
        const shape = 1 - Math.abs(i - (bars - 1) / 2) / bars;
        (b as HTMLElement).style.transform = `scaleY(${Math.max(0.14, v * shape)})`;
      });
    }, 50);
    return () => clearInterval(t);
  }, [mic, bars]);
  return <span ref={ref} className="meter" aria-hidden="true">{Array.from({ length: bars }, (_, i) => <b key={i} />)}</span>;
}
