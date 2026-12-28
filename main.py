"""AI Nurse: Annual Wellness Visit chatbot.  Run with:  uvicorn main:app --reload"""
import io
import logging
import os
import re
import secrets
import threading
import time
import zipfile
from datetime import date, datetime
from pathlib import Path
from typing import Literal, Optional

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, PlainTextResponse, Response
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app import ai_check, speech, voice
from app.answers import AnswerError, mentions_crisis, parse_answer
from app.drafts import Drafts
from app.pdf_report import build_pdf, build_text, pretty_date, report_filename
from app.questions import MODULES, build_plan, next_question, visit_kind
from app.stats import Stats

ROOT = Path(__file__).parent
STATIC = ROOT / "app" / "static"
load_dotenv(ROOT / ".env")
logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(message)s")

ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD") or ""
SESSION_TTL = 24 * 60 * 60  # seconds of inactivity before a visit is forgotten
MAX_RECORDING = 3 * 1024 * 1024  # bytes: well over the 25 seconds the page records
REPORTS_DIR = Path(os.getenv("REPORTS_DIR") or ROOT / "reports")

app = FastAPI(title="AI Nurse", docs_url=None, redoc_url=None, openapi_url=None)
stats = Stats(os.getenv("STATS_DB") or ROOT / "data" / "stats.db")

# Visits in progress are kept in memory and copied to disk next to the stats database.
# A finished visit is saved in REPORTS_DIR as a PDF, with a plain-text copy beside it.
drafts = Drafts(stats.path.parent / "drafts")
sessions = drafts.load()
lock = threading.Lock()

mia = speech.Mia(stats.path.parent / "speech")
if speech.available():
    threading.Thread(target=mia.warm, daemon=True).start()


class StartBody(BaseModel):
    name: str = Field(max_length=80)
    dob: str


class AnswerBody(BaseModel):
    question_id: str
    choices: Optional[list[int]] = None
    text: Optional[str] = Field(default=None, max_length=2000)
    follow_up: bool = False  # true when replying to an "also tell us..." question
    spoken: bool = False  # true when `text` is what the patient said aloud


@app.middleware("http")
async def no_store(request, call_next):
    response = await call_next(request)
    # The nurse's files are a few MB and hold nothing about a patient: kept, and checked before reuse.
    library = request.url.path.startswith(("/static/vendor/", "/static/mia/"))
    response.headers["Cache-Control"] = "no-cache" if library else "no-store"
    return response


def forget_expired(now):
    for key in [k for k, v in sessions.items() if now - v["seen"] > SESSION_TTL]:
        del sessions[key]
        drafts.delete(key)


def unfinished_visit(name, dob):
    """The most recent half-finished visit for this name and date of birth, if any."""
    matches = [
        (session["seen"], session_id) for session_id, session in sessions.items()
        if session["patient"]["name"].casefold() == name.casefold() and session["patient"]["dob"] == dob
        and next_question(session["patient"], session["answers"])
    ]
    return max(matches)[1] if matches else None


def get_session(session_id):
    now = time.time()
    forget_expired(now)
    session = sessions.get(session_id)
    if not session:
        raise HTTPException(404, "This visit has expired. Please start again.")
    session["seen"] = now
    return session


def save_report(session):
    """Writes the finished visit's PDF and text to REPORTS_DIR. Neither is sent to the patient."""
    content = build_pdf(session["patient"], session["answers"])
    text = build_text(session["patient"], session["answers"])
    path = session.get("report")
    if not path:
        REPORTS_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
        # Never overwrite another visit by a patient with the same name and date of birth.
        name = Path(report_filename(session["patient"]))
        path, copy = REPORTS_DIR / name, 1
        while path.exists():
            copy += 1
            path = REPORTS_DIR / f"{name.stem}_{copy}{name.suffix}"
    # The PDF goes last: a report is listed once its PDF exists, and by then the text is there too.
    for target, data in ((path.with_suffix(".txt"), text.encode()), (path, content)):
        target.touch(mode=0o600)
        target.write_bytes(data)
    session["report"] = path
    stats.mark_pdf(session["visit_id"])


def state(session_id, session):
    patient, answers, order = session["patient"], session["answers"], session["order"]
    plan = build_plan(patient, answers)
    by_id = {q["id"]: q for q in plan}
    question = next_question(patient, answers)

    def intro_for(qid):
        module = by_id[qid]["module"]
        first = next(q["id"] for q in plan if q["module"] == module)
        return MODULES[module] if qid == first else None

    history = [{
        "question": by_id[qid]["text"],
        "intro": intro_for(qid),
        "answer": ", ".join(answers[qid]["values"]),
    } for qid in order if qid in by_id]

    current, progress = None, 100
    if question:
        module = question["module"]
        in_module = [q for q in plan if q["module"] == module]
        done = sum(q["id"] in answers for q in in_module)
        progress = round(100 * (module + done / len(in_module)) / len(MODULES))
        current = {
            "id": question["id"],
            "text": question["text"],
            "intro": intro_for(question["id"]),
            "type": question["type"],
            "options": [o["label"] for o in question["options"]],
            "exclusive": question.get("exclusive"),
            "suggestions": question.get("suggestions", []),
            "placeholder": question.get("placeholder", "Select an option or type your answer"),
            "hint": question.get("hint"),
            "module": module,
        }

    pending = session.get("pending")
    if current and pending and pending["question_id"] == current["id"]:
        current.update(follow_up=True, asked=current["text"], said=pending["reply"], text=pending["ask"],
                       suggestions=[], placeholder="Type your answer")

    if current:
        current["say"], current["say_choices"] = speech.script(current)

    dob = date.fromisoformat(patient["dob"])
    return {
        "session_id": session_id,
        "patient": {"name": patient["name"], "dob": pretty_date(dob)},
        "history": history,
        "question": current,
        "modules": MODULES,
        "visit": visit_kind(answers),
        "progress": progress,
        "crisis": patient["crisis_text"] or answers.get("q2_2_9", {}).get("score", 0) >= 1,
    }


@app.post("/api/session")
def start(body: StartBody):
    name = " ".join(body.name.split())
    if name.islower() or name.isupper():
        name = name.title()
    if len(name) < 2 or not re.search(r"[^\W\d_]", name) or re.search(r"\d", name):
        raise HTTPException(422, "Please enter your full name using letters.")
    try:
        dob = date.fromisoformat(body.dob)
    except ValueError:
        raise HTTPException(422, "That date doesn't exist. Please check your date of birth.") from None
    today = date.today()
    age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
    if dob > today or age > 120:
        raise HTTPException(422, "Please check your date of birth.")

    with lock:
        forget_expired(time.time())
        session_id = unfinished_visit(name, dob.isoformat())
        if session_id:
            session = get_session(session_id)
            return state(session_id, session) | {"resumed": bool(session["order"])}

        session_id = secrets.token_urlsafe(24)
        sessions[session_id] = {
            "patient": {"name": name, "dob": dob.isoformat(), "age": age, "crisis_text": False},
            "answers": {}, "order": [], "pending": None, "seen": time.time(),
            "visit_id": secrets.token_hex(12),
        }
        drafts.save(session_id, sessions[session_id])
        return state(session_id, sessions[session_id])


@app.get("/api/session/{session_id}")
def resume(session_id: str):
    with lock:
        return state(session_id, get_session(session_id))


def current_question(session_id, body):
    """The visit and its open question, provided the request was made for that question."""
    session = get_session(session_id)
    question = next_question(session["patient"], session["answers"])
    if not question or question["id"] != body.question_id or bool(session.get("pending")) != body.follow_up:
        raise HTTPException(409, "That question was already answered.")
    return session, question


# Self-harm: what the AI thinks was meant is never saved without the patient's "yes".
ALWAYS_CONFIRM = {"q2_2_9"}


@app.post("/api/session/{session_id}/answer")
def answer(session_id: str, body: AnswerBody):
    with lock:
        _, question = current_question(session_id, body)

    # The AI check takes a moment, so it runs without holding up other patients.
    # It is asked once per question: whatever the follow-up reply says is accepted.
    follow_ups = []
    text = (body.text or "").strip()
    if question["type"] == "text" and not body.follow_up and 0 < len(text) <= 500:
        follow_ups = ai_check.follow_ups(question, text)

    # A spoken choice the rules can't read is put to the AI: what did the patient mean?
    meant = None
    if body.spoken and question["type"] in ("single", "multi") and text:
        try:
            voice.interpret(question, text)
        except AnswerError:
            meant = ai_check.understand(question, text)

    with lock:
        session, question = current_question(session_id, body)
        try:
            choices, reply = body.choices, body.text
            if body.spoken and question["type"] != "text":
                if meant and meant["sure"] and question["id"] not in ALWAYS_CONFIRM:
                    choices, reply = meant["choices"], None
                else:
                    choices, reply = voice.interpret(question, reply or "")
            parsed = parse_answer(question, choices, reply)
        except AnswerError as error:
            guess = None
            if body.spoken and meant and question["type"] == "single":
                guess = meant["choices"][0]
            elif body.spoken:
                guess = voice.closest(question, body.text or "")
            if mentions_crisis(body.text):
                session["patient"]["crisis_text"] = True
                drafts.save(session_id, session)
            elif guess is None:
                raise HTTPException(422, str(error)) from None
            return state(session_id, session) | {"error": str(error), "guess": guess}
        if mentions_crisis(body.text):
            session["patient"]["crisis_text"] = True

        if follow_ups:
            session["pending"] = {"question_id": question["id"], "reply": parsed["values"][0],
                                  "ask": " ".join(follow_ups)}
            drafts.save(session_id, session)
            return state(session_id, session)
        if session.get("pending"):
            parsed["values"] = [f"{session['pending']['reply']}; {parsed['values'][0]}"]
            session["pending"] = None

        session["answers"][question["id"]] = parsed
        session["order"].append(question["id"])
        stats.set_answers(session["visit_id"], len(session["order"]))
        if not next_question(session["patient"], session["answers"]):
            try:
                save_report(session)
            except Exception:
                logging.exception("Could not save the report")
                # Undo the last answer so that sending it again retries the save.
                del session["answers"][session["order"].pop()]
                stats.set_answers(session["visit_id"], len(session["order"]))
                raise HTTPException(500, "We couldn't save your answers. Please try again, or tell a staff member.")
            drafts.delete(session_id)  # the PDF is now the record
        else:
            drafts.save(session_id, session)
        return state(session_id, session)


@app.post("/api/session/{session_id}/back")
def back(session_id: str):
    with lock:
        session = get_session(session_id)
        if session.get("pending"):  # undo the half-given answer first
            session["pending"] = None
            drafts.save(session_id, session)
        elif session["order"]:
            del session["answers"][session["order"].pop()]
            stats.set_answers(session["visit_id"], len(session["order"]))
            drafts.save(session_id, session)
        return state(session_id, session)


@app.delete("/api/session/{session_id}", status_code=204)
def end(session_id: str):
    with lock:
        if sessions.pop(session_id, None):
            drafts.delete(session_id)


class SpeechBody(BaseModel):
    text: str = Field(min_length=1, max_length=600)


def require_speech():
    if not speech.available():
        raise HTTPException(503, "Voice isn't available.")


def require_voice(session_id):
    """Speech is only made or understood for a visit in progress."""
    with lock:
        get_session(session_id)
    require_speech()


@app.get("/api/voice")
def voice_status():
    return {"available": speech.available()}


@app.post("/api/session/{session_id}/speech")
def speak_aloud(session_id: str, body: SpeechBody):
    require_voice(session_id)
    return Response(mia.speak(body.text.strip()), media_type="audio/mp4")


@app.post("/api/session/{session_id}/listen")
async def hear_reply(session_id: str, request: Request):
    """The words in the recording sent as the request body. The recording is not saved."""
    await run_in_threadpool(require_voice, session_id)
    return await words_in(request)


async def words_in(request: Request):
    audio = bytearray()
    async for chunk in request.stream():
        audio += chunk
        if len(audio) > MAX_RECORDING:
            raise HTTPException(413, "That recording is too long.")
    raw = request.headers.get("content-type", "").startswith("audio/pcm")
    return {"text": await run_in_threadpool(mia.transcribe, bytes(audio), raw) if audio else ""}


# Mia asks for the name and date of birth aloud, before there is a visit to speak or listen for.
class DetailBody(BaseModel):
    field: Literal["name", "dob"]
    text: str = Field(min_length=1, max_length=200)


@app.post("/api/intake/speech")
def speak_before_the_visit(body: SpeechBody):
    """Her questions, and reading a name or birth date back. Only the script's own lines are saved."""
    require_speech()
    text = body.text.strip()
    if len(text) > 200:
        raise HTTPException(413, "That is too long to say.")
    return Response(mia.speak(text), media_type="audio/mp4")


@app.post("/api/intake/listen")
async def hear_before_the_visit(request: Request):
    require_speech()
    return await words_in(request)


@app.post("/api/intake/read")
def read_detail(body: DetailBody):
    """The name or birth date in what was heard, or null if it wasn't clear."""
    read = voice.heard_name if body.field == "name" else voice.heard_date
    return {"value": read(body.text)}


basic = HTTPBasic(auto_error=False)

REPORT_NAME = re.compile(r"(?P<name>.+)_DOB-(?P<dob>\d{4}-\d{2}-\d{2})_AWV-\d{4}-\d{2}-\d{2}(_\d+)?\.pdf")


def admin_guard(credentials: Optional[HTTPBasicCredentials] = Depends(basic)):
    """The dashboard hands out patient reports, so it stays closed until a password is set."""
    if not ADMIN_PASSWORD:
        raise HTTPException(503, "Set ADMIN_PASSWORD in the .env file, then restart the app.")
    if credentials and credentials.username == "admin" and secrets.compare_digest(
            credentials.password.encode(), ADMIN_PASSWORD.encode()):
        return
    raise HTTPException(401, "Login required", headers={"WWW-Authenticate": "Basic"})


def saved_reports():
    """The finished reports on disk, newest first."""
    reports = []
    for path in REPORTS_DIR.glob("*.pdf"):
        match = REPORT_NAME.fullmatch(path.name)
        if match:
            modified = path.stat().st_mtime
            reports.append({
                "file": path.name,
                "name": match["name"].replace("-", " "),
                "dob": pretty_date(date.fromisoformat(match["dob"])),
                "completed": datetime.fromtimestamp(modified).isoformat(timespec="minutes"),
                "modified": modified,
                "text": path.with_suffix(".txt").exists(),  # reports saved before text copies have none
            })
    return sorted(reports, key=lambda r: r["modified"], reverse=True)


@app.get("/admin", dependencies=[Depends(admin_guard)])
def admin_page():
    return FileResponse(STATIC / "admin.html")


@app.get("/api/admin/stats", dependencies=[Depends(admin_guard)])
def admin_stats():
    return stats.summary()


@app.get("/api/admin/reports", dependencies=[Depends(admin_guard)])
def admin_reports():
    return saved_reports()


@app.get("/api/admin/reports/{filename}", dependencies=[Depends(admin_guard)])
def admin_download(filename: str):
    # Only names that are in the listing are served, so no other file can be reached.
    if not any(r["file"] == filename for r in saved_reports()):
        raise HTTPException(404, "Report not found.")
    return FileResponse(REPORTS_DIR / filename, media_type="application/pdf", filename=filename)


@app.get("/api/admin/reports/{filename}/text", dependencies=[Depends(admin_guard)])
def admin_text(filename: str):
    """The report as plain text, for pasting into the medical record."""
    if not any(r["file"] == filename and r["text"] for r in saved_reports()):
        raise HTTPException(404, "There is no text copy of this report.")
    return PlainTextResponse((REPORTS_DIR / filename).with_suffix(".txt").read_text(encoding="utf-8"))


@app.delete("/api/admin/reports/{filename}", status_code=204, dependencies=[Depends(admin_guard)])
def admin_delete(filename: str):
    """Removes one finished report for good. The dashboard totals still count it as generated."""
    if not any(r["file"] == filename for r in saved_reports()):
        raise HTTPException(404, "Report not found.")
    (REPORTS_DIR / filename).unlink(missing_ok=True)
    (REPORTS_DIR / filename).with_suffix(".txt").unlink(missing_ok=True)


@app.get("/api/admin/reports.zip", dependencies=[Depends(admin_guard)])
def admin_download_all():
    reports = saved_reports()
    if not reports:
        raise HTTPException(404, "There are no reports yet.")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for report in reports:
            path = REPORTS_DIR / report["file"]
            archive.write(path, path.name)
            if report["text"]:
                archive.write(path.with_suffix(".txt"), path.with_suffix(".txt").name)
    name = f"AWV-reports_{date.today().isoformat()}.zip"
    return Response(buffer.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.get("/")
def home():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
