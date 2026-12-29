"""Turns a clicked chip or a typed message into a stored answer."""
import re

from app import voice_es

SYNONYMS = {
    "yeah": "yes", "yep": "yes", "yup": "yes", "y": "yes",
    "nope": "no", "nah": "no", "n": "no",
}

# Better a warning that wasn't needed than a missed one. Apostrophes are straightened before matching.
CRISIS_PATTERN = re.compile("|".join([
    r"suicid",
    r"(kill|hang|shoot|drown)(ing)? myself",
    r"(hurt|harm)(ing)? myself",
    r"cutting myself",
    r"self[- ]?harm",
    r"end(ing|ed)? (my (own )?life|it all)",
    r"(take|taking|took) my (own )?life",
    # "I take all my medicine" is an everyday answer: only with intent, or all at once.
    r"(going to|gonna|want to|wanna|might|thinking of|thought about) (take|taking|swallow(ing)?) "
    r"all (of )?my (pills|medicines?|medications?)",
    r"(take|taking|took|swallow(ing|ed)?) all (of )?my (pills|medicines?|medications?) at once",
    r"(want(s|ed|ing)? to|wanna) (die|be dead)\b",
    r"(rather|ready to) (die|be dead)\b",
    r"better off (dead|without me)",
    r"wish (i|that i) (was|were) dead",
    r"wish (i|that i) (was not|wasn'?t|were not|weren'?t) (alive|here|born)",
    r"(don'?t|do not|didn'?t|did not) (want|wanna) (to )?"
    r"(live(?! (in|at|with|near|there|here|alone|like that)\b)|be alive|wake up|be here any ?more)",
    r"(no reason|nothing) (left )?to live( for)?",
    r"(life (is not|isn'?t)|not) worth living",
    r"(sleep|go to bed) and (never|not) wake up",
    r"think(ing)? (about|of) (dying|death|ending)",
    r"thoughts? of (dying|death|suicide)",
]), re.IGNORECASE)


class AnswerError(ValueError):
    """Raised with a message that is safe to show the patient."""


def _normalize(text):
    text = text.lower().replace("–", "-").replace("’", "'")
    return " ".join(text.strip(" .!").split())


def _match_option(text, options):
    typed = _normalize(text)
    typed = SYNONYMS.get(typed, typed)
    if not typed:
        return None
    labels = [_normalize(o["label"]) for o in options]
    if typed in labels:
        return labels.index(typed)
    if re.fullmatch(r"\d+", typed):
        # A number only counts when options are numeric ranges, never as a list position.
        for i, option in enumerate(options):
            if option["num"] and option["num"][0] <= int(typed) <= option["num"][1]:
                return i
        return None
    starts = [i for i, label in enumerate(labels) if re.match(re.escape(typed) + r"(\W|$)", label)]
    return starts[0] if len(starts) == 1 else None


def _choice_answer(question, indices):
    options = question["options"]
    indices = sorted(set(indices))
    if not indices or any(i < 0 or i >= len(options) for i in indices):
        raise AnswerError("Please select one of the options below.")
    if question["type"] == "single" and len(indices) > 1:
        raise AnswerError("Please choose just one option.")
    exclusive = question.get("exclusive")
    if exclusive in indices and len(indices) > 1:
        raise AnswerError(f"“{options[exclusive]['label']}” can't be combined with other choices.")
    return {
        "values": [options[i]["label"] for i in indices],
        "score": sum(options[i]["score"] for i in indices),
    }


def parse_answer(question, choices, text):
    text = (text or "").strip()
    kind = question["type"]

    if kind in ("single", "multi"):
        if choices is None:
            parts = text.split(",") if kind == "multi" else [text]
            # Labels may themselves contain commas, so try the whole message first.
            whole = _match_option(text, question["options"])
            choices = [whole] if whole is not None else [_match_option(p, question["options"]) for p in parts]
            if any(c is None for c in choices):
                raise AnswerError("Please select one of the options below.")
        return _choice_answer(question, choices)

    if not text:
        raise AnswerError("Please type an answer before sending.")
    if len(text) > 500:
        raise AnswerError("Please keep your answer under 500 characters.")

    if kind == "number":
        low, high = question["min"], question["max"]
        try:
            number = float(text)
        except ValueError:
            raise AnswerError("Please enter just a number.") from None
        if not low <= number <= high:
            raise AnswerError(f"Please enter a number from {low} to {high}.")
        return {"values": [f"{number:g}"], "score": number}

    return {"values": [text], "score": 0}


def mentions_crisis(text):
    """Both languages are always looked for: people mix them, whichever page they are on."""
    return bool(text and (CRISIS_PATTERN.search(text.replace("’", "'")) or voice_es.mentions_crisis(text)))
