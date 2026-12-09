"""Build ATM2-Helper-Review.pptx from the slide outline (docs/ATM2-Helper-Slides.md content).

Run:  python docs\\make_pptx.py        (needs: pip install python-pptx)
"""
from __future__ import annotations

from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt
from lxml import etree

OUT = Path(__file__).resolve().parent / "ATM2-Helper-Review.pptx"

BG = RGBColor(0xF2, 0xF8, 0xFF)
INK = RGBColor(0x14, 0x37, 0x5E)
TEXT = RGBColor(0x22, 0x32, 0x44)
ACCENT = RGBColor(0x2F, 0x86, 0xD6)
SOFT = RGBColor(0xDC, 0xEB, 0xFA)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
WARN = RGBColor(0xB5, 0x6A, 0x00)

prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
BLANK = prs.slide_layouts[6]
TOTAL = 11
counter = {"n": 0}


def rect(slide, x, y, w, h, fill, shape=MSO_SHAPE.RECTANGLE, line=None):
    s = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    s.fill.solid()
    s.fill.fore_color.rgb = fill
    if line:
        s.line.color.rgb = line
        s.line.width = Pt(1)
    else:
        s.line.fill.background()
    s.shadow.inherit = False
    return s


def set_bullet(paragraph, char="\u2022", indent_emu=285750):
    pPr = paragraph._p.get_or_add_pPr()
    pPr.set("marL", str(indent_emu))
    pPr.set("indent", str(-indent_emu))
    for tag in ("a:buNone", "a:buChar", "a:buAutoNum"):
        for el in pPr.findall(qn(tag)):
            pPr.remove(el)
    bu = etree.SubElement(pPr, qn("a:buChar"))
    bu.set("char", char)


def textbox(slide, x, y, w, h, anchor=MSO_ANCHOR.TOP):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = Inches(0.05)
    return tf


def run(paragraph, text, size=20, bold=False, color=TEXT, italic=False):
    r = paragraph.add_run()
    r.text = text
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.italic = italic
    r.font.color.rgb = color
    r.font.name = "Segoe UI"
    return r


def bullets(slide, items, x=0.7, y=1.7, w=11.9, h=5.0, size=22, gap=8):
    """items: str, or (str, level), or (bold_prefix, rest)."""
    tf = textbox(slide, x, y, w, h)
    first = True
    for item in items:
        level = 0
        prefix = None
        if isinstance(item, tuple) and isinstance(item[1], int):
            text, level = item
        elif isinstance(item, tuple):
            prefix, text = item
        else:
            text = item
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        p.space_after = Pt(gap)
        p.level = 0
        set_bullet(p, "\u2022" if level == 0 else "\u2013", 285750 + level * 300000)
        if level:
            p._p.get_or_add_pPr().set("marL", str(285750 + level * 300000))
        s = size - 3 * level
        if prefix:
            run(p, prefix + " ", s, True, INK)
        run(p, text, s)
    return tf


def new_slide(title, notes=""):
    counter["n"] += 1
    slide = prs.slides.add_slide(BLANK)
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = BG
    rect(slide, 0, 0, 13.333, 1.25, INK)
    rect(slide, 0, 1.25, 13.333, 0.06, ACCENT)
    tf = textbox(slide, 0.6, 0.15, 12.1, 1.0, MSO_ANCHOR.MIDDLE)
    run(tf.paragraphs[0], title, 32, True, WHITE)
    foot = textbox(slide, 0.6, 7.05, 9, 0.35)
    run(foot.paragraphs[0], "ATM2 Helper - tool review", 11, False, RGBColor(0x6B, 0x84, 0xA0))
    num = textbox(slide, 11.7, 7.05, 1.1, 0.35)
    num.paragraphs[0].alignment = PP_ALIGN.RIGHT
    run(num.paragraphs[0], f"{counter['n']} / {TOTAL}", 11, False, RGBColor(0x6B, 0x84, 0xA0))
    if notes:
        slide.notes_slide.notes_text_frame.text = notes
    return slide


def card(slide, x, y, w, h, heading, lines, fill=WHITE, size=16):
    rect(slide, x, y, w, h, fill, MSO_SHAPE.ROUNDED_RECTANGLE, line=RGBColor(0xB9, 0xD4, 0xEF)).adjustments[0] = 0.06
    tf = textbox(slide, x + 0.2, y + 0.12, w - 0.4, h - 0.2)
    p = tf.paragraphs[0]
    run(p, heading, size + 2, True, INK)
    p.space_after = Pt(6)
    for line in lines:
        q = tf.add_paragraph()
        q.space_after = Pt(4)
        set_bullet(q, "\u2022", 228600)
        run(q, line, size)


# ----------------------------------------------------------------------------- 1 title
counter["n"] += 1
s = prs.slides.add_slide(BLANK)
s.background.fill.solid()
s.background.fill.fore_color.rgb = INK
rect(s, 0, 4.15, 13.333, 0.08, ACCENT)
tf = textbox(s, 0.9, 1.7, 11.5, 1.5, MSO_ANCHOR.BOTTOM)
run(tf.paragraphs[0], "ATM2 Helper", 60, True, WHITE)
tf = textbox(s, 0.9, 3.2, 11.5, 0.9)
run(tf.paragraphs[0], "From scoping sheet to ATM2 test plans", 30, False, RGBColor(0xCF, 0xE4, 0xFA))
tf = textbox(s, 0.9, 4.5, 11.5, 1.2)
run(tf.paragraphs[0], "Sustaining Programs - tool review", 22, False, WHITE)
p = tf.add_paragraph()
run(p, "Capabilities, use cases, quality and next steps", 18, False, RGBColor(0xCF, 0xE4, 0xFA))
s.notes_slide.notes_text_frame.text = ("One sentence: a local tool that turns our Excel scoping sheet into ATM2 test plans using what we already ran "
                                       "before, with an AI assistant that answers questions about ATM2 history.")

# ----------------------------------------------------------------------------- 2 problem
s = new_slide("The problem", "Use the Turin Patch 3 example: 6 test cases, each needing a configuration lookup across earlier plans.")
bullets(s, [
    "Every release needs many test plans configured by hand.",
    "\"What configuration did we use last time?\" means browsing a tree of about 30,000 plans in 15 projects.",
    "Sheet constraints (AMI / EDKII BIOS, full-pop, 1P / 2P) are matched by eye.",
    "Risk of inconsistent or missed configurations; slow onboarding for new team members.",
], size=26, gap=16)

# ----------------------------------------------------------------------------- 3 flow
s = new_slide("What the tool does", "Draw the four steps as a flow. Stress: you stay in control, nothing is created without confirmation.")
steps = [("1", "Upload", "Excel scoping sheet"), ("2", "Scope", "Project and release folder"), ("3", "Find", "Configurations from finished plans"),
         ("4", "Review", "Untick, rename, preview"), ("5", "Create", "Plans in ATM2 (confirmed)")]
x = 0.6
for i, (n, head, sub) in enumerate(steps):
    box = rect(s, x, 2.0, 2.2, 1.9, WHITE, MSO_SHAPE.ROUNDED_RECTANGLE, line=ACCENT)
    box.adjustments[0] = 0.08
    c = rect(s, x + 0.12, 2.12, 0.5, 0.5, ACCENT, MSO_SHAPE.OVAL)
    c.text_frame.text = n
    c.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
    c.text_frame.paragraphs[0].runs[0].font.size = Pt(16)
    c.text_frame.paragraphs[0].runs[0].font.bold = True
    c.text_frame.paragraphs[0].runs[0].font.color.rgb = WHITE
    tf = textbox(s, x + 0.1, 2.7, 2.0, 1.1)
    run(tf.paragraphs[0], head, 22, True, INK)
    q = tf.add_paragraph()
    run(q, sub, 14)
    if i < len(steps) - 1:
        a = rect(s, x + 2.25, 2.78, 0.3, 0.35, ACCENT, MSO_SHAPE.RIGHT_ARROW)
    x += 2.5
box = rect(s, 0.6, 4.5, 12.1, 1.5, SOFT, MSO_SHAPE.ROUNDED_RECTANGLE, line=ACCENT)
box.adjustments[0] = 0.08
tf = textbox(s, 0.85, 4.6, 11.6, 1.3, MSO_ANCHOR.MIDDLE)
run(tf.paragraphs[0], "Ask ATM2 assistant (side panel)", 22, True, INK)
q = tf.add_paragraph()
run(q, "Answers questions about ATM2 history with sources, and suggests configurations you can Apply or Ignore.", 18)
tf = textbox(s, 0.6, 6.25, 12.1, 0.6)
run(tf.paragraphs[0], "Nothing is created in ATM2 without your explicit confirmation.", 18, True, WARN)

# ----------------------------------------------------------------------------- 4 intake
s = new_slide("Capability: intake and scope")
bullets(s, [
    "Upload .xlsx / .xlsm / .xls; label-protected workbooks open through Excel.",
    "Header row found automatically (Test Case, Test Case ID); tolerant of preamble rows and spelling.",
    "Select rows by tick box, filter, or by pasting test case names or IDs.",
    "Whole ATM2 structure read in about 20 s and cached; pick a project, then a release folder.",
    "Project recognised from the sheet name (TurinPI-100B... selects Turin).",
    "GeneratedTP (our test-output folder) is never treated as history.",
], size=22, gap=12)

# ----------------------------------------------------------------------------- 5 finding
s = new_slide("Capability: finding configurations")
bullets(s, [
    "Newest finished plan that has the test case, or every distinct configuration.",
    "Optional folder-path filter, for example \"Patch-3\".",
    "Optional use of the Excel columns: BIOS Type, Memory Configuration, Platforms (1P / 2P).",
    "Finished = Completed or Closed. In-progress and drafted plans are ignored.",
    "Test cases without history get an explanatory note.",
    "Plan details are scanned per folder (about 1.5 plans/s) and cached; finished plans are never re-read.",
], size=22, gap=12)

# ----------------------------------------------------------------------------- 6 create
s = new_slide("Capability: review and create safely")
bullets(s, [
    ("Review:", "untick configurations, rename plans; counts update live."),
    ("Preview:", "shows the exact request and sends nothing."),
    ("Create:", "Manual, Drafted plans assigned to the owner, in the target folder (optional new sub-folder)."),
    ("Guards:", "duplicate names (also within one request) and plans with no selection are skipped with a reason; one failure does not stop the rest."),
    ("Confirmation:", "required in the UI and checked again on the server."),
], size=22, gap=14)

# ----------------------------------------------------------------------------- 7 assistant
s = new_slide("Capability: the ATM2 assistant", "Demo idea: ask the Breithorn question live, then ask for suggestions on the uploaded sheet.")
card(s, 0.6, 1.7, 5.9, 4.9, "Answers history questions", [
    "\"Last 5 runs of DDR Training Retry Count for Breithorn\"",
    "\"Which Quicklook plans exist for Venice?\"",
    "Searches projects, folders, plans, test cases, configurations.",
    "Prefers the project you asked about.",
    "Headline, bullets, sub-bullets, source tags, follow-up buttons.",
    "Says plainly when details are not scanned.",
])
card(s, 6.8, 1.7, 5.9, 4.9, "Suggest mode: you decide", [
    "\"Suggest EDKII only\", \"keep it compact\".",
    "Card with reasons and flagged inferences (\"please check\").",
    "Apply or Ignore: nothing changes until you press Apply.",
    "Invented configuration IDs are dropped and reported.",
    "Works one test case at a time, in parallel.",
], fill=SOFT)

# ----------------------------------------------------------------------------- 8 use cases (table)
s = new_slide("Use cases")
rows = [
    ("Use case", "Who", "Value"),
    ("Build the plan set for a release from the scoping sheet", "Test lead / SQA", "Hours to minutes, consistent configurations"),
    ("Repeat last release's coverage", "SQA engineer", "Reuses proven configurations"),
    ("Apply sheet constraints automatically", "SQA engineer", "Fewer manual mistakes"),
    ("\"What did we run last time?\"", "Anyone", "Instant history"),
    ("Compare projects, find plans and folders", "Leads", "One search across about 30,000 plans"),
    ("AI suggestion for unspecified values", "SQA engineer", "Reasoned, reviewable proposals"),
    ("Dry-run before creating", "Test lead", "No surprises in ATM2"),
    ("Onboarding", "New members", "Learn how plans were configured"),
]
shape = s.shapes.add_table(len(rows), 3, Inches(0.6), Inches(1.65), Inches(12.1), Inches(5.0))
table = shape.table
for col, width in enumerate((5.6, 2.3, 4.2)):
    table.columns[col].width = Inches(width)
for r, row in enumerate(rows):
    for c, value in enumerate(row):
        cell = table.cell(r, c)
        cell.text = value
        cell.fill.solid()
        cell.fill.fore_color.rgb = INK if r == 0 else (WHITE if r % 2 else SOFT)
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        for p in cell.text_frame.paragraphs:
            for rn in p.runs:
                rn.font.size = Pt(16)
                rn.font.bold = r == 0
                rn.font.name = "Segoe UI"
                rn.font.color.rgb = WHITE if r == 0 else TEXT

# ----------------------------------------------------------------------------- 9 quality
s = new_slide("Quality and safety", "Full report: TEST-REPORT.md in the project folder.")
card(s, 0.6, 1.7, 5.9, 4.9, "470 automated tests, all passing", [
    "Backend, HTTP API, browser UI and live read-only checks.",
    "14 defects or changes found and fixed through testing.",
    "Examples: Excel header case, partial settings save, sub-folder validation, duplicate plan names.",
    "Tests never write to ATM2 or touch real settings (fake ATM2 and fake LLM).",
])
card(s, 6.8, 1.7, 5.9, 4.9, "Built-in safety", [
    "Localhost only; requests from other sites are rejected.",
    "Token never shown in the browser or logs.",
    "Uploaded workbooks are deleted after reading.",
    "Confirmation required before creating; preview sends nothing.",
    "The assistant can only suggest; it never writes to ATM2.",
], fill=SOFT)

# ----------------------------------------------------------------------------- 10 limits and next steps
s = new_slide("Limits, next steps and decisions")
card(s, 0.6, 1.7, 5.9, 4.9, "Limits to be upfront about", [
    "LLM gateway is slow: 30 s to a few minutes per answer.",
    "Plan details exist only for scanned folders; scan release folders, not whole projects.",
    "AI inferences cannot be verified by the tool.",
    "Not yet tested: real plan creation in production, real protected Excel files, other browsers.",
    "Turin and Turin-PI_Auto-trigger can tie in project detection.",
], size=15)
card(s, 6.8, 1.7, 5.9, 3.2, "Next steps (for discussion)", [
    "Faster answers: no-LLM answers, streaming, faster model.",
    "Update existing plans, not only create new ones.",
    "Auto-scan the latest release folder.",
    "Shared team deployment with per-user tokens.",
], fill=SOFT, size=15)
card(s, 6.8, 5.05, 5.9, 1.55, "Decisions wanted", ["Pilot team and release", "Tool owner and priority of next steps"], size=15)

# ----------------------------------------------------------------------------- 11 demo script
s = new_slide("Appendix: live demo script (5 minutes)")
bullets(s, [
    "Open the tool; show the connection chip and the ATM2 structure summary.",
    "Upload the sample scoping sheet; select rows; note the project auto-detected.",
    "Pick the release folder; show \"plans in folder / not read yet\".",
    "Find configurations; untick one; Preview (nothing is sent).",
    "Open Ask ATM2: ask a history question, then request suggestions and Apply.",
    "Stop before Create, unless you want a test plan in GeneratedTP.",
], size=22, gap=14)

prs.save(OUT)
print("saved", OUT)
