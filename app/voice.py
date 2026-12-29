"""Turns what a patient said aloud into an answer to the current question.

These are fixed rules, not a model. A reply that could mean two things, or that negates what it
mentions, is rejected so Mia asks again: a wrong clinical answer is worse than a repeated question.
"""
import re
from datetime import date
from difflib import SequenceMatcher
from types import SimpleNamespace

from app import spanish, voice_es
from app.answers import AnswerError

UNITS = {word: n for n, word in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen "
    "fourteen fifteen sixteen seventeen eighteen nineteen".split())}
TENS = {word: n * 10 for n, word in enumerate(
    "twenty thirty forty fifty sixty seventy eighty ninety".split(), start=2)}

NEGATION = re.compile(
    r"\b(no|not|none|never|without|don't|dont|do not|isn't|haven't|hasn't|can't|cannot|won't|didn't|doesn't)\b")
UNSURE = re.compile(
    r"\b(not sure|don't know|do not know|don't remember|do not remember|can't remember|cannot remember|"
    r"maybe|no idea|rather not|prefer not|don't want to say)\b")
NONE_OF_THEM = re.compile(
    r"(no|nope|nah|none|nothing)( (of (these|them|those)|thank you|thanks|i don't|i do not|i'm (good|fine|ok|okay)))?"
    r"( apply| applies)?")
NUMBER = re.compile(r"\d+(?:\.\d+)?")
# A number someone cannot vouch for. ("Maybe ten" is an estimate, and is accepted.)
NO_IDEA = re.compile(
    r"\b(not sure|don't know|do not know|don't remember|do not remember|can't remember|cannot remember|no idea)\b")
# The whole reply, to count as zero: "I never counted" is not an answer.
ZERO = re.compile(r"(none|never|nothing)( at all| smoked)?|(i|i've|i have) never( smoked| did)?|not at all")

# A reply that is nothing but a denial. "No", "not" and "never" mean the same there ("not" is how "no"
# is often heard). Inside a longer sentence "no" proves nothing: "no but sometimes", "no I need help".
DENIAL = re.compile(r"(no|nope|nah|never|not|none)( (no|nope|never|not|at all|thanks|thank you))*")
WEAK_NO = {"no", "nope", "nah"}
# Two things asked at once (lonely? and supported? / taking as directed? and anything else?), so a bare "no"
# could mean the opposite of what it would record. Mia asks again.
NO_IS_UNCLEAR = {"q2_5", "q6_3"}
# What a bare "no" also means, though the option's other wordings don't say so.
ALSO_NO = {"Never used", "Not sexually active"}

# Other ways of saying an option, keyed by the option's label.
ALIASES = {
    "No": ["no", "nope", "nah"],
    "Yes": ["yes", "yeah", "yep"],
    "Female": ["woman"],
    "Male": ["man"],
    "Prefer not to say": ["rather not say"],
    "Not at all": ["never", "no", "not really"],
    "Several days": ["some days", "a few days"],
    "More than half the days": ["more than half", "most days"],
    "Nearly every day": ["almost every day", "every day", "daily", "all the time"],
    "Never": ["no", "i don't drink", "i do not drink"],
    "Very Often": ["all the time"],
    "Rarely or Never": ["rarely", "never", "no", "not often"],
    "Rarely lonely, and I have support": ["rarely", "never", "not lonely", "no"],
    "Sometimes lonely": ["sometimes"],
    "Often lonely, or no reliable support": ["often", "always"],
    "None": ["no", "nothing", "no pain", "not at all"],
    "Mild": ["a little", "slight"],
    "Moderate": ["medium"],
    "Severe": ["very bad", "terrible"],
    "Never used": ["never", "never smoked"],
    "Former user": ["former", "used to", "used to smoke", "used to vape", "used to chew", "i quit", "i stopped",
                    "quit vaping", "stopped vaping", "quit chewing"],
    "Current user": ["current", "currently", "i smoke", "i vape", "vape", "vaping", "i chew", "yes"],
    "Within the last 15 years": ["less than 15 years"],
    "More than 15 years ago": ["over 15 years", "more than 15 years"],
    "Monthly or less": ["monthly", "once a month", "rarely", "occasionally"],
    "2–4 times a month": ["2 times a month", "3 times a month", "4 times a month", "once a week"],
    "2–3 times a week": ["2 times a week", "3 times a week", "a few times a week"],
    "4 or more times a week": ["4 times a week", "5 times a week", "6 times a week", "every day", "daily"],
    "Less than monthly": ["less than once a month"],
    "Monthly": ["once a month"],
    "Weekly": ["once a week", "every week"],
    "Daily or almost daily": ["daily", "almost daily", "every day"],
    "0 days": ["no", "none", "never"],
    "5 or more days": ["every day", "daily"],
    "3+ servings, no food access issues": ["3 or more", "more than 3"],
    "1–2 servings": ["1 or 2", "1 to 2"],
    "0 servings, or trouble getting healthy food": ["0 servings", "trouble getting healthy food", "none"],
    "Seen dentist in past year, no issues": ["no issues", "seen a dentist this year"],
    "Over 12 months since last dental visit": ["over 12 months", "more than a year", "over a year"],
    "Active pain or trouble chewing": ["pain", "trouble chewing", "bleeding gums"],
    "Not sexually active": ["not active"],
    "Sexually active, no concerns": ["no concerns", "no problems"],
    "Sexually active with concerns or new partners": ["concerns", "new partner", "new partners"],
    "No, completely independent": ["completely independent", "independent"],
    "Yes, need help with one or more": ["need help", "i need some help"],
    "Independent": ["independently", "by myself", "on my own", "no help", "don't need help",
                    "do not need help", "don't need any help"],
    "Needs assistive device": ["assistive device", "device", "walker", "cane", "wheelchair"],
    "Needs human help": ["human help", "need help", "someone helps"],
    "Needs some help": ["some help", "need help", "someone helps"],
    "Unable to do": ["unable", "can't", "cannot"],
    "Sometimes": ["occasionally"],
    "Yes, frequently": ["frequently", "often"],
    "Already wear hearing aids": ["hearing aid", "hearing aids"],
    "None of these apply": ["none of these", "none"],
    "No working smoke or carbon monoxide detector": ["no smoke detector", "no carbon monoxide detector",
                                                     "don't have a smoke detector"],
    "Loose rugs, poor lighting, or no grab bars in bathroom": ["loose rugs", "poor lighting", "no grab bars"],
    "I don't always wear a seat belt": ["don't wear a seat belt", "don't always wear a seat belt",
                                        "no seat belt"],
    "My medication list is accurate, no changes": ["no changes", "no side effects", "accurate", "no"],
    "I have changes or side effects to report": ["changes", "side effects"],
    "No others": ["no", "none"],
    "Yes, occasionally": ["occasionally", "sometimes"],
    "On file, no discussion needed": ["no discussion"],
    "On file, want to review": ["review"],
    "Not on file, want to discuss today": ["discuss today", "want to discuss"],
    "Not on file, decline discussion today": ["decline"],
}


def normalize(text):
    """Lower case, no punctuation, numbers as digits."""
    text = text.lower().replace("’", "'").replace("–", "-")
    text = re.sub(r"\bone and a half\b", "1.5", text)
    text = re.sub(r"\b(a half|half an?|half)\b(?! the)", "0.5", text)
    text = re.sub(r"\btwice\b", "2 times", text)
    text = re.sub(r"\bonce\b", "1 times", text)
    text = re.sub(rf"\b({'|'.join(TENS)})[ -]({'|'.join(list(UNITS)[1:10])})\b",
                  lambda m: str(TENS[m[1]] + UNITS[m[2]]), text)
    text = re.sub(rf"\b({'|'.join([*TENS, *UNITS])})\b", lambda m: str(TENS.get(m[1], UNITS.get(m[1]))), text)
    text = re.sub(r"\b(?:(\d+) |a )?hundred\b(?:(?: and)? (\d{1,2})\b)?",
                  lambda m: str(int(m[1] or 1) * 100 + int(m[2] or 0)), text)
    text = re.sub(r"\b(a|an)(?= (pack|year|drink)\b)", "1", text)
    text = re.sub(r"[^a-z0-9'+.\- ]", " ", text)
    text = re.sub(r"(?<!\d)\.|\.(?!\d)", " ", text)
    return " ".join(text.split())


def _no_means(option):
    """Whether a plain "no" is a way of choosing this option."""
    label = normalize(option["label"])
    return (label == "no" or label.startswith("no ") or "no" in ALIASES.get(option["label"], [])
            or option["label"] in ALSO_NO)


def _yes_or_no(said):
    if UNSURE.search(said):
        return None
    if re.match(r"(no|nope|nah|none|never|not really|not at all|i don't|i do not|i'm not|i am not|"
                r"i haven't|i have not|i didn't|i did not)\b", said):
        unclear = (r"\b(yes|yeah|but|sometimes)\b|\bno (problem|worries)\b"
                   r"|\bi (do|have|am|did|need)\b(?! (not|never|no)\b)")  # "no I do", "no I need help"
        return None if re.search(unclear, said) else "no"
    if (re.match(r"(yes|yeah|yep|yup|sure|correct|absolutely|definitely)\b", said)
            or said in ("i do", "i am", "i have", "i did", "i do have")):
        return None if re.search(r"\b(no|not|never|but)\b", said) else "yes"
    return None


def _visit_type(said):
    """Options: first visit, had one before, not sure."""
    if UNSURE.search(said):
        return [2]
    if re.search(r"\b(before|not my first)\b", said):
        return [1]
    intent = _yes_or_no(said)
    if re.search(r"\bfirst\b", said):
        return None if intent == "no" else [0]
    return {"yes": [0], "no": [1], None: None}[intent]


# How a reply is read, in each language. Choices are always matched by their English label underneath.
RULES = {
    "en": SimpleNamespace(
        normalize=normalize, label=str, aliases=ALIASES, negation=NEGATION, unsure=UNSURE,
        none_of_them=NONE_OF_THEM, no_idea=NO_IDEA, zero=ZERO, denial=DENIAL, weak_no=WEAK_NO, never=("never",),
        but=re.compile(r"\bbut\b"), leading_no=re.compile(r"\b(no|nope|nah)\b"), yes_or_no=_yes_or_no,
        visit_type=_visit_type, place=re.compile(r"(?:the )?(first|second|third|fourth|fifth|last)(?: 1| option| answer)?"),
        places=("first", "second", "third", "fourth", "fifth", "last"),
        filler=re.compile(r"^(?:(?:um|uh|well|so|i'm|i am|it's|it is|i|a|an) )+")),
    "es": SimpleNamespace(
        normalize=voice_es.normalize, label=spanish.label, aliases=voice_es.ALIASES, negation=voice_es.NEGATION,
        unsure=voice_es.UNSURE, none_of_them=voice_es.NONE_OF_THEM, no_idea=voice_es.NO_IDEA, zero=voice_es.ZERO,
        denial=voice_es.DENIAL, weak_no=voice_es.WEAK_NO, never=voice_es.NEVER, but=voice_es.BUT,
        leading_no=voice_es.LEADING_NO, yes_or_no=voice_es.yes_or_no, visit_type=voice_es.visit_type,
        place=voice_es.PLACE, places=voice_es.PLACES, filler=voice_es.FILLER),
}


def unclear_no(question, transcript, lang="en"):
    """A bare denial to a question where it can't be trusted. ("Never" does answer "how often".)"""
    rules = RULES[lang]
    said = rules.normalize(transcript)
    return (question["id"] in NO_IS_UNCLEAR and bool(rules.denial.fullmatch(said))
            and not any(word in said for word in rules.never))


def _match(question, said, lang):
    """The option numbers meant by `said`, or None if that isn't clear."""
    rules = RULES[lang]
    options = question["options"]
    labels = [rules.normalize(rules.label(o["label"])) for o in options]
    if said in labels:
        return [labels.index(said)]

    place = rules.place.fullmatch(said)
    if place:
        index = next(i for i, word in enumerate(rules.places) if place[1].startswith(word))
        index = len(options) - 1 if index == len(rules.places) - 1 else index
        return [index] if index < len(options) else None
    multi = question["type"] == "multi"
    exclusive = question.get("exclusive")
    if unclear_no(question, said, lang):
        return None
    if rules.denial.fullmatch(said):
        if question["id"] == "visit_type":
            return [1]
        if exclusive is not None:
            return [exclusive]
        meant = [i for i, option in enumerate(options) if _no_means(option)]
        if len(meant) == 1:
            return meant
    if question["id"] == "visit_type":
        return rules.visit_type(said)

    if exclusive is not None and rules.none_of_them.fullmatch(said):
        return [exclusive]
    english = [normalize(o["label"]) for o in options]
    if len(options) == 2 and english[0].startswith("no") and english[1].startswith("yes"):
        intent = rules.yes_or_no(said)
        if intent:
            return [0 if intent == "no" else 1]

    # Longest wording first, so "almost never" is not also read as "never".
    phrases = sorted(((rules.normalize(alias), i) for i, option in enumerate(options)
                      for alias in [rules.label(option["label"]), *rules.aliases.get(option["label"], [])]),
                     key=lambda pair: len(pair[0]), reverse=True)
    found, rest = set(), said
    for phrase, i in phrases:
        if phrase in rules.weak_no:
            continue
        pattern = rf"(?<![\w']){re.escape(phrase)}(?![\w'])"
        if re.search(pattern, rest):
            found.add(i)
            rest = re.sub(pattern, "|", rest)

    numbers = [float(n) for n in NUMBER.findall(said)]
    if not found and numbers:
        if question["id"] == "q3_1_since":
            if len(numbers) == 1 and numbers[0] != 15:
                found, rest = {0 if numbers[0] < 15 else 1}, NUMBER.sub("|", said)
        else:
            hits = [{i for i, o in enumerate(options) if o["num"] and o["num"][0] <= n <= o["num"][1]}
                    for n in numbers]
            if all(hits) and len(set().union(*hits)) == 1:
                found, rest = hits[0], NUMBER.sub("|", said)

    # "no, not at all" and "no, never": the leading "no" agrees with what was found.
    if found and all(_no_means(options[i]) for i in found):
        rest = rules.leading_no.sub("|", rest)
    if not found or rules.negation.search(rest) or rules.unsure.search(rest) or rules.but.search(rest):
        return None
    if len(found) > 1 and (not multi or exclusive in found):
        return None
    return sorted(found)


def interpret(question, transcript, lang="en"):
    """(choices, text) to pass to parse_answer for a spoken reply to a choice or number question."""
    rules = RULES[lang]
    said = rules.normalize(transcript)
    if question["type"] == "number":
        numbers = NUMBER.findall(said)
        if not numbers and rules.zero.fullmatch(said):
            numbers = ["0"]
        elif rules.negation.search(said):  # "not ten"
            numbers = []
        if len(numbers) != 1 or rules.no_idea.search(said):
            raise AnswerError("Please say just one number.")
        return None, numbers[0]
    choices = _match(question, said, lang)
    if choices is None:
        raise AnswerError("Sorry, I didn't catch that.")
    return choices, None


# ---------- a best guess, for a reply that isn't clear ----------
def _sound(phrase):
    """The consonants of a phrase, which tend to survive when the vowels are misheard: "mel" sounds like "male"."""
    words = []
    for word in phrase.split():
        word = re.sub(r"c(?=[eiy])", "s", word.replace("ph", "f").replace("ck", "k")).replace("c", "k")
        first = "a" if word[0] in "aeiou" else word[0]
        words.append(re.sub(r"(.)\1+", r"\1", first + re.sub(r"[aeiouyhw']", "", word[1:])))
    return " ".join(words)


def _share_of_words(said, phrase, rarity):
    """How much of a phrase is in the reply, from 0 to 1. Words found in several choices count for less."""
    heard = said.split()
    words = phrase.split()
    found = sum(rarity.get(w, 1) for w in words
                if any(w == h or (len(w) > 3 and SequenceMatcher(None, w, h).ratio() >= 0.75) for h in heard))
    return found / sum(rarity.get(w, 1) for w in words)


def closest(question, transcript, lang="en"):
    """The one option a reply that wasn't understood is most likely to mean, or None.

    Only ever a suggestion: the patient has to say yes before it is recorded.
    """
    if question["type"] not in ("single", "multi") or unclear_no(question, transcript, lang):
        return None
    rules = RULES[lang]
    said = rules.normalize(transcript)
    if rules.negation.search(said) or rules.unsure.search(said):
        return None
    said = rules.filler.sub("", said)
    if len(said) < 3 or len(said.split()) > 12:
        return None
    phrases = [[rules.normalize(p) for p in [rules.label(o["label"]), *rules.aliases.get(o["label"], [])]]
               for o in question["options"]]
    if len(said.split()) <= 3:
        sound = _sound(said)
        alike = [i for i, ways in enumerate(phrases) if len(sound) >= 2 and sound in map(_sound, ways)]
        if alike:
            return alike[0] if len(alike) == 1 else None
    used = [word for ways in phrases for word in set(" ".join(ways).split())]
    rarity = {word: 1 / used.count(word) for word in used}
    scores = sorted(((max(max(SequenceMatcher(None, said, p).ratio(), _share_of_words(said, p, rarity))
                          for p in ways), i) for i, ways in enumerate(phrases)), reverse=True)
    clear = len(scores) == 1 or scores[0][0] - scores[1][0] >= 0.1
    return scores[0][1] if scores[0][0] >= 0.65 and clear else None


# ---------- name and date of birth, asked before the visit ----------
MONTHS = ("january february march april may june july august september october november december").split()
ORDINALS = {word: n for n, word in enumerate(
    "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth "
    "fifteenth sixteenth seventeenth eighteenth nineteenth twentieth".split(), start=1)} | {"thirtieth": 30}
# Replies that are not a name, including what speech recognition tends to make of background noise.
NOT_A_NAME = {"yes", "yeah", "no", "nope", "okay", "ok", "hello", "hi", "you", "thank you", "thanks", "what",
              "go back", "repeat", "i don't know", "not sure", "bye"}


def heard_name(transcript, lang="en"):
    """The name in a spoken reply, or None if it doesn't sound like one."""
    if lang == "es":
        return voice_es.heard_name(transcript)
    said = transcript.replace("’", "'").strip()
    said = re.sub(r"^(?:(?:um+|uh+|so|well|yes|yeah|sure|okay|ok|hi|hello)\b[,.!]?\s*)+", "", said, flags=re.I)
    said = re.sub(r"^(?:my (?:full |first and last )?name is|my name's|i am|i'm|it is|it's|this is)\b[,:]?\s*",
                  "", said, flags=re.I)
    said = " ".join(re.sub(r"[,.!?;:]", " ", said).split())
    if (len(said) < 2 or len(said) > 80 or len(said.split()) > 6 or said.lower() in NOT_A_NAME
            or not all(c.isalpha() or c in " '-" for c in said)):
        return None
    return said


def heard_date(transcript, today=None, lang="en"):
    """A spoken date of birth as YYYY-MM-DD, or None unless month, day and four-digit year are all clear.

    A date in figures is read month first, as it is said in the US.
    """
    today = today or date.today()
    if lang == "es":
        return _birth_date(voice_es.date_parts(transcript), today)
    said = re.sub(r"[/.,\-]", " ", transcript.lower())
    said = re.sub(r"\b(\d{1,2})(?:st|nd|rd|th)\b", r"\1", said)
    said = re.sub(r"\b(twenty|thirty) (first|second|third|fourth|fifth|sixth|seventh|eighth|ninth)\b",
                  lambda m: str((20 if m[1] == "twenty" else 30) + ORDINALS[m[2]]), said)
    said = re.sub(rf"\b({'|'.join(ORDINALS)})\b", lambda m: str(ORDINALS[m[1]]), said)
    said = normalize(said)
    said = re.sub(r"\b2 thousand(?: and)?(?: (\d{1,2})\b)?", lambda m: str(2000 + int(m[1] or 0)), said)
    said = re.sub(r"\b(19|20) (?:oh|o) (\d)\b", r"\g<1>0\2", said)  # "nineteen oh five"
    said = re.sub(r"\b(19|20) (\d\d)$", r"\1\2", said)              # "nineteen fifty": the year comes last
    months = [i for i, month in enumerate(MONTHS, start=1) if re.search(rf"\b{month}\b", said)]
    numbers = re.findall(r"\d+", said)
    if len(months) == 1 and len(numbers) == 2:
        return _birth_date((months[0], *numbers), today)
    if not months and len(numbers) == 3:
        return _birth_date(numbers, today)
    return None


def _birth_date(parts, today):
    if not parts:
        return None
    month, day, year = parts
    if len(str(year)) != 4:
        return None
    try:
        born = date(int(year), int(month), int(day))
    except ValueError:
        return None
    return born.isoformat() if born <= today and born.year >= today.year - 120 else None
