"""The Annual Wellness Visit branching script (see quetsion.txt).

`build_plan(patient, answers)` returns the ordered questions that apply given the
answers so far. The next question is the first one without an answer, so "back"
is simply removing the last answer.
"""

MODULES = [
    "About you",
    "Mood & wellbeing",
    "Lifestyle habits",
    "Daily activities",
    "Safety",
    "History & care team",
]


def opt(label, score=0, num=None):
    return {"label": label, "score": score, "num": num}


def yes_no(yes_score=1):
    return [opt("No", 0), opt("Yes", yes_score)]


FREQUENCY = [
    opt("Not at all", 0),
    opt("Several days", 1),
    opt("More than half the days", 2),
    opt("Nearly every day", 3),
]

SEVERITY = [opt("None", 0), opt("Mild", 1), opt("Moderate", 2), opt("Severe", 3)]

PHQ9_ITEMS = [
    (3, "sleep", "trouble falling or staying asleep, or sleeping too much"),
    (4, "energy", "feeling tired or having little energy"),
    (5, "appetite", "poor appetite or overeating"),
    (6, "self-worth", "feeling bad about yourself, or that you are a failure or have let yourself or your family down"),
    (7, "concentration", "trouble concentrating on things, such as reading or watching television"),
    (8, "movement", "moving or speaking so slowly that others could notice, or being so restless that you move around much more than usual"),
    (9, "self-harm thoughts", "thoughts that you would be better off dead, or of hurting yourself in some way"),
]

ADL_ITEMS = [
    ("bathing", "Bathing"),
    ("dressing", "Dressing"),
    ("grooming", "Grooming"),
    ("feeding", "Feeding"),
    ("toileting", "Toileting"),
    ("transferring", "Transferring / Ambulation"),
]

IADL_ITEMS = [
    ("telephone", "Using the telephone"),
    ("food", "Preparing food"),
    ("housekeeping", "Housekeeping"),
    ("laundry", "Laundry"),
    ("transportation", "Transportation"),
    ("shopping", "Shopping"),
    ("medications", "Taking medications"),
    ("finances", "Managing finances"),
]


def visit_kind(answers):
    """"initial" or "subsequent" once the patient has said which; otherwise None. Shown in the header only."""
    said = answers.get("visit_type", {}).get("values", [])
    if said == ["Yes, this is my first"]:
        return "initial"
    if said == ["No, I've had one before"]:
        return "subsequent"
    return None


def build_plan(patient, answers):
    plan = []
    age = patient["age"]

    def score(qid):
        a = answers.get(qid)
        return None if a is None else a["score"]

    def picked(qid):
        a = answers.get(qid)
        return [] if a is None else a["values"]

    def add(qid, module, label, text, options=None, type="single", **extra):
        plan.append({
            "id": qid, "module": module, "label": label, "text": text,
            "type": type, "options": options or [], **extra,
        })

    def add_text(qid, module, label, text, suggestions=(), placeholder="Type your answer"):
        add(qid, module, label, text, type="text", suggestions=list(suggestions), placeholder=placeholder)

    def add_number(qid, module, label, text, low, high, suggestions, placeholder="Type a number…"):
        add(qid, module, label, text, type="number", min=low, max=high,
            suggestions=list(suggestions), placeholder=placeholder)

    # Module 1: demographics & self-rated health
    add("sex", 0, "Sex assigned at birth",
        "What sex were you assigned at birth?",
        [opt("Female"), opt("Male"), opt("Prefer not to say")])
    add("visit_type", 0, "Wellness visit type",
        "Is this your first Medicare Annual Wellness Visit?",
        [opt("Yes, this is my first"), opt("No, I've had one before"), opt("I'm not sure")])
    add("q1_1", 0, "Q1.1 Language, hearing or visual assistance",
        "Before we start, do you need any language, hearing, or visual assistance for today's visit?",
        [opt("No"), opt("Interpreter"), opt("Large Print"), opt("Audio Assist"), opt("Caregiver Present")],
        type="multi", exclusive=0, hint="Select all that apply.")
    if "Interpreter" in picked("q1_1"):
        add_text("q1_1_language", 0, "Interpreter language", "Which language would you like an interpreter for?",
                 ["Urdu", "Spanish", "Arabic", "Chinese", "Hindi"])
    if "Caregiver Present" in picked("q1_1"):
        add("q1_1_proxy", 0, "Someone else answering",
            "Is your caregiver answering these questions on your behalf?", yes_no())
        if score("q1_1_proxy") == 1:
            add_text("q1_1_proxy_name", 0, "Caregiver / proxy respondent",
                     "What is their name and relationship to you?", placeholder="e.g. Sara Khan, daughter")
    add("q1_2", 0, "Q1.2 General health", "In general, would you say your health is:",
        [opt("Excellent", 1), opt("Very Good", 2), opt("Good", 3), opt("Fair", 4), opt("Poor", 5)])

    # Module 2: psychosocial risks
    add("q2_1a", 1, "PHQ-2 (a) Little interest or pleasure",
        "Over the last 2 weeks, how often have you been bothered by little interest or pleasure in doing things?",
        FREQUENCY)
    add("q2_1b", 1, "PHQ-2 (b) Feeling down or hopeless",
        "Over the last 2 weeks, how often have you been bothered by feeling down, depressed, or hopeless?",
        FREQUENCY)
    if (score("q2_1a") or 0) + (score("q2_1b") or 0) >= 3:
        for number, short, wording in PHQ9_ITEMS:
            add(f"q2_2_{number}", 1, f"PHQ-9 item {number}: {short}",
                f"Over the last 2 weeks, how often have you been bothered by {wording}?", FREQUENCY)
    add("q2_3", 1, "Q2.3 Stress",
        "How often have you felt overwhelmed by stress or unable to control important things in your life over the past month?",
        [opt("Never", 0), opt("Almost Never", 1), opt("Sometimes", 2), opt("Fairly Often", 3), opt("Very Often", 4)])
    add("q2_4", 1, "Q2.4 Anger", "How often do you feel irritable or have trouble controlling your temper?",
        [opt("Rarely or Never", 0), opt("Sometimes", 1), opt("Often", 2)])
    add("q2_5", 1, "Q2.5 Loneliness & support",
        "How often do you feel lonely or isolated from those around you, and do you have someone you can rely on if you need help?",
        [opt("Rarely lonely, and I have support", 0), opt("Sometimes lonely", 1),
         opt("Often lonely, or no reliable support", 2)])
    add("q2_6", 1, "Q2.6 Pain",
        "Over the past week, have you had physical pain that interfered with your daily activities?", SEVERITY)
    if (score("q2_6") or 0) >= 2:
        add_text("q2_6_where", 1, "Pain location", "Where is the pain located?",
                 ["Lower back", "Neck", "Knee", "Hip", "Shoulder", "Head"])
        add("q2_6_chronic", 1, "Pain for more than 3 months",
            "Have you had this pain for more than 3 months?", yes_no())
    add("q2_7", 1, "Q2.7 Fatigue",
        "Over the past week, how would you rate your average level of fatigue or tiredness?", SEVERITY)

    # Module 3: behavioral risks
    add("q3_1", 2, "Q3.1 Tobacco & nicotine",
        "Do you currently use any tobacco or nicotine products, including cigarettes, cigars, smokeless tobacco, or vapes?",
        [opt("Never used", 0), opt("Former user", 1), opt("Current user", 2)])
    tobacco = score("q3_1")
    if tobacco == 2:
        add_text("q3_1_perday", 2, "Uses per day", "How many cigarettes or uses per day?",
                 ["1–5 a day", "6–10 a day", "11–20 a day", "More than 20 a day"])
        add("q3_1_quit", 2, "Interested in quitting within 30 days",
            "Are you interested in quitting in the next 30 days?", yes_no())
    if tobacco in (1, 2) and 50 <= age <= 80:
        add_number("q3_1_years", 2, "Years smoked", "About how many years did you smoke?", 0, 80,
                   ["5", "10", "20", "30", "40"])
        add_number("q3_1_packs", 2, "Packs per day (average)", "On average, how many packs per day?", 0, 10,
                   ["0", "0.5", "1", "1.5", "2"])
        if tobacco == 1:
            add("q3_1_since", 2, "Time since quitting", "How long ago did you quit?",
                [opt("Within the last 15 years", 1), opt("More than 15 years ago", 0)])
    add("q3_2", 2, "Q3.2 Alcohol frequency", "How often do you have a drink containing alcohol?",
        [opt("Never", 0), opt("Monthly or less", 1), opt("2–4 times a month", 2),
         opt("2–3 times a week", 3), opt("4 or more times a week", 4)])
    if (score("q3_2") or 0) > 0:
        add("q3_3a", 2, "AUDIT-C: drinks on a typical day",
            "On a typical day when you drink, how many standard drinks do you have?",
            [opt("1–2", 0, (1, 2)), opt("3–4", 1, (3, 4)), opt("5–6", 2, (5, 6)),
             opt("7–9", 3, (7, 9)), opt("10+", 4, (10, 100))])
        male_under_65 = picked("sex") == ["Male"] and age < 65
        limit = 5 if male_under_65 else 4
        add("q3_3b", 2, f"AUDIT-C: {limit}+ drinks on one occasion",
            f"How often do you have {limit} or more drinks on one occasion?",
            [opt("Never", 0), opt("Less than monthly", 1), opt("Monthly", 2), opt("Weekly", 3),
             opt("Daily or almost daily", 4)])
    add("q3_4", 2, "Q3.4 Substance use",
        "In the past year, have you used any recreational drugs, or used prescription medications (such as pain pills or sedatives) for non-medical reasons or in higher doses than prescribed?",
        yes_no())
    if score("q3_4") == 1:
        add_text("q3_4_detail", 2, "Substances and frequency", "Which substances or medications, and how often?")
    add("q3_5", 2, "Q3.5 Exercise",
        "How many days per week do you do moderate-to-vigorous physical activity (like brisk walking) for at least 30 minutes?",
        [opt("0 days", 2, (0, 0)), opt("1–2 days", 1, (1, 2)), opt("3–4 days", 0, (3, 4)),
         opt("5 or more days", 0, (5, 7))])
    add("q3_6", 2, "Q3.6 Nutrition",
        "How many servings of fruits and vegetables do you eat on a typical day, and do you have trouble affording or accessing healthy food?",
        [opt("3+ servings, no food access issues", 0), opt("1–2 servings", 1),
         opt("0 servings, or trouble getting healthy food", 2)])
    add("q3_7", 2, "Q3.7 Oral health",
        "Have you seen a dentist in the past 12 months, or do you have any tooth pain, bleeding gums, or trouble chewing?",
        [opt("Seen dentist in past year, no issues", 0), opt("Over 12 months since last dental visit", 1),
         opt("Active pain or trouble chewing", 2)])
    add("q3_8", 2, "Q3.8 Sexual health",
        "Are you sexually active, and do you have any concerns about sexual health, function, or sexually transmitted infections?",
        [opt("Not sexually active", 0), opt("Sexually active, no concerns", 0),
         opt("Sexually active with concerns or new partners", 1)])

    # Module 4: functional ability
    add("q4_1", 3, "Q4.1 ADLs screen",
        "Do you need help from another person or special equipment with any of these: bathing, dressing, grooming, eating, using the toilet, or getting in and out of a bed or chair?",
        [opt("No, completely independent", 0), opt("Yes, need help with one or more", 1)])
    if score("q4_1") == 1:
        for key, name in ADL_ITEMS:
            add(f"q4_1_{key}", 3, f"ADL: {name}", f"{name}: how do you manage?",
                [opt("Independent", 0), opt("Needs assistive device", 1), opt("Needs human help", 2)])
    add("q4_2", 3, "Q4.2 IADLs screen",
        "Do you need help with any everyday tasks such as using the phone, preparing meals, housekeeping, laundry, transportation, grocery shopping, taking medications, or managing money?",
        [opt("No, completely independent", 0), opt("Yes, need help with one or more", 1)])
    if score("q4_2") == 1:
        for key, name in IADL_ITEMS:
            add(f"q4_2_{key}", 3, f"IADL: {name}", f"{name}: how do you manage?",
                [opt("Independent", 0), opt("Needs some help", 1), opt("Unable to do", 2)])

    # Module 5: safety
    add("q5_1a", 4, "Q5.1 Fallen in past 12 months", "Have you fallen in the past 12 months?", yes_no(2))
    if (score("q5_1a") or 0) > 0:
        add_number("q5_1_count", 4, "Number of falls", "How many times did you fall?", 1, 365,
                   ["1", "2", "3", "5"])
        add("q5_1_injured", 4, "Injured by a fall", "Were you injured?", yes_no())
    add("q5_1b", 4, "Q5.1 Unsteady standing or walking", "Do you feel unsteady when standing or walking?", yes_no())
    add("q5_1c", 4, "Q5.1 Worries about falling", "Do you worry about falling?", yes_no())
    add("q5_2", 4, "Q5.2 Hearing",
        "Do you have difficulty hearing the television, phone conversations, or people speaking in a noisy room?",
        [opt("No", 0), opt("Sometimes", 1), opt("Yes, frequently", 2), opt("Already wear hearing aids", 0)])
    add("q5_3", 4, "Q5.3 Home & vehicle safety", "Please check any safety gaps that apply to you right now:",
        [opt("None of these apply", 0), opt("No working smoke or carbon monoxide detector", 1),
         opt("Loose rugs, poor lighting, or no grab bars in bathroom", 1),
         opt("I don't always wear a seat belt", 1)],
        type="multi", exclusive=0, hint="Select all that apply.")
    add("q5_4", 4, "Q5.4 Drives a motor vehicle", "Do you currently drive a motor vehicle?", yes_no())
    if score("q5_4") == 1:
        add("q5_4_concern", 4, "Driving concerns",
            "Have you had any near-misses, trouble seeing road signs or glare at night, or family concerns about your driving?",
            yes_no())

    # Module 6: histories, medications, care team, memory
    subsequent = picked("visit_type") == ["No, I've had one before"]
    add("q6_1", 5, "Q6.1 Medical & surgical history",
        "Since your last wellness visit, have you had any new diagnoses, hospitalizations, ER visits, or surgeries?"
        if subsequent else
        "Have you ever been hospitalized, had surgery, or been diagnosed with major conditions like heart disease, diabetes, high blood pressure, stroke, COPD/asthma, or cancer?",
        yes_no())
    if score("q6_1") == 1:
        add_text("q6_1_detail", 5, "Medical history details", "Please list the conditions or events.",
                 ["High blood pressure", "Diabetes", "Heart disease", "Asthma / COPD", "Surgery", "Hospital stay"])
    add("q6_2", 5, "Q6.2 Family history",
        "Have there been any new major health diagnoses in your immediate family since your last visit?"
        if subsequent else
        "Have your parents, brothers, sisters, or children had heart disease, stroke, diabetes, high blood pressure, or cancer?",
        yes_no())
    if score("q6_2") == 1:
        add_text("q6_2_detail", 5, "Family history details", "Who was affected, and by what?",
                 placeholder="e.g. Father: diabetes")
    add("q6_3", 5, "Q6.3 Medications",
        "Are you taking all your prescribed medications as directed? And are you taking any over-the-counter drugs, vitamins, or herbal supplements your clinic may not know about?",
        [opt("My medication list is accurate, no changes", 0),
         opt("I have changes or side effects to report", 1)])
    if score("q6_3") == 1:
        add_text("q6_3_detail", 5, "Medication changes",
                 "Please describe what was added, stopped, or any side effects.")
    add("q6_3_opioid", 5, "Prescribed opioid",
        "Are you currently prescribed an opioid pain medicine, such as oxycodone, hydrocodone, tramadol, or morphine?",
        yes_no())
    if score("q6_3_opioid") == 1:
        add("q6_3_taking", 5, "Still taking opioid", "Are you still taking it as prescribed?", yes_no())
        add("q6_3_naloxone", 5, "Naloxone (Narcan) at home", "Do you have Naloxone (Narcan) at home?", yes_no())
    add("q6_4", 5, "Q6.4 Other providers & suppliers",
        "Aside from this clinic, do you see any specialists or behavioral health providers, or use medical equipment suppliers (like oxygen, CPAP, or walkers)?",
        [opt("No others", 0), opt("Yes", 1)])
    if score("q6_4") == 1:
        add_text("q6_4_detail", 5, "Providers and suppliers", "Please list their names and specialties.",
                 placeholder="e.g. Dr. Lee, cardiology")
    add("q6_5", 5, "Q6.5 Memory",
        "Have you, or has anyone close to you, noticed any new trouble with your memory, word-finding, or confusion over the past year?",
        [opt("No", 0), opt("Yes, occasionally", 1), opt("Yes, frequently", 2)])
    add("q6_6", 5, "Q6.6 Advance care planning",
        "Do you have a living will or healthcare proxy on file, and would you like to discuss advance care planning with your provider today?",
        [opt("On file, no discussion needed"), opt("On file, want to review"),
         opt("Not on file, want to discuss today"), opt("Not on file, decline discussion today")])

    return plan


def next_question(patient, answers):
    for question in build_plan(patient, answers):
        if question["id"] not in answers:
            return question
    return None
