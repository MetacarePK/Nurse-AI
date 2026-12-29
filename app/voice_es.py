"""The Spanish side of app/voice.py: how a reply said in Spanish is read. Same rules, same caution.

Everything is compared without accents, because speech recognition is not consistent about them.
"""
import re
import unicodedata

UNITS = {word: n for n, word in enumerate(
    "cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince dieciseis "
    "diecisiete dieciocho diecinueve veinte veintiuno veintidos veintitres veinticuatro veinticinco "
    "veintiseis veintisiete veintiocho veintinueve".split())} | {"veintiun": 21}
TENS = {word: n * 10 for n, word in enumerate(
    "treinta cuarenta cincuenta sesenta setenta ochenta noventa".split(), start=3)}
HUNDREDS = {"cien": 100, "ciento": 100} | {word: n * 100 for n, word in enumerate(
    "doscientos trescientos cuatrocientos quinientos seiscientos setecientos ochocientos novecientos".split(),
    start=2)}
PACK = r"(?:paquete|cajetilla)"


def fold(text):
    """Lower case, without accents or the opening ¿ and ¡."""
    plain = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in plain if not unicodedata.combining(c)).replace("¿", " ").replace("¡", " ")


def figures(text):
    """Spanish number words as digits: "mil novecientos cuarenta y ocho" is 1948."""
    small = "|".join(list(UNITS)[1:10])
    text = re.sub(rf"\b({'|'.join(TENS)}) y ({small})\b", lambda m: str(TENS[m[1]] + UNITS[m[2]]), text)
    text = re.sub(rf"\b({'|'.join([*UNITS, *TENS])})\b", lambda m: str(UNITS.get(m[1], TENS.get(m[1]))), text)
    text = re.sub(rf"\b({'|'.join(HUNDREDS)})\b(?: (\d{{1,2}})\b)?",
                  lambda m: str(HUNDREDS[m[1]] + int(m[2] or 0)), text)
    return re.sub(r"(?:\b(\d{1,2}) |\b)mil\b(?: (\d{1,3})\b)?",
                  lambda m: str(int(m[1] or 1) * 1000 + int(m[2] or 0)), text)


def normalize(text):
    """Lower case, no accents or punctuation, numbers as digits."""
    text = fold(text).replace("–", "-")
    text = re.sub(r"(\d),(\d)", r"\1.\2", text)
    text = re.sub(rf"\b(?:(?:un|una|1|uno) )?({PACK}) y medi[oa]\b", r"1.5 \1", text)
    text = re.sub(rf"\b(medio|media) ({PACK})\b|\bla mitad de (?:un|una) ({PACK})\b",
                  lambda m: f"0.5 {m[2] or m[3]}", text)
    # "un" and "una" are only a number before something counted.
    text = re.sub(rf"\b(un|una)(?= (vez|{PACK}|ano|trago|bebida)\b)", "1", text)
    text = figures(text)
    text = re.sub(rf"\b(\d+)(?: {PACK}s?)? y medi[oa]\b", r"\1.5", text)
    text = re.sub(r"\buno y medio\b", "1.5", text)
    text = re.sub(r"[^a-z0-9'+.\- ]", " ", text)
    text = re.sub(r"(?<!\d)\.|\.(?!\d)", " ", text)
    return " ".join(text.split())


# Other ways of saying a choice, by the English label it is stored as.
ALIASES = {
    "No": ["no", "para nada"],
    "Yes": ["si", "claro"],
    "Female": ["mujer", "hembra"],
    "Male": ["hombre", "varon"],
    "Prefer not to say": ["prefiero no decir", "prefiero no contestar"],
    "Yes, this is my first": ["es la primera", "primera vez"],
    "No, I've had one before": ["ya he tenido una"],
    "Not at all": ["nunca", "no", "para nada", "ningun dia"],
    "Several days": ["algunos dias", "unos dias"],
    "More than half the days": ["mas de la mitad", "la mayoria de los dias"],
    "Nearly every day": ["todos los dias", "a diario", "siempre", "casi siempre"],
    "Very Good": ["muy bien"],
    "Good": ["bien"],
    "Poor": ["mal"],
    "Never": ["no", "no tomo", "no bebo", "jamas"],
    "Very Often": ["muy seguido", "todo el tiempo"],
    "Fairly Often": ["bastante", "a menudo"],
    "Sometimes": ["algunas veces", "de vez en cuando", "a veces"],
    "Often": ["muchas veces", "con frecuencia"],
    "Rarely or Never": ["rara vez", "casi nunca", "nunca", "no"],
    "Rarely lonely, and I have support": ["casi nunca", "nunca", "no", "no me siento solo", "no me siento sola"],
    "Sometimes lonely": ["a veces", "algunas veces"],
    "Often lonely, or no reliable support": ["a menudo", "siempre", "muchas veces"],
    "None": ["no", "nada", "ningun dolor", "sin dolor", "para nada"],
    "Mild": ["poco", "un poco", "poquito", "un poquito"],
    "Moderate": ["regular", "mas o menos"],
    "Severe": ["fuerte", "muy fuerte", "mucho", "severo"],
    "Never used": ["nunca", "nunca he fumado", "nunca fume"],
    "Former user": ["antes", "fumaba", "usaba", "lo deje", "deje de fumar", "ya no fumo", "ya no uso"],
    "Current user": ["actualmente", "fumo", "uso vape", "vapeo", "si"],
    "Within the last 15 years": ["menos de 15 anos"],
    "More than 15 years ago": ["mas de 15 anos"],
    "Monthly or less": ["1 vez al mes", "mensualmente", "rara vez", "casi nunca"],
    "2–4 times a month": ["2 veces al mes", "3 veces al mes", "4 veces al mes", "1 vez a la semana"],
    "2–3 times a week": ["2 veces a la semana", "3 veces a la semana"],
    "4 or more times a week": ["4 veces a la semana", "5 veces a la semana", "6 veces a la semana",
                               "todos los dias", "a diario", "diario"],
    "Less than monthly": ["menos de 1 vez al mes"],
    "Monthly": ["1 vez al mes", "mensualmente"],
    "Weekly": ["1 vez a la semana", "semanalmente", "cada semana"],
    "Daily or almost daily": ["a diario", "casi a diario", "todos los dias"],
    "0 days": ["no", "ninguno", "ningun dia", "nunca"],
    "5 or more days": ["todos los dias", "a diario"],
    "3+ servings, no food access issues": ["3 o mas", "mas de 3"],
    "1–2 servings": ["1 o 2"],
    "0 servings, or trouble getting healthy food": ["0 porciones", "ninguna porcion", "ninguna"],
    "Seen dentist in past year, no issues": ["sin problemas", "vi al dentista este ano"],
    "Over 12 months since last dental visit": ["mas de 12 meses", "mas de 1 ano"],
    "Active pain or trouble chewing": ["dolor", "dificultad para masticar", "sangrado de encias"],
    "Not sexually active": ["no tengo actividad sexual", "no estoy activo", "no estoy activa"],
    "Sexually active, no concerns": ["sin preocupaciones", "sin problemas"],
    "Sexually active with concerns or new partners": ["preocupaciones", "pareja nueva", "parejas nuevas"],
    "No, completely independent": ["no necesito ayuda", "completamente independiente", "independiente"],
    "Yes, need help with one or more": ["necesito ayuda"],
    "Independent": ["solo", "sola", "yo solo", "yo sola", "sin ayuda", "no necesito ayuda", "independiente"],
    "Needs assistive device": ["aparato", "andador", "baston", "silla de ruedas"],
    "Needs human help": ["necesito ayuda", "alguien me ayuda", "me ayudan"],
    "Needs some help": ["algo de ayuda", "necesito ayuda", "me ayudan"],
    "Unable to do": ["no puedo", "no puedo hacerlo"],
    "Yes, frequently": ["con frecuencia", "frecuentemente", "a menudo"],
    "Already wear hearing aids": ["audifono", "audifonos"],
    "None of these apply": ["ninguno", "ninguno de estos", "ninguna", "ninguna de estas"],
    "No working smoke or carbon monoxide detector": ["no hay detector de humo", "no tengo detector de humo",
                                                     "no tengo detector"],
    "Loose rugs, poor lighting, or no grab bars in bathroom": ["alfombras sueltas", "poca luz",
                                                               "no hay barras de apoyo"],
    "I don't always wear a seat belt": ["no siempre uso el cinturon", "no uso el cinturon",
                                        "no uso cinturon"],
    "My medication list is accurate, no changes": ["sin cambios", "no hay cambios", "es correcta", "no"],
    "I have changes or side effects to report": ["cambios", "efectos secundarios"],
    "No others": ["no", "ninguno"],
    "Yes, occasionally": ["de vez en cuando", "a veces", "ocasionalmente"],
    "On file, no discussion needed": ["no necesito hablarlo"],
    "On file, want to review": ["revisarlo", "quiero revisarlo"],
    "Not on file, want to discuss today": ["quiero hablarlo", "hablarlo hoy"],
    "Not on file, decline discussion today": ["prefiero no hablarlo"],
}

NEGATION = re.compile(r"\b(no|nunca|ninguno|ninguna|ningun|nada|sin|tampoco|jamas)\b")
UNSURE = re.compile(
    r"\b(no estoy segur[oa]|no se|no lo se|no recuerdo|no me acuerdo|no me recuerdo|quizas?|tal vez|ni idea|"
    r"prefiero no|no quiero decir)\b")
NONE_OF_THEM = re.compile(
    r"(no|nada|ninguno|ninguna)( (de (estos|estas|esos|esas|ellos|ellas)|gracias|estoy bien))*( aplican?)?")
NO_IDEA = re.compile(
    r"\b(no estoy segur[oa]|no se|no lo se|no recuerdo|no me acuerdo|no me recuerdo|ni idea)\b")
ZERO = re.compile(r"(ninguno|ninguna|nunca|nada|cero)( (fume|fumado|en absoluto))?|(yo )?(nunca|jamas)( he)? "
                  r"(fume|fumado)")
DENIAL = re.compile(r"(no|nunca|jamas|para nada|tampoco)( (no|nunca|jamas|para nada|gracias))*")
WEAK_NO = {"no"}
NEVER = ("nunca", "jamas")  # these do answer "how often"
BUT = re.compile(r"\bpero\b")
FILLER = re.compile(r"^(?:(?:eh|este|pues|bueno|yo|soy|es|estoy|seria|creo que|un|una|el|la) )+")
PLACE = re.compile(r"(?:el |la )?(primer[oa]?|segund[oa]|tercer[oa]?|cuart[oa]|quint[oa]|ultim[oa])"
                   r"(?: opcion| respuesta)?")
PLACES = ("prim", "segund", "tercer", "cuart", "quint", "ultim")
LEADING_NO = re.compile(r"\bno\b")


def yes_or_no(said):
    if UNSURE.search(said):
        return None
    if re.match(r"(no|nunca|jamas|para nada|negativo)\b", said):
        unclear = r"\b(si|pero|a veces|algunas veces)\b|\bno (hay )?problema\b|\bno,? (lo )?(tengo|necesito|hago) que\b"
        return None if re.search(unclear, said) else "no"
    if (re.match(r"(si|claro|correcto|asi es|por supuesto|afirmativo|aja)\b", said)
            or said in ("tengo", "lo tengo", "la tengo", "lo hago", "lo estoy")):
        return None if re.search(r"\b(no|nunca|pero)\b", said) else "yes"
    return None


def visit_type(said):
    """Options: first visit, had one before, not sure."""
    if UNSURE.search(said):
        return [2]
    if re.search(r"\b(antes|no es la primera|no es mi primera|ya he tenido|ya tuve)\b", said):
        return [1]
    intent = yes_or_no(said)
    if re.search(r"\bprimera\b", said):
        return None if intent == "no" else [0]
    return {"yes": [0], "no": [1], None: None}[intent]


# ---------- name and date of birth ----------
MONTHS = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()
NOT_A_NAME = {"si", "no", "ok", "okay", "hola", "gracias", "que", "repita", "no se", "adios", "bien", "bueno",
              "buenos dias", "buenas tardes"}


def heard_name(transcript):
    said = transcript.strip()
    said = re.sub(r"^(?:(?:eh+|este|pues|bueno|s[ií]|claro|hola|buen[oa]s (?:d[ií]as|tardes|noches))\b[,.!]?\s*)+",
                  "", said, flags=re.I)
    said = re.sub(r"^(?:mi nombre(?: completo)? es|me llamo|yo soy|soy)\b[,:]?\s*", "", said, flags=re.I)
    said = " ".join(re.sub(r"[,.!?;:¿¡]", " ", said).split())
    if (len(said) < 2 or len(said) > 80 or len(said.split()) > 6 or fold(said) in NOT_A_NAME
            or not all(c.isalpha() or c in " '-" for c in said)):
        return None
    return said


def date_parts(transcript):
    """(month, day, year) as strings, or None. Month first, as dates are written in Puerto Rico's records."""
    said = fold(transcript)
    said = re.sub(r"[/.,\-]", " ", said)
    said = re.sub(r"\b(primero|1ro|1o)\b", "1", said)
    said = figures(said)
    said = " ".join(said.replace("setiembre", "septiembre").split())
    months = [i for i, month in enumerate(MONTHS, start=1) if re.search(rf"\b{month}\b", said)]
    numbers = re.findall(r"\d+", said)
    if len(months) == 1 and len(numbers) == 2:
        return str(months[0]), numbers[0], numbers[1]
    if not months and len(numbers) == 3:
        month, day, year = numbers
        if int(month) > 12 >= int(day):  # said day first: there is only one way to read it
            month, day = day, month
        return month, day, year
    return None


# ---------- self-harm ----------
# Better a warning that wasn't needed than a missed one. Matched against folded text.
CRISIS_PATTERN = re.compile("|".join([
    r"suicid",
    r"\b(matarme|me (voy a |quiero )?matar)\b",
    r"\b(ahorcarme|pegarme un tiro|cortarme las venas|me corto las venas)\b",
    r"\b(hacerme dano|me hago dano|me estoy haciendo dano|lastimarme|me lastimo a proposito)\b",
    r"\b(quitarme la vida|quitar la vida a mi mismo)\b",
    r"\b(acabar|terminar) con (mi vida|todo)\b",
    r"\b(quiero|quisiera|prefiero|preferiria|deseo|ganas de) (morir|morirme|estar muert[oa])\b",
    r"\bme (quiero|quisiera|deseo) morir\b",
    r"\bojala( (yo|que))?( me)? (muriera|muera|estuviera muert[oa])\b",
    r"\b(mejor|estarian mejor) (muert[oa]|sin mi)\b",
    r"\bno (quiero|deseo) (seguir )?(vivir|viviendo)\b(?! (en|con|cerca|solo|sola|alli|aqui|asi)\b)",
    r"\bno (quiero|deseo) (despertar|estar viv[oa])\b",
    r"\bno vale la pena (vivir|seguir)\b",
    r"\bno (tengo|hay) (razon|razones|motivo|motivos|ganas) (para|de) (vivir|seguir viviendo)\b",
    r"\b(pienso|pensado|pensando) (en )?(la muerte|morir|morirme|matarme)\b",
    r"\b(voy a|quiero|pense en|pensado en|pensando en) (tomar(me)?|tragar(me)?) "
    r"(todas (mis |las )?(pastillas|medicinas)|todos (mis |los )?medicamentos)\b",
    r"\b(tome|tomar|tomarme|trague) todas (mis |las )?(pastillas|medicinas) (de una vez|a la vez)\b",
]))


def mentions_crisis(text):
    return bool(CRISIS_PATTERN.search(" ".join(fold(text).split())))
