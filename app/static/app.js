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
  errorBox.textContent = "";
  selected = new Set();
  submit = () => {};
  $("send").hidden = false;
  document.querySelector("footer").hidden = false;
  $("composer").hidden = false;
}

function speak(text) {
  if (!("speechSynthesis" in window)) return;
  speechSynthesis.cancel();
  if (readAloud && text) speechSynthesis.speak(new SpeechSynthesisUtterance(text));
}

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
  $("crisis").hidden = $("back").hidden = true;
  $("title").textContent = "Welcome";
  $("subtitle").textContent = "";
  renderSteps(-1);

  const face = () => document.querySelector(".nurse .avatar").cloneNode(true);
  if (intake.step === "name") {
    const facts = el("ul", "facts");
    [["10–20", "minutes"], ["6", "short sections"], ["Tap", "or type your answers"]].forEach(([big, small]) => {
      const fact = facts.appendChild(el("li"));
      fact.append(el("strong", "", big), el("span", "", small));
    });
    hero(face(), el("h3", "", "Prepare for your visit"),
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
    hero(face(), el("h3", "", "Date of birth"), el("p", "ask", "What is your date of birth?"));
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
  const day = select("Day", Array.from({ length: 31 }, (_, i) => [pad(i + 1), i + 1]));
  const month = select("Month", MONTHS.map((m, i) => [pad(i + 1), m]));
  const year = select("Year", Array.from({ length: 121 }, (_, i) => [thisYear - i, thisYear - i]));
  if (intake.dob) [year.value, month.value, day.value] = intake.dob.split("-");

  submit = () => {
    if (!day.value || !month.value || !year.value) {
      errorBox.textContent = "Please choose the day, month and year of your birth.";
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
  [["Full name", intake.name], ["Date of birth", `${+d} ${MONTHS[m - 1]} ${y}`]].forEach(([label, value]) => {
    const row = record.appendChild(el("div"));
    row.append(el("dt", "", label), el("dd", "", value));
  });
  hero(el("h3", "", "Confirm your details"), el("p", "", "Please check your details before you begin."), record);
  $("composer").hidden = true;
  chips.classList.add("actions");
  chip("Edit details", () => { intake.step = "name"; showIntake(); });
  chip("Confirm and start", startVisit, "primary");
}

async function startVisit() {
  await run(() => api("/api/session", { method: "POST", body: { name: intake.name, dob: intake.dob } }));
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
  const waiting = [];
  // A typed answer may be checked before the next question, so show it straight away.
  if (question.type === "text" && payload.text) {
    waiting.push(bubble("me", payload.text, "new"), bubble("bot", "", "typing"));
    waiting[1].append(el("i"), el("i"), el("i"));
    scrollDown();
  }
  await run(() => api(`/api/session/${state.session_id}/answer`, {
    method: "POST",
    body: { question_id: question.id, follow_up: Boolean(question.follow_up), ...payload },
  }));
  waiting.forEach((node) => node.remove());
}

async function render(next) {
  const moved = !state || state.history.length < next.history.length;
  if (state && next.error && state.question?.id === next.question?.id) {
    state = next;
    $("crisis").hidden = !next.crisis;
    errorBox.textContent = next.error;
    return;
  }
  state = next;
  sessionStorage.setItem("visit", state.session_id);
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

  state.history.forEach((item) => {
    if (item.intro) bubble("bot", item.intro, "intro");
    bubble("bot", item.question);
    bubble("me", item.answer);
  });

  if (moved && chat.lastElementChild?.classList.contains("me")) {
    chat.lastElementChild.classList.add("new");
    const typing = bubble("bot", "", "typing");
    typing.append(el("i"), el("i"), el("i"));
    scrollDown();
    await new Promise((resolve) => setTimeout(resolve, 350));
    typing.remove();
  }

  if (state.resumed) bubble("bot", "Continuing from your last answer.", "new");
  if (state.question) renderQuestion(state.question);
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

function renderQuestion(q) {
  if (q.intro) bubble("bot", q.intro, "intro new");
  if (q.follow_up) {  // keep the first reply on screen above the follow-up
    bubble("bot", q.asked);
    bubble("me", q.said);
  }
  const message = bubble("bot", q.text, "current new");
  speak([q.intro, q.text, q.options.join(". ")].filter(Boolean).join(" "));

  if (q.type === "single" || q.type === "multi") {
    const input = textInput("Or type your answer");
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
    submit = () => {
      if (input.value.trim()) send({ text: input.value });
      else if (selected.size) send({ choices: [...selected] });
    };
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
  scrollDown();
  requestAnimationFrame(scrollDown);
}

function renderDone(first) {
  document.querySelector("footer").hidden = true;
  chat.replaceChildren();  // the finished answers are not left on screen
  const panel = hero(el("h3", "", `Thank you, ${first}.`), el("p", "", "Your responses have been submitted to your care team."));
  panel.insertAdjacentHTML("afterbegin", '<svg class="tick" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 12.5 9.5 18 20 6.5"/></svg>');
  speak(panel.textContent);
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
  if (state) api(`/api/session/${state.session_id}`, { method: "DELETE" }).catch(() => {});
  sessionStorage.removeItem("visit");
  state = null;
  intake = { step: "name", name: "", dob: "" };
  setLargeText(false);
  setReadAloud(false);
  showIntake();
}

$("composer").onsubmit = (event) => { event.preventDefault(); if (!busy) submit(); };
$("back").onclick = () => run(() => api(`/api/session/${state.session_id}/back`, { method: "POST" }));
$("textSize").onclick = () => { setLargeText(!document.body.classList.contains("large")); scrollDown(); };

(async () => {
  const saved = sessionStorage.getItem("visit");
  if (saved) {
    try { return await render(await api(`/api/session/${saved}`)); }
    catch { sessionStorage.removeItem("visit"); }
  }
  showIntake();
})();
