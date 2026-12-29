"""The pre-visit summary: a PDF, and the same content as plain text for pasting into an EMR."""
import io
import re
import unicodedata
from datetime import date
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import CondPageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .questions import MODULES, build_plan
from .scoring import FOLLOW_UP, NOTE, URGENT, evaluate

INK = colors.HexColor("#12263A")
MUTED = colors.HexColor("#5B6B7C")
BLUE = colors.HexColor("#2B6CC4")
BLUE_SOFT = colors.HexColor("#DAEBFF")
LINE = colors.HexColor("#DCE5EC")
STRIPE = colors.HexColor("#F7F9FB")
RED = colors.HexColor("#B91C1C")

LEVEL_COLORS = {URGENT: RED, FOLLOW_UP: colors.HexColor("#B45309"), NOTE: BLUE}

BODY = ParagraphStyle("body", fontName="Helvetica", fontSize=9, leading=12.5, textColor=INK)
SMALL = ParagraphStyle("small", parent=BODY, fontSize=7.5, leading=10, textColor=MUTED)
BOLD = ParagraphStyle("bold", parent=BODY, fontName="Helvetica-Bold")
HEADING = ParagraphStyle("heading", parent=BOLD, fontSize=12.5, leading=16, textColor=BLUE, spaceBefore=12, spaceAfter=6)

PAGE_WIDTH, PAGE_HEIGHT = letter
MARGIN = 16 * mm
WIDTH = PAGE_WIDTH - 2 * MARGIN


def report_filename(patient):
    """e.g. Ali-Hassan_DOB-2004-06-12_AWV-2026-12-14.pdf"""
    name = unicodedata.normalize("NFC", patient["name"])
    name = re.sub(r"[\\/:*?\"<>|.,;'\x00-\x1f]+", "", name)
    name = "-".join(name.split())[:60] or "Patient"
    return f"{name}_DOB-{patient['dob']}_AWV-{date.today().isoformat()}.pdf"


def pretty_date(value):
    return f"{value.strftime('%B')} {value.day}, {value.year}"


def p(text, style=BODY):
    return Paragraph(escape(str(text)), style)


def table(rows, widths, extra=(), **kwargs):
    t = Table(rows, colWidths=widths, **kwargs)
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 4.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        *extra,
    ]))
    return t


def data_table(header, rows, widths):
    head_style = ParagraphStyle("head", parent=BOLD, fontSize=8, textColor=BLUE)
    body = [[p(h, head_style) for h in header]] + rows
    return table(body, widths, [
        ("BACKGROUND", (0, 0), (-1, 0), BLUE_SOFT),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, STRIPE]),
        ("LINEBELOW", (0, 0), (-1, -1), 0.5, LINE),
    ], repeatRows=1)


class NumberedCanvas(canvas.Canvas):
    """Adds 'Page x of y' and the confidentiality footer to every page."""

    footer_name = ""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._pages = []

    def showPage(self):
        self._pages.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._pages)
        for state in self._pages:
            self.__dict__.update(state)
            self.setStrokeColor(LINE)
            self.line(MARGIN, 13 * mm, PAGE_WIDTH - MARGIN, 13 * mm)
            self.setFont("Helvetica", 7.5)
            self.setFillColor(MUTED)
            self.drawString(MARGIN, 8.5 * mm, f"Confidential health information  |  {self.footer_name}")
            self.drawRightString(PAGE_WIDTH - MARGIN, 8.5 * mm, f"Page {self._pageNumber} of {total}")
            super().showPage()
        super().save()


def patient_details(patient, answers):
    """(label, value) pairs for the top of the summary."""
    visit = answers.get("visit_type", {}).get("values", [""])[0]
    visit_label = "Subsequent AWV (G0439)" if visit == "No, I've had one before" else "Initial AWV (G0438)"
    if visit == "I'm not sure":
        visit_label = "Please verify (G0438 / G0439)"
    info = [
        ("Patient name", patient["name"]), ("Date of birth", pretty_date(date.fromisoformat(patient["dob"]))),
        ("Age", f"{patient['age']} years"), ("Sex at birth", answers.get("sex", {}).get("values", ["-"])[0]),
        ("Visit type", visit_label),
    ]
    if patient.get("lang") == "es":
        info.append(("Language", "Spanish (typed answers are as the patient gave them)"))
    return info


def answered_modules(patient, answers):
    """(module number, title, answered questions) for each module with at least one answer."""
    plan = build_plan(patient, answers)
    for index, title in enumerate(MODULES):
        answered = [q for q in plan if q["module"] == index and q["id"] in answers]
        if answered:
            yield index + 1, title, answered


# Curly quotes and long dashes turn into stray symbols in some medical record systems.
PLAIN = str.maketrans({"–": "-", "—": "-", "‘": "'", "’": "'", "“": '"', "”": '"', "…": "..."})


def build_text(patient, answers):
    """The summary as plain text: one item per line, no tables, ready to paste."""
    flags, scores = evaluate(patient, answers)
    info = patient_details(patient, answers)

    def one_line(value):
        return " ".join(str(value).split())

    lines = ["ANNUAL WELLNESS VISIT - PRE-VISIT SCREENING SUMMARY", f"Completed: {pretty_date(date.today())}", ""]
    lines += [f"{label}: {one_line(value)}" for label, value in info]
    lines += ["", "CLINICIAN FOLLOW-UPS"]
    for f in flags:
        code = f" ({f['code']})" if f["code"] else ""
        lines.append(f"- {f['level'].upper()}: {f['title']}. {one_line(f['detail'])}{code}")
    if not flags:
        lines.append("No screening triggers were raised by the answers given.")
    lines += ["", "SCREENING SCORES"]
    lines += [f"- {name}: {score} ({result})" for name, score, result in scores]
    for _, title, answered in answered_modules(patient, answers):
        lines += ["", title.upper()]
        lines += [f"- {q['label']}: {one_line(', '.join(answers[q['id']]['values']))}" for q in answered]
    lines += ["", "Based on the patient's self-reported answers. Screening results are not a diagnosis "
                  "and must be reviewed by a clinician."]
    return "\n".join(lines).translate(PLAIN) + "\n"


def build_pdf(patient, answers):
    flags, scores = evaluate(patient, answers)
    info = patient_details(patient, answers)

    def first_page(c, _doc):
        c.saveState()
        c.setFillColor(BLUE)
        c.rect(0, PAGE_HEIGHT - 33 * mm, PAGE_WIDTH, 33 * mm, stroke=0, fill=1)
        c.setFillColor(colors.white)
        c.setFont("Helvetica-Bold", 19)
        c.drawString(MARGIN, PAGE_HEIGHT - 15 * mm, "Annual Wellness Visit")
        c.setFont("Helvetica", 10.5)
        c.drawString(MARGIN, PAGE_HEIGHT - 22.5 * mm, "Pre-visit screening summary for the care team")
        c.setFont("Helvetica", 9)
        c.drawRightString(PAGE_WIDTH - MARGIN, PAGE_HEIGHT - 22.5 * mm, f"Completed {pretty_date(date.today())}")
        c.restoreState()

    story = [Spacer(1, 21 * mm)]

    cells = [[p(label, SMALL), p(value, BOLD)] for label, value in info]
    cells += [["", ""]] * (len(cells) % 2)  # two pairs to a row
    rows = [cells[i] + cells[i + 1] for i in range(0, len(cells), 2)]
    story.append(table(rows, [WIDTH * .16, WIDTH * .34, WIDTH * .16, WIDTH * .34], [
        ("BACKGROUND", (0, 0), (-1, -1), STRIPE),
        ("BOX", (0, 0), (-1, -1), 0.75, LINE),
    ]))

    story.append(Paragraph("Clinician follow-ups", HEADING))
    if flags:
        rows = []
        for f in flags:
            level = ParagraphStyle("level", parent=BOLD, fontSize=8, textColor=LEVEL_COLORS[f["level"]])
            finding = [p(f["title"], BOLD), p(f["detail"], SMALL)]
            rows.append([p(f["level"].upper(), level), finding, p(f["code"] or "-", SMALL)])
        story.append(data_table(["Priority", "Finding", "Code"], rows, [WIDTH * .14, WIDTH * .66, WIDTH * .20]))
    else:
        story.append(p("No screening triggers were raised by the answers given."))

    story.append(Paragraph("Screening scores", HEADING))
    story.append(data_table(
        ["Screen", "Score", "Result"], [[p(a), p(b, BOLD), p(c)] for a, b, c in scores],
        [WIDTH * .50, WIDTH * .22, WIDTH * .28]))

    for number, title, answered in answered_modules(patient, answers):
        rows = [[[p(q["label"], BOLD), p(q["text"], SMALL)], p(", ".join(answers[q["id"]]["values"]))] for q in answered]
        story += [CondPageBreak(35 * mm), Paragraph(f"Module {number}: {escape(title)}", HEADING),
                  data_table(["Question", "Patient answer"], rows, [WIDTH * .64, WIDTH * .36])]

    story += [Spacer(1, 16), p("Based on the patient's self-reported answers. Screening results are not a diagnosis "
                               "and must be reviewed by a clinician.", SMALL)]

    footer = f"{patient['name']}  |  DOB {pretty_date(date.fromisoformat(patient['dob']))}"
    canvas_class = type("PatientCanvas", (NumberedCanvas,), {"footer_name": footer})

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=letter, leftMargin=MARGIN, rightMargin=MARGIN, topMargin=MARGIN, bottomMargin=18 * mm,
        title=f"Annual Wellness Visit - {patient['name']}")
    doc.build(story, onFirstPage=first_page, canvasmaker=canvas_class)
    return buffer.getvalue()
