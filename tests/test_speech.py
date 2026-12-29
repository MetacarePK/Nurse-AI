import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import main
from app import speech

client = TestClient(main.app)


def start():
    return client.post("/api/session", json={"name": "Voice Patient", "dob": "1950-01-02"}).json()


def test_questions_carry_what_mia_says():
    question = start()["question"]
    assert question["say"].startswith("About you. ")
    assert question["say_choices"] == "You can say: Female; Male; Prefer not to say."


def test_script_speech_is_known_and_patient_words_are_not():
    assert "Is that right?" in speech.known_sentences()
    assert speech.script_sentences()[0] == "You're not alone."
    assert "Did you have it for more than 3 months?" not in speech.known_sentences()
    assert not any("Voice Patient" in sentence for sentence in speech.known_sentences())


def test_voice_is_refused_when_the_models_are_missing(monkeypatch):
    monkeypatch.setattr(speech, "available", lambda *_: False)
    session_id = start()["session_id"]
    assert client.get("/api/voice").json() == {"available": False}
    assert client.post(f"/api/session/{session_id}/speech", json={"text": "Hello."}).status_code == 503
    assert client.post(f"/api/session/{session_id}/listen", content=b"abc").status_code == 503


def test_speech_and_listening_need_a_visit(monkeypatch):
    monkeypatch.setattr(speech, "available", lambda *_: True)
    monkeypatch.setattr(main.mia, "speak", lambda text: b"RIFF")
    monkeypatch.setattr(main.mia, "transcribe", lambda audio, raw=False, lang="en": "yes")
    session_id = start()["session_id"]
    assert client.post(f"/api/session/{session_id}/speech", json={"text": "Hello."}).content == b"RIFF"
    assert client.post(f"/api/session/{session_id}/listen", content=b"abc").json() == {"text": "yes"}
    assert client.post("/api/session/unknown/speech", json={"text": "Hello."}).status_code == 404
    assert client.post("/api/session/unknown/listen", content=b"abc").status_code == 404


def test_every_line_mia_can_say_has_a_clip():
    clips = Path(__file__).resolve().parent.parent / "app" / "static" / "mia" / "clips"
    if not (clips / "index.json").exists():
        pytest.skip("Mia's clips are not installed")
    index = json.loads((clips / "index.json").read_text())
    missing = [line for line in speech.script_sentences() if not (clips / index.get(line, "-")).is_file()]
    assert not missing, f"these lines need new clips: {missing[:5]}"
