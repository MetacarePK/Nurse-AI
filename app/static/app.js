/* The interview: talks to the API, decides what to show, and hands plain data to UI (ui.js).
   Clinical logic (questions, branching, scoring, escalation flags) stays on the server. */
const $ = (id) => document.getElementById(id);
const scroller = $("scroller"), chat = $("chat"), chips = $("chips"), field = $("field"), notice = $("notice"), composer = $("composer"), panel = $("panel");
const calm = matchMedia("(prefers-reduced-motion: reduce)");
const MONTHS = (LANG === "es"
  ? "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre"
  : "January February March April May June July August September October November December").split(" ");
// A visit is kept per language, so opening the other page doesn't show this one's questions.
const VISIT = LANG === "es" ? "visit-es" : "visit";

// Each practice opens the app with its own link (/?practice=name), so its reports go to its own login.
const PRACTICE = new URLSearchParams(location.search).get("practice") || "";

let state = null;          // server state once the visit has started
let intake = { step: "name", name: "", dob: "" };
let busy = false;
let submit = () => {};     // what Continue does for the current step
let finishTimer;           // clears the finished screen if nobody presses Finish
const removed = new Map(); // answers taken back with Back, by question: still chosen when it comes round again
let intakeShown = false;   // the thread still shows the name and birth date conversation
let renderSeq = 0;         // a newer screen replaces one still waiting for Mia's "typing" pause

/* voice interview */
let interview = false;     // Mia speaks each question and listens for the answer
let stage = null;          // Mia's status line and the words heard
let unconfirmed = "";      // a spoken written answer waiting for "yes"
let waiting = null;        // a visit behind the Continue button, not yet on screen
let suggested = null;      // the choices she thinks were meant, waiting for "yes"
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
function setSend(mode, label = t("Continue")) {
  const send = $("send");
  send.hidden = false;
  send.classList.toggle("wide", mode === "label");
  if (mode === "icon") {
    send.replaceChildren(UI.icon("send"));
    send.setAttribute("aria-label", t("Send answer"));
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
  $("viewToggle").replaceChildren(UI.icon(view === "video" ? "chat" : "video"), el("span", "", t(view === "video" ? "Chat" : "Video")));
  $("viewToggle").setAttribute("aria-label", t(view === "video" ? "Switch to chat" : "Switch to video"));
  scrollDown();
}
setView(view);

/** Header and banners for a screen that is not a question. */
function resetChrome() {
  $("meter").hidden = $("crisis").hidden = $("back").hidden = true;
  $("progressLabel").textContent = t("Annual Wellness Visit");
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
    const error = new Error(fromServer(typeof data.detail === "string" ? data.detail : "Something went wrong. Please try again."));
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
const GREETING = t("Hello, I'm Nurse Mia.");
const prettyDob = () => {
  const [y, m, d] = intake.dob.split("-");
  return LANG === "es" ? `${+d} de ${MONTHS[m - 1]} de ${y}` : `${MONTHS[m - 1]} ${+d}, ${y}`;
};

/** The conversation so far, rebuilt for the current step: each answer stays on screen as a reply.
    With `typing`, the patient chose to correct something by hand, so Mia stays quiet. */
function showIntake(typing = false) {
  if (typing) Voice.stop();
  clearComposer();
  chat.replaceChildren();
  resetChrome();
  intakeShown = true;
  const first = intake.name.split(" ")[0];
  const earlier = (...nodes) => { chat.append(...nodes); still(); };

  if (intake.step === "name") {
    const { root } = UI.ask(t("What is your full name?"), { lead: [GREETING] });
    chat.appendChild(root);
    setSend("icon");
    const input = UI.textBox({ label: t("Full name"), placeholder: t("Type your full name"), kind: "line", value: intake.name, maxLength: 80 });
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
        notify(t("Enter your full name using letters."));
        input.focus();
        return;
      }
      intake = { ...intake, name, step: intake.dob ? "confirm" : "dob" };  // corrected: straight back
      showIntake();
    };
    input.addEventListener("input", () => { input.removeAttribute("aria-invalid"); if (lastNotice.kind === "error") notify(""); });
    enterToSend(input);
  } else if (intake.step === "dob") {
    earlier(UI.say([GREETING, t("What is your full name?")]).root, UI.reply(intake.name));
    const { root } = UI.ask(t("What is your date of birth?"), {
      lead: [t("Nice to meet you, {name}.", { name: first })], hint: t("Month, day, year. For example 03/14/1948"),
    });
    chat.appendChild(root);
    showDobBox();
  } else {
    earlier(
      UI.say([GREETING, t("What is your full name?")]).root, UI.reply(intake.name),
      UI.say([t("Nice to meet you, {name}.", { name: first }), t("What is your date of birth?")]).root, UI.reply(prettyDob()),
    );
    showConfirm();
  }
  focusQuestion();
  scrollDown(true);
  if (!typing) speakIntake();
}

/* In the video view Mia asks for these aloud, and the patient can answer by speaking or typing. */
const INTAKE_ASKS = { name: "What is your full name?", dob: "What is your date of birth?", confirm: "Is that right?" };
let offered = "";  // a name she heard, waiting for "yes"

function speakIntake() {
  if (view !== "video" || !Voice.available() || !Voice.micOn()) return;
  const thanks = offered && !byHand && intake.step === "dob" ? t("Thank you. ") : "";  // she checked the name
  offered = "";
  byHand = false;
  silences = 0;
  buildStage();
  askAloud(intake.step === "confirm" ? t("Your date of birth is {date}. Is that right?", { date: prettyDob() })
    : thanks + t(INTAKE_ASKS[intake.step]));
}

async function askAloud(text) {
  const current = stage;
  if (!current) return;
  if (text) setPhase("speaking", t("Mia is speaking…"));
  let words;
  try {
    words = await Voice.converse(null, text, {
      ...onStage(),
      listening: () => setPhase("listening", t(intake.step === "confirm" ? "Listening…" : "Listening… or type below")),
      barge: true,
      quiet: () => { silences += 1; if (silences === 2) askAloud(t("Take your time. I'm listening.")); },
      guess: false,  // names and dates have pauses in them
    });
  } catch {
    if (stage === current) setPhase("idle", t("I couldn't hear that. Please type it."));
    return;
  }
  if (stage !== current) return;  // the screen has moved on
  if (byHand) return setPhase("idle", t("Tap or type your answer."));
  if (words === null) return;
  if (words) intakeHeard(words);
  else askAloud("");  // only noise
}

async function intakeHeard(words) {
  const current = stage;
  stage.heard.textContent = t("You said: “{words}”", { words });
  setPhase("thinking", t("One moment…"));
  const said = fold(words.toLowerCase()).replace(/[.!?,]/g, "").trim();
  if (WORDS.repeat.test(said)) return askAloud(t(INTAKE_ASKS[intake.step]));
  if (WORDS.asking.test(fold(words.trim()))) return askAloud(t("Please ask a staff member."));
  if (intake.step === "confirm") {
    if (WORDS.yes.test(said)) return begin(true, createVisit);
    if (WORDS.no.test(said)) { intake.step = "dob"; return showIntake(); }  // the name was already confirmed
    return askAloud(t("Sorry, I didn't catch that."));
  }
  const input = field.querySelector("input");
  if (offered && WORDS.yes.test(said)) { input.value = offered; return submit(); }
  if (offered && WORDS.no.test(said)) {
    offered = input.value = "";
    return askAloud(t("Sorry, I didn't catch that."));
  }
  let value = null;
  try {
    value = (await api("/api/intake/read", { method: "POST", body: { field: intake.step, text: words, lang: LANG } })).value;
  } catch { /* asked again below */ }
  if (stage !== current || byHand) return;
  if (!value) return askAloud(t("Sorry, I didn't catch that."));
  if (intake.step === "dob") {
    intake = { ...intake, dob: value, step: "confirm" };
    return showIntake();  // shown with the name, and she asks if it is right
  }
  offered = input.value = value;
  askAloud(t("Did you say {words}? Is that right?", { words: value }));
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

/** Puts the slashes into a date as it is typed: a phone's number pad has none. */
function spaced(text) {
  const parts = [""];
  for (const key of text) {
    const i = parts.length - 1;
    if (/\d/.test(key)) {
      if (i < 2 && parts[i].length === 2) parts.push(key);
      else if (i < 2 || parts[i].length < 4) parts[i] += key;
      // No month starts with 2 to 9, and no day with 4 to 9, so that digit is the whole number.
      const last = parts.length - 1;
      if (parts[last].length === 1 && ((last === 0 && key > "1") || (last === 1 && key > "3"))) parts[last] = `0${key}`;
    } else if (i < 2 && parts[i]) {
      parts[i] = parts[i].padStart(2, "0");
      parts.push("");
    }
  }
  return parts.join("/");
}

/** One box for the whole date, typed with the number pad. */
function showDobBox() {
  setSend("icon");
  const [y, m, d] = intake.dob.split("-");
  const input = UI.textBox({
    label: t("Date of birth"), placeholder: t("MM/DD/YYYY"), kind: "line", value: intake.dob ? `${m}/${d}/${y}` : "",
    maxLength: 10,
  });
  input.inputMode = "numeric";
  input.addEventListener("input", (event) => {
    // Left alone while deleting, or a slash could never be rubbed out.
    if (!event.inputType?.startsWith("delete")) input.value = spaced(input.value);
    input.removeAttribute("aria-invalid");
    if (lastNotice.kind === "error") notify("");
  });
  field.appendChild(input);
  enterToSend(input);

  submit = () => {
    const bad = (text) => { input.setAttribute("aria-invalid", "true"); notify(text); input.focus(); };
    const typed = input.value.trim().match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})$/);
    if (!typed) return bad(t("Enter month, day and year, for example 03/14/1948."));
    const [, month, day, year] = typed;
    const date = new Date(+year, month - 1, +day);
    if (date.getMonth() !== month - 1 || date.getDate() !== +day || date > new Date()
        || +year < new Date().getFullYear() - 120) {
      return bad(t("That date doesn't look right. Please check it."));
    }
    intake = { ...intake, dob: `${year}-${month.padStart(2, "0")}-${day.padStart(2, "0")}`, step: "confirm" };
    showIntake();
  };
}

function showConfirm() {
  const first = intake.name.split(" ")[0];
  const { root } = UI.ask(t("Please check your details."), { lead: [t("Thank you, {name}.", { name: first })] });
  root.querySelector(".stack").appendChild(UI.detailsCard([[t("Name"), intake.name], [t("Date of birth"), prettyDob()]]));
  chat.appendChild(root);
  composer.hidden = true;
  $("send").hidden = true;  // these buttons are the answers
  const edit = (step) => {
    intake.step = step;
    showIntake(true);
    field.querySelector("input").focus();  // inside the tap, so a phone opens its keyboard
  };
  action(t("Start interview"), () => begin(view === "video" && Voice.available(), createVisit));
  action(t("Edit name"), () => edit("name"), "ghost half");
  action(t("Edit date of birth"), () => edit("dob"), "ghost half");
}

const createVisit = () => run(() => api("/api/session", {
  method: "POST", body: { name: intake.name, dob: intake.dob, practice: PRACTICE, lang: LANG },
}));

/* ---------- starting ---------- */

const MIC_OFF = t("The microphone is off, so please tap or type your answers.");

/** The first screen. The tap also lets the browser play sound later. */
function showStart() {
  intakeShown = false;
  message(GREETING, [t("Annual Wellness Visit")]);
  action(t("Start"), start);
}

/** Asks for the microphone if it is needed. If it is refused the visit carries on as a chat. */
async function allowMicrophone(append) {
  if (Voice.micOn()) return true;
  message(t("Allow your microphone"), [t("Choose Allow when your browser asks.")], "", append);
  try {
    await Voice.enable();
    return true;
  } catch {
    setView("chat");
    return false;
  }
}

/** Uses the whole of an Android tablet. An iPad will not allow typing in this mode: there, the page is
    added to the Home Screen instead. */
function fillScreen() {
  const tablet = matchMedia("(pointer: coarse) and (min-width: 600px) and (min-height: 600px)").matches;
  if (tablet && /Android/.test(navigator.userAgent) && !document.fullscreenElement) {
    document.documentElement.requestFullscreen?.().catch(() => {});
  }
}

async function start() {
  fillScreen();
  Voice.unlock();  // while the tap still counts
  const refused = view === "video" && Voice.available() && !(await allowMicrophone(false));
  showIntake();
  if (refused) notify(MIC_OFF, "info");
}

/** Starts or continues a visit. */
async function begin(aloud, open) {
  fillScreen();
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
  action(t("Continue"), () => begin(view === "video" && Voice.available(), () => render(visit)));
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
  speaking: () => setPhase("speaking", t("Mia is speaking…")),
  listening: () => setPhase("listening", t("Listening…")),
  speech: () => setPhase("listening", t("I'm hearing you…")),
  thinking: () => setPhase("thinking", t("One moment…")),
});

function buildStage() {
  stage = UI.voiceStage();
  $("voice").replaceChildren(stage.root);
}

/** Previous and next question, at the two ends of the listening line. Next does not skip: it saves the
    answer that is chosen or typed, or asks for one. */
function addSteps() {
  const step = (name, label, onClick) => {
    const button = el("button", `step ${name}`);
    button.type = "button";
    button.title = t(label);
    button.setAttribute("aria-label", t(label));
    button.appendChild(UI.icon(name));
    button.onclick = onClick;
    return button;
  };
  const back = step("back", "Go back one question", () => $("back").click());
  back.disabled = $("back").hidden;  // the first question
  stage.root.prepend(back);
  stage.root.append(step("next", "Next question", () => { if (!busy) submit(); }));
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
    setPhase("speaking", t("Mia is speaking…"));
    Voice.prefetch(state.session_id, text);
  }
  let words;
  let unsure = false;  // said over her, in words she was saying too
  try {
    words = await Voice.converse(state.session_id, text, {
      ...onStage(),
      barge,
      // Not while she is asking "is that right?": her own "yes" must never confirm anything.
      answers: (said) => suggested === null && optionSaid(said) !== null,
      unsure: () => { unsure = true; },
      quiet: () => { silences += 1; if (silences === 2) mia(t("Take your time. I'm listening.")); },
      guess: state.question.type !== "text",  // names and medicines pause too often to guess early
    });
  } catch {
    if (!Voice.micOn()) return setPhase("idle", t("The microphone stopped. Please reload the page."));
    setPhase("idle", t("I couldn't hear that. Trying again…"));
    setTimeout(() => { if (stage === current && interview) mia(""); }, 2000);
    return;
  }
  if (byHand && stage === current) return setPhase("idle", t("Tap or type your answer."));  // typed meanwhile
  if (words === null) return;  // something else took over
  if (words) heard(words, unsure);
  else mia("");  // only noise
}

const plain = (text) => fold(text.toLowerCase()).replace(/–/g, LANG === "es" ? " a " : " to ")
  .replace(/\+/g, LANG === "es" ? " o mas" : " or more")
  .replace(/[^a-z0-9' ]+/g, " ").trim().replace(/\s+/g, " ");

/** The option whose own words these are, or null. */
function optionSaid(words) {
  const said = plain(words).replace(/^(yeah|yep|yup)$/, "yes").replace(/^(nope|nah)$/, "no");
  const found = (state.question?.options || []).findIndex((label) => plain(label) === said);
  return found < 0 ? null : found;
}

/** Asks before recording what she is not sure of. */
function doYouMean(choices) {
  suggested = choices;
  const meant = choices.map((i) => state.question.options[i]).join(t(" and "));
  notify(t("Did you mean “{choice}”? Say yes or no.", { choice: meant }), "info");
  mia(t("Did you say {words}? Is that right?", { words: meant.replace(/[.?!;]/g, "") }));
}

const SAY_AGAIN = t("Please say it again, or tap an answer.");
const SAFETY = t("You're not alone. Please tell a staff member now. You can also call or text 9 8 8.");

/** For words that are not sent as an answer. True if they have just brought up the safety message. */
async function warned(words) {
  if (state.crisis) return false;  // already on screen
  try {
    const { crisis } = await api(`/api/session/${state.session_id}/said`, { method: "POST", body: { text: words } });
    if (!crisis) return false;
  } catch {
    return false;  // the interview carries on; sending the answer checks them again
  }
  state.crisis = true;
  $("crisis").hidden = false;
  return true;
}

async function heard(words, unsure = false) {
  stage.heard.textContent = t("You said: “{words}”", { words });
  setPhase("thinking", t("One moment…"));
  const said = fold(words.toLowerCase()).replace(/[.!?,]/g, "").trim();
  if (WORDS.back.test(said)) return $("back").hidden ? mia(t("This is the first question.")) : $("back").click();
  if (WORDS.repeat.test(said)) {
    return mia(questionSpeech(state.question, true));
  }
  const asking = WORDS.asking.test(fold(words.trim()));
  let warning = "";
  if (asking || state.question.type === "text") {
    const current = stage;
    if (await warned(words)) warning = `${SAFETY} `;
    if (stage !== current) return;  // the screen has moved on
  }
  if (asking) return mia(`${warning}${t("Please ask a staff member.")}`, { barge: !warning });
  if (suggested !== null) {
    const choices = suggested;
    suggested = null;
    if (WORDS.yes.test(said)) { answeredAloud = true; return send({ choices }); }
    if (WORDS.no.test(said)) { notify(SAY_AGAIN, "info"); return mia(t("Sorry, I didn't catch that.")); }
  }
  if (state.question.type !== "text") {
    if (unsure) return doYouMean([optionSaid(words)]);
    answeredAloud = true;
    return send({ text: words, spoken: true });
  }
  // Written answers are checked first: names and medicines are easy to mishear.
  const input = field.querySelector("input, textarea");
  if (unconfirmed && WORDS.yes.test(said)) {
    answeredAloud = true;
    return send({ text: input.value.trim() || unconfirmed });
  }
  if (unconfirmed && WORDS.no.test(said)) {
    unconfirmed = input.value = "";
    return mia(t("Sorry, I didn't catch that."));
  }
  unconfirmed = input.value = words.slice(0, 500);
  input.dispatchEvent(new Event("input"));
  // read back to them; a very long reply is only shown
  const readBack = unconfirmed.length <= 200
    ? t("You said: {words}. Is that right?", { words: unconfirmed.replace(/[.?!\s]+$/, "") }) : t("Is that right?");
  mia(`${warning}${readBack}`, { barge: !warning });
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
    else notify(error.message || t("Connection problem. Please try again."));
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
  }), t("Saving…"));
  row?.classList.remove("loading");
  row?.setAttribute("aria-pressed", "false");
  // Still on the same question with a message: the spoken reply wasn't understood.
  if (interview && payload.spoken && state?.question?.id === question.id && lastNotice.kind === "error") {
    answeredAloud = false;
    misses += 1;
    if (state.guess != null) return doYouMean([].concat(state.guess));  // ask, don't assume
    // A message with no clip stays on screen, and she says the usual one.
    const sorry = t("Sorry, I didn't catch that.");
    const reason = window.Avatar?.knows(lastNotice.text) === false ? sorry : lastNotice.text;
    // Not understood is nobody's mistake: say what to do next, without the red warning.
    if (lastNotice.text === sorry) notify(SAY_AGAIN, "info");
    else if (lastNotice.text === t("Please say just one number.")) notify(lastNotice.text, "info");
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
    notify(fromServer(next.error));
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
  const earlier = q ? removed.get(q.text) : null;
  state = next;
  sessionStorage.setItem(VISIT, state.session_id);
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
    spoken.push(SAFETY);
  }
  let recorded = "";
  if (moved && answeredAloud) recorded = state.history[state.history.length - 1].answer;  // shown, not read back
  // Thanks only after that extra step: said after every answer it sounds mechanical.
  if (moved && answeredAloud && checked && !spoken.length) spoken.push(t("Thank you."));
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
  const label = state.question ? t("Section {n} of {total}", { n: current + 1, total }) : t("Complete");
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
    addSteps();
    if (recorded) stage.heard.textContent = t("You said: {words}", { words: recorded });
  }
  const { root } = UI.ask(q.text, {
    hint: q.type === "multi" ? q.hint : "",
  });
  chat.appendChild(root);

  if (q.type === "single" || q.type === "multi") {
    setSend("label");
    const previous = earlier ? matchPrevious(q, earlier) : [];
    // A tap answers a single choice. One already answered is kept with Next, or with Continue in the chat.
    $("send").hidden = q.type === "single" && (!previous.length || interview);
    const list = UI.choices({
      options: q.options,
      multi: q.type === "multi",
      exclusive: q.exclusive,
      previous,
      onSingle: (i, row) => send({ choices: [i] }, row),
      onChange: () => { if (lastNotice.kind === "error") notify(""); },
    });
    chips.appendChild(list.root);
    submit = () => {
      const chosen = list.values();
      if (chosen.length) send({ choices: chosen });
      else notify(t(q.type === "multi" ? "Choose at least one answer to continue." : "Choose an answer to continue."));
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
        notify(t(number ? "Enter a number to continue." : "Type an answer, or choose one of the suggestions."));
        input.focus();
      } else if (number && !/^\d*\.?\d+$/.test(value)) {
        input.setAttribute("aria-invalid", "true");
        notify(t("Enter just a number, for example 2."));
        input.focus();
      } else send({ text: value });
    };
  }
  // the safety message is heard to the end
  if (interview) mia([spoken, questionSpeech(q)].filter(Boolean).join(" "), { barge: !spoken.startsWith(SAFETY) });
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
  const safety = state.crisis ? `${t("You're not alone. Please tell a staff member now.")} ` : "";
  const closing = t("Thank you. Your responses have been submitted to your care team.");
  if (interview) Voice.say(state.session_id, safety + closing).catch(() => {});
  // The next patient must not see this visit. A refresh now starts fresh, and so does Finish.
  // The screen also clears itself after a long while, except when crisis numbers are showing.
  sessionStorage.removeItem(VISIT);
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
  sessionStorage.removeItem(VISIT);
  setView("video");
  interview = false;
  removed.clear();  // never shown to the next patient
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
  // Back removes the last answer; keep it to show as chosen. A pending follow-up changes nothing stored.
  const last = state.history[state.history.length - 1];
  if (!state.question?.follow_up && last) removed.set(last.question, last.answer);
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
  setPhase("idle", t("Tap or type your answer."));
}
chips.addEventListener("click", (event) => { if (event.target.closest("button")) answeringByHand(); }, true);
chips.addEventListener("change", answeringByHand);  // a ticked box
field.addEventListener("input", (event) => { if (event.isTrusted) answeringByHand(); });  // not words she heard
field.addEventListener("pointerdown", answeringByHand);  // about to type: nothing she hears may replace it
document.addEventListener("pointerdown", () => { if (stage) Voice.unlock(); });
document.addEventListener("visibilitychange", () => {
  if (!stage) return;
  if (document.hidden) { Voice.stop(); setPhase("idle"); }
  else if (state?.question) { Voice.unlock(); mia(questionSpeech(state.question, false)); }
  else if (intakeShown) { Voice.unlock(); speakIntake(); }
});

(async () => {
  await Voice.check();  // whether the server has Mia's voice
  const saved = sessionStorage.getItem(VISIT);
  if (saved) {
    try {
      const visit = await api(`/api/session/${saved}`);
      if (view === "video" && sessionStorage.getItem("voice") && visit.question && Voice.available()) {
        return showContinue(visit);
      }
      return await render(visit);
    } catch { sessionStorage.removeItem(VISIT); }
  }
  showStart();
})();
