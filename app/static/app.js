/* The interview: talks to the API, decides what to show, and hands plain data to UI (ui.js).
   Clinical logic (questions, branching, scoring, escalation flags) stays on the server. */
const $ = (id) => document.getElementById(id);
const scroller = $("scroller"), chat = $("chat"), chips = $("chips"), field = $("field"), notice = $("notice"), composer = $("composer"), panel = $("panel");
const calm = matchMedia("(prefers-reduced-motion: reduce)");
const MONTHS = ["January", "February", "March", "April", "May", "June", "July",
  "August", "September", "October", "November", "December"];

let state = null;          // server state once the visit has started
let intake = { step: "name", name: "", dob: "" };
let busy = false;
let submit = () => {};     // what Continue does for the current step
let finishTimer;           // clears the finished screen if nobody presses Finish
let restore = null;        // the answer removed by Back, offered again on the question
let intakeShown = false;   // the thread still shows the name and birth date conversation
let renderSeq = 0;         // a newer screen replaces one still waiting for Mia's "typing" pause

/* voice interview */
let interview = false;     // Mia speaks each question and listens for the answer
let stage = null;          // Mia's status line and the words heard
let unconfirmed = "";      // a spoken written answer waiting for "yes"
let waiting = null;        // a visit behind the Continue button, not yet on screen
let suggested = null;      // the choice she thinks she misheard, waiting for "yes"
let answeredAloud = false; // so the screen can show what was recorded
let misses = 0;            // replies to this question that weren't understood
let lastChoices = "";      // the choices last read out, so a repeated scale isn't read every time
let silences = 0;          // quiet spells on this question
let byHand = false;        // the patient started tapping or typing an answer, so Mia doesn't listen over it
let lastNotice = { text: "", kind: "" };
let view = sessionStorage.getItem("view") === "chat" ? "chat" : "video";  // Mia on screen, or the chat

const el = UI.el;

/* The thread follows the newest message, unless the patient has scrolled up to reread. */
let pinned = true;
scroller.addEventListener("scroll", () => {
  pinned = scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight < 80;
}, { passive: true });
function scrollDown(smooth = false) {
  pinned = true;
  scroller.scrollTo({ top: scroller.scrollHeight, behavior: smooth && !calm.matches ? "smooth" : "auto" });
}
new ResizeObserver(() => { if (pinned) scroller.scrollTop = scroller.scrollHeight; }).observe(chat);
new ResizeObserver(() => { if (pinned) scroller.scrollTop = scroller.scrollHeight; }).observe(scroller);

/** Messages already on screen do not animate again when the thread is rebuilt. */
const still = () => [...chat.children].forEach((node) => { node.style.animation = "none"; });
/** Only the newest question carries the id that focus and screen readers use. */
function retire() {
  const old = chat.querySelector("#question");
  old?.removeAttribute("id");
  old?.removeAttribute("tabindex");
}
const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/* ---------- the shell ---------- */

$("mark").appendChild(UI.presence());
UI.withIcon($("back"), "back");
$("crisisIcon").appendChild(UI.icon("alert", "icon"));

/** A message under the answers. The line is always there, so nothing moves when it fills. */
function notify(text, kind = "error") {
  lastNotice = { text, kind: text ? kind : "" };
  notice.className = `notice ${text ? kind : ""}`.trim();
  notice.replaceChildren();
  if (!text) return;
  if (kind === "error") notice.appendChild(UI.icon("alert", "icon"));
  notice.appendChild(el("span", "", text));
}

function setBusy(on) {
  panel.setAttribute("aria-busy", on);
  panel.querySelectorAll("button, input, select, textarea").forEach((control) => { control.disabled = on; });
}

/** Moves screen readers and keyboards to the new question, without scrolling the page. */
function focusQuestion() {
  const input = field.querySelector("input, textarea");
  if (input && matchMedia("(pointer: fine)").matches) input.focus();
  else chat.querySelector("#question")?.focus({ preventScroll: true });
}

function clearComposer() {
  chips.replaceChildren();
  chips.className = "options";
  field.replaceChildren();
  composer.classList.remove("stacked");
  $("voice").replaceChildren();
  stage = null;
  notify("");
  submit = () => {};
  setSend("label");
  $("send").disabled = false;  // it may have been disabled while Mia was typing
  panel.classList.remove("waiting");
  panel.setAttribute("aria-busy", "false");
  panel.hidden = false;
  composer.hidden = false;
}

/** Continue is a round send arrow beside a text box ("icon"), or a wide labelled button ("label"). */
function setSend(mode, label = "Continue") {
  const send = $("send");
  send.hidden = false;
  send.classList.toggle("wide", mode === "label");
  if (mode === "icon") {
    send.replaceChildren(UI.icon("send"));
    send.setAttribute("aria-label", "Send answer");
  } else {
    send.textContent = label;
    send.removeAttribute("aria-label");
  }
}

/** "video" is Mia speaking and listening; "chat" is the whole conversation, quiet. */
function setView(next) {
  view = next;
  sessionStorage.setItem("view", view);
  document.querySelector(".app").dataset.view = view;
  $("viewToggle").replaceChildren(UI.icon(view === "video" ? "chat" : "video"), el("span", "", view === "video" ? "Chat" : "Video"));
  $("viewToggle").setAttribute("aria-label", view === "video" ? "Switch to chat" : "Switch to video");
  scrollDown();
}
setView(view);

/** Header and banners for a screen that is not a question. */
function resetChrome() {
  $("meter").hidden = $("crisis").hidden = $("back").hidden = true;
  $("progressLabel").textContent = "Annual Wellness Visit";
  $("sectionName").textContent = "";
  document.body.classList.remove("interview");
}

/** A button in the answers area (for screens with no question to answer). */
function action(label, onClick, kind = "primary") {
  const button = el("button", `btn ${kind}`, label);
  button.type = "button";
  button.onclick = onClick;
  chips.appendChild(button);
  return button;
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

/** Mia says something and offers buttons. With `append` it continues the conversation on screen. */
function message(title, lines, hint = "", append = false) {
  clearComposer();
  if (append) { still(); retire(); }
  else { chat.replaceChildren(); resetChrome(); intakeShown = false; }
  const { root } = UI.ask(title, { lead: lines, hint, leadAfter: true });
  chat.appendChild(root);
  composer.hidden = true;
  $("send").hidden = true;  // these screens have their own buttons
  scrollDown(true);
  return root;
}

/* ---------- name and date of birth (required) ---------- */
const GREETING = "Hello, I'm Nurse Mia.";
const prettyDob = () => { const [y, m, d] = intake.dob.split("-"); return `${MONTHS[m - 1]} ${+d}, ${y}`; };

/** The conversation so far, rebuilt for the current step: each answer stays on screen as a reply. */
function showIntake() {
  clearComposer();
  chat.replaceChildren();
  resetChrome();
  intakeShown = true;
  const first = intake.name.split(" ")[0];
  const earlier = (...nodes) => { chat.append(...nodes); still(); };

  if (intake.step === "name") {
    const { root } = UI.ask("What is your full name?", { lead: [GREETING] });
    chat.appendChild(root);
    setSend("icon");
    const input = UI.textBox({ label: "Full name", placeholder: "Type your full name", kind: "line", value: intake.name, maxLength: 80 });
    input.autocapitalize = "words";
    input.spellcheck = false;
    field.appendChild(input);
    submit = () => {
      let name = input.value.trim().replace(/\s+/g, " ");
      if (name === name.toLowerCase() || name === name.toUpperCase()) {
        name = name.toLowerCase().replace(/(^|[\s'-])\p{L}/gu, (letter) => letter.toUpperCase());
      }
      if (name.length < 2 || !/\p{L}/u.test(name) || /\d/.test(name)) {
        input.setAttribute("aria-invalid", "true");
        notify("Enter your full name using letters.");
        input.focus();
        return;
      }
      intake = { ...intake, name, step: "dob" };
      showIntake();
    };
    input.addEventListener("input", () => { input.removeAttribute("aria-invalid"); if (lastNotice.kind === "error") notify(""); });
    enterToSend(input);
  } else if (intake.step === "dob") {
    earlier(UI.say([GREETING, "What is your full name?"]).root, UI.reply(intake.name));
    const { root } = UI.ask("What is your date of birth?", { lead: [`Nice to meet you, ${first}.`] });
    chat.appendChild(root);
    showDobPicker();
  } else {
    earlier(
      UI.say([GREETING, "What is your full name?"]).root, UI.reply(intake.name),
      UI.say([`Nice to meet you, ${first}.`, "What is your date of birth?"]).root, UI.reply(prettyDob()),
    );
    showConfirm();
  }
  focusQuestion();
  scrollDown(true);
  speakIntake();
}

/* In the video view Mia asks for these aloud, and the patient can answer by speaking or typing. */
const INTAKE_ASKS = { name: "What is your full name?", dob: "What is your date of birth?", confirm: "Is that right?" };
let offered = "";  // a name she heard, waiting for "yes"

function speakIntake() {
  if (view !== "video" || !Voice.available() || !Voice.micOn()) return;
  const thanks = offered && !byHand && intake.step === "dob" ? "Thank you. " : "";  // she checked the name
  offered = "";
  byHand = false;
  silences = 0;
  buildStage();
  askAloud(intake.step === "confirm" ? `Your date of birth is ${prettyDob()}. Is that right?` : thanks + INTAKE_ASKS[intake.step]);
}

async function askAloud(text) {
  const current = stage;
  if (!current) return;
  if (text) setPhase("speaking", "Mia is speaking…");
  let words;
  try {
    words = await Voice.converse(null, text, {
      ...onStage(),
      barge: true,
      quiet: () => { silences += 1; if (silences === 2) askAloud("Take your time. I'm listening."); },
      guess: false,  // names and dates have pauses in them
    });
  } catch {
    if (stage === current) setPhase("idle", "I couldn't hear that. Please type it.");
    return;
  }
  if (stage !== current) return;  // the screen has moved on
  if (byHand) return setPhase("idle", "Tap or type your answer.");
  if (words === null) return;
  if (words) intakeHeard(words);
  else askAloud("");  // only noise
}

async function intakeHeard(words) {
  const current = stage;
  stage.heard.textContent = `You said: “${words}”`;
  setPhase("thinking", "One moment…");
  const said = words.toLowerCase().replace(/[.!?,]/g, "").trim();
  if (REPEAT.test(said)) return askAloud(INTAKE_ASKS[intake.step]);
  if (ASKING.test(words.trim())) return askAloud("Please ask a staff member.");
  if (intake.step === "confirm") {
    if (YES.test(said)) return begin(true, createVisit);
    if (NO.test(said)) { intake.step = "dob"; return showIntake(); }  // the name was already confirmed
    return askAloud("Sorry, I didn't catch that.");
  }
  const input = field.querySelector("input");
  if (offered && YES.test(said)) { input.value = offered; return submit(); }
  if (offered && NO.test(said)) {
    offered = input.value = "";
    return askAloud("Sorry, I didn't catch that.");
  }
  let value = null;
  try {
    value = (await api("/api/intake/read", { method: "POST", body: { field: intake.step, text: words } })).value;
  } catch { /* asked again below */ }
  if (stage !== current || byHand) return;
  if (!value) return askAloud("Sorry, I didn't catch that.");
  if (intake.step === "dob") {
    intake = { ...intake, dob: value, step: "confirm" };
    return showIntake();  // shown with the name, and she asks if it is right
  }
  offered = input.value = value;
  askAloud(`Did you say ${value}? Is that right?`);
}

/** Enter sends a written answer; Shift+Enter starts a new line. */
function enterToSend(input) {
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      composer.requestSubmit();
    }
  });
}

function showDobPicker() {
  composer.classList.add("stacked");
  setSend("label");
  const pad = (n) => String(n).padStart(2, "0");
  const thisYear = new Date().getFullYear();
  const month = UI.select("Month", MONTHS.map((m, i) => [pad(i + 1), m]));
  const day = UI.select("Day", Array.from({ length: 31 }, (_, i) => [pad(i + 1), i + 1]));
  const year = UI.textBox({ label: "Year", placeholder: "Year", kind: "number", maxLength: 4 });
  year.inputMode = "numeric";
  field.append(month, day, year);
  if (intake.dob) {
    const [y, m, d] = intake.dob.split("-");
    [year.value, month.value, day.value] = [y, m, d];
  }
  enterToSend(year);

  submit = () => {
    const bad = (text, control) => { notify(text); control.focus(); };
    if (!month.value) return bad("Choose the month you were born.", month);
    if (!day.value) return bad("Choose the day you were born.", day);
    if (!/^\d{4}$/.test(year.value.trim())) return bad("Enter your birth year, for example 1950.", year);
    const date = new Date(+year.value, month.value - 1, +day.value);
    if (date.getDate() !== +day.value || date > new Date() || +year.value < thisYear - 120) {
      return bad("That date doesn't look right. Please check it.", day);
    }
    intake = { ...intake, dob: `${year.value.trim()}-${month.value}-${day.value}`, step: "confirm" };
    showIntake();
  };
}

function showConfirm() {
  const first = intake.name.split(" ")[0];
  const { root } = UI.ask("Please check your details.", { lead: [`Thank you, ${first}.`] });
  root.querySelector(".stack").appendChild(UI.detailsCard([["Name", intake.name], ["Date of birth", prettyDob()]]));
  chat.appendChild(root);
  composer.hidden = true;
  $("send").hidden = true;  // these buttons are the answers
  const edit = () => { intake.step = "name"; showIntake(); };
  action("Start interview", () => begin(view === "video" && Voice.available(), createVisit));
  action("Edit details", edit, "quiet");
}

const createVisit = () => run(() => api("/api/session", { method: "POST", body: { name: intake.name, dob: intake.dob } }));

/* ---------- starting ---------- */

const MIC_OFF = "The microphone is off, so please tap or type your answers.";

/** The first screen. The tap also lets the browser play sound later. */
function showStart() {
  intakeShown = false;
  message(GREETING, ["Annual Wellness Visit"]);
  action("Start", start);
}

/** Asks for the microphone if it is needed. If it is refused the visit carries on as a chat. */
async function allowMicrophone(append) {
  if (Voice.micOn()) return true;
  message("Allow your microphone", ["Choose Allow when your browser asks."], "", append);
  try {
    await Voice.enable();
    return true;
  } catch {
    setView("chat");
    return false;
  }
}

async function start() {
  Voice.unlock();  // while the tap still counts
  const refused = view === "video" && Voice.available() && !(await allowMicrophone(false));
  showIntake();
  if (refused) notify(MIC_OFF, "info");
}

/** Starts or continues a visit. */
async function begin(aloud, open) {
  Voice.unlock();  // while the tap still counts
  const refused = aloud && !(await allowMicrophone(true));
  interview = aloud && !refused;
  lastChoices = "";
  sessionStorage.setItem("voice", interview ? "1" : "");
  await open();
  if (refused) notify(MIC_OFF, "info");
}

/** After a reload, browsers need one tap before they will play sound again. */
function showContinue(visit) {
  clearComposer();  // only Mia and the button: there is nothing to say yet
  chat.replaceChildren();
  resetChrome();
  intakeShown = false;
  composer.hidden = true;
  $("send").hidden = true;
  waiting = visit;
  action("Continue", () => begin(view === "video" && Voice.available(), () => render(visit)));
}

/* ---------- voice interview ---------- */
function setPhase(phase, text = "") {
  if (!stage) return;
  stage.root.className = `voice ${phase}`;
  stage.root.style.removeProperty("--level");
  stage.status.textContent = text;
}
const showLevel = (level) => stage?.root.style.setProperty("--level", level.toFixed(2));
/** What the status line shows while she speaks and listens. */
const onStage = () => ({
  level: showLevel,
  ignore: () => byHand,
  speaking: () => setPhase("speaking", "Mia is speaking…"),
  listening: () => setPhase("listening", "Listening…"),
  speech: () => setPhase("listening", "I'm hearing you…"),
  thinking: () => setPhase("thinking", "One moment…"),
});

function buildStage() {
  stage = UI.voiceStage();
  $("voice").replaceChildren(stage.root);
}

/** What Mia says for a question. Choices are read when they change, or on request. */
function questionSpeech(q, again) {
  const choices = again || q.say_choices !== lastChoices ? q.say_choices : "";
  lastChoices = q.say_choices;
  return [q.say, choices].filter(Boolean).join(" ");
}

/** Mia says something (or nothing) while listening for the reply. */
async function mia(text, { barge = true } = {}) {
  const current = stage;
  if (!current) return;
  if (text) {
    setPhase("speaking", "Mia is speaking…");
    Voice.prefetch(state.session_id, text);
  }
  let words;
  try {
    words = await Voice.converse(state.session_id, text, {
      ...onStage(),
      barge,
      quiet: () => { silences += 1; if (silences === 2) mia("Take your time. I'm listening."); },
      guess: state.question.type !== "text",  // names and medicines pause too often to guess early
    });
  } catch {
    if (!Voice.micOn()) return setPhase("idle", "The microphone stopped. Please reload the page.");
    setPhase("idle", "I couldn't hear that. Trying again…");
    setTimeout(() => { if (stage === current && interview) mia(""); }, 2000);
    return;
  }
  if (byHand && stage === current) return setPhase("idle", "Tap or type your answer.");  // typed meanwhile
  if (words === null) return;  // something else took over
  if (words) heard(words);
  else mia("");  // only noise
}

// The patient is asking Mia something. She only asks the set questions.
const ASKING = /^(what|why|how|who|when|where|can|could|do|does|is|are)\b.*\?$|\b(what does (that|this|it) mean|what do you mean|i don'?t understand|i do not understand|can you explain)\b/i;

// Every word has to belong to a yes (or a no), so "yes, but..." or a new answer is not taken for one.
const YES = /^(?=.*\b(yes|yeah|yep|yup|ya|yah|correct|right|sure|send|it is|that['’]?s it)\b)((yes|yeah|yep|yup|ya|yah|correct|right|sure|send|ok|okay|that['’]?s|that|it['’]?s|it|is|very|good|absolutely|please)\b\s*)+$/;
const NO = /^(?=.*\b(no|nope|nah|not|wrong|incorrect|try again)\b)((no|nope|nah|not|wrong|incorrect|that['’]?s|that|it['’]?s|it|is|right|correct|try|again)\b\s*)+$/;
const SAY_AGAIN = "Please say it again, or tap an answer.";
const REPEAT = /^((can you |could you )?(repeat|repeat that|repeat the question|say that again)|pardon)$/;

function heard(words) {
  stage.heard.textContent = `You said: “${words}”`;
  setPhase("thinking", "One moment…");
  const said = words.toLowerCase().replace(/[.!?,]/g, "").trim();
  if (/^(go back|previous question)$/.test(said)) return $("back").hidden ? mia("This is the first question.") : $("back").click();
  if (REPEAT.test(said)) {
    return mia(questionSpeech(state.question, true));
  }
  if (ASKING.test(words.trim())) return mia("Please ask a staff member.");
  if (suggested !== null) {
    const choice = suggested;
    suggested = null;
    if (YES.test(said)) { answeredAloud = true; return send({ choices: [choice] }); }
    if (NO.test(said)) { notify(SAY_AGAIN, "info"); return mia("Sorry, I didn't catch that."); }
  }
  if (state.question.type !== "text") {
    answeredAloud = true;
    return send({ text: words, spoken: true });
  }
  // Written answers are checked first: names and medicines are easy to mishear.
  const input = field.querySelector("input, textarea");
  if (unconfirmed && YES.test(said)) {
    answeredAloud = true;
    return send({ text: input.value.trim() || unconfirmed });
  }
  if (unconfirmed && NO.test(said)) {
    unconfirmed = input.value = "";
    return mia("Sorry, I didn't catch that.");
  }
  unconfirmed = input.value = words.slice(0, 500);
  input.dispatchEvent(new Event("input"));
  // read back to them; a very long reply is only shown
  mia(unconfirmed.length <= 200 ? `You said: ${unconfirmed.replace(/[.?!\s]+$/, "")}. Is that right?` : "Is that right?");
}

/* ---------- sending answers ---------- */
async function run(request, label = "") {
  if (busy) return;
  busy = true;
  notify(label, "info");
  setBusy(true);
  let next = null;
  try {
    next = await request();
  } catch (error) {
    if (error.status === 404 && state) { reset(); notify(error.message); }
    else if (error.status === 409 && state) next = await api(`/api/session/${state.session_id}`);
    else notify(error.message || "Connection problem. Please try again.");
  }
  busy = false;
  setBusy(false);
  if (next) await render(next);
}

async function send(payload, row = null) {
  if (busy) return;
  const question = state.question;
  // Mark the chosen row at once, so a tap never seems ignored while it is being saved.
  row?.classList.add("loading");
  row?.setAttribute("aria-pressed", "true");
  await run(() => api(`/api/session/${state.session_id}/answer`, {
    method: "POST",
    body: { question_id: question.id, follow_up: Boolean(question.follow_up), ...payload },
  }), "Saving…");
  row?.classList.remove("loading");
  row?.setAttribute("aria-pressed", "false");
  // Still on the same question with a message: the spoken reply wasn't understood.
  if (interview && payload.spoken && state?.question?.id === question.id && lastNotice.kind === "error") {
    answeredAloud = false;
    misses += 1;
    if (state.guess != null) {  // it sounded like one of the choices: ask, don't assume
      suggested = state.guess;
      const meant = `Did you mean “${state.question.options[suggested]}”? Say yes or no.`;
      notify(meant, "info");
      return mia(`Did you say ${state.question.options[suggested]}? Is that right?`);
    }
    // A message with no clip stays on screen, and she says the usual one.
    const reason = window.Avatar?.knows(lastNotice.text) === false ? "Sorry, I didn't catch that." : lastNotice.text;
    // Not understood is nobody's mistake: say what to do next, without the red warning.
    if (lastNotice.text === "Sorry, I didn't catch that.") notify(SAY_AGAIN, "info");
    else if (lastNotice.text === "Please say just one number.") notify(lastNotice.text, "info");
    if (misses <= 2) mia(`${reason} ${question.say_choices}`);
    else mia("");  // keep listening without repeating ourselves
  }
}

/* ---------- showing the visit ---------- */
/** Mia's "typing" pause before a question. None for the voice interview or reduced motion. */
const typingTime = (text) => (view === "video" || interview || calm.matches ? 0 : Math.min(400 + text.length * 5, 800));

async function render(next) {
  waiting = null;
  if (state && next.error && state.question?.id === next.question?.id) {
    state = next;
    $("crisis").hidden = !next.crisis;
    notify(next.error);
    return;
  }
  const seq = ++renderSeq;
  const before = state;
  const moved = Boolean(before) && next.history.length > before.history.length;
  const q = next.question;
  // The first reply stays above its follow-up; the same question is asked again with more to say.
  const followUp = Boolean(before?.question) && !moved && q?.follow_up && !before.question.follow_up && q.id === before.question.id;
  const fromIntake = !before && intakeShown && next.history.length === 0;
  const advance = Boolean(q) && ((moved && next.history.length === before.history.length + 1) || followUp || fromIntake);
  const earlier = restore && next.history.length < restore.count ? restore.answer : null;
  restore = null;
  state = next;
  sessionStorage.setItem("visit", state.session_id);
  if (interview) Voice.stop();
  const checked = misses > 0 || Boolean(unconfirmed);  // she had to ask again, or ask if it was right
  unconfirmed = "";
  suggested = null;
  misses = 0;
  silences = 0;
  byHand = false;

  const first = state.patient.name.split(" ")[0];
  $("crisis").hidden = !state.crisis;
  $("back").hidden = state.history.length === 0 && !q?.follow_up;
  renderProgress();
  document.body.classList.toggle("interview", interview && Boolean(q));

  // Said before the next question: the safety message first.
  const spoken = [];
  if (state.crisis && !before?.crisis) {
    spoken.push("You're not alone. Please tell a staff member now. You can also call or text 9 8 8.");
  }
  let recorded = "";
  if (moved && answeredAloud) recorded = state.history[state.history.length - 1].answer;  // shown, not read back
  // Thanks only after that extra step: said after every answer it sounds mechanical.
  if (moved && answeredAloud && checked && !spoken.length) spoken.push("Thank you.");
  answeredAloud = false;

  if (!q) {
    clearComposer();
    intakeShown = false;
    return renderDone(first);
  }

  if (advance) {
    // The conversation carries on: their reply, then Mia "types", then her question.
    panel.classList.add("waiting");  // the old answers stay until the new ones are ready
    setBusy(true);
    retire();
    still();
    if (followUp) chat.appendChild(UI.reply(q.said));
    else if (moved) {
      let said = next.history[next.history.length - 1].answer;
      if (before.question?.follow_up) said = said.slice(before.question.said.length + 2);  // "first reply; this reply"
      chat.appendChild(UI.reply(said));
    }
    if (q.intro && !followUp) chat.appendChild(UI.sectionMark(q.intro));
    const dots = chat.appendChild(UI.typing());
    scrollDown(true);
    await pause(typingTime(q.text));
    dots.remove();
    if (seq !== renderSeq) return;  // something newer took over while Mia was typing
    clearComposer();
    renderQuestion(q, spoken.join(" "), recorded, earlier);
  } else {
    clearComposer();
    intakeShown = false;
    chat.replaceChildren();
    next.history.forEach((turn) => {
      if (turn.intro) chat.appendChild(UI.sectionMark(turn.intro));
      chat.appendChild(UI.turn(turn.question, turn.answer));
    });
    if (q.intro) chat.appendChild(UI.sectionMark(q.intro));
    if (q.follow_up) chat.appendChild(UI.turn(q.asked, q.said));  // the first reply stays above the follow-up
    still();  // only the new question animates
    renderQuestion(q, spoken.join(" "), recorded, earlier);
  }
  intakeShown = false;
}

function renderProgress() {
  const total = state.modules.length;
  const current = state.question ? state.question.module : total;
  const label = state.question ? `Section ${current + 1} of ${total}` : "Complete";
  const bar = $("meter");
  bar.firstElementChild.style.setProperty("--p", `${state.progress}%`);
  bar.setAttribute("aria-valuenow", state.progress);
  bar.setAttribute("aria-valuetext", `${label}${state.question ? `, ${state.modules[current]}` : ""}`);
  bar.hidden = false;
  $("progressLabel").textContent = label;
  $("sectionName").textContent = state.question ? ` · ${state.modules[current]}` : "";
}

/** The previous answer as option positions, so Back can offer it again. */
function matchPrevious(q, answer) {
  if (q.type === "single") { const i = q.options.indexOf(answer); return i < 0 ? [] : [i]; }
  const found = [];
  let rest = answer;
  q.options.forEach((label, i) => {  // answers are stored in option order, joined by ", "
    if (rest === label || rest.startsWith(`${label}, `)) { found.push(i); rest = rest.slice(label.length + 2); }
  });
  return found;
}

/** Mia's question goes on the thread; the ways to answer it go in the tray below. */
function renderQuestion(q, spoken, recorded, earlier) {
  if (interview) {
    buildStage();
    if (recorded) stage.heard.textContent = `You said: ${recorded}`;
  }
  const { root } = UI.ask(q.text, {
    hint: q.type === "multi" ? q.hint : "",
  });
  chat.appendChild(root);

  if (q.type === "single" || q.type === "multi") {
    setSend("label");
    $("send").hidden = q.type === "single";  // a tap answers a single choice
    const list = UI.choices({
      options: q.options,
      multi: q.type === "multi",
      exclusive: q.exclusive,
      previous: earlier ? matchPrevious(q, earlier) : [],
      onSingle: (i, row) => send({ choices: [i] }, row),
      onChange: () => { if (lastNotice.kind === "error") notify(""); },
    });
    chips.appendChild(list.root);
    submit = () => {
      const chosen = list.values();
      if (chosen.length) send({ choices: chosen });
      else notify("Choose at least one answer to continue.");
    };
  } else {
    const number = q.type === "number";
    setSend("icon");
    const input = UI.textBox({
      placeholder: q.placeholder, kind: number ? "number" : "text", value: earlier || "",
    });
    field.appendChild(input);
    if (q.suggestions.length) {
      chips.appendChild(UI.suggestions(q.suggestions, (suggestion) => {
        // Numbers are one tap. Text suggestions fill the box so more can be added.
        if (number) return send({ text: suggestion });
        const current = input.value.trim();
        input.value = current ? `${current}, ${suggestion}` : suggestion;
        input.dispatchEvent(new Event("input"));
        input.focus();
      }));
    }
    input.addEventListener("input", () => { input.removeAttribute("aria-invalid"); if (lastNotice.kind === "error") notify(""); });
    enterToSend(input);
    submit = () => {
      const value = input.value.trim();
      if (!value) {
        input.setAttribute("aria-invalid", "true");
        notify(number ? "Enter a number to continue." : "Type an answer, or choose one of the suggestions.");
        input.focus();
      } else if (number && !/^\d*\.?\d+$/.test(value)) {
        input.setAttribute("aria-invalid", "true");
        notify("Enter just a number, for example 2.");
        input.focus();
      } else send({ text: value });
    };
  }
  // the safety message is heard to the end
  if (interview) mia([spoken, questionSpeech(q)].filter(Boolean).join(" "), { barge: !spoken.startsWith("You're") });
  scrollDown(true);
  requestAnimationFrame(() => { scrollDown(true); focusQuestion(); });
}

function renderDone(first) {
  panel.hidden = true;
  $("back").hidden = true;  // no way back into this patient's answers
  chat.replaceChildren();  // the finished answers are not left on screen
  const { root, heading } = UI.completion({ first, onFinish: reset });
  chat.appendChild(root);
  scrollDown();
  heading.focus({ preventScroll: true });
  Voice.releaseMic();  // nothing more to hear
  const safety = state.crisis ? "You're not alone. Please tell a staff member now. " : "";
  const closing = "Thank you. Your responses have been submitted to your care team.";
  if (interview) Voice.say(state.session_id, safety + closing).catch(() => {});
  // The next patient must not see this visit. A refresh now starts fresh, and so does Finish.
  // The screen also clears itself after a long while, except when crisis numbers are showing.
  sessionStorage.removeItem("visit");
  if (!state.crisis) finishTimer = setTimeout(reset, 5 * 60 * 1000);
}

/* ---------- phone keyboards ---------- */
// iOS does not shrink the page when the keyboard opens, so size the app to the visible area.
if (window.visualViewport) {
  const fit = () => {
    if (visualViewport.scale > 1.05) return;  // the patient is pinch-zooming
    const root = document.documentElement;
    root.style.setProperty("--app-height", `${visualViewport.height}px`);
    root.classList.toggle("keyboard-open", window.innerHeight - visualViewport.height > 150);
    window.scrollTo(0, 0);
    scrollDown();
  };
  visualViewport.addEventListener("resize", fit);
  fit();
}

/* ---------- controls ---------- */
function endLocalVisit() {
  clearTimeout(finishTimer);
  Voice.release();
  sessionStorage.removeItem("voice");
  sessionStorage.removeItem("visit");
  setView("video");
  interview = false;
  restore = null;
  state = null;
  waiting = null;
  intake = { step: "name", name: "", dob: "" };
}

/** Starts again for the next patient and forgets this visit on the server. */
function reset() {
  if (state) api(`/api/session/${state.session_id}`, { method: "DELETE" }).catch(() => {});
  endLocalVisit();
  showStart();
}

composer.onsubmit = (event) => { event.preventDefault(); if (!busy) submit(); };
$("back").onclick = () => {
  if (busy) return;
  Voice.stop();
  // Back removes the last answer; keep it so it can be offered again. A pending follow-up changes nothing stored.
  const last = state.history[state.history.length - 1];
  restore = state.question?.follow_up || !last ? null : { answer: last.answer, count: state.history.length };
  run(() => api(`/api/session/${state.session_id}/back`, { method: "POST" }));
};
$("viewToggle").onclick = async () => {
  if (busy) return;
  const asking = Boolean(state?.question);
  if (view === "video") {
    setView("chat");
    interview = false;
      Voice.release();  // the chat is quiet, and the microphone is off
    if (intakeShown) { $("voice").replaceChildren(); stage = null; }
    if (waiting) {
      sessionStorage.setItem("voice", "");
      return render(waiting);
    }
  } else {
    setView("video");
    if ((asking || intakeShown) && Voice.available()) {
      Voice.unlock();
      try {
        await Voice.enable();
        interview = asking;
      } catch {
        setView("chat");
        notify(MIC_OFF, "info");
        return;
      }
    }
  }
  if (!asking) {
    if (intakeShown) speakIntake();
    return;
  }
  sessionStorage.setItem("voice", interview ? "1" : "");
  lastChoices = "";
  render({ ...state, error: null });
};

// Tapping never cuts Mia off mid-sentence; only sending an answer or going back does. Once the patient
// answers by hand she stops listening, so background sound can't overwrite what they typed or ticked.
function answeringByHand() {
  if (!stage) return;
  byHand = true;
  if (!stage.root.classList.contains("listening")) return;  // still speaking: she finishes first
  Voice.stop();
  setPhase("idle", "Tap or type your answer.");
}
chips.addEventListener("click", (event) => { if (event.target.closest("button")) answeringByHand(); }, true);
chips.addEventListener("change", answeringByHand);  // a ticked box
field.addEventListener("input", (event) => { if (event.isTrusted) answeringByHand(); });  // not words she heard
document.addEventListener("pointerdown", () => { if (stage) Voice.unlock(); });
document.addEventListener("visibilitychange", () => {
  if (!stage) return;
  if (document.hidden) { Voice.stop(); setPhase("idle"); }
  else if (state?.question) { Voice.unlock(); mia(questionSpeech(state.question, false)); }
  else if (intakeShown) { Voice.unlock(); speakIntake(); }
});

(async () => {
  await Voice.check();  // whether the server has Mia's voice
  const saved = sessionStorage.getItem("visit");
  if (saved) {
    try {
      const visit = await api(`/api/session/${saved}`);
      if (view === "video" && sessionStorage.getItem("voice") && visit.question && Voice.available()) {
        return showContinue(visit);
      }
      return await render(visit);
    } catch { sessionStorage.removeItem("visit"); }
  }
  showStart();
})();
