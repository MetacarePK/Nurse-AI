"""The Spanish page: its wording matches Mia's recordings, replies are understood, and reports stay in English."""
import json

import pytest
from fastapi.testclient import TestClient

import main
from app import spanish, speech
from app.ai_check import REQUIRED_DETAILS
from app.answers import AnswerError, mentions_crisis
from app.voice import closest, heard_date, heard_name, interpret
from test_voice import QUESTIONS

client = TestClient(main.app)


def every_question():
    for question in speech._every_question():
        yield question, [o["label"] for o in question["options"]]


def test_every_line_has_spanish_wording_a_recording_and_a_clip():
    lines = []
    for question, labels in every_question():
        assert question["text"] in spanish.TEXT
        assert all(label in spanish.LABELS for label in labels)
        assert all(s in spanish.OTHER or s.replace(".", "").isdigit() for s in question.get("suggestions", []))
        said = {"text": spanish.said(question["text"]), "type": question["type"],
                "options": [spanish.label(label) for label in labels]}
        lines += speech.script(said, "es")
    lines += [f"{name}." for name in spanish.MODULE_NAMES.values()]
    lines += [spanish.TEXT[ask] for details in REQUIRED_DETAILS.values() for ask in details.values()]
    lines += ["¿Es correcto?", "Gracias.", "¿Cuál es su nombre completo?", "¿Cuál es su fecha de nacimiento?",
              "Perdón, no le entendí.", "Tómese su tiempo. Le escucho.", "Por favor pregunte a un miembro del personal.",
              "No está solo. Por favor avise ahora a un miembro del personal."]
    sentences = {s for line in lines for s in speech.sentences(line)}
    assert not sentences - set(spanish.recordings()), "no recording"
    clips = spanish.FOLDER / "clips"
    index = json.loads((clips / "index.json").read_text(encoding="utf-8"))
    missing = [s for s in sentences if not (clips / index.get(s, "-")).is_file()]
    assert not missing, f"no clip: {missing}"


@pytest.mark.parametrize("qid, said, expected", [
    ("q5_1a", "No, no me he caído.", ["No"]),
    ("q5_1a", "Sí.", ["Yes"]),
    ("q5_1a", "claro que sí", ["Yes"]),
    ("visit_type", "es la primera vez", ["Yes, this is my first"]),
    ("visit_type", "no, ya he tenido una antes", ["No, I've had one before"]),
    ("q2_1a", "casi todos los días", ["Nearly every day"]),
    ("q2_1a", "Ningún día.", ["Not at all"]),
    ("q1_2", "muy buena", ["Very Good"]),
    ("q2_3", "casi nunca", ["Almost Never"]),
    ("q3_3a", "tres o cuatro tragos", ["3–4"]),
    ("q3_3b", "menos de una vez al mes", ["Less than monthly"]),
    ("q3_1", "fumaba antes", ["Former user"]),
    ("q4_1_bathing", "no necesito ayuda", ["Independent"]),
    ("q5_3", "alfombras sueltas y no hay detector de humo",
     ["No working smoke or carbon monoxide detector", "Loose rugs, poor lighting, or no grab bars in bathroom"]),
    ("q5_2", "ya uso audífonos", ["Already wear hearing aids"]),
])
def test_clear_spanish_replies(qid, said, expected):
    choices, _ = interpret(QUESTIONS[qid], said, "es")
    assert [QUESTIONS[qid]["options"][i]["label"] for i in choices] == expected


@pytest.mark.parametrize("qid, said", [
    ("q5_1a", "no me acuerdo"), ("q5_1a", "sí y no"), ("q5_3", "no tengo alfombras sueltas"), ("q1_2", "no muy buena"),
    ("q2_5", "no"), ("q6_3", "No."), ("q3_1", "no, ya no sé"),
])
def test_unclear_spanish_replies_are_asked_again(qid, said):
    if qid not in QUESTIONS:
        pytest.skip("not in this branch")
    with pytest.raises(AnswerError):
        interpret(QUESTIONS[qid], said, "es")


@pytest.mark.parametrize("said, number", [("veinticinco años", "25"), ("como diez", "10"), ("nunca", "0"),
                                          ("un paquete y medio", "1.5"), ("medio paquete", "0.5"),
                                          ("ciento cinco", "105"), ("0,5", "0.5")])
def test_spanish_numbers(said, number):
    assert interpret(QUESTIONS["q3_1_years"], said, "es") == (None, number)


def test_a_loose_spanish_reply_is_only_ever_a_guess():
    assert closest(QUESTIONS["q3_1"], "actual mente", "es") == 2


@pytest.mark.parametrize("said, born", [
    ("14 de marzo de 1948", "1948-03-14"), ("catorce de marzo de mil novecientos cuarenta y ocho", "1948-03-14"),
    ("primero de mayo del 1950", "1950-05-01"), ("03/14/1948", "1948-03-14"), ("14/3/1948", "1948-03-14"),
    ("5 de enero de dos mil cinco", "2005-01-05"), ("en marzo", None), ("14 de marzo del 48", None),
])
def test_a_spanish_date_of_birth(said, born):
    assert heard_date(said, lang="es") == born


@pytest.mark.parametrize("said, name", [("Me llamo María Rivera.", "María Rivera"), ("Mi nombre es José Peña", "José Peña"),
                                        ("Sí, soy Ana Colón.", "Ana Colón"), ("Buenos días.", None), ("Sí.", None)])
def test_a_spanish_name(said, name):
    assert heard_name(said, "es") == name


@pytest.mark.parametrize("said", [
    "quiero morir", "Me quiero morir.", "he pensado en suicidarme", "me quiero matar", "quiero quitarme la vida",
    "quisiera estar muerta", "ya no quiero vivir", "no quiero despertar", "pienso en hacerme daño",
    "ojalá me muriera", "estarían mejor sin mí", "no tengo ganas de vivir", "quiero acabar con todo",
    "voy a tomarme todas las pastillas",
])
def test_spanish_crisis_words(said):
    assert mentions_crisis(said)


@pytest.mark.parametrize("said", [
    "me tomo todas mis pastillas a tiempo", "no quiero vivir en un asilo", "me corto el pelo", "me muero de hambre",
    "no tengo dolor", "quiero dormir",
])
def test_everyday_spanish_is_not_a_crisis(said):
    assert not mentions_crisis(said)


def start(lang="es", name="Carmen Vélez"):
    return client.post("/api/session", json={"name": name, "dob": "1950-02-03", "lang": lang}).json()


def test_a_spanish_visit_is_shown_in_spanish_and_stored_in_english():
    state = start()
    session_id = state["session_id"]
    question = state["question"]
    assert question["text"] == "¿Qué sexo le asignaron al nacer?"
    assert question["options"] == ["Femenino", "Masculino", "Prefiero no decirlo"]
    assert question["say"].startswith("Sobre usted. ") and question["say_choices"].startswith("Puede decir: ")
    state = client.post(f"/api/session/{session_id}/answer",
                        json={"question_id": "sex", "text": "mujer", "spoken": True}).json()
    assert state["history"][0]["answer"] == "Femenino"
    assert main.sessions[session_id]["answers"]["sex"]["values"] == ["Female"]
    assert state["modules"][0] == "Sobre usted"
    # the same patient opening the English page carries on, in English
    again = start("en")
    assert again["resumed"] and again["history"][0]["answer"] == "Female"


def test_spanish_speech_is_only_her_recordings(monkeypatch):
    monkeypatch.setattr(speech, "available", lambda *_: True)
    monkeypatch.setattr(main.mia, "speak", lambda text: pytest.fail("the server has no Spanish voice"))
    heard = []
    monkeypatch.setattr(main.mia, "transcribe", lambda audio, raw=False, lang="en": heard.append(lang) or "sí")
    session_id = start(name="Luis Ortiz")["session_id"]
    said = client.post(f"/api/session/{session_id}/speech", json={"text": "¿Es correcto?"})
    assert said.status_code == 200 and said.headers["content-type"] == "audio/mp4"
    assert client.post(f"/api/session/{session_id}/speech", json={"text": "Hola, Luis."}).status_code == 404
    assert client.post(f"/api/session/{session_id}/listen", content=b"abc").json() == {"text": "sí"}
    assert client.post("/api/intake/listen?lang=es", content=b"abc").json() == {"text": "sí"}
    assert heard == ["es", "es"]


def test_the_spanish_page_is_served():
    assert client.get("/es").status_code == 200
    assert "i18n.js" in client.get("/es?practice=x").text
