/* Presentation components for the interview. Nothing in here knows about the API,
   scoring or branching: app.js decides what to show and passes plain data in. */
const UI = (() => {
  const NS = "http://www.w3.org/2000/svg";
  const PATHS = {
    back: '<path d="m15 18-6-6 6-6"/>',
    alert: '<circle cx="12" cy="12" r="9"/><path d="M12 7.5v5"/><path d="M12 16.2h.01"/>',
    check: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
    checkCircle: '<circle cx="12" cy="12" r="9.5"/><path d="m7.5 12.5 3 3 6-6.5"/>',
    send: '<path d="M12 19V5"/><path d="m5.5 11.5 6.5-6.5 6.5 6.5"/>',
    chat: '<path d="M20 11.5a7.5 7.5 0 0 1-10.9 6.7L4 19.5l1.4-4.6A7.5 7.5 0 1 1 20 11.5z"/>',
    video: '<rect x="3" y="6.5" width="12.5" height="11" rx="2.5"/><path d="m15.5 11 5.5-3v8l-5.5-3"/>',
    nurse: '<g fill="currentColor" stroke="none"><path fill-rule="evenodd" d="M6.8 9.4V8.6C6.8 5.5 9 3.2 12 3.2s5.2 2.3 5.2 5.4v.8zM11.5 4.7h1v.8h.8v1h-.8v.8h-1v-.8h-.8v-1h.8z"/><circle cx="12" cy="13" r="3"/><path d="M4.5 21.5c0-3 3-4.6 7.5-4.6s7.5 1.6 7.5 4.6z"/></g>',
  };

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function icon(name, className = "icon") {
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "2");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("class", className);
    svg.innerHTML = PATHS[name];
    return svg;
  }

  /** A button with an icon and, optionally, a visible word. */
  function withIcon(button, name, label) {
    button.replaceChildren(icon(name));
    if (label) button.appendChild(el("span", "tool-label", label));
    return button;
  }

  /* ---------- the conversation ---------- */

  /** Nurse Mia's mark: a teal disc with a nurse (cap with a cross, face, collar). The voice interview animates its ring. */
  function avatar(size = "") {
    const node = el("span", `avatar ${size}`.trim());
    node.appendChild(icon("nurse", "avatar-icon"));
    return node;
  }

  /** Mia's mark with a small "online" dot, for the header. */
  function presence() {
    const root = el("span", "presence");
    root.append(avatar(), el("i", "dot"));
    return root;
  }

  /** A centred label shown where a new section of the interview begins. */
  function sectionMark(name) {
    const mark = el("div", "section-mark");
    mark.appendChild(el("span", "", name));
    return mark;
  }

  /** What the patient said, on the right. */
  function reply(text) {
    const node = el("div", "msg me");
    node.appendChild(el("p", "bubble", text));
    return node;
  }

  /**
   * Mia speaking: one or more bubbles in a group, her mark beside the first.
   * The bubble flagged `main` is the question being asked (the page focuses it for screen readers).
   */
  function say(lines, { main = -1, hint = "" } = {}) {
    const root = el("div", "msg mia");
    root.appendChild(avatar("sm"));
    const stack = root.appendChild(el("div", "stack"));
    let heading = null;
    lines.forEach((line, i) => {
      const bubble = stack.appendChild(el("p", "bubble", line));
      if (i === main) {
        bubble.classList.add("q");
        bubble.tabIndex = -1;
        heading = bubble;
      }
    });
    if (hint) stack.appendChild(el("div", "hint", hint));
    return { root, heading, stack };
  }

  /** An earlier question and the reply to it: the history stays on screen like any chat. */
  function turn(question, answer) {
    const fragment = document.createDocumentFragment();
    fragment.append(say([question]).root, reply(answer));
    return fragment;
  }

  /** The question being asked now. A greeting comes before the question; an explanation after it. */
  function ask(text, { lead = [], hint = "", leadAfter = false } = {}) {
    const lines = leadAfter ? [text, ...lead] : [...lead, text];
    const made = say(lines, { main: leadAfter ? 0 : lines.length - 1, hint });
    made.heading.id = "question";
    return made;
  }

  /** Mia is writing. Replaced by her message a moment later. */
  function typing() {
    const root = el("div", "msg mia typing");
    root.setAttribute("aria-hidden", "true");
    root.appendChild(avatar("sm"));
    const bubble = root.appendChild(el("p", "bubble"));
    for (let i = 0; i < 3; i += 1) bubble.appendChild(el("i"));
    return root;
  }

  /** Mia speaking and listening, for the voice interview. */
  function voiceStage() {
    const root = el("div", "voice");
    const face = root.appendChild(el("div", "voice-face"));
    face.appendChild(avatar());
    for (let i = 0; i < 5; i += 1) face.appendChild(el("i"));  // the sound wave on the video screen
    const words = root.appendChild(el("div", "voice-words"));
    const status = words.appendChild(el("p", "voice-status"));
    const heard = words.appendChild(el("p", "voice-heard"));
    return { root, status, heard };
  }

  /* ---------- answers ---------- */

  /**
   * Choices for one question, offered as quick replies.
   * single: tapping one answers at once (onSingle). multi: toggles, answered by Continue.
   * previous: indices the patient chose before pressing Back, offered again, never auto-sent.
   */
  function choices({ options, multi, exclusive, previous = [], onSingle, onChange }) {
    const root = el("div", "choices");
    root.setAttribute("role", "group");
    root.setAttribute("aria-labelledby", "question");
    const short = options.length === 2 && options.every((label) => label.length <= 14);
    if (short) root.classList.add("pair");
    const selected = new Set(multi ? previous : []);
    const rows = [];

    const paint = () => rows.forEach((row, i) => {
      const box = row.querySelector("input");
      if (box) box.checked = selected.has(i);
    });

    options.forEach((label, i) => {
      let row;
      if (multi) {
        row = el("label", "choice multi");
        const box = row.appendChild(el("input"));
        box.type = "checkbox";
        box.checked = selected.has(i);
        box.onchange = () => {
          if (box.checked) {
            if (i === exclusive) selected.clear();
            else if (exclusive !== null && exclusive !== undefined) selected.delete(exclusive);
            selected.add(i);
          } else selected.delete(i);
          paint();
          onChange?.([...selected].sort((a, b) => a - b));
        };
        const mark = el("span", "mark");
        mark.appendChild(icon("check", "tick"));
        row.append(mark, el("span", "label", label));
      } else {
        row = el("button", "choice");
        row.type = "button";
        row.setAttribute("aria-pressed", "false");
        row.appendChild(el("span", "label", label));
        if (previous.includes(i)) {
          row.classList.add("was");  // a dashed outline: offered again, not chosen
          row.appendChild(el("span", "sr", ", your earlier answer"));
        }
        row.onclick = () => onSingle(i, row);
      }
      rows.push(row);
      root.appendChild(row);
    });
    return { root, rows, values: () => [...selected].sort((a, b) => a - b) };
  }

  /** Short suggested answers for an open question. */
  function suggestions(list, onPick) {
    const root = el("div", "chips");
    list.forEach((text) => {
      const chip = el("button", "chip", text);
      chip.type = "button";
      chip.onclick = () => onPick(text);
      root.appendChild(chip);
    });
    return root;
  }

  /** A text box. kind "text" is a box that grows, "line" a single line, "number" a numeric keypad. */
  function textBox({ label, placeholder, kind = "text", value = "", maxLength = 500 }) {
    const input = el(kind === "text" ? "textarea" : "input", "input");
    if (kind === "text") input.rows = 1;
    else input.type = "text";
    if (kind === "number") input.inputMode = "decimal";
    input.placeholder = placeholder;
    input.maxLength = maxLength;
    input.value = value;
    input.enterKeyHint = "send";
    if (label) input.setAttribute("aria-label", label);
    else input.setAttribute("aria-labelledby", "question");
    const grow = () => {
      if (kind !== "text") return;
      input.style.height = "auto";
      input.style.height = `${Math.min(input.scrollHeight + 2, 132)}px`;
    };
    input.addEventListener("input", grow);
    requestAnimationFrame(grow);
    return input;
  }

  function select(placeholder, entries) {
    const node = el("select", "input");
    node.setAttribute("aria-label", placeholder);
    node.appendChild(new Option(placeholder, ""));
    entries.forEach(([value, text]) => node.appendChild(new Option(text, value)));
    return node;
  }

  /* ---------- summaries ---------- */

  function detailsCard(rows) {
    const card = el("dl", "record");
    rows.forEach(([name, value]) => {
      const row = card.appendChild(el("div"));
      row.append(el("dt", "", name), el("dd", "", value));
    });
    return card;
  }

  /** The finished screen: nothing clinical on it. */
  function completion({ first, onFinish }) {
    const root = el("section", "done");
    const badge = root.appendChild(el("span", "done-badge"));
    badge.appendChild(icon("checkCircle", "done-icon"));
    const heading = root.appendChild(el("h2", "done-title", `Thank you, ${first}.`));
    heading.id = "question";
    heading.tabIndex = -1;
    root.appendChild(el("p", "done-text", "Your answers have been sent to your care team."));
    const finish = root.appendChild(el("button", "btn primary", "Finish"));
    finish.type = "button";
    finish.onclick = onFinish;
    return { root, heading };
  }

  return {
    el, icon, withIcon, avatar, presence, sectionMark, reply, say, turn, ask, typing, voiceStage,
    choices, suggestions, textBox, select, detailsCard, completion,
  };
})();
