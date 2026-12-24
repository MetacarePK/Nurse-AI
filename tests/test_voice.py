import pytest

from app.answers import AnswerError
from app.questions import build_plan
from app.voice import interpret

# A patient whose answers open every branch, so each question can be looked up by id.
PATIENT = {"age": 67}
ANSWERS = {qid: {"values": [], "score": score} for qid, score in
           {"q2_1a": 3, "q2_1b": 3, "q2_6": 3, "q3_1": 1, "q3_2": 2, "q4_1": 1, "q5_4": 1}.items()}
QUESTIONS = {q["id"]: q for q in build_plan(PATIENT, ANSWERS)}


@pytest.mark.parametrize("qid, said, expected", [
    ("q5_1a", "No, I have not.", ["No"]),
    ("q5_1a", "yeah", ["Yes"]),
    ("visit_type", "this is my first time", ["Yes, this is my first"]),
    ("visit_type", "no I've had one before", ["No, I've had one before"]),
    ("q5_3", "loose rugs and no smoke detector", ["No working smoke or carbon monoxide detector",
                                                "Loose rugs, poor lighting, or no grab bars in bathroom"]),
    ("q5_3", "no thank you", ["None of these apply"]),
    ("q2_1a", "nearly every day", ["Nearly every day"]),
    ("q2_3", "almost never", ["Almost Never"]),
    ("q3_3a", "three or four drinks", ["3–4"]),
    ("q3_1_since", "about ten years ago", ["Within the last 15 years"]),
    ("q4_1_bathing", "I don't need help", ["Independent"]),
    ("q3_3b", "less than once a month", ["Less than monthly"]),
])
def test_clear_spoken_replies(qid, said, expected):
    choices, _ = interpret(QUESTIONS[qid], said)
    assert [QUESTIONS[qid]["options"][i]["label"] for i in choices] == expected


@pytest.mark.parametrize("qid, said", [
    ("q5_1a", "I don't remember"),
    ("q5_1a", "yes and no"),
    ("q5_3", "I don't have loose rugs"),
    ("q1_2", "not good"),
    ("q5_2", "yes"),
    ("q5_3", "no I don't have any smoke alarm"),
    ("q3_1", "no I quit"),
    ("q3_1", "I used to smoke but now I vape"),
    ("q3_1", "I quit smoking but I vape"),
])
def test_unclear_replies_are_asked_again(qid, said):
    with pytest.raises(AnswerError):
        interpret(QUESTIONS[qid], said)


@pytest.mark.parametrize("said", ["not ten", "I never counted", "maybe ten, I don't know", "I don't remember"])
def test_a_number_the_patient_did_not_give_is_asked_again(said):
    with pytest.raises(AnswerError):
        interpret(QUESTIONS["q3_1_years"], said)


@pytest.mark.parametrize("said, label", [("I used to vape", "Former user"), ("I vape", "Current user"),
                                         ("I used to smoke", "Former user")])
def test_vaping_counts_as_tobacco(said, label):
    choices, _ = interpret(QUESTIONS["q3_1"], said)
    assert [QUESTIONS["q3_1"]["options"][i]["label"] for i in choices] == [label]


@pytest.mark.parametrize("said, number", [("about twenty five years", "25"), ("ten", "10"), ("maybe ten", "10"),
                                          ("never", "0"), ("none at all", "0"), ("I never smoked", "0"),
                                          ("one hundred", "100"), ("a hundred and five", "105")])
def test_spoken_numbers(said, number):
    assert interpret(QUESTIONS["q3_1_years"], said) == (None, number)
