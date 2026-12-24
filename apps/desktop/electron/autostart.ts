/**
 * Membuka VIRA saat laptop menyala. Program keamanan boleh menolak perubahan ini, dan penolakan itu tidak diakali:
 * VIRA hanya memeriksa hasilnya dan memberi tahu pengguna, yang bisa memasangnya sendiri lewat folder Startup.
 */
export type Startup = "on" | "off" | "blocked" | "manual";
export interface Host {
  /** Terdaftar di daftar startup Windows oleh VIRA sendiri. */
  listed: () => boolean;
  list: (on: boolean) => void;
  /** Ada pintasan VIRA yang ditaruh pengguna di folder Startup. */
  shortcut: () => boolean;
}

export class Autostart {
  private tried: boolean | null = null;

  constructor(private host: Host) {}

  /** Mencoba sekali untuk setiap perubahan pilihan, supaya program keamanan tidak ditanya berulang-ulang. */
  apply(want: boolean): Startup {
    if (want !== this.tried && want !== this.host.listed() && !(want && this.host.shortcut())) this.host.list(want);
    this.tried = want;
    return this.state(want);
  }

  state(want: boolean): Startup {
    if (this.host.shortcut()) return want ? "on" : "manual";
    if (this.host.listed()) return "on";
    return want ? "blocked" : "off";
  }
}
