import pytest

from app.answers import AnswerError, mentions_crisis
from app.questions import build_plan
from app.voice import closest, interpret, heard_date, heard_name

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


@pytest.mark.parametrize("said, name", [
    ("John Smith.", "John Smith"), ("My name is Mary O'Neil.", "Mary O'Neil"),
    ("Um, it's Anne-Marie Clark", "Anne-Marie Clark"), ("Yes, I'm David, Lee.", "David Lee"),
    ("Yes.", None), ("Thank you.", None), ("you", None), ("1950", None),
    ("I would like to talk to somebody about my knee today", None),
])
def test_a_spoken_name(said, name):
    assert heard_name(said) == name


@pytest.mark.parametrize("said, born", [
    ("March 5th, 1950.", "1950-03-05"), ("5 March 1950", "1950-03-05"), ("3/5/1950", "1950-03-05"),
    ("March fifth, nineteen fifty", "1950-03-05"), ("the twenty first of May nineteen forty two", "1942-05-21"),
    ("May nineteen nineteen fifty", "1950-05-19"), ("June 2 nineteen oh five", None),
    ("December 1 nineteen hundred and forty nine", "1949-12-01"), ("I was born on July 4, 1946", "1946-07-04"),
    ("March 1950", None), ("March 5 50", None), ("February 30 1950", None), ("I'm 76", None),
    ("I don't remember", None), ("March 5 2090", None),
])
def test_a_spoken_birth_date(said, born):
    assert heard_date(said) == born


@pytest.mark.parametrize("said, meant", [
    ("mil", "Male"), ("Mel.", "Male"), ("mail", "Male"), ("I'm a mel", "Male"), ("femail", "Female"),
    ("femal", "Female"), ("banana", None), ("not mel", None), ("I don't know", None), ("um", None),
])
def test_a_misheard_choice_is_only_suggested(said, meant):
    labels = ["Female", "Male"]
    question = {"id": "sex", "type": "single", "options": [{"label": label, "num": None} for label in labels]}
    found = closest(question, said)
    assert (None if found is None else labels[found]) == meant



@pytest.mark.parametrize("options, said, meant", [
    (["Never used", "Former user", "Current user"], "not", 0),
    (["Not sexually active", "Sexually active, no concerns"], "no", 0),
    (["Never", "Monthly or less"], "not", 0),
    (["No", "Yes"], "never", 0),
])
def test_no_not_and_never_are_the_same_reply(options, said, meant):
    question = {"id": "x", "type": "single", "options": [{"label": o, "num": None} for o in options]}
    assert interpret(question, said) == ([meant], None)


def test_a_sentence_that_starts_with_no_is_not_a_bare_no():
    options = ["Never used", "Former user", "Current user"]
    question = {"id": "x", "type": "single", "options": [{"label": o, "num": None} for o in options]}
    with pytest.raises(AnswerError):
        interpret(question, "no longer smoking")


@pytest.mark.parametrize("qid, said", [
    ("q2_1a", "no but sometimes"), ("q2_1a", "never but lately yes"), ("q2_1a", "no I need help"),
    ("q2_3", "no problem"), ("q4_1", "no I need help"), ("q5_1a", "no I do"), ("q5_1a", "no but once"),
    ("q3_2", "no longer"),
])
def test_no_inside_a_longer_reply_is_not_taken_for_no(qid, said):
    with pytest.raises(AnswerError):
        interpret(QUESTIONS[qid], said)


@pytest.mark.parametrize("qid, said, expected", [
    ("q2_1a", "no, not at all", ["Not at all"]), ("q2_1a", "never", ["Not at all"]),
    ("q3_2", "no I don't drink", ["Never"]), ("q5_1a", "no I have not fallen", ["No"]),
    ("q4_1", "not", ["No, completely independent"]),
])
def test_a_plain_no_is_still_understood(qid, said, expected):
    choices, _ = interpret(QUESTIONS[qid], said)
    assert [QUESTIONS[qid]["options"][i]["label"] for i in choices] == expected


@pytest.mark.parametrize("qid, said, meant", [
    ("q1_2", "I feel pretty good I guess", "Good"),
    ("q1_2", "it's been fair lately", "Fair"),
    ("q1_2", "excelent", "Excellent"),
    ("q2_1a", "several of the days", "Several days"),
    ("q2_1a", "nearly everyday", "Nearly every day"),
    ("q5_3", "them loose rug in my house", "Loose rugs, poor lighting, or no grab bars in bathroom"),
])
def test_loose_wording_gets_a_best_guess(qid, said, meant):
    found = closest(QUESTIONS[qid], said)
    assert found is not None and QUESTIONS[qid]["options"][found]["label"] == meant


@pytest.mark.parametrize("qid, said", [
    ("q1_2", "my daughter drove me here today"), ("q1_2", "not very good"), ("q1_2", "good or maybe fair"),
    ("q2_1a", "days"),
])
def test_no_guess_when_nothing_stands_out(qid, said):
    assert closest(QUESTIONS[qid], said) is None


@pytest.mark.parametrize("qid", ["q2_5", "q6_3"])
@pytest.mark.parametrize("said", ["no", "No.", "nope", "nah", "not", "no no", "none"])
def test_a_bare_no_records_nothing_when_two_things_are_asked(qid, said):
    with pytest.raises(AnswerError):
        interpret(QUESTIONS[qid], said)
    assert closest(QUESTIONS[qid], said) is None  # and it is not suggested either


@pytest.mark.parametrize("qid, said, expected", [
    ("q2_5", "never", "Rarely lonely, and I have support"),
    ("q2_5", "no, rarely", "Rarely lonely, and I have support"),
    ("q6_3", "no changes", "My medication list is accurate, no changes"),
    ("q6_3", "no, no changes", "My medication list is accurate, no changes"),
    ("q6_3", "I have changes to report", "I have changes or side effects to report"),
])
def test_a_clear_reply_to_those_questions_is_still_taken(qid, said, expected):
    try:
        choices, _ = interpret(QUESTIONS[qid], said)
    except AnswerError:
        assert said == "no, no changes", said  # asked again, which is safe
        return
    assert [QUESTIONS[qid]["options"][i]["label"] for i in choices] == [expected]


@pytest.mark.parametrize("said", [
    "I want to die", "I wanna die", "I've been wanting to be dead", "I don't want to live anymore",
    "I don’t want to live", "want to end it all", "I've thought about taking my own life", "I wish I were dead",
    "I wish I wasn't here", "there's no reason to live", "nothing left to live for", "life isn't worth living",
    "I'd be better off dead", "they'd be better off without me", "I might take all my pills",
    "I think about ending things", "I want to go to sleep and never wake up", "I'm thinking of suicide",
    "I could just kill myself", "I've been hurting myself", "I don't want to be here anymore",
])
def test_crisis_words_are_noticed(said):
    assert mentions_crisis(said), said


@pytest.mark.parametrize("said", [
    "I don't want to live in a nursing home", "I don't want to be here all day", "my knee is killing me",
    "I take all my medicine on time? yes", "I took my pills this morning", "I'd like to sleep better",
    "my husband died last year", "I want to diet", "I ended my subscription",
])
def test_everyday_words_are_not_taken_for_a_crisis(said):
    assert not mentions_crisis(said), said
