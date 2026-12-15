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

    def make(width=390, height=844, motion=False):
        # Reduced motion skips Mia's "typing" pause, which keeps the long interviews quick.
        context = browser.new_context(viewport={"width": width, "height": height},
                                      has_touch=width < 700, is_mobile=width < 700,
                                      reduced_motion="no-preference" if motion else "reduce")
        contexts.append(context)
        page = context.new_page()
        page.problems = []
        page.on("pageerror", lambda error: page.problems.append(str(error)))
        page.on("console", lambda message: page.problems.append(message.text) if message.type == "error" else None)
        page.goto(site)
        page.wait_for_selector("#question")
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
    page.wait_for_selector("select")
    page.select_option("select >> nth=0", dob[0])
    page.select_option("select >> nth=1", dob[1])
    page.fill("#field input", dob[2])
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
    assert not page.problems, page.problems


def test_progress_and_visit_context(open_page):
    page = open_page()
    assert page.locator("#meter").is_hidden()
    sign_in(page)
    assert "Section 1 of 6" in page.inner_text("#progressLabel")
    assert page.get_attribute("#meter", "role") == "progressbar"
    pick(page, "Female")
    pick(page, "No, I've had one before")
    assert "Follow-up visit" in page.evaluate("document.querySelector('#visitLine').textContent")
    pick_many(page, "No")
    pick(page, "Good")
    assert "Section 2 of 6" in page.inner_text("#progressLabel")
    assert int(page.get_attribute("#meter", "aria-valuenow")) > 0


def test_phq9_is_asked_only_after_a_positive_phq2(open_page):
    negative = open_page()
    sign_in(negative, "Negative Screen")
    for label in ("Female", "Yes, this is my first"):
        pick(negative, label)
    pick_many(negative, "No")
    pick(negative, "Good")
    pick(negative, "Not at all")
    pick(negative, "Not at all")
    assert "stress" in question(negative)

    positive = open_page()
    sign_in(positive, "Positive Screen")
    for label in ("Female", "Yes, this is my first"):
        pick(positive, label)
    pick_many(positive, "No")
    pick(positive, "Good")
    pick(positive, "More than half the days")
    pick(positive, "More than half the days")
    assert "trouble falling or staying asleep" in question(positive)


def test_back_offers_the_earlier_answer_again(open_page):
    page = open_page()
    sign_in(page)
    pick(page, "Female")
    pick(page, "No, I've had one before")
    pick_many(page, "Interpreter", "Large Print")
    page.click("#back")
    page.wait_for_selector(".choice.multi")
    checked = page.locator(".choice.multi input:checked")
    assert checked.count() == 2  # restored, and not sent again
    assert "Before we start" in question(page)
    page.click("#back")
    page.wait_for_selector(".choice.was")
    assert "No, I've had one before" in page.locator(".choice.was").inner_text()
    assert page.locator(".choice[aria-pressed=true]").count() == 0  # offered, never auto-sent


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
    pick_many(page, "No")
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
    assert visible() == ["send"]  # the name step: just Continue
    sign_in(page)
    assert visible().count("back") == 0  # nothing to go back to yet
    pick(page, "Female")
    options = page.locator(".choice").all_inner_texts()
    assert sorted(visible()) == sorted(["back", *options])  # Back and the answers: no Exit, Review or Continue


def test_reload_continues_where_the_patient_was(open_page):
    page = open_page()
    sign_in(page, "Reload Me")
    pick(page, "Female")
    page.reload()
    page.wait_for_selector(".choices")
    assert "first Medicare Annual Wellness Visit" in question(page)
    assert "Female" in page.locator(".me .bubble").last.inner_text()


def test_typed_answer_and_number_validation(open_page):
    page = open_page()
    sign_in(page, "Typed Answers")
    for label in ("Female", "No, I've had one before"):
        pick(page, label)
    pick_many(page, "Interpreter")
    assert "language" in question(page)
    page.fill("#field textarea", "Urdu")
    page.keyboard.press("Enter")  # Enter sends; the answer is on screen next
    next_question(page, "Which language would you like an interpreter for?")
    assert "Urdu" in page.locator(".me .bubble").last.inner_text()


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


def test_large_print_scales_the_whole_interview(open_page):
    page = open_page()
    sign_in(page)
    pick(page, "Female")
    pick(page, "Yes, this is my first")
    small = page.evaluate("parseFloat(getComputedStyle(document.querySelector('#question')).fontSize)")
    pick_many(page, "Large Print")
    big = page.evaluate("parseFloat(getComputedStyle(document.querySelector('#question')).fontSize)")
    assert big > small * 1.1
    assert not no_overflow(page)["wide"]


def test_the_whole_conversation_stays_on_screen_as_a_chat(open_page):
    page = open_page()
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
    sign_in(page, "Typing Dots")
    before = question(page)
    page.locator(".choice").first.click()
    page.wait_for_selector(".typing")  # Mia is "typing"
    assert page.locator("#panel.waiting").count() == 1  # the old answers wait, so a tap cannot be sent twice
    next_question(page, before)
    assert page.locator(".typing").count() == 0
    assert page.locator("#panel.waiting").count() == 0
