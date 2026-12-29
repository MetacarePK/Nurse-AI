import io
import os
import tempfile
import zipfile

TMP = tempfile.mkdtemp()
os.environ["STATS_DB"] = os.path.join(TMP, "stats.db")
os.environ["REPORTS_DIR"] = os.path.join(TMP, "reports")
os.environ["ADMIN_PASSWORD"] = "test-password"
os.environ["AI_CHECKS"] = "off"  # tests never call the real API

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

import main

client = TestClient(main.app)
ADMIN = ("admin", "test-password")


@pytest.fixture(autouse=True)
def no_visits_left_over():
    """Each test starts without half-finished visits from earlier ones."""
    for session_id in list(main.sessions):
        main.drafts.delete(session_id)
    main.sessions.clear()


def start(name="Ali Hassan", dob="2004-06-12"):
    response = client.post("/api/session", json={"name": name, "dob": dob})
    assert response.status_code == 200, response.text
    return response.json()


def reply(state, pick):
    """pick(question) returns the request body for the current question."""
    question = state["question"]
    response = client.post(f"/api/session/{state['session_id']}/answer",
                           json={"question_id": question["id"], **pick(question)})
    assert response.status_code == 200, f"{question['id']}: {response.text}"
    return response.json()


def finish(state, choose):
    seen = []
    while state["question"]:
        seen.append(state["question"]["id"])
        state = reply(state, choose)
    return state, seen


def lowest(question):
    if question["type"] in ("single", "multi"):
        return {"choices": [0]}
    return {"text": "1"}


def highest(question):
    if question["type"] == "single":
        return {"choices": [len(question["options"]) - 1]}
    if question["type"] == "multi":
        return {"choices": [i for i in range(len(question["options"])) if i != question["exclusive"]]}
    return {"text": "40" if question["id"] == "q3_1_years" else "2" if question["type"] == "number" else "Lower back"}


def saved(state):
    return main.sessions[state["session_id"]]["report"]


def pdf_text(state):
    return " ".join(page.extract_text() for page in PdfReader(saved(state)).pages)


def test_name_and_dob_are_required():
    for body in ({}, {"name": "Ali"}, {"name": "", "dob": "2000-01-01"}, {"name": "Ali", "dob": "2000-02-30"},
                 {"name": "Ali", "dob": "2999-01-01"}, {"name": "12345", "dob": "2000-01-01"}):
        assert client.post("/api/session", json=body).status_code == 422, body


def test_healthy_path_skips_branches_and_builds_pdf():
    state, seen = finish(start(), lowest)
    assert not [q for q in seen if q.startswith(("q2_2_", "q4_1_", "q4_2_", "q3_3"))]
    assert not state["crisis"] and state["progress"] == 100
    text = pdf_text(state)
    assert saved(state).name.startswith("Ali-Hassan_DOB-2004-06-12_AWV-")
    assert "Ali Hassan" in text and "June 12, 2004" in text and "URGENT" not in text


def test_high_risk_path_raises_every_branch_and_flags():
    state, seen = finish(start("Mary O'Neil", "1956-03-02"), highest)
    for qid in ("q2_2_9", "q3_1_packs", "q3_3a", "q4_1_bathing", "q4_2_finances", "q5_1_count", "q6_3_naloxone"):
        assert qid in seen, qid
    assert state["crisis"]
    text = " ".join(pdf_text(state).split())
    for expected in ("URGENT", "PHQ-9 total", "Low-dose CT", "80 pack-years", "AUDIT-C", "Fall", "Z60.2"):
        assert expected in text, expected


def test_state_says_which_visit_it_is_once_the_patient_has_said():
    state = start("Visit Kind")
    assert state["visit"] is None
    state = reply(state, lambda q: {"choices": [0]})  # sex
    assert state["visit"] is None
    for choice, kind in ((0, "initial"), (1, "subsequent"), (2, None)):
        state = main.state(state["session_id"], main.sessions[state["session_id"]])
        answer = client.post(f"/api/session/{state['session_id']}/answer",
                             json={"question_id": "visit_type", "choices": [choice]}).json()
        assert answer["visit"] == kind
        client.post(f"/api/session/{state['session_id']}/back")


def test_back_removes_the_last_answer():
    state = start()
    first = state["question"]["id"]
    state = reply(state, lowest)
    state = client.post(f"/api/session/{state['session_id']}/back").json()
    assert state["question"]["id"] == first and state["history"] == []


def test_lowercase_names_are_capitalised():
    assert start("sara o'neil")["patient"]["name"] == "Sara O'Neil"
    assert start("Ronald McDonald")["patient"]["name"] == "Ronald McDonald"


def test_typed_answers():
    state = start()
    while state["question"]["id"] != "q1_2":
        state = reply(state, lowest)
    url = f"/api/session/{state['session_id']}/answer"
    assert client.post(url, json={"question_id": "q1_2", "text": "banana"}).status_code == 422
    assert client.post(url, json={"question_id": "q1_2", "text": "3"}).status_code == 422
    state = client.post(url, json={"question_id": "q1_2", "text": "very good"}).json()
    assert state["history"][-1]["answer"] == "Very Good"
    assert client.post(url, json={"question_id": "q1_2", "choices": [0]}).status_code == 409


def test_crisis_words_show_the_alert_even_when_not_an_answer():
    state = start()
    state = reply(state, lambda q: {"text": "I want to die"})
    assert state["crisis"] and state["error"]


def test_admin_counts_one_pdf_per_visit():
    before = client.get("/api/admin/stats", auth=ADMIN).json()
    state, seen = finish(start(), lowest)
    state = client.post(f"/api/session/{state['session_id']}/back").json()
    finish(state, lowest)  # finishing again replaces the same file
    after = client.get("/api/admin/stats", auth=ADMIN).json()
    assert after["pdfs"] == before["pdfs"] + 1
    assert after["answers"] == before["answers"] + len(seen)
    assert client.get("/admin", auth=ADMIN).status_code == 200


def test_patient_never_receives_the_pdf():
    state, _ = finish(start(), lowest)
    assert client.get(f"/api/session/{state['session_id']}/pdf").status_code == 404
    assert ".pdf" not in client.get(f"/api/session/{state['session_id']}").text


def test_same_name_and_dob_do_not_overwrite_each_other():
    first, _ = finish(start("Same Person", "1950-01-01"), lowest)
    second, _ = finish(start("Same Person", "1950-01-01"), lowest)
    assert saved(first) != saved(second) and saved(first).exists() and saved(second).exists()


def test_failed_save_can_be_retried(monkeypatch):
    def broken(*args):
        raise OSError("disk full")

    state = start()
    monkeypatch.setattr(main, "build_pdf", broken)
    while True:
        question = state["question"]
        response = client.post(f"/api/session/{state['session_id']}/answer",
                               json={"question_id": question["id"], **lowest(question)})
        if response.status_code != 200:
            break
        state = response.json()
    assert response.status_code == 500
    monkeypatch.undo()
    state = reply(state, lowest)
    assert state["question"] is None and saved(state).exists()


def test_admin_needs_the_password(monkeypatch):
    for url in ("/admin", "/api/admin/stats", "/api/admin/reports", "/api/admin/reports.zip", "/api/admin/reports/x.pdf"):
        assert client.get(url).status_code == 401, url
        assert client.get(url, auth=("admin", "wrong")).status_code == 401, url
    monkeypatch.setattr(main, "ADMIN_PASSWORD", "")
    assert client.get("/api/admin/reports", auth=ADMIN).status_code == 503


def test_admin_downloads_one_report_or_all():
    state, _ = finish(start("Zara Sheikh", "1955-07-09"), lowest)
    name = saved(state).name
    listed = client.get("/api/admin/reports", auth=ADMIN).json()
    assert listed[0]["file"] == name and listed[0]["name"] == "Zara Sheikh" and listed[0]["dob"] == "July 9, 1955"
    one = client.get(f"/api/admin/reports/{name}", auth=ADMIN)
    assert one.status_code == 200 and one.content == saved(state).read_bytes()
    everything = client.get("/api/admin/reports.zip", auth=ADMIN)
    stems = [r["file"].removesuffix(".pdf") for r in listed]
    assert sorted(zipfile.ZipFile(io.BytesIO(everything.content)).namelist()) == sorted(
        f"{stem}{suffix}" for stem in stems for suffix in (".pdf", ".txt"))
    assert client.get("/api/admin/reports/..%2Fmain.py", auth=ADMIN).status_code == 404


def test_report_has_a_plain_text_copy_to_paste():
    state, _ = finish(start("Paste Me", "1956-03-02"), highest)
    name = saved(state).name
    url = f"/api/admin/reports/{name}/text"
    assert client.get(url).status_code == 401
    response = client.get(url, auth=ADMIN)
    assert response.headers["content-type"].startswith("text/plain")
    text = response.text
    for expected in ("Patient name: Paste Me", "- URGENT: Self-harm thoughts reported.", "SCREENING SCORES",
                     "- Q1.2 General health: Poor", "DAILY ACTIVITIES"):
        assert expected in text, expected
    assert not set("–—’“”\t") & set(text)

    saved(state).with_suffix(".txt").unlink()  # a report saved before text copies existed
    assert client.get(url, auth=ADMIN).status_code == 404
    listed = client.get("/api/admin/reports", auth=ADMIN).json()
    assert next(r for r in listed if r["file"] == name)["text"] is False


def test_pdf_has_no_clinic_name_notes_signature_or_urgent_banner():
    state, _ = finish(start(), highest)
    text = " ".join(pdf_text(state).split())
    for gone in ("Meta X Care", "Clinician notes", "Clinician signature", "needs immediate clinical follow-up"):
        assert gone not in text, gone


def test_only_the_nurse_files_may_be_kept_by_the_browser():
    for path in ("/static/mia/idle.mp4", "/static/mia/poster.jpg"):
        response = client.get(path)
        assert response.status_code == 200 and response.headers["cache-control"] == "no-cache", path
    # Safari only plays a video that can be fetched in pieces.
    assert client.get("/static/mia/idle.mp4", headers={"Range": "bytes=0-99"}).status_code == 206
    for path in ("/", "/static/app.js", "/api/voice"):
        assert client.get(path).headers["cache-control"] == "no-store", path


def test_admin_deletes_only_the_chosen_report():
    finish(start("Delete Me"), lowest)
    finish(start("Keep Me"), lowest)
    listed = client.get("/api/admin/reports", auth=ADMIN).json()
    gone = next(r["file"] for r in listed if r["name"] == "Delete Me")
    kept = next(r["file"] for r in listed if r["name"] == "Keep Me")
    assert client.delete(f"/api/admin/reports/{gone}", auth=("admin", "wrong")).status_code == 401
    assert client.delete(f"/api/admin/reports/{gone}", auth=ADMIN).status_code == 204
    assert not (main.REPORTS_DIR / gone).with_suffix(".txt").exists()
    left = [r["file"] for r in client.get("/api/admin/reports", auth=ADMIN).json()]
    assert gone not in left and kept in left
    assert client.delete(f"/api/admin/reports/{gone}", auth=ADMIN).status_code == 404


def test_same_name_and_dob_continue_where_they_left_off():
    state = start("Ali Hassan", "2004-06-12")
    for _ in range(5):
        state = reply(state, lowest)

    again = start("  ali   HASSAN ", "2004-06-12")
    assert again["resumed"] and again["session_id"] == state["session_id"]
    assert again["question"]["id"] == state["question"]["id"] and len(again["history"]) == 5

    assert start("Ali Hassan", "2004-06-13")["history"] == []
    assert start("Ali Hasan", "2004-06-12")["history"] == []


def test_progress_survives_a_restart():
    state = start()
    state = reply(reply(state, lowest), lowest)
    main.sessions.clear()
    main.sessions.update(main.drafts.load())  # what happens when the app starts
    again = start()
    assert again["question"]["id"] == state["question"]["id"] and len(again["history"]) == 2


def test_finished_and_expired_visits_are_not_continued():
    finished, _ = finish(start(), lowest)
    assert not (main.drafts.folder / f"{finished['session_id']}.json").exists()
    fresh = start()
    assert fresh["session_id"] != finished["session_id"] and fresh["history"] == []

    fresh = reply(fresh, lowest)
    main.sessions[fresh["session_id"]]["seen"] -= main.SESSION_TTL + 1
    assert start()["history"] == []
    assert not (main.drafts.folder / f"{fresh['session_id']}.json").exists()


FAMILY = {"id": "q6_2_detail", "text": "Who was affected, and by what?", "suggestions": []}


def at_family_history():
    state = start("Family History", "1950-05-05")
    while state["question"]["id"] != "q6_2_detail":
        state = reply(state, lambda q: {"choices": [1]} if q["id"] == "q6_2" else lowest(q))
    return state


def test_incomplete_answer_gets_one_follow_up(monkeypatch):
    monkeypatch.setattr(main.ai_check, "follow_ups", lambda question, text: ["What condition did they have?"])
    state = reply(at_family_history(), lambda q: {"text": "my dad"})
    question = state["question"]
    assert question["id"] == "q6_2_detail" and question["follow_up"] and question["said"] == "my dad"
    assert question["text"] == "What condition did they have?"

    state = reply(state, lambda q: {"text": "diabetes", "follow_up": True})
    assert state["history"][-1]["answer"] == "my dad; diabetes"
    assert state["question"]["id"] != "q6_2_detail"


def test_undo_during_a_follow_up_asks_the_question_again(monkeypatch):
    monkeypatch.setattr(main.ai_check, "follow_ups", lambda question, text: ["What condition did they have?"])
    state = reply(at_family_history(), lambda q: {"text": "my dad"})
    answered = len(state["history"])
    state = client.post(f"/api/session/{state['session_id']}/back").json()
    assert not state["question"].get("follow_up") and len(state["history"]) == answered


def test_ai_check_is_off_without_a_key_and_never_blocks(monkeypatch):
    calls = []
    monkeypatch.setattr(main.ai_check, "_ask_model", lambda *args: calls.append(args) or ["condition"])
    monkeypatch.delenv("AI_CHECKS")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    assert main.ai_check.follow_ups(FAMILY, "my dad") == [] and not calls

    monkeypatch.setenv("OPENROUTER_API_KEY", "test")
    assert main.ai_check.follow_ups(FAMILY, "my dad") == ["What condition did they have?"]
    assert calls[0] == ("Who was affected, and by what?",
                        main.ai_check.REQUIRED_DETAILS["q6_2_detail"], "my dad")

    def broken(*args):
        raise TimeoutError

    monkeypatch.setattr(main.ai_check, "_ask_model", broken)
    assert main.ai_check.follow_ups(FAMILY, "my dad") == []


def test_request_sent_to_openrouter(monkeypatch):
    import httpx

    seen = {}

    def fake_post(url, json, headers, timeout):
        seen.update(url=url, body=json, headers=headers)
        content = '{"missing": ["condition"]}'
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]},
                              request=httpx.Request("POST", url))

    monkeypatch.setattr(main.ai_check.httpx, "post", fake_post)
    monkeypatch.delenv("AI_CHECKS")
    monkeypatch.delenv("AI_MODEL", raising=False)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test")

    assert main.ai_check.follow_ups(FAMILY, "my dad") == ["What condition did they have?"]
    assert seen["url"] == "https://openrouter.ai/api/v1/chat/completions"
    assert seen["body"]["model"] == "openai/gpt-4o-mini"
    assert seen["body"]["provider"] == {"require_parameters": True, "data_collection": "deny"}
    assert seen["headers"]["Authorization"] == "Bearer test"
    assert "Family History" not in str(seen["body"])


def test_name_and_birth_date_can_be_spoken_before_the_visit():
    def read(field, text):
        return client.post("/api/intake/read", json={"field": field, "text": text}).json()["value"]

    assert read("name", "My name is Jane Doe.") == "Jane Doe"
    assert read("dob", "April 2nd, nineteen fifty one") == "1951-04-02"
    assert read("dob", "sometime in spring") is None
    # the tests run without the voice models
    assert client.post("/api/intake/speech", json={"text": "What is your full name?"}).status_code == 503
    assert client.post("/api/intake/listen", content=b"x").status_code == 503


def test_a_misheard_choice_waits_for_the_patient_to_say_yes():
    visit = client.post("/api/session", json={"name": "Mel Heard", "dob": "1950-03-05"}).json()
    url = f"/api/session/{visit['session_id']}/answer"
    body = {"question_id": "sex", "text": "mel", "spoken": True}
    reply = client.post(url, json=body).json()
    assert reply["question"]["options"][reply["guess"]] == "Male"
    assert reply["question"]["id"] == "sex" and reply["history"] == []  # nothing recorded yet
    assert client.post(url, json=body | {"text": "banana"}).status_code == 422
    client.delete(f"/api/session/{visit['session_id']}")



def test_the_ai_reads_a_reply_the_rules_cannot(monkeypatch):
    said = {"choices": [1], "sure": True}
    monkeypatch.setattr(main.ai_check, "_ask_meaning", lambda *args: said)
    monkeypatch.setenv("AI_CHECKS", "")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test")
    visit = client.post("/api/session", json={"name": "Una Sure", "dob": "1950-03-05"}).json()
    url = f"/api/session/{visit['session_id']}/answer"
    body = {"question_id": "sex", "text": "the second sort", "spoken": True}

    said["sure"] = False  # not certain: asked about, nothing saved
    reply = client.post(url, json=body).json()
    assert reply["guess"] == 1 and reply["history"] == []

    said["sure"] = True
    assert client.post(url, json=body).json()["history"][0]["answer"] == "Male"
    client.delete(f"/api/session/{visit['session_id']}")


def test_an_ai_answer_that_does_not_fit_is_ignored(monkeypatch):
    monkeypatch.setenv("AI_CHECKS", "")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test")
    question = {"type": "single", "text": "?", "options": [{"label": "No"}, {"label": "Yes"}]}
    for said in ({"choices": [], "sure": True}, {"choices": [0, 1], "sure": True}, {"choices": [7], "sure": True}):
        monkeypatch.setattr(main.ai_check, "_ask_meaning", lambda *args, said=said: said)
        assert main.ai_check.understand(question, "hmm") is None


def test_the_self_harm_question_always_waits_for_yes(monkeypatch):
    monkeypatch.setattr(main.ai_check, "_ask_meaning", lambda *args: {"choices": [0], "sure": True})
    monkeypatch.setenv("AI_CHECKS", "")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test")
    visit = client.post("/api/session", json={"name": "Phq Nine", "dob": "1950-03-05"}).json()
    url = f"/api/session/{visit['session_id']}/answer"
    state = visit
    while state["question"]["id"] != "q2_2_9":  # the highest scoring answers open the nine questions
        question = state["question"]
        body = {"question_id": question["id"]}
        if question.get("options"):
            body["choices"] = [len(question["options"]) - 1]
        else:
            body["text"] = "5" if question["type"] == "number" else "something"
        state = client.post(url, json=body | {"follow_up": bool(question.get("follow_up"))}).json()
    answered = len(state["history"])
    reply = client.post(url, json={"question_id": "q2_2_9", "text": "that hasn't been on my mind", "spoken": True}).json()
    assert reply["guess"] == 0 and len(reply["history"]) == answered
    client.delete(f"/api/session/{visit['session_id']}")


PRACTICES = {"sunrise": "sunrise-password", "oak": "oak-password"}
SUNRISE, OAK = ("sunrise", "sunrise-password"), ("oak", "oak-password")


def visit_at(practice, name):
    response = client.post("/api/session", json={"name": name, "dob": "1950-03-05", "practice": practice})
    assert response.status_code == 200, response.text
    return response.json()


def test_each_practice_sees_only_its_own_reports(monkeypatch):
    monkeypatch.setattr(main, "PRACTICES", PRACTICES)
    counted = client.get("/api/admin/stats", auth=SUNRISE).json()["pdfs"]
    state, seen = finish(visit_at("sunrise", "Sun Patient"), lowest)
    name = saved(state).name
    assert saved(state).parent.name == "sunrise"

    listed = lambda who: [r["file"] for r in client.get("/api/admin/reports", auth=who).json()]
    assert name in listed(SUNRISE) and name in listed(ADMIN) and listed(OAK) == []
    for url in (f"/api/admin/reports/{name}", f"/api/admin/reports/{name}/text"):
        assert client.get(url, auth=OAK).status_code == 404
        assert client.get(url, auth=SUNRISE).status_code == 200
        assert client.get(url, auth=ADMIN).status_code == 200
    assert client.delete(f"/api/admin/reports/{name}", auth=OAK).status_code == 404
    assert client.get("/api/admin/reports.zip", auth=OAK).status_code == 404  # nothing of theirs
    everything = client.get("/api/admin/reports.zip", auth=ADMIN)
    assert f"sunrise/{name}" in zipfile.ZipFile(io.BytesIO(everything.content)).namelist()

    after = client.get("/api/admin/stats", auth=SUNRISE).json()
    assert after["pdfs"] == counted + 1
    assert client.get("/api/admin/stats", auth=OAK).json() == {"pdfs": 0, "answers": 0, "pdfs_today": 0, "answers_today": 0}
    assert client.get("/api/admin/me", auth=OAK).json() == {"practice": "oak", "links": ["oak"]}
    assert client.get("/api/admin/me", auth=ADMIN).json() == {"practice": "", "links": ["oak", "sunrise"]}
    assert client.get("/api/admin/reports", auth=("sunrise", "oak-password")).status_code == 401
    assert client.delete(f"/api/admin/reports/{name}", auth=SUNRISE).status_code == 204


def test_the_same_patient_at_two_practices_is_two_visits(monkeypatch):
    monkeypatch.setattr(main, "PRACTICES", PRACTICES)
    here = visit_at("sunrise", "Twice Seen")
    assert visit_at("oak", "Twice Seen")["session_id"] != here["session_id"]
    assert visit_at("sunrise", "Twice Seen")["session_id"] == here["session_id"]
    first, _ = finish(here, lowest)
    second, _ = finish(visit_at("oak", "Twice Seen"), lowest)
    assert saved(first).name != saved(second).name  # the admin can tell them apart


def test_a_link_for_an_unknown_practice_is_refused():
    response = client.post("/api/session", json={"name": "Lost Link", "dob": "1950-03-05", "practice": "nowhere"})
    assert response.status_code == 422


def test_practice_logins_need_a_safe_name_and_a_long_password():
    read = main.practice_logins("Sunrise:long-password, oak:short, admin:long-password, ../x:long-password,")
    assert read == {"sunrise": "long-password"}


def test_an_unsure_reading_of_several_choices_is_asked_about(monkeypatch):
    monkeypatch.setenv("AI_CHECKS", "")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test")
    state = start("Several Things", "1950-03-05")
    while state["question"]["type"] != "multi":
        state = reply(state, lowest)
    question = state["question"]
    meant = [i for i in range(len(question["options"])) if i != question["exclusive"]][:2]
    monkeypatch.setattr(main.ai_check, "_ask_meaning", lambda *args: {"choices": meant, "sure": False})
    body = {"question_id": state["question"]["id"], "text": "the carpet thing and the alarm", "spoken": True}
    response = client.post(f"/api/session/{state['session_id']}/answer", json=body).json()
    assert response["guess"] == meant and len(response["history"]) == len(state["history"])


def test_the_ai_is_not_asked_what_a_bare_no_means_where_two_things_are_asked(monkeypatch):
    monkeypatch.setenv("AI_CHECKS", "")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test")
    monkeypatch.setattr(main.ai_check, "_ask_meaning", lambda *args: {"choices": [0], "sure": True})
    monkeypatch.setattr(main.ai_check, "_ask_model", lambda *args: [])
    state = start("Two Things", "1950-03-05")
    while state["question"]["id"] != "q2_5":
        state = reply(state, lowest)
    body = {"question_id": "q2_5", "text": "no", "spoken": True}
    response = client.post(f"/api/session/{state['session_id']}/answer", json=body)
    assert response.status_code == 422
    assert "q2_5" not in main.sessions[state["session_id"]]["answers"]


def test_words_that_are_not_an_answer_still_raise_the_safety_message():
    state = start("Only Said", "1950-03-05")
    url = f"/api/session/{state['session_id']}"
    assert client.post(f"{url}/said", json={"text": "Can you say that again?"}).json() == {"crisis": False}
    assert client.post(f"{url}/said", json={"text": "Can I tell you I want to die?"}).json() == {"crisis": True}
    now = client.get(url).json()
    assert now["crisis"] is True and now["history"] == []  # nothing was recorded as an answer
