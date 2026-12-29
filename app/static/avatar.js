/* The nurse on screen: a video of her sitting quietly, and a clip of her saying each of Mia's lines.
   The clips are made ahead of time and have no sound: voice.js plays the voice.
   A line without a clip is heard over the quiet video. */
const box = document.getElementById("avatar");
const FADE = 180;   // ms from one picture to the next, so a change of video is not a jump
const FADE_IN = 60; // shorter as she starts to speak: a long one blurs the first movements of her mouth
const KEEP = 60;    // clips held in memory

// Spanish has its own clips, beside the English ones.
const CLIPS = `/static/mia/${LANG === "es" ? "es/" : ""}clips`;
let clips = {};           // line -> file
const fetched = new Map();  // file -> its bytes, as a URL
let idle, speaker, canvas, pen, held, heldPen;
let talking = false;
let fade = 1;             // 1: the picture before has gone
let fadeFor = FADE;
let before = 0;

/** Split the same way as voice.js and the server, which is how the clips are named. */
const lines = (text) => (text.match(/[^.?!;]+[.?!;]*/g) || []).map((line) => line.trim()).filter(Boolean);

function video(src) {
  const element = document.createElement("video");
  element.muted = element.playsInline = true;
  element.setAttribute("playsinline", "");
  element.preload = "auto";
  if (src) element.src = src;
  return element;
}

/** The bytes of a clip, fetched once. */
function clip(file) {
  if (!fetched.has(file)) {
    const request = fetch(`${CLIPS}/${file}`).then(async (response) => {
      if (!response.ok) throw new Error(`no clip ${file}`);
      return URL.createObjectURL(await response.blob());
    });
    request.catch(() => fetched.delete(file));
    fetched.set(file, request);
    if (fetched.size > KEEP) {
      const [oldest, url] = fetched.entries().next().value;
      fetched.delete(oldest);
      url.then(URL.revokeObjectURL, () => {});
    }
  }
  return fetched.get(file);
}

/** Keeps the picture on screen, to fade from it into what comes next. */
function hold(length = FADE) {
  heldPen.drawImage(canvas, 0, 0);
  fade = 0;
  fadeFor = length;
}

function draw(now) {
  const passed = Math.min(100, now - before);
  before = now;
  const source = talking ? speaker : idle;
  if (source.readyState < 2) return;  // still loading or seeking: the last picture stays
  pen.globalAlpha = 1;
  pen.drawImage(source, 0, 0, canvas.width, canvas.height);
  if (fade < 1) {
    fade = Math.min(1, fade + passed / fadeFor);
    pen.globalAlpha = 1 - fade;
    pen.drawImage(held, 0, 0);
  }
}

/** Plays and draws only while she is on screen. */
function watch() {
  let frame = 0;
  const loop = (now) => { draw(now); frame = requestAnimationFrame(loop); };
  const show = () => {
    const visible = box.clientHeight > 0;
    if (visible && !frame) { idle.play().catch(() => {}); frame = requestAnimationFrame(loop); }
    if (!visible && frame) { cancelAnimationFrame(frame); frame = 0; idle.pause(); }
  };
  new ResizeObserver(show).observe(box);
  // A phone on low power only plays a video after a touch.
  document.addEventListener("pointerdown", () => { if (frame && idle.paused) idle.play().catch(() => {}); });
}

async function load() {
  canvas = document.createElement("canvas");
  held = document.createElement("canvas");
  canvas.width = held.width = 540;
  canvas.height = held.height = 720;
  pen = canvas.getContext("2d");
  heldPen = held.getContext("2d");

  const poster = new Image();
  poster.src = "/static/mia/poster.jpg";
  await poster.decode();
  pen.drawImage(poster, 0, 0, canvas.width, canvas.height);

  idle = video("/static/mia/idle.mp4");
  idle.loop = true;
  speaker = video();
  box.append(canvas, idle, speaker);
  box.hidden = false;
  box.classList.add("ready");
  watch();

  const index = await fetch(`${CLIPS}/index.json`);
  if (index.ok) clips = await index.json();
  else console.warn("Mia's clips are not installed: her lips will not move. See the README.");
}

window.Avatar = {
  /** Starts fetching the clips for what Mia is about to say. */
  fetch(text) {
    for (const line of lines(text)) if (clips[line]) clip(clips[line]).catch(() => {});
  },

  /** Whether there is a clip for every line of `text`. True when no clips are installed. */
  knows: (text) => !Object.keys(clips).length || lines(text).every((line) => clips[line]),

  /** Gets the clip for `line` ready to start. False if there is none. */
  async prepare(line) {
    const file = clips[line];
    if (!file || !box.clientHeight) return false;
    try {
      const url = await clip(file);
      if (speaker.dataset.file !== file || speaker.error) {
        speaker.dataset.file = file;
        speaker.src = url;
      }
      if (speaker.readyState < 2) {
        await new Promise((resolve, reject) => {
          speaker.addEventListener("loadeddata", resolve, { once: true });
          speaker.addEventListener("error", reject, { once: true });
        });
      }
      if (speaker.currentTime) {  // said before: wind it back now, not as she starts
        await new Promise((resolve) => {
          speaker.addEventListener("seeked", resolve, { once: true });
          speaker.currentTime = 0;
        });
      }
      speaker.dataset.line = line;
      return true;
    } catch {
      return false;
    }
  },

  /** Starts the clip for `line`. Resolves once her picture is moving: to false if there is no clip. */
  async play(line) {
    if (!box.clientHeight || speaker?.dataset.line !== line || speaker.readyState < 1) return false;
    hold(FADE_IN);
    if (speaker.currentTime) speaker.currentTime = 0;
    const moving = new Promise((resolve) => {
      speaker.addEventListener("playing", resolve, { once: true });
      setTimeout(resolve, 300);  // never hold her voice back for long
    });
    talking = true;
    speaker.play().catch(() => {});
    await moving;
    return true;
  },

  /** Back to sitting quietly, from where the clip left her. */
  hush() {
    if (!talking) return;
    hold();
    talking = false;
    speaker.pause();
    if (idle.duration) idle.currentTime = speaker.currentTime % idle.duration;
  },

  /** How far into a clip she is, in seconds, or null while she is quiet (for the tests). */
  speaking: () => (talking ? speaker.currentTime : null),
};

if (box) load().catch((error) => { if (!idle) box.hidden = true; console.warn("The nurse could not be shown:", error.message); });
