"""Screening scores and clinician triggers, as written in quetsion.txt."""
from .questions import ADL_ITEMS, IADL_ITEMS

URGENT, FOLLOW_UP, NOTE = "Urgent", "Follow-up", "Note"


def evaluate(patient, answers):
    """Return (flags, scores) for the clinician summary."""
    flags, scores = [], []

    def s(qid):
        return answers[qid]["score"] if qid in answers else 0

    def values(qid):
        return answers[qid]["values"] if qid in answers else []

    def flag(level, title, detail, code=""):
        flags.append({"level": level, "title": title, "detail": detail, "code": code})

    age = patient["age"]
    sex = values("sex")

    if s("q2_2_9") >= 1:
        flag(URGENT, "Self-harm thoughts reported", "PHQ-9 item 9 is positive. Immediate live clinical escalation required.")
    if patient.get("crisis_text"):
        flag(URGENT, "Possible crisis language in a typed answer", "Please speak with the patient now.")

    if s("q1_2") >= 4:
        flag(FOLLOW_UP, "Suboptimal self-rated health", f"Patient rates health as {values('q1_2')[0]}.")

    phq2 = s("q2_1a") + s("q2_1b")
    scores.append(("PHQ-2 (depression screen)", f"{phq2} / 6", "Positive" if phq2 >= 3 else "Negative"))
    if phq2 >= 3:
        phq9 = phq2 + sum(s(f"q2_2_{i}") for i in range(3, 10))
        scores.append(("PHQ-9 (depression severity)", f"{phq9} / 27", "Positive (10+)" if phq9 >= 10 else "Below 10"))
        if phq9 >= 10:
            flag(FOLLOW_UP, "Moderate-to-severe depression screen",
                 f"PHQ-9 total {phq9}. Queue behavioral health referral.", "ICD-10 R45.89 / F32.9 review")

    if s("q2_3") >= 3:
        flag(FOLLOW_UP, "Elevated stress", f"Feels overwhelmed: {values('q2_3')[0]}.")
    if s("q2_4") == 2:
        flag(FOLLOW_UP, "Anger / irritability risk", "Often irritable or struggles with temper.")
    if s("q2_5") == 2:
        flag(FOLLOW_UP, "Social isolation / SDOH risk", "Often lonely or has no reliable support.", "Z60.2")
    if s("q2_6") >= 2:
        where = values("q2_6_where")
        chronic = " More than 3 months." if values("q2_6_chronic") == ["Yes"] else ""
        flag(FOLLOW_UP, "Functional pain assessment needed",
             f"{values('q2_6')[0]} pain" + (f" ({where[0]})." if where else ".") + chronic)
    if s("q2_7") == 3:
        flag(FOLLOW_UP, "Severe fatigue workup", "Fatigue rated severe.")

    tobacco = s("q3_1")
    if tobacco == 2:
        wants = " Interested in quitting within 30 days." if values("q3_1_quit") == ["Yes"] else ""
        flag(FOLLOW_UP, "Tobacco cessation counseling", "Current tobacco or nicotine user." + wants, "CPT 99406 / 99407")
    if "q3_1_packs" in answers:
        pack_years = s("q3_1_years") * s("q3_1_packs")
        eligible = 50 <= age <= 80 and pack_years >= 20 and (tobacco == 2 or s("q3_1_since") == 1)
        scores.append(("Smoking history", f"{pack_years:g} pack-years", "LDCT eligible" if eligible else "Not LDCT eligible"))
        if eligible:
            flag(FOLLOW_UP, "Low-dose CT lung cancer screening eligible", f"Age {age}, {pack_years:g} pack-years.")

    audit = s("q3_2") + s("q3_3a") + s("q3_3b")
    threshold = 4 if sex == ["Male"] else 3
    scores.append(("AUDIT-C (alcohol)", f"{audit} / 12", "Positive" if audit >= threshold else "Negative"))
    if audit >= threshold:
        flag(FOLLOW_UP, "Unhealthy alcohol use", f"AUDIT-C {audit} (threshold {threshold}).", "G0442")

    if s("q3_4") == 1:
        detail = values("q3_4_detail")
        flag(FOLLOW_UP, "Substance use / opioid risk review", detail[0] if detail else "Non-medical use reported.")
    if s("q3_5") >= 1:
        flag(NOTE, "Physical activity counseling", f"Exercises {values('q3_5')[0]} per week.")
    if s("q3_6") == 2:
        flag(FOLLOW_UP, "Nutrition counseling / food insecurity", "No fruit or vegetables, or trouble getting healthy food.", "Z59.41")
    if s("q3_7") >= 1:
        flag(NOTE, "Dental referral / oral health risk", values("q3_7")[0] + ".")
    if s("q3_8") == 1:
        flag(NOTE, "STI / sexual health counseling", "Concerns or new partners reported.")

    adl_help = [name for key, name in ADL_ITEMS if s(f"q4_1_{key}") == 2]
    if adl_help:
        flag(FOLLOW_UP, "ADL impairment: home health & caregiver support evaluation",
             "Needs human help with: " + ", ".join(adl_help) + ".")
    if s("q4_2_medications"):
        flag(FOLLOW_UP, "High-risk medication non-adherence", "Needs help taking medications.")
    support = [name for key, name in IADL_ITEMS if key in ("finances", "transportation") and s(f"q4_2_{key}")]
    if support:
        flag(FOLLOW_UP, "Cognitive / social support review", "Deficit in: " + ", ".join(support) + ".")

    fall = s("q5_1a") + s("q5_1b") + s("q5_1c")
    scores.append(("STEADI fall risk", f"{fall} / 4", "Positive" if fall else "Negative"))
    if fall:
        injured = " Injured in a fall." if values("q5_1_injured") == ["Yes"] else ""
        falls = f" Falls in past year: {values('q5_1_count')[0]}." if "q5_1_count" in answers else ""
        flag(FOLLOW_UP, "Positive fall risk: perform Timed Up and Go (TUG) test",
             f"STEADI score {fall}.{falls}{injured}", "CPT 3288F / 1100F")
    if s("q5_2") >= 1:
        flag(NOTE, "Audiology / hearing screen needed", "Difficulty hearing reported.")
    if s("q5_3") >= 1:
        flag(NOTE, "Home / vehicle safety education", "; ".join(values("q5_3")) + ".")
    if s("q5_4_concern") == 1:
        flag(FOLLOW_UP, "Driving safety evaluation", "Near-misses, vision trouble or family concern.")

    if s("q6_1") == 1:
        flag(NOTE, "Update problem list and surgical history", values("q6_1_detail")[0] if "q6_1_detail" in answers else "New events reported.")
    if s("q6_3") == 1:
        flag(FOLLOW_UP, "Medication reconciliation required", values("q6_3_detail")[0] if "q6_3_detail" in answers else "Changes reported.")
    if s("q6_3_opioid") == 1:
        naloxone = "has" if values("q6_3_naloxone") == ["Yes"] else "does NOT have"
        flag(FOLLOW_UP, "CMS opioid safety & naloxone review", f"Prescribed opioid; patient {naloxone} naloxone at home.")
    if s("q6_5") >= 1:
        flag(FOLLOW_UP, "Subjective cognitive concern", "Perform Mini-Cog, MoCA or GPCOG during the exam.")
    if values("q6_6") == ["Not on file, want to discuss today"]:
        flag(FOLLOW_UP, "Advance care planning discussion requested", "Patient wants to discuss today.", "CPT 99497")

    order = {URGENT: 0, FOLLOW_UP: 1, NOTE: 2}
    flags.sort(key=lambda f: order[f["level"]])
    return flags, scores
