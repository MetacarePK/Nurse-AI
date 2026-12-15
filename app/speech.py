"""Mia's voice (Kokoro) and hearing (Whisper), both running on this server.

No audio is sent to another company, and recordings are never written to disk.
Speech for the script's own wording is saved so it is made only once. Anything holding
a patient's words is made on the spot and not saved.
"""
import hashlib
import importlib.util
import io
import logging
import os
import re
import threading
import time
import wave
from functools import lru_cache
from pathlib import Path

from app import audio as recordings
from app.ai_check import REQUIRED_DETAILS
from app.questions import MODULES, build_plan

MODELS = Path(os.getenv("MODELS_DIR") or Path(__file__).parent.parent / "models")
KOKORO_MODEL = MODELS / "kokoro-v1.0.onnx"
KOKORO_VOICES = MODELS / "voices-v1.0.bin"
WHISPER_MODEL = MODELS / "whisper"

# Sentences Mia says besides the questions themselves (the page uses the same wording).
PHRASES = [
    "You're not alone.", "Please tell a staff member now.", "You can also call or text 9 8 8.",
    "Sorry, I didn't catch that.", "Please say just one number.", "Okay, please say it again.",
    "Is that right?", "Take your time.", "I'm listening.", "This is the first question.",
    "Got it.", "You can choose more than one.", "Your responses have been submitted to your care team.",
]


def voice_name():
    return os.getenv("KOKORO_VOICE") or "af_heart"


def available():
    """True once the voice models and their libraries are installed, unless VOICE=off."""
    if (os.getenv("VOICE") or "").strip().lower() == "off":
        return False
    return (all(path.exists() for path in (KOKORO_MODEL, KOKORO_VOICES, WHISPER_MODEL / "model.bin"))
            and all(importlib.util.find_spec(name) for name in ("kokoro_onnx", "faster_whisper")))


def sentences(text):
    """Split the same way as the page, which asks for one sentence at a time."""
    return [part.strip() for part in re.findall(r"[^.?!]+[.?!]*", text) if part.strip()]


def script(question):
    """(what Mia asks, the choices she reads out) for a question as sent to the page."""
    parts = [f"{question['intro']}." if question.get("intro") else "", question["text"]]
    if question["type"] == "multi":
        parts.append("You can choose more than one.")
    labels = question["options"]
    choices = f"You can say: {'; '.join(labels)}." if labels and labels != ["No", "Yes"] else ""
    return " ".join(part for part in parts if part), choices


def _every_question():
    """All questions in the script, found by answering so that every branch opens."""
    scores = {"q1_1_proxy": 1, "q2_1a": 3, "q2_6": 3, "q3_2": 1, "q3_4": 1, "q4_1": 1, "q4_2": 1, "q5_1a": 2,
              "q5_4": 1, "q6_1": 1, "q6_2": 1, "q6_3": 1, "q6_3_opioid": 1, "q6_4": 1}
    for age, sex, visit, tobacco in ((67, "Female", "Yes, this is my first", 2),
                                     (60, "Male", "No, I've had one before", 1)):
        answers = {qid: {"values": [], "score": score} for qid, score in (scores | {"q3_1": tobacco}).items()}
        answers["sex"] = {"values": [sex], "score": 0}
        answers["visit_type"] = {"values": [visit], "score": 0}
        answers["q1_1"] = {"values": ["Interpreter", "Caregiver Present"], "score": 0}
        yield from build_plan({"age": age}, answers)


@lru_cache(maxsize=1)
def known_sentences():
    """Everything Mia can say that holds nothing about a patient."""
    lines = list(PHRASES) + [f"{name}." for name in MODULES]
    lines += [ask for details in REQUIRED_DETAILS.values() for ask in details.values()]
    for question in _every_question():
        labels = [option["label"] for option in question["options"]]
        lines += script({"text": question["text"], "type": question["type"], "options": labels})
        lines += [f"Got it: {label}." for label in labels]
    return frozenset(sentence for line in lines for sentence in sentences(line))


def _spoken_form(text):
    return re.sub(r"(\d)–(\d)", r"\1 to \2", text).replace("+", " or more")


def _wav(samples, rate):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes((samples.clip(-1, 1) * 32767).astype("<i2").tobytes())
    return buffer.getvalue()


class Mia:
    """The two models, loaded when first needed. Each handles one request at a time."""

    def __init__(self, cache):
        self.cache = Path(cache)
        self._speaking = threading.Lock()
        self._hearing = threading.Lock()
        self._kokoro = None
        self._whisper = None

    @staticmethod
    def _threads():
        return int(os.getenv("VOICE_THREADS") or 2)

    def _voice_model(self):
        if self._kokoro is None:
            import onnxruntime
            from kokoro_onnx import Kokoro
            options = onnxruntime.SessionOptions()
            options.intra_op_num_threads = self._threads()
            session = onnxruntime.InferenceSession(str(KOKORO_MODEL), options, providers=["CPUExecutionProvider"])
            self._kokoro = Kokoro.from_session(session, str(KOKORO_VOICES))
        return self._kokoro

    def _hearing_model(self):
        if self._whisper is None:
            from faster_whisper import WhisperModel
            self._whisper = WhisperModel(str(WHISPER_MODEL), device="cpu", compute_type="int8",
                                         cpu_threads=self._threads())
        return self._whisper

    def speak(self, text):
        """`text` as WAV audio."""
        keep = text in known_sentences()
        speed = float(os.getenv("KOKORO_SPEED") or 1.0)
        path = self.cache / (hashlib.sha256(f"{voice_name()}|{speed}|{text}".encode()).hexdigest() + ".wav")
        if keep and path.exists():
            return path.read_bytes()
        with self._speaking:
            samples, rate = self._voice_model().create(_spoken_form(text), voice=voice_name(),
                                                       speed=speed, lang="en-us")
            audio = _wav(samples, rate)
            if keep:
                self.cache.mkdir(parents=True, exist_ok=True)
                temporary = path.with_suffix(".tmp")
                temporary.write_bytes(audio)
                os.replace(temporary, path)
        return audio

    def transcribe(self, audio):
        """The words in a recording, or "" if there were none."""
        samples = recordings.decode(audio)  # decoded here: faster-whisper's own decoder is version-sensitive
        if len(samples) < 1600:  # under a tenth of a second
            return ""
        with self._hearing:
            segments, _ = self._hearing_model().transcribe(
                samples, language="en", beam_size=5, vad_filter=True,
                condition_on_previous_text=False)
            return " ".join(s.text.strip() for s in segments if s.no_speech_prob < 0.6).strip()

    def warm(self):
        """Make the script's speech ahead of time, so questions play without a wait."""
        try:
            with self._hearing:
                self._hearing_model()
            for sentence in sorted(known_sentences()):
                self.speak(sentence)
                time.sleep(0.2)  # lets a waiting patient go first
            logging.info("Mia's voice is ready")
        except Exception:
            logging.exception("Could not prepare Mia's voice")
