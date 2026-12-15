"""The pre-visit summary PDF."""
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
from reportlab.platypus import CondPageBreak, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .questions import MODULES, build_plan
from .scoring import FOLLOW_UP, NOTE, URGENT, evaluate

INK = colors.HexColor("#12263A")
MUTED = colors.HexColor("#5B6B7C")
BLUE = colors.HexColor("#2B6CC4")
BLUE_SOFT = colors.HexColor("#DAEBFF")
LINE = colors.HexColor("#DCE5EC")
STRIPE = colors.HexColor("#F7F9FB")
RED = colors.HexColor("#B91C1C")
RED_SOFT = colors.HexColor("#FDECEC")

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


def build_pdf(patient, answers, clinic_name):
    flags, scores = evaluate(patient, answers)
    dob = date.fromisoformat(patient["dob"])
    visit = answers.get("visit_type", {}).get("values", [""])[0]
    visit_label = "Subsequent AWV (G0439)" if visit == "No, I've had one before" else "Initial AWV (G0438)"
    if visit == "I'm not sure":
        visit_label = "Please verify (G0438 / G0439)"
    assistance = ", ".join(answers.get("q1_1", {}).get("values", ["No"]))
    if "q1_1_language" in answers:
        assistance += f" ({answers['q1_1_language']['values'][0]})"
    respondent = "Patient"
    if "q1_1_proxy_name" in answers:
        respondent = "Proxy: " + answers["q1_1_proxy_name"]["values"][0]

    def first_page(c, _doc):
        c.saveState()
        c.setFillColor(BLUE)
        c.rect(0, PAGE_HEIGHT - 33 * mm, PAGE_WIDTH, 33 * mm, stroke=0, fill=1)
        c.setFillColor(colors.white)
        c.setFont("Helvetica-Bold", 19)
        c.drawString(MARGIN, PAGE_HEIGHT - 15 * mm, "Annual Wellness Visit")
        c.setFont("Helvetica", 10.5)
        c.drawString(MARGIN, PAGE_HEIGHT - 22.5 * mm, "Pre-visit screening summary for the care team")
        c.setFont("Helvetica-Bold", 11)
        c.drawRightString(PAGE_WIDTH - MARGIN, PAGE_HEIGHT - 15 * mm, clinic_name)
        c.setFont("Helvetica", 9)
        c.drawRightString(PAGE_WIDTH - MARGIN, PAGE_HEIGHT - 22.5 * mm, f"Completed {pretty_date(date.today())}")
        c.restoreState()

    story = [Spacer(1, 21 * mm)]

    info = [
        ("Patient name", patient["name"]), ("Date of birth", pretty_date(dob)),
        ("Age", f"{patient['age']} years"), ("Sex at birth", answers.get("sex", {}).get("values", ["-"])[0]),
        ("Visit type", visit_label), ("Answered by", respondent),
    ]
    cells = [[p(label, SMALL), p(value, BOLD)] for label, value in info]
    rows = [cells[i] + cells[i + 1] for i in range(0, len(cells), 2)]
    rows.append([p("Assistance needs", SMALL), p(assistance, BOLD), "", ""])
    story.append(table(rows, [WIDTH * .16, WIDTH * .34, WIDTH * .16, WIDTH * .34], [
        ("BACKGROUND", (0, 0), (-1, -1), STRIPE),
        ("BOX", (0, 0), (-1, -1), 0.75, LINE),
        ("SPAN", (1, -1), (3, -1)),
    ]))

    if any(f["level"] == URGENT for f in flags):
        banner = ParagraphStyle("banner", parent=BOLD, fontSize=11, leading=15, textColor=RED)
        story += [Spacer(1, 8), table(
            [[p("URGENT: this patient needs immediate clinical follow-up. See the items below.", banner)]], [WIDTH],
            [("BACKGROUND", (0, 0), (-1, -1), RED_SOFT), ("BOX", (0, 0), (-1, -1), 1.2, RED)])]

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

    plan = build_plan(patient, answers)
    for index, title in enumerate(MODULES):
        answered = [q for q in plan if q["module"] == index and q["id"] in answers]
        rows = [[[p(q["label"], BOLD), p(q["text"], SMALL)], p(", ".join(answers[q["id"]]["values"]))] for q in answered]
        if rows:
            story += [CondPageBreak(35 * mm), Paragraph(f"Module {index + 1}: {escape(title)}", HEADING),
                      data_table(["Question", "Patient answer"], rows, [WIDTH * .64, WIDTH * .36])]

    blank = [[""] for _ in range(3)]
    story.append(KeepTogether([
        Paragraph("Clinician notes", HEADING),
        table(blank, [WIDTH], [("LINEBELOW", (0, 0), (-1, -1), 0.5, LINE)], rowHeights=[8 * mm] * 3),
        Spacer(1, 22),
        table([[p("Clinician signature", SMALL), "", p("Date", SMALL)]], [WIDTH * .55, WIDTH * .10, WIDTH * .35],
              [("LINEABOVE", (0, 0), (0, 0), 0.8, INK), ("LINEABOVE", (2, 0), (2, 0), 0.8, INK)]),
        Spacer(1, 10),
        p("Based on the patient's self-reported answers. Screening results are not a diagnosis and must be reviewed by a clinician.", SMALL),
    ]))

    footer = f"{patient['name']}  |  DOB {pretty_date(date.fromisoformat(patient['dob']))}"
    canvas_class = type("PatientCanvas", (NumberedCanvas,), {"footer_name": footer})

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=letter, leftMargin=MARGIN, rightMargin=MARGIN, topMargin=MARGIN, bottomMargin=18 * mm,
        title=f"Annual Wellness Visit - {patient['name']}", author=clinic_name)
    doc.build(story, onFirstPage=first_page, canvasmaker=canvas_class)
    return buffer.getvalue()
