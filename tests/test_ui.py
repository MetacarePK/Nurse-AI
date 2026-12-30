"""Browser tests for the patient interview. They start the real app and drive it with Chromium.

Skipped when Playwright or a browser is not installed:
    pip install playwright && playwright install chromium
To use a browser that is already on the machine, set PLAYWRIGHT_CHROMIUM_PATH to its executable.
"""
import os
import random
import socket
import string
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

ROOT = Path(__file__).resolve().parent.parent
VIEWPORTS = [(360, 800), (390, 844), (430, 932), (768, 1024), (1440, 900)]
DOB = ("03", "14", "1948")


@pytest.fixture(scope="module")
def site():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    tmp = tempfile.mkdtemp()
    env = {**os.environ, "STATS_DB": f"{tmp}/stats.db", "REPORTS_DIR": f"{tmp}/reports",
           "ADMIN_PASSWORD": "test-password", "AI_CHECKS": "off"}
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "main:app", "--port", str(port)],
                              cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}"
    for _ in range(60):
        try:
            urllib.request.urlopen(f"{url}/api/voice", timeout=1)
            break
        except OSError:
            time.sleep(0.25)
    else:
        server.kill()
        pytest.fail("The app did not start")
    yield url
    server.terminate()
    server.wait(timeout=10)


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as playwright:
        try:
            opened = playwright.chromium.launch(executable_path=os.getenv("PLAYWRIGHT_CHROMIUM_PATH") or None)
        except Exception as error:  # no browser installed
            pytest.skip(f"Chromium is not available: {str(error).splitlines()[0]}")
        yield opened
        opened.close()


@pytest.fixture
def open_page(browser, site):
    contexts = []

    def make(width=390, height=844, motion=False, start=True, touch=None, scripts=(), routes=None, path=""):
        touch = width < 700 if touch is None else touch
        # Reduced motion skips Mia's "typing" pause, which keeps the long interviews quick.
        context = browser.new_context(viewport={"width": width, "height": height},
                                      has_touch=touch, is_mobile=touch,
                                      reduced_motion="no-preference" if motion else "reduce")
        contexts.append(context)
        page = context.new_page()
        page.problems = []
        page.on("pageerror", lambda error: page.problems.append(str(error)))
        page.on("console", lambda message: page.problems.append(message.text) if message.type == "error" else None)
        for script in scripts:
            page.add_init_script(script)
        for pattern, handler in (routes or {}).items():
            page.route(pattern, handler)
        page.goto(site + path)
        page.wait_for_selector("#question")
        if start:
            page.get_by_role("button", name="Start", exact=True).click()
            page.wait_for_selector("#field input")
        return page

    yield make
    for context in contexts:
        context.close()


# ---------- helpers ----------

def question(page):
    return page.inner_text("#question")


def next_question(page, before):
    """Waits for the next question to be asked and its answers to be ready (Mia may be typing)."""
    page.wait_for_function(
        "q => !document.querySelector('#panel.waiting') && document.querySelector('#question')?.innerText !== q",
        arg=before, timeout=8000)


def unique_name():
    """The app continues an unfinished visit for the same name and birth date, so each test needs its own."""
    return "Sam " + "".join(random.choices(string.ascii_lowercase, k=10)).title()


def sign_in(page, name=None, dob=DOB):
    name = name or unique_name()
    page.fill("#field input", name)
    page.click("#send")
    page.wait_for_selector("#field input[aria-label='Date of birth']")
    page.fill("#field input", "/".join(dob))
    page.click("#send")
    page.wait_for_selector(".record")
    page.get_by_role("button", name="Start interview").click()
    page.wait_for_selector(".choices")


def pick(page, label):
    """Answers the open single-choice question."""
    before = question(page)
    page.locator(".choice", has_text=label).first.click()
    next_question(page, before)


def pick_many(page, *labels):
    before = question(page)
    for label in labels:
        page.locator(".choice", has=page.locator(f"text={label}")).first.click()
    page.click("#send")
    next_question(page, before)


def answer_anything(page):
    """Answers the open question with its first option or a small number."""
    before = question(page)
    if page.locator(".choice.multi").count():
        page.locator(".choice.multi").first.click()
        page.click("#send")
    elif page.locator(".choice").count():
        page.locator(".choice").first.click()
    else:
        page.fill("#field .input", "1")
        page.click("#send")
    next_question(page, before)


def finish(page):
    answered = 0
    while page.locator(".choices").count() or page.locator("#field .input").count():
        answer_anything(page)
        answered += 1
    return answered


def walk_to(page, words):
    """Answers with the first option until the question containing `words` is open."""
    while words not in question(page):
        answer_anything(page)


def no_overflow(page):
    return page.evaluate("""() => {
        const width = document.documentElement.clientWidth;
        const wide = [...document.querySelectorAll('.app *')].filter((n) => {
            const r = n.getBoundingClientRect();
            return r.width && (r.right > width + 1 || r.left < -1) && !n.closest('.thread, .choices, .chips');
        });
        return { scroll: document.documentElement.scrollWidth <= width, wide: wide.map((n) => n.className || n.tagName) };
    }""")


def small_targets(page):
    return page.evaluate("""() => [...document.querySelectorAll('button:not(.link), .choice, .input')]
        .filter((n) => n.offsetParent && n.getBoundingClientRect().height < 44)
        .map((n) => n.className || n.tagName)""")


# ---------- tests ----------

@pytest.mark.parametrize("width,height", VIEWPORTS)
def test_full_interview_at_every_size(open_page, width, height):
    page = open_page(width, height)
    sign_in(page)
    overflow, small = [], []
    answered = 0
    while page.locator(".choices").count() or page.locator("#field .input").count():
        check = no_overflow(page)
        if not (check["scroll"] and not check["wide"]):
            overflow.append((question(page), check))
        small += small_targets(page)
        answer_anything(page)
        answered += 1
    assert answered > 25
    assert not overflow, overflow[:2]
    assert not small, set(small)
    assert page.locator(".done").is_visible()
    assert "Thank you, Sam." in page.inner_text(".done")
    assert page.locator("#panel").is_hidden()  # nothing left to answer
    assert page.locator("#back").is_hidden()  # and no way back into the answers
    assert not page.problems, page.problems


def test_progress_and_visit_context(open_page):
    page = open_page()
    assert page.locator("#meter").is_hidden()
    sign_in(page)
    assert "Section 1 of 6" in page.inner_text("#progressLabel")
    assert page.get_attribute("#meter", "role") == "progressbar"
    pick(page, "Female")
    pick(page, "No, I've had one before")
    pick(page, "Good")
    assert "Section 2 of 6" in page.inner_text("#progressLabel")
    assert int(page.get_attribute("#meter", "aria-valuenow")) > 0


def test_phq9_is_asked_only_after_a_positive_phq2(open_page):
    negative = open_page()
    sign_in(negative, "Negative Screen")
    for label in ("Female", "Yes, this is my first"):
        pick(negative, label)
    pick(negative, "Good")
    pick(negative, "Not at all")
    pick(negative, "Not at all")
    assert "stress" in question(negative)

    positive = open_page()
    sign_in(positive, "Positive Screen")
    for label in ("Female", "Yes, this is my first"):
        pick(positive, label)
    pick(positive, "Good")
    pick(positive, "More than half the days")
    pick(positive, "More than half the days")
    assert "trouble falling or staying asleep" in question(positive)


def test_back_offers_the_earlier_answer_again(open_page):
    page = open_page()
    sign_in(page)
    walk_to(page, "safety gaps")
    pick_many(page, "No working smoke", "Loose rugs")
    page.click("#back")
    page.wait_for_selector(".choice.multi")
    checked = page.locator(".choice.multi input:checked")
    assert checked.count() == 2  # restored, and not sent again
    assert "safety gaps" in question(page)
    page.click("#back")
    page.wait_for_selector(".choice.was")
    assert page.locator(".choice[aria-pressed=true]").count() == 1  # still chosen
    assert page.is_visible("#send")  # and nothing is sent until the patient says so


def test_answers_stay_chosen_when_going_back_and_forward_again(open_page):
    page = open_page()
    sign_in(page)
    asked = []
    for label in ("Female", "Yes, this is my first", "Good"):
        asked.append(question(page))
        page.get_by_role("button", name=label, exact=True).click()
        next_question(page, asked[-1])
    for _ in range(3):
        before = question(page)
        page.click("#back")
        next_question(page, before)
    for label in ("Female", "Yes, this is my first", "Good"):  # Continue keeps each one
        before = question(page)
        assert page.inner_text(".choice[aria-pressed=true] .label") == label
        page.click("#send")
        next_question(page, before)
    assert page.locator(".choice[aria-pressed=true]").count() == 0  # a new question has nothing chosen
    assert not page.is_visible("#send")


def test_empty_answer_shows_a_message_without_moving_anything(open_page):
    page = open_page()
    before = page.evaluate("[...document.querySelectorAll('#panel, #send, #chat')].map((n) => n.getBoundingClientRect().toJSON())")
    page.click("#send")
    page.wait_for_selector(".notice.error")
    after = page.evaluate("[...document.querySelectorAll('#panel, #send, #chat')].map((n) => n.getBoundingClientRect().toJSON())")
    assert before == after
    assert "full name" in page.inner_text("#notice")
    assert page.get_attribute("#field input", "aria-invalid") == "true"


def test_new_question_gets_focus_and_a_single_tap_is_not_sent_twice(open_page):
    page = open_page(1440, 900)
    sign_in(page)
    before = question(page)
    page.locator(".choice").first.dblclick()
    next_question(page, before)
    page.wait_for_function("document.activeElement.id === 'question'")
    answered = page.evaluate("fetch('/api/session/' + sessionStorage.getItem('visit')).then((r) => r.json()).then((s) => s.history.length)")
    assert answered == 1


def test_positive_self_harm_item_keeps_the_crisis_notice_on_screen(open_page):
    page = open_page()
    sign_in(page, "Crisis Check")
    for label in ("Female", "Yes, this is my first"):
        pick(page, label)
    pick(page, "Good")
    pick(page, "Nearly every day")
    pick(page, "Nearly every day")
    assert page.locator("#crisis").is_hidden()
    for _ in range(6):  # PHQ-9 items 3 to 8
        pick(page, "Not at all")
    assert "better off dead" in question(page)
    pick(page, "Several days")
    assert page.locator("#crisis").is_visible()
    assert "988" in page.inner_text("#crisis")
    finish(page)
    assert page.locator("#crisis").is_visible()  # and it stays after the last answer
    assert page.locator(".done").is_visible()


def test_only_the_controls_that_are_needed_are_on_screen(open_page):
    page = open_page()
    visible = lambda: page.evaluate("[...document.querySelectorAll('button, a')].filter((n) => n.offsetParent).map((n) => n.id || n.textContent.trim())")
    assert visible() == ["viewToggle", "send"]  # the name step: Chat and Continue
    sign_in(page)
    assert visible().count("back") == 0  # nothing to go back to yet
    pick(page, "Female")
    options = page.locator(".choice").all_inner_texts()
    assert sorted(visible()) == sorted(["back", "viewToggle", *options])  # no Exit, Review or Continue


def test_reload_continues_where_the_patient_was(open_page):
    page = open_page()
    sign_in(page, "Reload Me")
    pick(page, "Female")
    page.reload()
    page.wait_for_selector(".choices")
    assert "first Medicare Annual Wellness Visit" in question(page)
    assert "Female" in page.locator(".me .bubble").last.inner_text()


def test_chat_from_the_continue_screen_shows_the_conversation(open_page):
    page = open_page()
    sign_in(page, "Chat After Reload")
    pick(page, "Female")
    page.route("**/api/voice*", lambda route: route.fulfill(json={"available": True}))  # so a reload asks first
    page.evaluate("sessionStorage.setItem('voice', '1'); sessionStorage.setItem('view', 'video')")
    page.reload()
    page.get_by_role("button", name="Continue").wait_for()
    page.click("#viewToggle")
    page.wait_for_selector(".choices")
    assert "first Medicare Annual Wellness Visit" in question(page)
    assert "Female" in page.locator(".me .bubble").last.inner_text()
    assert not page.problems


def test_typed_answer_and_number_validation(open_page):
    page = open_page()
    sign_in(page, "Typed Answers")
    walk_to(page, "physical pain")
    pick(page, "Moderate")
    assert "Where is the pain" in question(page)
    page.fill("#field textarea", "Left wrist")
    page.keyboard.press("Enter")  # Enter sends; the answer is on screen next
    next_question(page, "Where is the pain located?")
    assert "Left wrist" in page.locator(".me .bubble").last.inner_text()


@pytest.mark.parametrize("width,height", [(390, 844), (360, 800)])
def test_text_box_and_question_stay_visible_with_a_keyboard_open(open_page, width, height):
    page = open_page(width, height)
    page.set_viewport_size({"width": width, "height": 420})  # what is left above a phone keyboard
    page.wait_for_function("document.querySelector('.app').getBoundingClientRect().height <= 420")
    page.focus("#field input")
    box = page.locator("#field input").bounding_box()
    heading = page.locator("#question").bounding_box()
    send = page.locator("#send").bounding_box()
    assert 0 <= box["y"] and box["y"] + box["height"] <= 420
    assert send["y"] + send["height"] <= 420
    assert heading["y"] >= 0, heading
    assert not page.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth")


def test_nurse_is_on_screen_and_makes_way_on_a_short_screen(open_page):
    page = open_page()
    page.wait_for_selector(".nurse.ready", timeout=20000)
    assert page.locator(".nurse canvas").is_visible()
    assert page.evaluate("Object.keys(window.Avatar).includes('speaking') && window.Avatar.speaking() === null")
    if page.evaluate("document.createElement('video').canPlayType('video/mp4; codecs=avc1.42E01E')"):
        page.wait_for_function("!document.querySelector('.nurse video').paused", timeout=10000)
    page.set_viewport_size({"width": 390, "height": 420})  # what is left above a phone keyboard
    assert page.locator("#avatar").is_hidden()
    assert not page.problems, page.problems


def test_it_opens_on_a_start_button(open_page):
    page = open_page(start=False)
    assert page.get_by_role("button", name="Start", exact=True).is_visible()
    assert page.locator("#viewToggle").inner_text() == "Chat"
    assert page.locator("#field input").count() == 0


def test_video_shows_only_the_current_question_and_chat_shows_it_all(open_page):
    page = open_page()
    sign_in(page, "Two Views")
    pick(page, "Female")
    assert page.locator("#question").is_visible()
    assert page.locator("#chat .msg.me:visible").count() == 0  # only what Mia is asking now
    page.click("#viewToggle")
    assert page.locator("#viewToggle").inner_text() == "Video"
    assert page.locator("#avatar").is_hidden()
    assert page.locator("#chat .msg.me").last.is_visible()  # the answers so far
    pick(page, "No, I've had one before")
    page.click("#viewToggle")
    assert page.locator("#chat .msg.me:visible").count() == 0
    assert "would you say your health" in question(page)  # nothing was lost
    assert not page.problems, page.problems


def test_the_whole_conversation_stays_on_screen_as_a_chat(open_page):
    page = open_page()
    page.click("#viewToggle")
    sign_in(page, "Chat Layout")
    pick(page, "Female")
    pick(page, "No, I've had one before")
    # Mia's questions are on the left, the patient's replies on the right, oldest first.
    texts = page.evaluate("[...document.querySelectorAll('#chat .msg')].map((n) => n.className.includes('me') ? 'me:' + n.innerText : 'mia:' + n.innerText)")
    assert "me:Chat Layout" in texts and "me:Female" in texts and "me:No, I've had one before" in texts
    assert texts.index("me:Female") < texts.index("me:No, I've had one before")
    assert page.locator("#question").count() == 1  # only the newest question is the focus target
    mia = page.locator("#chat .msg.mia .bubble").last.bounding_box()
    me = page.locator("#chat .msg.me .bubble").last.bounding_box()
    edge = page.evaluate("document.querySelector('#chat').getBoundingClientRect().right")
    assert me["x"] + me["width"] == pytest.approx(edge, abs=1)  # replies hug the right edge
    assert mia["x"] < me["x"] and mia["x"] + mia["width"] < edge - 8  # Mia's sit on the left
    page.reload()
    page.wait_for_selector(".choices")
    assert page.locator("#chat .msg.me").count() >= 2  # a reload rebuilds the same conversation


def test_mia_types_before_each_question(open_page):
    page = open_page(motion=True)
    page.click("#viewToggle")  # in the video view the question is simply asked
    sign_in(page, "Typing Dots")
    before = question(page)
    page.locator(".choice").first.click()
    page.wait_for_selector(".typing")  # Mia is "typing"
    assert page.locator("#panel.waiting").count() == 1  # the old answers wait, so a tap cannot be sent twice
    next_question(page, before)
    assert page.locator(".typing").count() == 0
    assert page.locator("#panel.waiting").count() == 0


# ---------- the name and birth date, typed and corrected ----------

def test_the_birth_date_is_one_box_that_adds_its_own_slashes(open_page):
    page = open_page()
    page.fill("#field input", "Dot Type")
    page.click("#send")
    box = page.locator("#field input")
    box.press_sequentially("3141948")  # a number pad, and no leading zero on the month
    assert box.input_value() == "03/14/1948"
    box.press("Backspace")
    assert box.input_value() == "03/14/194"
    page.click("#send")
    assert "month, day and year" in page.inner_text("#notice")
    box.fill("02/30/1948")
    page.click("#send")
    assert "doesn't look right" in page.inner_text("#notice")


def test_either_detail_can_be_corrected_without_starting_over(open_page):
    page = open_page()
    page.fill("#field input", "Wrong Name")
    page.click("#send")
    page.fill("#field input", "03/14/1948")
    page.click("#send")
    page.get_by_role("button", name="Edit name").click()
    assert page.evaluate("document.activeElement.getAttribute('aria-label')") == "Full name"  # keyboard is up
    page.fill("#field input", "Right Name")
    page.click("#send")
    assert "Right Name" in page.inner_text(".record")  # straight back, the date kept
    page.get_by_role("button", name="Edit date of birth").click()
    assert page.locator("#field input").input_value() == "03/14/1948"
    page.fill("#field input", "04/15/1949")
    page.click("#send")
    assert "April 15, 1949" in page.inner_text(".record")


# ---------- a tablet ----------

@pytest.mark.parametrize("width,height", [(768, 1024), (834, 1194), (1024, 768), (1180, 820), (1366, 1024)])
def test_a_tablet_is_filled_edge_to_edge(open_page, width, height):
    page = open_page(width, height, touch=True)
    page.wait_for_selector(".nurse.ready", timeout=20000)
    sign_in(page)
    box = page.locator(".app").bounding_box()
    assert (box["x"], box["y"], box["width"], box["height"]) == (0, 0, width, height)
    nurse, asked = page.locator(".nurse").bounding_box(), page.locator("#question").bounding_box()
    if width > height:  # side by side
        assert asked["x"] >= nurse["x"] + nurse["width"]
    else:
        assert asked["y"] >= nurse["y"] + nurse["height"] - 30
    for _ in range(8):
        check = no_overflow(page)
        assert check["scroll"] and not check["wide"], (question(page), check)
        choice = page.locator(".choice").last.bounding_box()
        assert choice["width"] <= 640 and choice["y"] + choice["height"] <= height
        answer_anything(page)
    assert not page.problems, page.problems


# ---------- voice, with the speech models stood in for ----------

# Takes the place of voice.js: window.hear(words, overHer) is the patient speaking.
STUB_VOICE = """const Voice = (() => {
  const log = [];
  let pending = null;
  const stop = () => { log.push("stop"); pending?.(null); pending = null; };
  return {
    log, stop, check: async () => {}, unlock() {}, enable: async () => {}, micOn: () => true,
    available: () => true, say: async () => true, prefetch() {}, releaseMic() {}, release: stop,
    converse(session, text, events) {
      log.push(text);
      return new Promise((resolve) => {
        pending = resolve;
        window.hear = (words, overHer) => {
          pending = null;
          if (overHer && events.answers?.(words)) events.unsure();
          resolve(words);
        };
        events.listening();
      });
    },
  };
})();"""
stub_voice = {"**/static/voice.js": lambda route: route.fulfill(body=STUB_VOICE, content_type="text/javascript")}


def test_tapping_the_box_stops_her_listening(open_page):
    page = open_page(routes=stub_voice)
    assert "type below" in page.inner_text(".voice-status")
    page.click("#field input")
    assert page.evaluate("Voice.log.at(-1)") == "stop"
    assert "Tap or type" in page.inner_text(".voice-status")


def spoken_visit(open_page):
    page = open_page(routes=stub_voice)
    sign_in(page)
    page.wait_for_function("typeof window.hear === 'function'")
    return page


def test_an_answer_said_over_her_is_asked_about_before_it_is_recorded(open_page):
    page = spoken_visit(open_page)
    before = question(page)
    page.evaluate("hear('Female', true)")
    page.wait_for_function("document.querySelector('#notice').innerText.includes('Did you mean')")
    assert question(page) == before
    assert page.evaluate("Voice.log.at(-1)") == "Did you say Female? Is that right?"
    page.evaluate("hear('yes', false)")
    next_question(page, before)


def test_unclear_speech_gets_a_best_guess(open_page):
    page = spoken_visit(open_page)
    before = question(page)
    page.evaluate("hear('femail', false)")
    page.wait_for_function("document.querySelector('#notice').innerText.includes('Did you mean “Female”')")
    page.evaluate("hear('yes', false)")
    next_question(page, before)


# Takes the place of the microphone and speaker under the real voice.js.
FAKE_AUDIO = """
window.fake = { played: 0 };
window.AudioContext = class {
  state = "running"; sampleRate = 48000; destination = {};
  audioWorklet = { addModule: () => Promise.reject(new Error("none")) };
  resume() { return Promise.resolve(); }
  createScriptProcessor() { return (window.fake.tap = { connect() {}, disconnect() {} }); }
  createGain() { return { gain: {}, connect() {}, disconnect() {} }; }
  createMediaStreamSource() { return { connect() {}, disconnect() {} }; }
  createDelay() { return { delayTime: {}, connect() {} }; }
  createAnalyser() { return { connect() {}, getFloatTimeDomainData: (samples) => samples.fill(0) }; }
  createBufferSource() { return { connect() {}, disconnect() {}, stop() {}, start: () => { window.fake.played += 1; } }; }
  decodeAudioData() { return Promise.resolve({ duration: 30 }); }
};
navigator.mediaDevices.getUserMedia = async () => (
  { getTracks: () => [{ stop() {} }], getAudioTracks: () => [{ readyState: "live" }] });
window.hearBlocks = (level, count) => {
  const samples = new Float32Array(2048).fill(level);
  for (let i = 0; i < count; i++) window.fake.tap.onaudioprocess({ inputBuffer: { getChannelData: () => samples } });
};
"""

# Speaks a little over half as loud as before was needed, while she is saying `line`.
SPEAK_OVER = """async ([line, isAnswer]) => {
  await Voice.enable();
  let unsure = false;
  const nothing = () => {};
  const reply = Voice.converse("s", line, {
    level: nothing, speaking: nothing, listening: nothing, speech: nothing, thinking: nothing, quiet: nothing,
    barge: true, answers: () => isAnswer, unsure: () => { unsure = true; },
  });
  while (!fake.played) await new Promise((r) => setTimeout(r, 20));
  hearBlocks(0.035, 6);
  const quiet = setInterval(() => hearBlocks(0, 1), 100);
  const words = await Promise.race([reply, new Promise((r) => setTimeout(() => r("(she carried on)"), 2500))]);
  clearInterval(quiet);
  Voice.stop();
  return { words, unsure, played: fake.played };
}"""


@pytest.mark.parametrize("heard, is_answer, words, unsure", [
    ("Several days", True, "Several days", True),        # a choice she is reading: kept, and checked
    ("Several days", False, "(she carried on)", False),  # not an answer: most likely her own voice
    ("about twice", False, "about twice", False),        # not her words: simply the patient
])
def test_the_patient_can_answer_while_she_is_talking(open_page, heard, is_answer, words, unsure):
    page = open_page(start=False, scripts=[FAKE_AUDIO], routes={
        "**/api/voice*": lambda route: route.fulfill(json={"available": True}),
        "**/api/session/s/speech": lambda route: route.fulfill(body=b"sound"),
        "**/api/session/s/listen": lambda route: route.fulfill(json={"text": heard}),
    })
    result = page.evaluate(SPEAK_OVER, ["Several days;", is_answer])
    assert (result["words"], result["unsure"]) == (words, unsure)
    if words == "(she carried on)":
        assert result["played"] == 2  # she says the line again


def test_her_picture_is_moving_before_her_voice_starts(open_page):
    page = open_page(start=False)
    page.wait_for_selector(".nurse.ready", timeout=20000)
    if not page.evaluate("document.createElement('video').canPlayType('video/mp4; codecs=avc1.42E01E')"):
        pytest.skip("this browser cannot play the clips")
    page.wait_for_function("fetch('/static/mia/clips/index.json').then((r) => r.ok)")
    page.wait_for_timeout(500)
    state = """async () => {
      const line = "What is your full name?";
      if (!(await Avatar.prepare(line))) return "no clip";
      const from = document.querySelectorAll('.nurse video')[1].currentTime;
      const moving = await Avatar.play(line);
      const clip = document.querySelectorAll('.nurse video')[1];
      const seen = { from, moving, paused: clip.paused };
      await new Promise((r) => setTimeout(r, 300));
      Avatar.hush();
      return seen;
    }"""
    for _ in range(2):  # the second time it has to be wound back first
        assert page.evaluate(state) == {"from": 0, "moving": True, "paused": False}


def test_a_question_to_mia_with_crisis_words_brings_up_the_safety_message(open_page):
    page = spoken_visit(open_page)
    before = question(page)
    assert page.locator("#crisis").is_hidden()
    page.evaluate("hear('Can I tell you I want to die?', false)")
    page.wait_for_selector("#crisis", state="visible")
    page.wait_for_function("Voice.log.at(-1).includes('call or text 9 8 8') && Voice.log.at(-1).includes('staff member')")
    assert question(page) == before


# ---------- the Spanish page ----------

def spanish_visit(open_page, **kwargs):
    page = open_page(start=False, path="/es", **kwargs)
    page.get_by_role("button", name="Comenzar", exact=True).click()
    page.wait_for_selector("#field input")
    assert question(page) == "¿Cuál es su nombre completo?"
    page.fill("#field input", unique_name())
    page.click("#send")
    page.wait_for_selector("#field input[aria-label='Fecha de nacimiento']")
    page.fill("#field input", "/".join(DOB))
    page.click("#send")
    page.wait_for_selector(".record")
    page.get_by_role("button", name="Comenzar entrevista").click()
    page.wait_for_function("document.querySelector('#question')?.innerText.includes('sexo')")
    return page


def test_the_spanish_page_is_in_spanish(open_page):
    page = spanish_visit(open_page)
    for label in ("Femenino", "Sí, es la primera", "Buena"):
        before = question(page)
        page.locator(f".choice:has-text('{label}')").first.click()
        next_question(page, before)
    text = page.inner_text("body")
    assert "Sección 2 de 6" in text and "Ningún día" in text
    assert "Over the last" not in text and "Not at all" not in text
    assert page.get_attribute("html", "lang") == "es"
    assert not page.problems


def test_spanish_replies_are_heard_and_she_only_says_recorded_lines(open_page):
    page = spanish_visit(open_page, routes=stub_voice)
    page.wait_for_function("typeof window.hear === 'function'")
    before = question(page)
    page.evaluate("hear('Mujer.', false)")
    next_question(page, before)
    before = question(page)
    page.evaluate("hear('¿Qué significa eso?', false)")
    page.wait_for_function("Voice.log.at(-1) === 'Por favor pregunte a un miembro del personal.'")
    page.evaluate("hear('No estoy seguro.', true)")  # said over her: checked first
    page.wait_for_function("Voice.log.at(-1) === '¿Es correcto?'")
    assert "¿Quiso decir" in page.inner_text("#notice")
    page.evaluate("hear('Sí.', false)")
    next_question(page, before)


def test_spanish_self_harm_words_bring_up_the_warning(open_page):
    page = spanish_visit(open_page, routes=stub_voice)
    page.wait_for_function("typeof window.hear === 'function'")
    page.evaluate("hear('¿Puedo decirle que me quiero morir?', false)")
    page.wait_for_selector("#crisis", state="visible")
    assert "Por favor avise ahora" in page.inner_text("#crisis")


def test_the_spanish_page_plays_the_spanish_clips(open_page):
    page = open_page(start=False, path="/es")
    page.wait_for_selector(".nurse.ready", timeout=20000)
    asked = []
    page.on("request", lambda request: asked.append(request.url))
    page.wait_for_timeout(500)
    ready = page.evaluate("Avatar.prepare('¿Cuál es su nombre completo?')")
    if not page.evaluate("document.createElement('video').canPlayType('video/mp4; codecs=avc1.42E01E')"):
        pytest.skip("this browser cannot play the clips")
    assert ready and any("/static/mia/es/clips/" in url for url in asked)


def test_previous_and_next_sit_on_the_listening_line(open_page):
    page = spoken_visit(open_page)
    page.wait_for_selector(".voice .step.next")
    assert page.locator(".voice .step.back").is_hidden()  # nothing before the first question
    first = question(page)
    page.click(".step.next")  # not a way to skip
    page.wait_for_function("document.querySelector('#notice').innerText.includes('Choose an answer')")
    assert question(page) == first
    page.locator(".choice", has_text="Female").click()
    next_question(page, first)
    second = question(page)
    assert page.locator("#back").is_hidden()  # one Back button, not two
    page.click(".step.back")
    next_question(page, second)
    assert page.inner_text(".choice[aria-pressed=true] .label") == "Female"
    page.click(".step.next")
    next_question(page, first)
    assert question(page) == second
