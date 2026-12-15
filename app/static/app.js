const $ = (id) => document.getElementById(id);
const chat = $("chat"), chips = $("chips"), field = $("field"), errorBox = $("error");
const ARROW = '<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12h14"/><path d="m13 6 6 6-6 6"/></svg>';
const MONTHS = ["January", "February", "March", "April", "May", "June", "July",
  "August", "September", "October", "November", "December"];

let state = null;          // server state once the visit has started
let intake = { step: "name", name: "", dob: "" };
let selected = new Set();  // multi-select choices
let busy = false;
let readAloud = false;
let submit = () => {};     // what the send button does for the current step
let nextPatientTimer;      // returns to the welcome screen after the thank-you

/* voice interview */
let interview = false;     // Mia speaks each question and listens for the answer
let stage = null;          // the animated Mia, her status line and the words heard
let unconfirmed = "";      // a spoken written answer waiting for "yes"
let answeredAloud = false; // so Mia can say back what she recorded
let misses = 0;            // replies to this question that weren't understood
let lastChoices = "";      // the choices last read out, so a repeated scale isn't read every time
let silences = 0;          // quiet spells on this question

/* ---------- small helpers ---------- */
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}
const bubble = (who, text, extra = "") => chat.appendChild(el("div", `msg ${who} ${extra}`, text));
const scrollDown = () => { chat.scrollTop = chat.scrollHeight; };

const SECTIONS = ["About you", "Mood & wellbeing", "Lifestyle habits", "Daily activities", "Safety", "History & care team"];

/** A centred panel for the welcome, confirm and thank-you screens. `parts` are built with el(). */
function hero(...parts) {
  const panel = chat.appendChild(el("div", "hero"));
  panel.append(...parts);
  chat.scrollTop = 0;
  return panel;
}

/** The side rail: which sections are finished and which one is open. */
function renderSteps(current) {
  $("steps").replaceChildren(...SECTIONS.map((name, i) => {
    const item = el("li", i < current ? "done" : i === current ? "current" : "", name);
    if (i === current) item.setAttribute("aria-current", "step");
    return item;
  }));
}

function chip(label, onClick, className = "") {
  const button = el("button", `chip ${className}`, label);
  button.type = "button";
  button.onclick = onClick;
  chips.appendChild(button);
  return button;
}

function textInput(placeholder, type = "text") {
  const input = el("input");
  input.type = type;
  input.placeholder = placeholder;
  input.setAttribute("aria-label", placeholder);
  input.maxLength = 500;
  if (type === "number") input.step = "any";
  field.appendChild(input);
  if (matchMedia("(pointer: fine)").matches) input.focus();
  return input;
}

function clearComposer() {
  chips.replaceChildren();
  chips.className = "chips";
  field.replaceChildren();
  $("composer").classList.remove("stacked");
  stage = null;
  errorBox.textContent = "";
  selected = new Set();
  submit = () => {};
  $("send").hidden = false;
  document.querySelector("footer").hidden = false;
  $("composer").hidden = false;
}

/** Reads out text for patients who asked for audio assistance in the tap version. */
function speak(text) {
  window.speechSynthesis?.cancel();
  if (!readAloud) return;
  if (!text) Voice.stop();
  else if (state && Voice.ready()) Voice.say(state.session_id, text).catch(() => {});
  else window.speechSynthesis?.speak(new SpeechSynthesisUtterance(text));
}

const miaFace = () => document.querySelector(".nurse .avatar").cloneNode(true);

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: { "Content-Type": "application/json" },
    body: options.body && JSON.stringify(options.body),
  });
  if (response.status === 204) return null;
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new Error(typeof data.detail === "string" ? data.detail : "Something went wrong. Please try again.");
    error.status = response.status;
    throw error;
  }
  return data;
}

/* ---------- name and date of birth (required) ---------- */
function showIntake() {
  clearComposer();
  chat.replaceChildren();
  $("progress").hidden = $("progressLabel").hidden = $("patientCard").hidden = true;
  $("crisis").hidden = $("back").hidden = $("voiceToggle").hidden = true;
  document.body.classList.remove("interview");
  $("title").textContent = "Welcome";
  $("subtitle").textContent = "";
  renderSteps(-1);

  if (intake.step === "name") {
    const facts = el("ul", "facts");
    [["10–20", "minutes"], ["6", "short sections"], ["Tap", Voice.available() ? "or talk to answer" : "or type your answers"]].forEach(([big, small]) => {
      const fact = facts.appendChild(el("li"));
      fact.append(el("strong", "", big), el("span", "", small));
    });
    hero(miaFace(), el("h3", "", "Prepare for your visit"),
      el("p", "", "Please answer a few questions so your care team can prepare."),
      facts, el("p", "ask", "What is your full name?"));

    const input = textInput("Full name");
    input.maxLength = 80;
    input.value = intake.name;
    submit = () => {
      let name = input.value.trim().replace(/\s+/g, " ");
      if (name === name.toLowerCase() || name === name.toUpperCase()) {
        name = name.toLowerCase().replace(/(^|[\s'-])\p{L}/gu, (letter) => letter.toUpperCase());
      }
      if (name.length < 2 || !/\p{L}/u.test(name) || /\d/.test(name)) {
        errorBox.textContent = "Please enter your full name using letters.";
        return;
      }
      intake = { ...intake, name, step: "dob" };
      showIntake();
    };
  } else if (intake.step === "dob") {
    hero(miaFace(), el("h3", "", "Date of birth"), el("p", "ask", "What is your date of birth?"));
    showDobPicker();
  } else {
    showConfirm();
  }
  speak(chat.querySelector(".hero").textContent);
}

function showDobPicker() {
  $("composer").classList.add("stacked");  // on phones the button goes underneath
  const select = (placeholder, entries) => {
    const node = el("select");
    node.setAttribute("aria-label", placeholder);
    node.appendChild(new Option(placeholder, ""));
    entries.forEach(([value, label]) => node.appendChild(new Option(label, value)));
    field.appendChild(node);
    return node;
  };
  const pad = (n) => String(n).padStart(2, "0");
  const thisYear = new Date().getFullYear();
  const month = select("Month", MONTHS.map((m, i) => [pad(i + 1), m]));
  const day = select("Day", Array.from({ length: 31 }, (_, i) => [pad(i + 1), i + 1]));
  const year = select("Year", Array.from({ length: 121 }, (_, i) => [thisYear - i, thisYear - i]));
  if (intake.dob) [year.value, month.value, day.value] = intake.dob.split("-");

  submit = () => {
    if (!day.value || !month.value || !year.value) {
      errorBox.textContent = "Please choose the month, day and year of your birth.";
      return;
    }
    const date = new Date(+year.value, month.value - 1, +day.value);
    if (date.getDate() !== +day.value || date > new Date()) {
      errorBox.textContent = "That date doesn't look right. Please check it.";
      return;
    }
    intake = { ...intake, dob: `${year.value}-${month.value}-${day.value}`, step: "confirm" };
    showIntake();
  };
}

function showConfirm() {
  const [y, m, d] = intake.dob.split("-");
  const record = el("dl", "record");
  [["Full name", intake.name], ["Date of birth", `${MONTHS[m - 1]} ${+d}, ${y}`]].forEach(([label, value]) => {
    const row = record.appendChild(el("div"));
    row.append(el("dt", "", label), el("dd", "", value));
  });
  const aloud = Voice.available();
  hero(el("h3", "", "Confirm your details"),
    el("p", "", aloud ? "Check your details, then choose how to answer." : "Please check your details before you begin."),
    record);
  $("composer").hidden = true;
  chips.classList.add("actions");
  const edit = () => { intake.step = "name"; showIntake(); };
  if (aloud) {
    chat.querySelector(".hero").appendChild(el("p", "fine",
      "In a voice interview Mia asks each question and listens to your answer. Recordings are not saved."));
    chips.classList.add("modes");
    chip("Tap answers", () => begin(false, createVisit));
    chip("Voice interview", () => begin(true, createVisit), "primary");
    chip("Edit details", edit, "quiet");
  } else {
    chip("Edit details", edit);
    chip("Confirm and start", () => begin(false, createVisit), "primary");
  }
}

const createVisit = () => run(() => api("/api/session", { method: "POST", body: { name: intake.name, dob: intake.dob } }));

/** Starts or continues a visit. For an interview the microphone is allowed first. */
async function begin(aloud, open) {
  Voice.unlock();  // while the tap still counts
  if (aloud && !(await allowMicrophone(open))) return;
  interview = aloud;
  lastChoices = "";
  sessionStorage.setItem("voice", aloud ? "1" : "");
  await open();
}

async function allowMicrophone(open) {
  const permission = Voice.enable();
  clearComposer();
  chat.replaceChildren();
  document.querySelector("footer").hidden = true;
  hero(miaFace(), el("h3", "", "Allow your microphone"),
    el("p", "", "Your browser may ask for permission. Choose Allow so Mia can hear your answers."));
  try {
    await permission;
    return true;
  } catch {
    clearComposer();
    chat.replaceChildren();
    $("composer").hidden = true;
    hero(miaFace(), el("h3", "", "The microphone is off"),
      el("p", "", "Allow the microphone for this site in your browser settings, then try again."));
    chips.classList.add("actions", "modes");
    chip("Tap answers", () => begin(false, open));
    chip("Try again", () => begin(true, open), "primary");
    return false;
  }
}

/** After a reload, browsers need one tap before they will play sound again. */
function showContinue(visit) {
  clearComposer();
  chat.replaceChildren();
  $("composer").hidden = true;
  hero(miaFace(), el("h3", "", "Welcome back"), el("p", "", "Your interview is saved where you left it."));
  chips.classList.add("actions", "modes");
  const open = () => render(visit);
  chip("Tap answers", () => begin(false, open));
  chip("Continue interview", () => begin(true, open), "primary");
}

/* ---------- voice interview ---------- */
function setPhase(phase, message = "") {
  if (!stage) return;
  stage.root.className = `stage ${phase}`;
  stage.root.style.removeProperty("--level");
  stage.status.textContent = message;
}
const showLevel = (level) => stage?.root.style.setProperty("--level", level.toFixed(2));

function buildStage() {
  const root = chat.appendChild(el("div", "stage"));
  root.appendChild(el("div", "face")).appendChild(miaFace());
  stage = { root, status: root.appendChild(el("p", "stage-status")), heard: root.appendChild(el("p", "stage-heard")) };
}

/** What Mia says for a question. Choices are read when they change, or on request. */
function questionSpeech(q, again) {
  const choices = again || q.say_choices !== lastChoices ? q.say_choices : "";
  lastChoices = q.say_choices;
  return [q.say, choices].filter(Boolean).join(" ");
}

/** Mia says something, then listens. */
async function mia(text) {
  setPhase("speaking", "Mia is speaking…");
  try {
    if (!(await Voice.say(state.session_id, text, showLevel))) return;  // interrupted
  } catch {
    // The question is on screen, so carry on and listen.
  }
  listen();
}

async function listen() {
  const current = stage;
  if (!current) return;
  setPhase("listening", "Listening…");
  let words;
  try {
    words = await Voice.listen(state.session_id, {
      level: showLevel,
      speech: () => setPhase("listening", "I'm hearing you…"),
      quiet: () => { silences += 1; if (silences === 2) mia("Take your time. I'm listening."); },
      thinking: () => setPhase("thinking", "One moment…"),
    });
  } catch {
    if (!Voice.micOn()) return setPhase("idle", "The microphone stopped. Please reload the page.");
    setPhase("idle", "I couldn't hear that. Trying again…");
    setTimeout(() => { if (stage === current && interview) listen(); }, 2000);
    return;
  }
  if (words === null) return;  // something else took over
  if (words) heard(words);
  else listen();  // only noise
}

function heard(words) {
  stage.heard.textContent = `“${words}”`;
  setPhase("thinking", "One moment…");
  const said = words.toLowerCase().replace(/[.!?,]/g, "").trim();
  if (/^(go back|previous question)$/.test(said)) return $("back").hidden ? mia("This is the first question.") : $("back").click();
  if (/^(repeat|repeat that|repeat the question|say that again|pardon)$/.test(said)) {
    return mia(questionSpeech(state.question, true));
  }
  if (state.question.type !== "text") {
    answeredAloud = true;
    return send({ text: words, spoken: true });
  }
  // Written answers are read back first: names and medicines are easy to mishear.
  const input = field.querySelector("input");
  if (unconfirmed && /^(yes|yeah|yep|correct|right|that's right|that is right|yes it is|yes that's right|send)$/.test(said)) {
    answeredAloud = true;
    return send({ text: input.value.trim() || unconfirmed });
  }
  if (unconfirmed && /^(no|nope|wrong|try again|that's wrong)$/.test(said)) {
    unconfirmed = input.value = "";
    return mia("Okay, please say it again.");
  }
  unconfirmed = input.value = words.slice(0, 500);
  mia(`I heard: ${unconfirmed.replace(/[.?!]+$/, "")}. Is that right?`);
}

/* ---------- questions ---------- */
async function run(request) {
  if (busy) return;
  busy = true;
  errorBox.textContent = "";
  document.querySelectorAll("footer button").forEach((b) => (b.disabled = true));
  let next = null;
  try {
    next = await request();
  } catch (error) {
    if (error.status === 404 && state) { reset(); errorBox.textContent = error.message; }
    else if (error.status === 409 && state) next = await api(`/api/session/${state.session_id}`);
    else errorBox.textContent = error.message || "Connection problem. Please try again.";
  }
  busy = false;
  document.querySelectorAll("footer button").forEach((b) => (b.disabled = false));
  if (next) await render(next);
}

async function send(payload) {
  if (busy) return;
  const question = state.question;
  // Show the answer at once, so a tap never seems ignored while it is being sent.
  const reply = payload.text || payload.choices.map((i) => question.options[i]).join(", ");
  const picked = question.type === "single" && payload.choices ? chips.children[payload.choices[0]] : null;
  picked?.classList.add("picked");
  const waiting = [bubble("me", reply, "new"), bubble("bot", "", "typing")];
  waiting[1].append(el("i"), el("i"), el("i"));
  scrollDown();
  await run(() => api(`/api/session/${state.session_id}/answer`, {
    method: "POST",
    body: { question_id: question.id, follow_up: Boolean(question.follow_up), ...payload },
  }));
  waiting.forEach((node) => node.remove());
  picked?.classList.remove("picked");
  // Still on the same question with a message: the spoken reply wasn't understood.
  if (interview && payload.spoken && state?.question?.id === question.id && errorBox.textContent) {
    answeredAloud = false;
    misses += 1;
    if (misses <= 2) mia(`${errorBox.textContent} ${question.say_choices}`);
    else listen();  // keep listening without repeating ourselves
  }
}

async function render(next) {
  if (state && next.error && state.question?.id === next.question?.id) {
    state = next;
    $("crisis").hidden = !next.crisis;
    errorBox.textContent = next.error;
    return;
  }
  const before = state;
  const moved = Boolean(before) && next.history.length > before.history.length;
  state = next;
  sessionStorage.setItem("visit", state.session_id);
  if (interview) Voice.stop();
  unconfirmed = "";
  misses = 0;
  silences = 0;
  if (state.large_text) setLargeText(true);
  if (state.read_aloud) setReadAloud(true);

  clearComposer();
  chat.replaceChildren();
  const first = state.patient.name.split(" ")[0];
  $("subtitle").textContent = `${state.patient.name} · born ${state.patient.dob}`;
  $("patientName").textContent = state.patient.name;
  $("patientDob").textContent = `Born ${state.patient.dob}`;
  $("patientCard").hidden = false;
  $("crisis").hidden = !state.crisis;
  $("back").hidden = state.history.length === 0 && !state.question?.follow_up;
  renderProgress();
  $("voiceToggle").hidden = !(Voice.available() && state.question);
  $("voiceToggle").setAttribute("aria-pressed", interview);
  document.body.classList.toggle("interview", interview && Boolean(state.question));

  state.history.forEach((item) => {
    if (item.intro) bubble("bot", item.intro, "intro");
    bubble("bot", item.question);
    bubble("me", item.answer);
  });

  if (state.resumed) bubble("bot", "Continuing from your last answer.", "new");
  // Said before the next question: the safety message first, then what was just recorded.
  const lead = [];
  if (state.crisis && !before?.crisis) {
    lead.push("You're not alone. Please tell a staff member now. You can also call or text 9 8 8.");
  }
  let recorded = "";
  if (moved && answeredAloud) {
    lead.push("Okay.");  // the answer is shown on screen rather than read back each time
    recorded = state.history[state.history.length - 1].answer;
  }
  answeredAloud = false;
  if (state.question) renderQuestion(state.question, lead.join(" "), recorded);
  else renderDone(first);
}

function renderProgress() {
  const current = state.question ? state.question.module : state.modules.length;
  $("progress").hidden = $("progressLabel").hidden = false;
  $("bar").style.width = `${state.progress}%`;
  $("progressLabel").textContent = `${state.progress}% complete`;
  $("title").textContent = state.question ? state.modules[current] : "All done";
  renderSteps(current);
}

/** Short answers sit side by side; long ones get two wide columns. */
function columns(options) {
  const longest = Math.max(...options.map((label) => label.length));
  return Math.min(options.length, longest <= 15 ? 4 : longest <= 27 ? (options.length === 4 ? 4 : 3) : 2);
}

function renderQuestion(q, lead, recorded) {
  if (interview) buildStage();
  if (recorded) stage.heard.textContent = `Recorded: ${recorded}`;
  if (q.intro) bubble("bot", q.intro, "intro new");
  if (q.follow_up) {  // keep the first reply on screen above the follow-up
    bubble("bot", q.asked);
    bubble("me", q.said);
  }
  const message = bubble("bot", q.text, "current new");
  if (!interview) speak([q.say, q.say_choices].filter(Boolean).join(" "));

  if (q.type === "single" || q.type === "multi") {
    $("send").hidden = true;  // choices are tapped (or spoken): no typing box
    chips.classList.add("tiles");
    chips.style.setProperty("--cols", columns(q.options));
    chips.classList.toggle("two", q.options.length === 2);  // phones: only Yes / No sit side by side
    const buttons = q.options.map((label, i) => chip(label, () => {
      if (q.type === "single") return send({ choices: [i] });
      // Multi-select: the "none" option clears the others, and vice versa.
      if (selected.has(i)) selected.delete(i);
      else {
        if (i === q.exclusive) selected.clear();
        else selected.delete(q.exclusive);
        selected.add(i);
      }
      buttons.forEach((b, n) => b.setAttribute("aria-pressed", selected.has(n)));
      next.disabled = selected.size === 0;
    }));
    let next;
    if (q.type === "multi") {
      buttons.forEach((b) => b.setAttribute("aria-pressed", "false"));
      next = chip("Continue", () => send({ choices: [...selected] }), "primary");
      next.insertAdjacentHTML("beforeend", ARROW);
      next.disabled = true;
      message.appendChild(el("div", "hint", q.hint));
    }
    submit = () => { if (selected.size) send({ choices: [...selected] }); };
  } else {
    const input = textInput(q.placeholder, q.type === "number" ? "number" : "text");
    q.suggestions.forEach((suggestion) => chip(suggestion, () => {
      // Numbers are one tap. Text suggestions fill the box so more can be added.
      if (q.type === "number") return send({ text: suggestion });
      const current = input.value.trim();
      input.value = current ? `${current}, ${suggestion}` : suggestion;
      input.focus();
    }));
    submit = () => {
      if (input.value.trim()) send({ text: input.value });
      else errorBox.textContent = "Please type an answer, or tap a suggestion.";
    };
  }
  if (interview) {
    mia([lead, questionSpeech(q)].filter(Boolean).join(" "));
  }
  scrollDown();
  requestAnimationFrame(scrollDown);
}

function renderDone(first) {
  document.querySelector("footer").hidden = true;
  chat.replaceChildren();  // the finished answers are not left on screen
  const panel = hero(el("h3", "", `Thank you, ${first}.`), el("p", "", "Your responses have been submitted to your care team."));
  panel.insertAdjacentHTML("afterbegin", '<svg class="tick" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 12.5 9.5 18 20 6.5"/></svg>');
  Voice.releaseMic();  // nothing more to hear
  const safety = state.crisis ? "You're not alone. Please tell a staff member now. " : "";
  if (interview) Voice.say(state.session_id, safety + panel.textContent).catch(() => {});
  else speak(panel.textContent);
  // The next patient must not see this visit. A refresh now starts fresh, and so does waiting,
  // except when crisis numbers are showing: those stay on screen.
  sessionStorage.removeItem("visit");
  if (!state.crisis) nextPatientTimer = setTimeout(reset, 30000);
}

// Phones have no side rail, so Mia appears in the header (shown by the phone styles).
const headerFace = document.querySelector(".nurse .avatar").cloneNode(true);
headerFace.classList.add("header-face");
document.querySelector("header").prepend(headerFace);

/* ---------- phone keyboards ---------- */
// iOS does not shrink the page when the keyboard opens, so size the app to the visible area.
if (window.visualViewport) {
  const fit = () => {
    if (visualViewport.scale > 1.05) return;  // the patient is pinch-zooming
    document.documentElement.style.setProperty("--app-height", `${visualViewport.height}px`);
    window.scrollTo(0, 0);
    scrollDown();
  };
  visualViewport.addEventListener("resize", fit);
  fit();
}

/* ---------- controls ---------- */
function setLargeText(on) {
  document.body.classList.toggle("large", on);
  $("textSize").setAttribute("aria-pressed", on);
}
function setReadAloud(on) {
  readAloud = on;
  if (!on) speak("");
}

function reset() {
  clearTimeout(nextPatientTimer);
  Voice.release();
  sessionStorage.removeItem("voice");
  interview = false;
  if (state) api(`/api/session/${state.session_id}`, { method: "DELETE" }).catch(() => {});
  sessionStorage.removeItem("visit");
  state = null;
  intake = { step: "name", name: "", dob: "" };
  setLargeText(false);
  setReadAloud(false);
  showIntake();
}

$("composer").onsubmit = (event) => { event.preventDefault(); if (!busy) submit(); };
$("back").onclick = () => {
  Voice.stop();
  run(() => api(`/api/session/${state.session_id}/back`, { method: "POST" }));
};
$("voiceToggle").onclick = async () => {
  if (busy) return;
  if (interview) {
    interview = false;
    Voice.release();
  } else {
    try { await Voice.enable(); }
    catch { errorBox.textContent = "The microphone is off. Allow it in your browser settings."; return; }
    interview = true;
  }
  sessionStorage.setItem("voice", interview ? "1" : "");
  lastChoices = "";
  render({ ...state, error: null });
};
// Tapping or typing takes over from the microphone.
const takeOver = () => {
  if (!interview || !stage) return;
  Voice.stop();
  setPhase("idle", "Tap or type your answer.");
};
chips.addEventListener("click", takeOver);
field.addEventListener("pointerdown", takeOver);
field.addEventListener("keydown", takeOver);
document.addEventListener("pointerdown", () => { if (interview) Voice.unlock(); });
document.addEventListener("visibilitychange", () => {
  if (!interview || !stage) return;
  if (document.hidden) { Voice.stop(); setPhase("idle"); }
  else if (state?.question) { Voice.unlock(); mia(questionSpeech(state.question, false)); }
});

(async () => {
  await Voice.check();  // whether the server has Mia's voice
  const saved = sessionStorage.getItem("visit");
  if (saved) {
    try {
      const visit = await api(`/api/session/${saved}`);
      if (sessionStorage.getItem("voice") && visit.question && Voice.available()) return showContinue(visit);
      return await render(visit);
    } catch { sessionStorage.removeItem("visit"); }
  }
  showIntake();
})();
