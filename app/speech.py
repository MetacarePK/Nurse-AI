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
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

from app import audio as recordings
from app import spanish
from app.ai_check import REQUIRED_DETAILS
from app.questions import MODULES, build_plan

MODELS = Path(os.getenv("MODELS_DIR") or Path(__file__).parent.parent / "models")
KOKORO_MODEL = MODELS / "kokoro-v1.0.onnx"
KOKORO_VOICES = MODELS / "voices-v1.0.bin"
WHISPER_MODEL = MODELS / "whisper"
WHISPER_ES_MODEL = MODELS / "whisper-es"  # a multilingual model: the English one can't hear Spanish

# Sentences Mia says besides the questions themselves (the page uses the same wording).
PHRASES = [
    "You're not alone.", "Please tell a staff member now.", "You can also call or text 9 8 8.",
    "Sorry, I didn't catch that.", "Please say just one number.", "Okay, please say it again.",
    "Is that right?", "Take your time.", "I'm listening.", "This is the first question.",
    "Okay.", "Got it.", "You can choose more than one.", "Your responses have been submitted to your care team.",
    "Please ask a staff member.", "Thank you.", "What is your full name?", "What is your date of birth?",
]


def voice_name():
    return os.getenv("KOKORO_VOICE") or "af_heart"


def available(lang="en"):
    """True once the voice models and their libraries are installed, unless VOICE=off.

    Spanish needs its own hearing model and Mia's recordings; her voice is not made on the server.
    """
    if (os.getenv("VOICE") or "").strip().lower() == "off":
        return False
    if lang == "es":
        return bool((WHISPER_ES_MODEL / "model.bin").exists() and spanish.recordings()
                    and importlib.util.find_spec("faster_whisper"))
    return (all(path.exists() for path in (KOKORO_MODEL, KOKORO_VOICES, WHISPER_MODEL / "model.bin"))
            and all(importlib.util.find_spec(name) for name in ("kokoro_onnx", "faster_whisper")))


def sentences(text):
    """Split the same way as the page, which asks for one sentence at a time."""
    return [part.strip() for part in re.findall(r"[^.?!;]+[.?!;]*", text) if part.strip()]


def script(question, lang="en"):
    """(what Mia asks, the choices she reads out) for a question as sent to the page."""
    more, lead, plain = (("Puede elegir más de una.", "Puede decir: ", ["No", "Sí"]) if lang == "es" else
                         ("You can choose more than one.", "You can say: ", ["No", "Yes"]))
    parts = [f"{question['intro']}." if question.get("intro") else "", question["text"]]
    if question["type"] == "multi":
        parts.append(more)
    labels = question["options"]
    choices = f"{lead}{'; '.join(labels)}." if labels and labels != plain else ""
    return " ".join(part for part in parts if part), choices


def _every_question():
    """All questions in the script, found by answering so that every branch opens."""
    scores = {"q2_1a": 3, "q2_6": 3, "q3_2": 1, "q3_4": 1, "q4_1": 1, "q4_2": 1, "q5_1a": 2,
              "q5_4": 1, "q6_1": 1, "q6_2": 1, "q6_3": 1, "q6_3_opioid": 1, "q6_4": 1}
    for age, sex, visit, tobacco in ((67, "Female", "Yes, this is my first", 2),
                                     (60, "Male", "No, I've had one before", 1)):
        answers = {qid: {"values": [], "score": score} for qid, score in (scores | {"q3_1": tobacco}).items()}
        answers["sex"] = {"values": [sex], "score": 0}
        answers["visit_type"] = {"values": [visit], "score": 0}
        yield from build_plan({"age": age}, answers)


@lru_cache(maxsize=1)
def script_sentences():
    """Everything Mia can say that holds nothing about a patient, in the order a visit reaches it."""
    lines = list(PHRASES) + [f"{name}." for name in MODULES]
    lines += [ask for details in REQUIRED_DETAILS.values() for ask in details.values()]
    for question in _every_question():
        labels = [option["label"] for option in question["options"]]
        lines += script({"text": question["text"], "type": question["type"], "options": labels})
    return tuple(dict.fromkeys(sentence for line in lines for sentence in sentences(line)))


@lru_cache(maxsize=1)
def known_sentences():
    return frozenset(script_sentences())


def _spoken_form(text):
    return re.sub(r"(\d)–(\d)", r"\1 to \2", text).replace("+", " or more")


def _compress(samples, rate):
    """Speech as AAC in an mp4 file: a tenth of the size of WAV, which is what a phone network feels."""
    import av
    import numpy
    pcm = numpy.clip(samples, -1, 1).astype("float32")
    pcm = numpy.pad(pcm, (0, -len(pcm) % 1024))  # the encoder takes whole blocks
    buffer = io.BytesIO()
    with av.open(buffer, "w", format="mp4") as out:
        stream = out.add_stream("aac", rate=rate)
        stream.layout = "mono"
        stream.bit_rate = 64000
        for start in range(0, len(pcm), 1024):
            frame = av.AudioFrame.from_ndarray(pcm[None, start:start + 1024], format="fltp", layout="mono")
            frame.sample_rate = rate
            frame.pts = start
            out.mux(stream.encode(frame))
        out.mux(stream.encode(None))
    return buffer.getvalue()


class Mia:
    """The two models, loaded when first needed. Each handles one request at a time."""

    def __init__(self, cache):
        self.cache = Path(cache)
        self._speaking = threading.Lock()
        self._hearing = threading.Lock()
        self._kokoro = None
        self._whisper = None
        self._spanish = None
        self._patients = 0       # requests from patients being worked on now
        self._last_patient = 0.0  # when the last one finished
        self._count = threading.Lock()

    @staticmethod
    def _threads():
        return int(os.getenv("VOICE_THREADS") or min(4, os.cpu_count() or 2))

    @contextmanager
    def _for_a_patient(self):
        """While a patient is waiting, the background preparation stands aside."""
        with self._count:
            self._patients += 1
        try:
            yield
        finally:
            with self._count:
                self._patients -= 1
                self._last_patient = time.monotonic()

    def _voice_model(self):
        if self._kokoro is None:
            import onnxruntime
            from kokoro_onnx import Kokoro
            options = onnxruntime.SessionOptions()
            options.intra_op_num_threads = self._threads()
            session = onnxruntime.InferenceSession(str(KOKORO_MODEL), options, providers=["CPUExecutionProvider"])
            self._kokoro = Kokoro.from_session(session, str(KOKORO_VOICES))
        return self._kokoro

    def _load(self, folder):
        from faster_whisper import WhisperModel
        return WhisperModel(str(folder), device="cpu", compute_type="int8", cpu_threads=self._threads())

    def _hearing_model(self, lang="en"):
        if lang == "es":
            self._spanish = self._spanish or self._load(WHISPER_ES_MODEL)
            return self._spanish
        self._whisper = self._whisper or self._load(WHISPER_MODEL)
        return self._whisper

    def _make(self, text):
        speed = float(os.getenv("KOKORO_SPEED") or 1.0)
        with self._speaking:
            samples, rate = self._voice_model().create(_spoken_form(text), voice=voice_name(),
                                                       speed=speed, lang="en-us")
        return _compress(samples, rate)

    def speak(self, text, patient=True):
        """`text` as audio (AAC in mp4). Script wording is made once and kept."""
        keep = text in known_sentences()
        speed = os.getenv("KOKORO_SPEED") or "1.0"
        name = hashlib.sha256(f"aac|{voice_name()}|{speed}|{text}".encode()).hexdigest() + ".m4a"
        path = self.cache / name
        if keep and path.exists():
            return path.read_bytes()
        started = time.monotonic()
        if patient:
            with self._for_a_patient():
                audio = self._make(text)
            logging.info("Spoke %d characters in %.1fs (not prepared ahead)", len(text), time.monotonic() - started)
        else:
            audio = self._make(text)
        if keep:
            self.cache.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(".tmp")
            temporary.write_bytes(audio)
            os.replace(temporary, path)
        return audio

    def transcribe(self, recording, raw=False, lang="en"):
        """The words in a recording, or "" if there were none. `raw` means 16 kHz samples, not a file."""
        started = time.monotonic()
        # Decoded here: faster-whisper's own decoder is version-sensitive.
        samples = recordings.pcm(recording) if raw else recordings.decode(recording)
        if len(samples) < 1600:  # under a tenth of a second
            return ""
        with self._for_a_patient(), self._hearing:
            # Short replies need no second guesses: one candidate, and no retries at higher temperatures.
            segments, _ = self._hearing_model(lang).transcribe(
                samples, language=lang, beam_size=1, best_of=1, temperature=0.0, without_timestamps=True,
                vad_filter=True, condition_on_previous_text=False)
            words = " ".join(s.text.strip() for s in segments if s.no_speech_prob < 0.6).strip()
        logging.info("Heard %.1fs of audio in %.1fs", len(samples) / 16000, time.monotonic() - started)
        return words

    def warm(self):
        """Make the script's speech ahead of time, so questions play without a wait."""
        try:
            with self._hearing:
                self._hearing_model()
                if available("es"):
                    self._hearing_model("es")
            todo = [s for s in script_sentences() if not (self.cache / (
                hashlib.sha256(f"aac|{voice_name()}|{os.getenv('KOKORO_SPEED') or '1.0'}|{s}".encode()).hexdigest()
                + ".m4a")).exists()]
            for done, sentence in enumerate(todo, start=1):
                while self._patients or time.monotonic() - self._last_patient < 4:
                    time.sleep(0.5)  # a patient is talking to Mia: wait
                self.speak(sentence, patient=False)
                if done % 25 == 0 or done == len(todo):
                    logging.info("Mia's voice: %d of %d sentences prepared", done, len(todo))
            logging.info("Mia's voice is ready")
        except Exception:
            logging.exception("Could not prepare Mia's voice")
