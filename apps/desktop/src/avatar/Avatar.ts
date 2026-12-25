import { VRMLoaderPlugin, VRMUtils, type VRM, type VRMHumanBoneName } from "@pixiv/three-vrm";
import {
  AmbientLight, DirectionalLight, Euler as ThreeEuler, Group, MathUtils, Object3D, PerspectiveCamera, Quaternion, Scene, SRGBColorSpace, Vector3, WebGLRenderer,
} from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import {
  ACTIVITY, addPose, type Activity, type Arms2, BEATS, dancePose, EMOTIONS, type Emotion, type Euler, fingers, type Gesture, GESTURES, idlePose, type Pose, REST, SOFT_BEATS, spring, STANCES, talkPose, weightShift,
} from "./motion";
import { type Arms, curl, mirror, type Side, solveAll } from "./arms";
import { type Bounds, measure, slim } from "./fit";

export interface Mouth { aa: number; ih: number; ou: number; ee: number; oh: number; level: number }
export interface AvatarOptions { fps: number; framing: "half" | "full"; lookAtCursor: boolean; reduceMotion: boolean }

const SILENT: Mouth = { aa: 0, ih: 0, ou: 0, ee: 0, oh: 0, level: 0 };
const IDLE: Gesture[] = ["tilt", "look", "sway", "stretch", "lean", "nod", "look", "tilt", "giggle", "sway"];
const addTo = (m: Map<string, Euler>, p: Pose) => Object.entries(p).forEach(([b, e]) => m.set(b, e));
const FACE = ["happy", "angry", "sad", "relaxed", "surprised"] as const;

/** Karakter 3D VIRA. Bagian lain hanya memakai metode publik di sini, jadi model atau mesin render bisa diganti. */
export class Avatar {
  private renderer: WebGLRenderer;
  private scene = new Scene();
  private camera = new PerspectiveCamera(20, 1, 0.1, 20);
  private gaze = new Object3D();
  private vrm: VRM | null = null;
  /** Pembungkus karakter: menyamakan ukuran dan letak karakter yang dibuat dengan satuan atau titik tengah yang tidak biasa. */
  private holder = new Group();
  private jaw: Object3D | null = null;
  private lids: string[] = ["blink"];
  private pose = new Map<string, Euler>();
  private speed = new Map<string, Euler>();
  private arms: Arms | null = null;
  private stance = { index: 0, until: 9 };
  private beat = { index: -1, until: 0 };
  private quietSince = 0;
  private distance = 0;
  private middle = 0;
  private back = 1;
  private smile = { until: 0, next: 7 };
  private face = new Map<string, number>();
  private emotion: Emotion = "netral";
  private emotionUntil = 0;
  private activity: Activity = "idle";
  private music = false;
  private sway = 0;
  private gesture: { name: Gesture; start: number } | null = null;
  private mouth: Mouth = SILENT;
  private mouthNow: Mouth = { ...SILENT };
  private cursor = { x: 0.75, y: 0.3, at: -10 };
  private look = { x: 0, y: 0 };
  private saccade = { x: 0, y: 0, next: 0 };
  private blink = { next: 1.5, start: -1, double: false };
  private nextIdleGesture = 14;
  private time = 0;
  private last = 0;
  private raf = 0;
  private loading = 0;
  private e = new ThreeEuler();
  private q = new Quaternion();
  private v = new Vector3();
  private eye = 1.4;
  private pixel = new Uint8Array(4);
  private probe: { x: number; y: number } | null = null;
  private solid = false;
  mouthSource: (() => Mouth) | null = null;
  onSolid: ((solid: boolean) => void) | null = null;

  constructor(private canvas: HTMLCanvasElement, public options: AvatarOptions) {
    this.renderer = new WebGLRenderer({ canvas, alpha: true, antialias: true, powerPreference: "low-power", premultipliedAlpha: true });
    this.renderer.setClearColor(0, 0);
    this.renderer.outputColorSpace = SRGBColorSpace;
    const key = new DirectionalLight(0xfff4ee, 2.1);
    key.position.set(0.6, 1.6, 2.2);
    const rim = new DirectionalLight(0xc7a8ff, 0.7);
    rim.position.set(-1.4, 1.2, -1.2);
    this.scene.add(key, rim, new AmbientLight(0xffffff, 0.95), this.gaze, this.holder);
    this.resize();
    this.raf = requestAnimationFrame(this.tick);
  }

  async loadModel(url: string): Promise<void> {
    const ticket = ++this.loading;
    const loader = new GLTFLoader();
    loader.register((parser) => new VRMLoaderPlugin(parser));
    const gltf = await loader.loadAsync(url);
    const vrm = gltf.userData.vrm as VRM | undefined;
    if (!vrm) throw new Error("Berkas ini bukan model VRM");
    if (ticket !== this.loading) return VRMUtils.deepDispose(vrm.scene);
    VRMUtils.removeUnnecessaryVertices(gltf.scene);
    VRMUtils.combineSkeletons(gltf.scene);
    VRMUtils.rotateVRM0(vrm);
    vrm.scene.traverse((o) => (o.frustumCulled = false));
    await slim(vrm.scene);
    if (ticket !== this.loading) return VRMUtils.deepDispose(vrm.scene);
    this.removeModel();
    this.vrm = vrm;
    try {
      if (vrm.lookAt) vrm.lookAt.target = this.gaze;
      this.pose.clear();
      this.speed.clear();
      this.settle(vrm);
      // Dada mengikuti badan tanpa berayun sendiri, supaya VIRA pantas dipakai siapa saja. Rambut dan baju tetap bergerak.
      for (const j of [...(vrm.springBoneManager?.joints ?? [])]) if (/bust|breast/i.test(j.bone.name)) vrm.springBoneManager!.deleteJoint(j);
      this.arms = this.reach(vrm);
      const has = (n: string) => !!vrm.expressionManager?.getExpression(n);
      this.lids = has("blink") || !(has("blinkLeft") && has("blinkRight")) ? ["blink"] : ["blinkLeft", "blinkRight"];
      this.jaw = has("aa") ? null : vrm.humanoid.getNormalizedBoneNode("jaw");
      this.frame();
      this.update(1 / 60, true);
      vrm.springBoneManager?.reset();
    } catch (e) {
      this.removeModel(); // karakter yang setengah jadi akan gagal lagi di setiap gambar
      throw e;
    }
  }

  /** Ukuran yang wajar dibiarkan. Karakter raksasa atau sangat kecil disamakan, dan yang berdiri di pinggir digeser ke tengah. */
  private settle(vrm: VRM): void {
    this.holder.scale.setScalar(1);
    this.holder.position.set(0, 0, 0);
    this.holder.add(vrm.scene);
    this.holder.updateMatrixWorld(true);
    const tall = measure(vrm).tall;
    if (tall < 0.55 || tall > 2.6) this.holder.scale.setScalar(1.5 / tall);
    this.holder.updateMatrixWorld(true);
    const hips = vrm.humanoid.getNormalizedBoneNode("hips")!.getWorldPosition(new Vector3());
    if (Math.abs(hips.x) > 0.03) this.holder.position.x = -hips.x;
    if (Math.abs(hips.z) > 0.2) this.holder.position.z = -hips.z;
    this.holder.updateMatrixWorld(true);
    this.bounds = measure(vrm);
  }

  /** Sudut lengan untuk tubuh karakter ini. Dihitung sekali saat model dimuat, dari posisi tulangnya sebelum digerakkan. */
  private reach(vrm: VRM): Arms | null {
    const at = (b: VRMHumanBoneName) => vrm.humanoid.getNormalizedBoneNode(b)?.getWorldPosition(new Vector3());
    const [shoulder, elbow, wrist, head, hips] = [at("leftUpperArm"), at("leftLowerArm"), at("leftHand"), at("head"), at("hips")];
    if (!shoulder || !elbow || !wrist || !head || !hips) return null;
    return solveAll({ shoulder, elbow, wrist, head, hips, knuckle: at("leftMiddleProximal") ?? wrist.clone().add(new Vector3(0.06, 0, 0)) });
  }

  private hands(goal: Map<string, Euler>, arms: Arms2, weight = 1): void {
    if (!this.arms) return;
    for (const side of ["left", "right"] as const) {
      const name = arms[side];
      if (!name) continue;
      const p: Pose = side === "left" ? this.arms[name] : mirror(this.arms[name]);
      for (const [bone, e] of Object.entries(p)) {
        const g = goal.get(bone) ?? [0, 0, 0];
        goal.set(bone, [g[0] + (e[0] - g[0]) * weight, g[1] + (e[1] - g[1]) * weight, g[2] + (e[2] - g[2]) * weight]);
      }
    }
  }

  private removeModel(): void {
    if (!this.vrm) return;
    this.holder.remove(this.vrm.scene);
    VRMUtils.deepDispose(this.vrm.scene);
    this.vrm = null;
    this.jaw = null;
  }

  get ready(): boolean {
    return !!this.vrm;
  }

  setExpression(name: string, seconds = 9): void {
    const e = (name in EMOTIONS ? name : "netral") as Emotion;
    this.emotion = e;
    this.emotionUntil = this.time + seconds;
    const g = EMOTIONS[e].gestures;
    if (g && !this.gesture) this.play(g[Math.floor(Math.random() * g.length)]!);
  }

  setActivity(a: Activity): void {
    this.activity = a;
    if (a === "thinking" && !this.gesture) this.play("think");
  }

  setMusic(on: boolean): void {
    this.music = on;
    if (on) this.setExpression("senang", 6);
  }

  play(name: Gesture): void {
    if (this.options.reduceMotion && name !== "nod") return;
    this.gesture = { name, start: this.time };
    this.nextIdleGesture = this.time + 9 + Math.random() * 12;
  }

  /** Posisi kursor relatif terhadap jendela, 0 sampai 1. Nilai di luar itu berarti kursor di luar jendela. */
  setGaze(x: number, y: number): void {
    if (Math.hypot(x - this.cursor.x, y - this.cursor.y) > 0.004) this.cursor = { x, y, at: this.time };
  }

  /** Titik yang diperiksa: apakah kursor menyentuh tubuh karakter atau bagian transparan. */
  setProbe(p: { x: number; y: number } | null): void {
    this.probe = p;
    if (!p && this.solid) this.onSolid?.((this.solid = false));
  }

  area(y: number): "kepala" | "badan" {
    const head = this.vrm?.humanoid.getNormalizedBoneNode("head");
    if (!head) return "badan";
    head.getWorldPosition(this.v).project(this.camera);
    const r = this.canvas.getBoundingClientRect();
    return y - r.top < ((1 - this.v.y) / 2) * r.height + r.height * 0.02 ? "kepala" : "badan";
  }

  resize(): void {
    const w = this.canvas.clientWidth || 1;
    const h = this.canvas.clientHeight || 1;
    this.renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
    this.renderer.setSize(w, h, false);
    this.camera.aspect = w / h;
    this.frame();
  }

  setOptions(o: Partial<AvatarOptions>): void {
    this.options = { ...this.options, ...o };
    this.frame();
  }

  private bounds: Bounds = { crown: 1.6, floor: 0, tall: 1.6 };

  private frame(): void {
    if (!this.vrm) return;
    const { crown, floor } = this.bounds;
    const head = this.vrm.humanoid.getNormalizedBoneNode("head")!.getWorldPosition(new Vector3());
    const hips = this.vrm.humanoid.getNormalizedBoneNode("hips")!.getWorldPosition(new Vector3());
    this.eye = head.y + 0.06;
    const top = Math.max(crown, head.y + 0.2) + 0.05;
    const bottom = this.options.framing === "full" ? floor - 0.02 : hips.y - (hips.y - floor) * 0.34;
    const height = top - bottom;
    const distance = height / 2 / Math.tan(MathUtils.degToRad(this.camera.fov / 2));
    this.distance = distance;
    this.middle = (top + bottom) / 2;
    this.back = 1;
    this.camera.position.set(0, (top + bottom) / 2, distance);
    this.camera.lookAt(0, (top + bottom) / 2, 0);
    this.camera.updateProjectionMatrix();
  }

  /** Kamera mundur sedikit saat tangan mendekati tepi jendela, lalu kembali pelan-pelan. Kaki tetap di tempatnya. */
  private follow(dt: number): void {
    if (!this.vrm || !this.distance) return;
    let reach = 0;
    const half = Math.tan(MathUtils.degToRad(this.camera.fov / 2)) * this.distance * this.camera.aspect;
    for (const b of ["leftHand", "rightHand", "leftLowerArm", "rightLowerArm"] as const) {
      const n = this.vrm.humanoid.getNormalizedBoneNode(b);
      if (n) reach = Math.max(reach, Math.abs(n.getWorldPosition(this.v).x) + (b.endsWith("Hand") ? 0.11 : 0.06));
    }
    const want = Math.min(1.22, Math.max(1, reach / half));
    this.back += (want - this.back) * (1 - Math.exp(-dt * (want > this.back ? 5.5 : 0.7)));
    this.camera.position.z = this.distance * this.back;
    // Geser titik pandang supaya dasar gambar tidak naik saat kamera mundur.
    this.camera.position.y = this.middle + (this.back - 1) * this.distance * Math.tan(MathUtils.degToRad(this.camera.fov / 2));
  }

  /** Foto wajah sampai dada dengan perbandingan 3:4, untuk daftar karakter. Kamera dikembalikan sebelum layarnya sempat tampil. */
  portrait(): string | null {
    const head = this.vrm?.humanoid.getNormalizedBoneNode("head")?.getWorldPosition(new Vector3());
    if (!head) return null;
    const top = Math.min(Math.max(this.bounds.crown, head.y + 0.22), head.y + 0.4) + 0.03;
    const bottom = head.y - 0.26;
    const { position } = this.camera;
    const old = position.clone();
    // Jendelanya bisa lebih ramping dari fotonya, jadi kamera mundur sampai bahunya ikut masuk.
    const h = Math.min(this.canvas.height, this.canvas.width / 0.75), w = h * 0.75;
    position.set(head.x, (top + bottom) / 2, head.z + ((top - bottom) * this.canvas.height) / h / 2 / Math.tan(MathUtils.degToRad(this.camera.fov / 2)));
    this.renderer.render(this.scene, this.camera);
    const c = Object.assign(document.createElement("canvas"), { width: 300, height: 400 });
    const g = c.getContext("2d")!;
    const back = g.createLinearGradient(0, 0, 0, 400);
    back.addColorStop(0, "#5b4a86");
    back.addColorStop(1, "#c58fb4");
    g.fillStyle = back;
    g.fillRect(0, 0, 300, 400);
    g.drawImage(this.canvas, (this.canvas.width - w) / 2, (this.canvas.height - h) / 2, w, h, 0, 0, 300, 400);
    position.copy(old);
    this.renderer.render(this.scene, this.camera);
    return c.toDataURL("image/jpeg", 0.86);
  }

  private quat(e: Euler): Quaternion {
    const s = this.vrm?.meta.metaVersion === "0" ? -1 : 1;
    return this.q.setFromEuler(this.e.set(e[0] * s, e[1], e[2] * s, "XYZ"));
  }

  private tick = (now: number): void => {
    this.raf = requestAnimationFrame(this.tick);
    const quiet = this.activity === "idle" && !this.gesture && this.time - this.cursor.at > 6;
    const fps = quiet ? Math.min(30, this.options.fps) : this.options.fps;
    const elapsed = now - this.last;
    if (elapsed < 1000 / fps - 2) return;
    this.last = now;
    if (!this.vrm) return;
    this.update(Math.min(0.05, elapsed / 1000), false);
    this.renderer.render(this.scene, this.camera);
    this.sample();
  };

  private sample(): void {
    if (!this.probe) return;
    const gl = this.renderer.getContext();
    const ratio = this.renderer.getPixelRatio();
    gl.readPixels(Math.round(this.probe.x * ratio), Math.round((this.canvas.clientHeight - this.probe.y) * ratio), 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, this.pixel);
    const solid = this.pixel[3]! > 40;
    if (solid !== this.solid) this.onSolid?.((this.solid = solid));
  }

  private update(dt: number, snap: boolean): void {
    const vrm = this.vrm!;
    const t = (this.time += dt);
    const calm = this.options.reduceMotion ? 0.25 : 1;
    if (t > this.emotionUntil && this.emotion !== "netral" && this.activity !== "speaking") this.emotion = "netral";
    const mood = EMOTIONS[this.emotion];
    this.mouth = this.mouthSource?.() ?? SILENT;

    const goal = new Map<string, Euler>();
    addPose(goal, REST);
    addPose(goal, fingers());
    const still = this.options.reduceMotion;
    const speaking = this.mouth.level > 0.02;
    if (speaking) this.quietSince = t;
    const chatting = t - this.quietSince < 0.45 && t > 0.5;
    const dancing = this.music && this.activity === "idle" && !this.gesture && !still;

    // Tangan: gerakan khusus, lalu irama bicara, lalu gaya berdiri.
    const g = this.gesture && GESTURES[this.gesture.name];
    const p = g ? (t - this.gesture!.start) / g.seconds : 1;
    if (t > this.stance.until) this.stance = { index: (this.stance.index + 1 + Math.floor(Math.random() * (STANCES.length - 1))) % STANCES.length, until: t + 11 + Math.random() * 14 };
    if (chatting && t > this.beat.until) {
      const soft = ["sedih", "khawatir", "ngantuk", "malu"].includes(this.emotion);
      const from = soft ? SOFT_BEATS : BEATS.map((_, i) => i);
      this.beat = { index: from[Math.floor(Math.random() * from.length)]!, until: t + 1.3 + Math.random() * 1.5 };
    } else if (!chatting) this.beat = { index: -1, until: 0 };
    const stance = STANCES[still ? 0 : this.stance.index]!;
    const beat = still ? undefined : BEATS[this.beat.index];
    if (!still) addPose(goal, weightShift(stance.side));
    if (g?.arms && p < 0.78) {
      this.hands(goal, g.arms);
      if (g.fingers) addTo(goal, curl(g.fingers.side, 1.35, g.fingers.only));
    } else if (beat && !g) {
      this.hands(goal, beat.arms, 0.92);
      if (beat.fingers) addTo(goal, curl(beat.fingers.side, 1.35, beat.fingers.only));
      if (beat.pose) addPose(goal, beat.pose);
    } else if (!g && this.activity !== "thinking" && !dancing) {
      this.hands(goal, stance.arms);
      if (stance.pose) addPose(goal, stance.pose);
    }

    addPose(goal, idlePose(t, calm));
    addPose(goal, mood.pose, calm === 1 ? 1 : 0.6);
    addPose(goal, ACTIVITY[this.activity]);
    this.sway += ((dancing ? 1 : 0) - this.sway) * (1 - Math.exp(-dt * 2));
    if (this.sway > 0.01) addPose(goal, dancePose(t, this.sway));
    if (speaking) addPose(goal, talkPose(t, this.mouth.level), calm);
    this.aim(dt, t);
    addPose(goal, { head: [this.look.y * 0.22, this.look.x * 0.34, 0], neck: [this.look.y * 0.08, this.look.x * 0.12, 0], chest: [0, this.look.x * 0.06, 0] });

    const bends = (side: Side) => Math.abs(goal.get(`${side}LowerArm`)?.[1] ?? 0) > Math.abs(this.pose.get(`${side}LowerArm`)?.[1] ?? 0) - 0.05;
    const folding = { left: bends("left"), right: bends("right") };
    for (const [bone, to] of goal) {
      const c = this.pose.get(bone);
      if (!c || snap) {
        this.pose.set(bone, [...to]);
        this.speed.set(bone, [0, 0, 0]);
        continue;
      }
      const v = this.speed.get(bone)!;
      const { speed: w, damping } = spring(bone, bone.startsWith("left") ? folding.left : bone.startsWith("right") ? folding.right : false);
      for (let i = 0; i < 3; i++) {
        v[i]! += (w * w * (to[i]! - c[i]!) - 2 * damping * w * v[i]!) * dt;
        c[i]! += v[i]! * dt;
      }
    }
    let lift = 0;
    let extra: Partial<Record<string, Euler>> = {};
    if (g) {
      if (p >= 1) this.gesture = null;
      else {
        const { y = 0, ...bones } = g.at(p);
        lift = y;
        extra = bones as typeof extra;
      }
    } else if (t > this.nextIdleGesture && this.activity === "idle" && !still && !dancing) {
      this.play(IDLE[Math.floor(Math.random() * IDLE.length)]!);
    }
    for (const [bone, now] of this.pose) {
      const x = extra[bone];
      const node = vrm.humanoid.getNormalizedBoneNode(bone as VRMHumanBoneName);
      node?.quaternion.copy(this.quat(x ? [now[0] + x[0], now[1] + x[1], now[2] + x[2]] : now));
    }
    if (this.jaw) this.jaw.quaternion.copy(this.quat([Math.min(1, this.mouthNow.aa + this.mouthNow.oh * 0.8 + this.mouthNow.ee * 0.5) * 0.3, 0, 0]));
    const unit = 1 / this.holder.scale.x; // geseran ditulis dalam meter, sebelum ukuran karakternya disamakan
    vrm.scene.position.x = (this.pose.get("hips")?.[2] ?? 0) * 0.18 * unit;
    vrm.scene.position.y = (lift + Math.sin(t * 1.65) * 0.0015) * unit;
    this.applyFace(dt, t, this.idleFace(t, mood.face));
    vrm.update(dt);
    if (snap) this.back = 1;
    else this.follow(dt);
  }

  /** Saat santai, sesekali tersenyum sendiri. */
  private idleFace(t: number, face: Record<string, number>): Record<string, number> {
    if (this.emotion !== "netral") return face;
    if (t > this.smile.next) this.smile = { until: t + 2 + Math.random() * 3, next: t + 9 + Math.random() * 12 };
    return t < this.smile.until ? { happy: 0.45, relaxed: 0.2 } : face;
  }

  private aim(dt: number, t: number): void {
    if (t > this.saccade.next) {
      this.saccade = { x: (Math.random() - 0.5) * 0.35, y: (Math.random() - 0.5) * 0.18, next: t + 1.2 + Math.random() * 3.5 };
    }
    const follow = this.options.lookAtCursor && t - this.cursor.at < 5 && this.activity !== "thinking";
    const r = this.canvas.getBoundingClientRect();
    const cx = (r.left + r.width / 2) / Math.max(1, window.innerWidth);
    const gx = follow ? MathUtils.clamp((this.cursor.x - cx) * 1.5, -1, 1) : this.saccade.x;
    const gy = follow ? MathUtils.clamp((this.cursor.y - 0.28) * 1.3, -0.8, 0.9) : this.saccade.y;
    const k = 1 - Math.exp(-dt * (follow ? 5 : 3));
    this.look.x += (gx - this.look.x) * k;
    this.look.y += (gy - this.look.y) * k;
    this.gaze.position.set(this.look.x * 1.6, this.eye - this.look.y * 1.0, 2.4);
  }

  private applyFace(dt: number, t: number, target: Record<string, number>): void {
    const mn = this.mouthNow;
    for (const v of ["aa", "ih", "ou", "ee", "oh"] as const) mn[v] += (this.mouth[v] - mn[v]) * (1 - Math.exp(-dt * 24));
    const m = this.vrm!.expressionManager;
    if (!m) return;
    const damp = (key: string, goal: number, speed: number) => {
      const now = this.face.get(key) ?? 0;
      const next = now + (goal - now) * (1 - Math.exp(-dt * speed));
      this.face.set(key, next);
      return next;
    };
    for (const f of FACE) {
      // Model VRM 0.x sering menamai ekspresi kaget dengan huruf besar.
      const name = m.getExpression(f) ? f : f === "surprised" && m.getExpression("Surprised") ? "Surprised" : "";
      const talking = this.mouth.level > 0.05 ? 0.7 : 1;
      if (name) m.setValue(name, damp(f, (target[f] ?? 0) * talking, 6));
    }
    for (const v of ["aa", "ih", "ou", "ee", "oh"] as const) m.setValue(v, mn[v]);
    if (t > this.blink.next && this.blink.start < 0) this.blink.start = t;
    let lid = 0;
    if (this.blink.start >= 0) {
      const p = (t - this.blink.start) / 0.17;
      lid = p < 0.4 ? p / 0.4 : Math.max(0, 1 - (p - 0.4) / 0.6);
      if (p >= 1) {
        this.blink = { start: -1, double: !this.blink.double && Math.random() < 0.18, next: t + 2 + Math.random() * 4.5 };
        if (this.blink.double) this.blink.next = t + 0.12;
      }
    }
    const smiling = Math.min(1, (this.face.get("happy") ?? 0) * 1.1);
    const shut = Math.max(damp("blink", target.blink ?? 0, 4), lid * (1 - smiling * 0.9));
    for (const l of this.lids) m.setValue(l, shut);
  }

  dispose(): void {
    cancelAnimationFrame(this.raf);
    this.loading++;
    this.removeModel();
    this.renderer.dispose();
    this.renderer.forceContextLoss(); // supaya memori kartu grafisnya langsung kembali, tidak menunggu pembersihan otomatis
  }
}
