export interface Device { id: string; label: string }
type Raw = Pick<MediaDeviceInfo, "deviceId" | "kind" | "label">;

/** Mikrofon buatan program lain. Biasanya hening kalau programnya tidak sedang dipakai. */
const VIRTUAL = /\bndi\b|virtual|cable|voicemeeter|vb-audio|hitpaw|voicemod|droidcam|iriun|epoccam|ivcam|stereo mix|what u hear|loopback|\bobs\b|vtube/i;
const WIRELESS = /bluetooth|hands-?free|airpods|\bbuds\b/i;

export const isVirtual = (label: string) => VIRTUAL.test(label);
export const isWireless = (label: string) => WIRELESS.test(label);

/** Mikrofon yang ada, tanpa entri "Default - ..." yang hanya menunjuk ke salah satunya. */
export const microphones = (all: Raw[]): Device[] =>
  all.filter((d) => d.kind === "audioinput" && d.label && d.deviceId !== "default" && d.deviceId !== "communications").map((d) => ({ id: d.deviceId, label: d.label }));

export function systemDefault(all: Raw[]): Device | undefined {
  const mark = all.find((d) => d.kind === "audioinput" && d.deviceId === "default");
  return mark && microphones(all).find((d) => mark.label.endsWith(d.label));
}

/**
 * Urutan mikrofon yang dicoba. Pilihan pengguna dipakai apa adanya. Tanpa pilihan: bawaan Windows kalau itu mikrofon sungguhan,
 * lalu yang terakhir terbukti bersuara, bawaan laptop, Bluetooth, dan terakhir mikrofon virtual.
 * Bluetooth belakangan karena memakai mikrofonnya membuat suara di headset itu turun ke mutu telepon.
 */
export function order(all: Raw[], chosen = "", proven = ""): Device[] {
  const mics = microphones(all);
  const pick = mics.find((d) => d.label === chosen);
  if (pick) return [pick];
  const std = systemDefault(all);
  const score = (d: Device) => {
    if (isVirtual(d.label)) return d.id === std?.id ? 5 : 6;
    if (d.id === std?.id) return 0;
    if (d.label === proven) return 1;
    return isWireless(d.label) ? 4 : 2;
  };
  return mics.map((d) => [score(d), d] as const).sort((a, b) => a[0] - b[0]).map(([, d]) => d);
}

/** Nama yang enak dibaca: "Microphone Array (Realtek(R) Audio)" menjadi "Microphone Array, Realtek". */
export function pretty(label: string): string {
  const m = /^(.*?) \((.*)\)$/.exec(label.replace(/ \((Bluetooth|[0-9a-f]{4}:[0-9a-f]{4})\)$/i, "").replace(/\((R|TM)\)/gi, ""));
  return m ? `${m[1]}, ${m[2]!.replace(/\s*Audio$/i, "").trim()}` : label;
}
