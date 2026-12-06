"""Editable PowerPoint version of the 5-part deck (native shapes + speaker notes).

    uv run --with python-pptx python reports/slides/build_pptx.py

Writes reports/slides/slides.pptx. Opens in PowerPoint, Google Slides, Keynote,
and can be imported into Canva (Create -> Import file). Content mirrors slides.html,
with presenter-specific speaker notes embedded on every slide.
"""

from __future__ import annotations

from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Pt
from PIL import Image

HERE = Path(__file__).parent
FIG, REP = HERE / "fig", HERE.parent / "figures"
PX = 9525  # EMU per CSS px; slide is 1280x720 px like the HTML deck


def rgb(h: str) -> RGBColor:
    return RGBColor.from_string(h.lstrip("#"))


INK, INK2, MUTED, LINE = "#0b0b0b", "#52514e", "#8a8984", "#e4e3df"
SURFACE, CARD, DARK = "#fcfcfb", "#f3f2ee", "#10161f"
BLUE, ORANGE, GREEN, PURPLE = "#2a78d6", "#eb6834", "#12875d", "#5b3aa8"
FONT = "Arial"

PART_FOOTERS = {
    1: "Part 1 / 5 · Problem, Data & PyDuckLake DE",
    2: "Part 2 / 5 · CV, Calibration & Statistical Method",
    3: "Part 3 / 5 · City Rhythms, Traffic DNA & Core Rain Impact",
    4: "Part 4 / 5 · Spatial Vulnerability, Tidal Corridors & Longdo Validation",
    5: "Part 5 / 5 · Live BI Demo, Limitations & Wrap-Up",
}

prs = Presentation()
prs.slide_width, prs.slide_height = Emu(1280 * PX), Emu(720 * PX)
BLANK = prs.slide_layouts[6]


def px(v: float) -> Emu:
    return Emu(int(v * PX))


def set_notes(s, notes_text: str):
    ns = s.notes_slide
    ns.notes_text_frame.text = notes_text.strip()


def new_slide(bg: str = SURFACE, page: int | None = None, part: int | None = None, notes: str | None = None):
    s = prs.slides.add_slide(BLANK)
    s.background.fill.solid()
    s.background.fill.fore_color.rgb = rgb(bg)
    if part:
        text(s, 72, 688, 900, 20, PART_FOOTERS[part], 10, MUTED)
    if page:
        text(s, 1180, 688, 60, 20, str(page), 10, MUTED, align=PP_ALIGN.RIGHT)
    if notes:
        set_notes(s, notes)
    return s


def text(s, x, y, w, h, runs, size=16, color=INK2, bold=False, align=PP_ALIGN.LEFT,
         anchor=MSO_ANCHOR.TOP, bullets=False, spacing=6):
    """runs: str, or list of paragraphs; each paragraph is str or list of (text, bold) pairs."""
    tb = s.shapes.add_textbox(px(x), px(y), px(w), px(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    for side in ("margin_left", "margin_right", "margin_top", "margin_bottom"):
        setattr(tf, side, 0)
    paras = [runs] if isinstance(runs, str) else runs
    for i, para in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.space_after = Pt(spacing)
        parts = [(para, bold)] if isinstance(para, str) else para
        if bullets:
            parts = [("•  ", False)] + list(parts)
        for t, b in parts:
            r = p.add_run()
            r.text = t
            r.font.size, r.font.bold, r.font.name = Pt(size), b, FONT
            r.font.color.rgb = rgb(INK if b and color == INK2 else color)
    return tb


def box(s, x, y, w, h, fill=CARD, line=None, radius=True, dash=False):
    shp = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE,
                             px(x), px(y), px(w), px(h))
    if radius:
        shp.adjustments[0] = min(0.5, 10 / min(w, h))
    shp.fill.solid()
    shp.fill.fore_color.rgb = rgb(fill)
    if line:
        shp.line.color.rgb = rgb(line)
        shp.line.width = Pt(1.2)
        if dash:
            shp.line.dash_style = 4
    else:
        shp.line.fill.background()
    shp.shadow.inherit = False
    shp.text_frame.text = ""
    return shp


def image(s, path, x, y, w, h, crop_top=False):
    """Fit image inside the box keeping aspect ratio (centred, or top-aligned)."""
    iw, ih = Image.open(path).size
    k = min(w / iw, h / ih)
    dw, dh = iw * k, ih * k
    s.shapes.add_picture(str(path), px(x + (w - dw) / 2), px(y if crop_top else y + (h - dh) / 2), px(dw), px(dh))


def header(s, kicker, title, title_size=22):
    text(s, 72, 38, 1136, 20, kicker.upper(), 11.5, BLUE, bold=True)
    text(s, 72, 60, 1136, 76, title, title_size, INK, bold=True, spacing=0)


def stat(s, x, y, w, h, v, label):
    box(s, x, y, w, h)
    text(s, x + 18, y + 12, w - 36, 44, v, 28, INK, bold=True)
    text(s, x + 18, y + 58, w - 36, h - 62, label, 12, INK2)


def card(s, x, y, w, h, title, body, size=14, title_size=15):
    box(s, x, y, w, h)
    text(s, x + 18, y + 14, w - 36, 24, title, title_size, INK, bold=True, spacing=0)
    text(s, x + 18, y + 40, w - 36, h - 50, body, size, INK2, spacing=2)


def takeaway_cards(s, items, y=532, h=136):
    """Three horizontal cards across x=72..1208 under wide 2-panel figures."""
    for i, (t, b) in enumerate(items):
        card(s, 72 + i * 384, y, 368, h, t, b, size=11.5, title_size=13)


def callout(s, x, y, w, h, body, color=ORANGE, fill="#fdf4f0"):
    box(s, x, y, w, h, fill=fill, radius=False)
    bar = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, px(x), px(y), px(4), px(h))
    bar.fill.solid()
    bar.fill.fore_color.rgb = rgb(color)
    bar.line.fill.background()
    text(s, x + 18, y + 10, w - 30, h - 16, body, 12.5, INK2, anchor=MSO_ANCHOR.MIDDLE)


def bullets(s, x, y, w, h, items, size=16):
    text(s, x, y, w, h, items, size, INK2, bullets=True, spacing=10)


def cap(s, x, y, w, t):
    text(s, x, y, w, 20, t, 11, MUTED)


# ==================== PART 1: PROBLEM, DATA & PYDUCKLAKE DE (Slides 1-6) ====================

# 1 Title -----------------------------------------------------------------
s = new_slide(
    DARK,
    notes="""Part 1 · Presenter 1 [Member 1] · Target: 0:15 (0:00–0:15)
- Introduce Group Jarn Touz and the research question: Does rain make Bangkok roads look more congested?
- State dataset scope: 100 BMA CCTV cameras over 1 full week (25–31 Aug 2026), 61,319 raw images audited to 60,053 usable snapshots.""",
)
image(s, FIG / "frame_dry_day.png", 920, 0, 360, 360)
image(s, FIG / "frame_wet_night.png", 920, 360, 360, 360)
text(s, 88, 190, 760, 22, "2110403 DSDE · FINAL PROJECT 2026/1", 12, "#7fb2ef", bold=True)
text(s, 88, 220, 760, 140, "Does rain make Bangkok roads look more congested?", 40, "#ffffff", bold=True)
text(s, 88, 370, 760, 56, "A one-week study of 61,319 CCTV snapshots (60,053 audited) from 100 BMA traffic cameras", 17, "#b9c2cf")
text(s, 88, 450, 120, 18, "GROUP", 10, "#8693a6", bold=True)
text(s, 88, 470, 160, 30, "Jarn Touz", 15, "#dfe5ee")
text(s, 260, 450, 140, 18, "MEMBERS (5)", 10, "#8693a6", bold=True)
text(s, 260, 470, 560, 56, ["[Member 1] · [Member 2] · [Member 3]", "[Member 4] · [Member 5]"], 15, "#dfe5ee", spacing=2)

# 2 Short answer ----------------------------------------------------------
s = new_slide(
    page=2, part=1,
    notes="""Part 1 · Presenter 1 [Member 1] · Target: 0:35 (0:15–0:50)
- Give the executive takeaway up front: heavy rain (>5 mm/h) adds +5.6 percentage points of vehicles in the same hour.
- Emphasize why data engineering mattered: removing 1,086 blank/frozen frames unlocked 5 statistically tested insights (Traffic DNA, rain vulnerability DiD, 7/21 tidal corridors, <=1 km spillover, and Longdo glare proof).""",
)
header(s, "Part 1 · The short answer", "Heavy rain adds +5.6 pts of vehicles — and auditing the feeds unlocks 5 insights")
for i, (v, l) in enumerate([("+5.6 pts", "heavy rain (>5 mm/h) vs dry hours, same camera & hour"),
                            ("1,086", "corrupted frames removed: 507 blank + 579 frozen"),
                            ("7 / 21", "co-located pairs with AM↔PM tidal flip (FDR q < 0.05)"),
                            ("≤ 1 km", "local spatial spillover radius (Mantel p = 0.0005)")]):
    stat(s, 72 + i * 289, 150, 271, 114, v, l)
bullets(s, 72, 294, 1136, 330, [
    [("Traffic DNA (k=3)", True), (" splits Bangkok into all-day retail (n=44), morning-commute arterial (n=43), and evening-peak office (n=13) cameras (bootstrap ARI 0.92, OSM p = 0.011).", False)],
    [("Only heavy rain in the same hour", True), (" raises counts (+6.6% vs +1.0% dry); signalized intersections (+10.1 pts) and surface roads (+6.6 pts) absorb the hit.", False)],
    [("Trustworthy counts first: ", True), ("1,000 hand labels calibrated the detector, and Longdo GPS probes prove Monday 31 Aug's evening dip (−17.8%) is wet-night glare.", False)],
], 16)

# 3 Presentation Roadmap (5 Parts) ----------------------------------------
s = new_slide(
    page=3, part=1,
    notes="""Part 1 · Presenter 1 [Member 1] · Target: 0:15 (0:50–1:05)
- Briefly preview the 5 parts (~3 minutes each = 15 minutes total) so the audience knows how each teammate owns one piece of the end-to-end DSDE workflow.""",
)
header(s, "Part 1 · Presentation roadmap (15 min)", "Five balanced parts — every teammate owns one stage of the workflow")
r_rows = [
    ("Part", "Presenter", "Slides", "Time", "Scope & key deliverables"),
    ("Part 1", "[Member 1]", "Slides 1–6", "~3:00", "Problem, Data & Lakehouse DE — headline answer, 5 sources (3 APIs + Playwright), PyDuckLake Medallion DAG & feed audit"),
    ("Part 2", "[Member 2]", "Slides 7–10", "~3:00", "CV, Calibration & Statistical Method — YOLO11-L detections, 1,000 hand labels, cross-fitted calibration & zoom-free inference"),
    ("Part 3", "[Member 3]", "Slides 11–17", "~3:00", "City Rhythms, Traffic DNA & Rain Impact — weekday/weekend split, k=3 DNA + method, +5.6 pts heavy rain & LODO checks"),
    ("Part 4", "[Member 4]", "Slides 18–21", "~3:00", "Spatial, Tidal & Longdo Validation — rain vulnerability DiD, 7/21 tidal pairs, ≤1 km spillover, 262 shocks & Longdo probes"),
    ("Part 5", "[Member 5]", "Slides 22–24", "~3:00", "Live BI Dashboard Demo & Wrap-Up — 1:45 live walkthrough of 8-tab Streamlit app (PyDuckLake / Cloud), limits & summary"),
]
rtbl = s.shapes.add_table(len(r_rows), 5, px(72), px(142), px(1136), px(424)).table
for j, w in enumerate([100, 145, 120, 85, 686]):
    rtbl.columns[j].width = px(w)
part_colors = [MUTED, BLUE, GREEN, "#c24f1f", PURPLE, INK]
for i, row in enumerate(r_rows):
    for j, val in enumerate(row):
        c = rtbl.cell(i, j)
        c.fill.solid()
        c.fill.fore_color.rgb = rgb(CARD if i == 0 else SURFACE)
        c.text = val
        for p in c.text_frame.paragraphs:
            for r in p.runs:
                r.font.size, r.font.name = Pt(11.5 if i == 0 else 12.5), FONT
                r.font.bold = i == 0 or j in (0, 1)
                if i == 0:
                    r.font.color.rgb = rgb(MUTED)
                elif j == 0:
                    r.font.color.rgb = rgb(part_colors[i])
                elif j == 1:
                    r.font.color.rgb = rgb(INK)
                else:
                    r.font.color.rgb = rgb(INK2)
callout(s, 72, 586, 1136, 62, "Detailed speaker script, pacing and demo checklist: reports/slides/PRESENTATION_SCOPE.md (target total: 14:30–15:00).", BLUE, "#f2f7fd")

# 4 Data ------------------------------------------------------------------
s = new_slide(
    page=4, part=1,
    notes="""Part 1 · Presenter 1 [Member 1] · Target: 0:40 (1:05–1:45)
- Walk through all 6 data inputs: BMA CCTV images + 4 external sources (exceeding the required scraping task: headless Playwright SPA scraper for Longdo Traffic + 3 APIs: Open-Meteo, Overpass OSM, sunrise-sunset.org) + 1,000 team hand labels.
- Note that all external responses and Playwright captures are cached in data/raw/external/ so the 18-step PyDuckLake pipeline runs 100% offline.""",
)
header(s, "Part 1 · Data sources", "One CCTV dataset plus four outside sources (3 APIs + Playwright) & labels", title_size=21)
rows = [("Source", "How we got it", "What it adds"),
        ("BMA CCTV images", "Provided (scraped)", "100 cameras, 25–31 Aug 2026, 61,319 raw → 60,053 audited snapshots (~1 / 10 min, 352×288 px)"),
        ("Longdo Traffic", "Playwright (headless)", "Interactive SPA road events + 2026 archive (416 BKK study-week events, 228 accidents) & 5-min Bangkok Traffic Index"),
        ("Open-Meteo archive", "REST API", "Hourly modelled rainfall at each camera's coordinates → rain level per snapshot (lag 0, 1 h, 2 h)"),
        ("OpenStreetMap", "Overpass API (QL)", "Nearest road class, lanes, bridges; signals (100 m / 500 m), schools, hospitals, malls & rail stations within 500 m"),
        ("sunrise-sunset.org", "REST API", "Sunrise, sunset, civil twilight per day → day / twilight / night label per snapshot"),
        ("Team hand labels", "Our labelling web app", "1,000 frames counted by 5 people (199 counted twice) → ground truth for detector selection & calibration")]
tbl = s.shapes.add_table(len(rows), 3, px(72), px(142), px(1136), px(444)).table
for j, w in enumerate([220, 200, 716]):
    tbl.columns[j].width = px(w)
for i, row in enumerate(rows):
    for j, val in enumerate(row):
        c = tbl.cell(i, j)
        c.fill.solid()
        c.fill.fore_color.rgb = rgb(CARD if i == 0 else SURFACE)
        c.text = val
        for p in c.text_frame.paragraphs:
            for r in p.runs:
                r.font.size, r.font.name = Pt(11.5 if i == 0 else 12.5), FONT
                r.font.bold = i == 0 or j == 0
                r.font.color.rgb = rgb(MUTED if i == 0 else (INK if j == 0 else INK2))
text(s, 72, 604, 1136, 26, [[("All external responses & Playwright caches live in ", False), ("data/raw/external/", True),
                              (", so the 18-step PyDuckLake pipeline re-runs fully offline.", False)]], 13)

# 5 Architecture ----------------------------------------------------------
s = new_slide(
    page=5, part=1,
    notes="""Part 1 · Presenter 1 [Member 1] · Target: 0:40 (1:45–2:25)
- Explain how all 4 course components interconnect on our PyDuckLake Medallion Lakehouse (data/lake/catalog.duckdb).
- Bronze holds 13 raw & external tables; Silver holds 2 audited/calibrated tables; Gold holds 25 analytical/BI tables + 3 SQL views; Meta logs snapshot lineage in meta.pipeline_runs.
- One command (cctv.pipeline) executes all 18 steps incrementally with ACID transactions and exports 4.5 MB to data/processed/ for Streamlit Community Cloud.""",
)
header(s, "Part 1 · System architecture (PyDuckLake Medallion Lakehouse)", "From raw JPEGs to ACID lakehouse tables, models & a live dashboard")
for x, t, c in [(72, "SOURCES", MUTED), (312, "COMPONENT 1 · PYDUCKLAKE DE", MUTED), (620, "· COMPONENT 2 · DATA SCIENCE", "#c24f1f"), (994, "COMPONENT 3 & 4", MUTED)]:
    text(s, x, 134, 214 if x == 994 else 306, 18, t, 10, c, bold=True)
srcs = [("CCTV images", "61.3k JPEGs, 100 cams"), ("Longdo Traffic", "Playwright events & index"),
        ("Open-Meteo & sun", "hourly rain & light phase"), ("OpenStreetMap", "roads, signals, POIs"),
        ("Hand labels", "1,000 frames (5 people)")]
for i, (t, d) in enumerate(srcs):
    y = 158 + i * 98
    box(s, 72, y, 206, 86, fill="#f2f7fd", line="#b8d1f0")
    text(s, 86, y + 12, 180, 68, [[(t, True)], d], 12.5, INK2, spacing=2)
text(s, 280, 392, 30, 30, "→", 22, MUTED, align=PP_ALIGN.CENTER)
cells = [
    ("Bronze · Raw & External (13 tables)", "cameras · labels · inventory · YOLO11-L detect · weather · osm · daylight · longdo", "#f1faf6", "#c7e9da"),
    ("Silver · Audited Core (2 tables)", "2-stage feed audit (blank + frozen) · calibrated 60,053 rain snapshots", "#f1faf6", "#c7e9da"),
    ("Gold · Analytics & BI (25 tables + 3 views)", "Traffic DNA · shocks · rain DiD · tidal · Mantel · Longdo validation · BI mart", "#fdf4f0", "#f4cdbd"),
    ("Meta · Lineage & Export (1 table)", "meta.pipeline_runs ACID snapshots · time travel · 4.5 MB Cloud export", "#f6f5f1", "#d9d6ce"),
]
for i, (t, d, fill, line) in enumerate(cells):
    x, y = 312 + (i % 2) * 332, 158 + (i // 2) * 168
    box(s, x, y, 320, 154, fill=fill, line=line)
    text(s, x + 14, y + 14, 292, 126, [[(t, True)], d], 12.5, INK2, spacing=4)
box(s, 312, 496, 652, 150, fill=SURFACE, line="#1baf7a", dash=True)
text(s, 328, 506, 622, 132, [
    [("cctv.pipeline", True), (" runs an 18-step Medallion DAG in data/lake/catalog.duckdb and skips unchanged stages via DuckLake lineage:", False)],
    "cameras → labels → inventory → audit → detect → weather → osm → daylight → longdo →",
    "rain → dna → shocks → insights → longdo_val → mart → views → export → charts",
], 11.5, GREEN, spacing=4)
text(s, 964, 392, 30, 30, "→", 22, MUTED, align=PP_ALIGN.CENTER)
for i, (t, d) in enumerate([
    ("8-tab Streamlit BI", "reads PyDuckLake gold locally & synced parquet on Streamlit Cloud"),
    ("Insights & SQL views", "9 figures + 3 Gold SQL views + report: DNA, DiD, tidal, spillover & Longdo"),
]):
    y = 158 + i * 250
    box(s, 994, y, 214, 238, fill="#f6f2fd", line="#d6c8f0")
    text(s, 1008, y + 14, 186, 206, [[(t, True)], d], 12.5, INK2, spacing=4)

# 6 DE --------------------------------------------------------------------
s = new_slide(
    page=6, part=1,
    notes="""Part 1 · Presenter 1 [Member 1] · Target: 0:35 (2:25–3:00)
- Detail the two-stage feed audit: 507 blank frames (504 morning whiteouts) + 579 watermark-frozen frames whose ticking clock tricked MD5 hashes (caught via center_mad < 1.0).
- Highlight the measurable payoff: heavy-rain gap jumps +3.7 -> +5.6 pts, DNA ARI rises 0.85 -> 0.92, Cam 206 weekend slump is fixed.
- Mention PyDuckLake ACID tables/views/time-travel CLI and 36 passing pytest tests.
- Handoff: 'Now that our Bronze and Silver feeds are clean, [Member 2] will show how we turned pixels into calibrated counts and statistical tests.'""",
)
header(s, "Part 1 · Component 1 · Data engineering & feed audit", "Two-stage image auditing + PyDuckLake lakehouse ensure trustworthy data")
bullets(s, 72, 150, 564, 500, [
    [("Timestamps", True), (" parsed from filename, then EXIF; camera/hour cells with ", False), ("< 3 snapshots", True), (" dropped.", False)],
    [("Stage-1 Feed Audit", True), (" removed ", False), ("1,086 bad frames", True), (" from 61,319: ", False), ("507 blank", True), (" (504 morning whiteouts) + ", False), ("579 frozen", True), (" whose moving watermark tricked MD5 (center MAD < 1.0).", False)],
    [("Audit payoff:", True), (" heavy-rain gap sharpens from ", False), ("+3.7 → +5.6 pts", True), (", DNA ARI improves ", False), ("0.85 → 0.92", True), (", and Cam 206's weekend slump corrects (95 frozen frames removed).", False)],
    [("Outside data", True), (" fuses 3 REST/Overpass APIs + headless ", False), ("Playwright", True), (" Longdo scraper directly into Bronze tables.", False)],
], 15)
for i, (t, b) in enumerate([
    ("PyDuckLake Medallion Lakehouse", "4 namespaces (bronze/silver/gold/meta), 41 ACID tables, 3 Gold SQL views, atomic commits & cctv.lake timetravel CLI."),
    ("18-step incremental DAG (~63 s cold)", "uv run python -m cctv.pipeline tracks snapshot lineage in meta.pipeline_runs; --dry-run previews, YOLO resumes cleanly."),
    ("Tested (36 pytest tests)", "Covers timestamps, OSM, daylight, Playwright Longdo, blank/frozen audit, DNA, shocks, DiD, tidal, Mantel & DuckLake ACID/time travel."),
]):
    card(s, 672, 150 + i * 158, 536, 142, t, b, size=13)


# ==================== PART 2: CV, CALIBRATION & STATISTICAL METHOD (Slides 7-10) ====================

# 7 Detection examples ----------------------------------------------------
s = new_slide(
    page=7, part=2,
    notes="""Part 2 · Presenter 2 [Member 2] · Target: 0:35 (3:00–3:35)
- Show how YOLO11-L extracts vehicle counts by class (car, truck, motorcycle) from 352x288 CCTV snapshots.
- Contrast dry morning (clean bounding boxes) vs wet evening (headlight glare & wet reflections cause missed vehicles) — motivating our golden set and calibration.""",
)
header(s, "Part 2 · Component 1→2 · From pixels to counts", "YOLO11 turns each frame into vehicle counts by class")
image(s, FIG / "frame_dry_day.png", 72, 150, 554, 444)
image(s, FIG / "frame_wet_night.png", 654, 150, 554, 444)
cap(s, 72, 600, 554, "Dry morning, 31 Aug 09:10")
cap(s, 654, 600, 554, "Wet evening, 28 Aug 19:25: glare and reflections make misses more likely")
text(s, 72, 634, 1136, 22, "Blue = car · green = truck · orange = motorcycle. Boxes shown at confidence ≥ 0.25 for readability; counting uses 0.05.", 12, INK2)

# 8 Golden set ------------------------------------------------------------
s = new_slide(
    page=8, part=2,
    notes="""Part 2 · Presenter 2 [Member 2] · Target: 0:45 (3:35–4:20)
- Explain how we created ground truth: 1,000 stratified frames (12 strata of time x rain x traffic + 100 zero-detection frames).
- All 5 teammates labeled 240 frames each via our homelab Docker + Tailscale Funnel web app with no model boxes shown.
- 199 double-counted frames quantify human-to-human disagreement at 2.7 vehicles/frame (our irreducible noise floor).""",
)
header(s, "Part 2 · Component 2 · How good are the counts?", "We counted 1,000 frames by hand to measure the detector")
bullets(s, 72, 158, 660, 480, [
    [("Stratified sample: ", True), ("12 strata (time of day × rain × traffic) × 75 frames, plus 100 frames where the model saw nothing.", False)],
    [("5 people, 240 frames each", True), (", through a small labelling web app on our homelab (Docker + Tailscale Funnel). The page never shows model boxes.", False)],
    [("199 frames counted twice", True), (" → two people differ by ", False), ("2.7 vehicles", True), (" per frame. No detector can look better than that.", False)],
    [("Pickups count as cars by hand; YOLO calls many of them trucks, so we also compare ", False), ("cars + trucks", True), (".", False)],
], 16)
for i, (v, l) in enumerate([("1,000", "hand-counted frames (12 unusable)"), ("2.7", "vehicles: human vs human disagreement"),
                            ("4.9", "vehicles: MAE of the chosen detector")]):
    stat(s, 790, 168 + i * 135, 418, 115, v, l)

# 9 Detector error --------------------------------------------------------
s = new_slide(
    page=9, part=2,
    notes="""Part 2 · Presenter 2 [Member 2] · Target: 0:50 (4:20–5:10)
- Walk through the detector bake-off: the initial baseline missed 63% of vehicles, worst in wet night.
- Testing YOLO11 s/m/l/x across resolutions showed yolo11l @ 640 px, conf 0.05 wins (MAE 4.9).
- Explain cross-fitted calibration (scaling per lighting x wet/dry x vehicle class using other labelers' frames) and note the honest late-wet caveat (34 frames) — raw counts confirm the same headline.""",
)
header(s, "Part 2 · Component 2 · Detector bake-off and calibration", "The first detector missed 63% of vehicles, worst at night in rain")
image(s, REP / "detector_error.png", 72, 150, 680, 476, crop_top=True)
bullets(s, 790, 158, 418, 340, [
    [("Tried YOLO11 ", False), ("s / m / l / x", True), (" at 640 / 960 / 1280 px and several thresholds, tune/test split.", False)],
    [("yolo11l, 640 px, conf 0.05", True), (" wins. Bigger inputs don't help on 352×288 frames.", False)],
    [("Calibration", True), (": per condition (day/evening/late × wet/dry) and class, scale by hand ÷ model.", False)],
    [("Bars are ", False), ("cross-fitted", True), (": each person's frames are corrected with factors from everyone else.", False)],
], 14)
callout(s, 790, 518, 418, 96, "Late wet hours (34 frames) stay unreliable. No headline number depends on them: raw counts give the same result.")

# 10 Method ---------------------------------------------------------------
s = new_slide(
    page=10, part=2,
    notes="""Part 2 · Presenter 2 [Member 2] · Target: 0:50 (5:10–6:00)
- Present the zoom-free baseline formula: excess = log(1 + count) - mean log(1 + count) within (camera, hour, weekday/weekend).
- Explain why subtracting each camera's usual hourly profile removes zoom, road width, and rush-hour confounding.
- Explain rain tiers (dry/light/moderate/heavy) at lags 0/1/2 h and our inference suite (2,000 camera-day cluster bootstraps, 5,000 tidal & 2,000 Mantel permutations, BH FDR).
- Handoff: 'With calibrated counts and zoom-free inference ready, [Member 3] will share Bangkok's Traffic DNA and rain impact findings.'""",
)
header(s, "Part 2 · Component 2 · Analysis method", "Compare each snapshot with what is usual for that camera and hour")
box(s, 72, 150, 1136, 96, fill=DARK)
text(s, 94, 166, 1100, 70, ["excess = log(1 + count) − mean log(1 + count) in (camera, hour, weekday/weekend)",
                            "exp(excess) − 1 ≈ “% above usual”"], 16, "#e9eef5", spacing=8)
for i, (t, b) in enumerate([("Why a zoom-free baseline?", "Rush hour, camera zoom and road size differ far more than rain does. Subtracting the camera-hour mean isolates within-camera shifts cleanly."),
                            ("Rain levels & timing", "dry · light 0.1–2 · moderate 2–5 · heavy >5 mm/h, tested at lag 0 h, 1 h earlier, and 2 h earlier across OSM & DNA groups."),
                            ("Honest uncertainty", "2,000 camera-day cluster bootstraps (rain & DiD), 5,000 tidal / 2,000 Mantel & day-block permutations, and Benjamini-Hochberg FDR.")]):
    card(s, 72 + i * 386, 278, 364, 210, t, b, 14)


# ==================== PART 3: TRAFFIC RHYTHMS, DNA & RAIN IMPACT (Slides 11-16) ====================

# 11 Patterns -------------------------------------------------------------
s = new_slide(
    page=11, part=3,
    notes="""Part 3 · Presenter 3 [Member 3] · Target: 0:25 (6:00–6:25)
- Show Bangkok's baseline temporal rhythm: weekday evening peak at 17:00 (~23.0 veh/frame), morning peak at 08:00 (~19.1), weekends 22% lower and flatter.
- Note that cars dominate detections while motorcycles are under-detected, reinforcing per-class calibration.""",
)
header(s, "Part 3 · Component 4 · Traffic patterns", "Clear weekday rush hours; cars dominate what the cameras see")
image(s, FIG / "hourly_profile.png", 72, 150, 554, 380, crop_top=True)
image(s, FIG / "vehicle_mix.png", 654, 150, 554, 380, crop_top=True)
text(s, 72, 556, 554, 60, [[("Weekday evening peak at ", False), ("17:00", True), (" (~23.0 vehicles/frame), morning peak at 08:00 (~19.1). Weekends are lower (−22%) and flatter.", False)]], 13)
text(s, 654, 556, 554, 60, "Motorcycles are under-detected (small, often hidden), which is why calibration is done per class.", 13)

# 12 Weekday vs weekend ---------------------------------------------------
s = new_slide(
    page=12, part=3,
    notes="""Part 3 · Presenter 3 [Member 3] · Target: 0:30 (6:25–6:55)
- Contrast weekend traffic by district: office zones like Narathiwas & Sathorn drop to 35–38% and Chitralada to 39%.
- Shopping areas stay busy: cameras with 3+ malls keep 81% vs 72% with none (permutation p = 0.005); Phra Athit 117%, Pratunam 100%.""",
)
header(s, "Part 3 · Traffic patterns · Weekday vs weekend", "Weekends empty the office districts, not the shopping areas")
image(s, FIG / "weekend_map.png", 72, 150, 640, 496, crop_top=True)
image(s, FIG / "weekend_by_mall.png", 740, 150, 468, 218, crop_top=True)
bullets(s, 740, 380, 468, 215, [
    [("Weekends carry ", False), ("22% less traffic", True), (" (13.1 vs 16.7 vehicles/frame). The 06–08 commute peak vanishes; middays match weekdays.", False)],
    [("3+ malls nearby keep ", False), ("81%", True), (" vs ", False), ("72%", True), (" with none (permutation p = 0.005).", False)],
    [("Narathiwas & Sathorn offices keep ", False), ("35–38%", True), (", Chitralada ", False), ("39%", True), ("; Phra Athit keeps ", False), ("117%", True), (" and Pratunam ", False), ("100%", True), (".", False)],
], 12.5)
callout(s, 740, 604, 468, 52, "One weekend only. Compared hour by hour after removing 95 frozen frames on Cam 206.", BLUE, "#f2f7fd")

# 13 Finding 1 - Traffic DNA ----------------------------------------------
s = new_slide(
    page=13, part=3,
    notes="""Part 3 · Presenter 3 [Member 3] · Target: 0:40 (6:55–7:35)
- Present Finding 1: Unsupervised Traffic DNA clustering (k=3) separates 100 cameras purely from zoom-invariant rhythms into All-day retail (n=44), Morning-commute arterials (n=43), and Evening/office corridors (n=13).
- Emphasize rigor: structure permutation test proves non-random clustering (R^2=0.44, p=0.003, bootstrap ARI=0.92), and held-out OSM urban_core_pois validates land use externally (KW H=8.43, p=0.011).""",
)
header(s, "Part 3 · Finding 1 · Traffic DNA clustering", "Unsupervised rhythms split Bangkok into 3 distinct road archetypes", title_size=21)
image(s, REP / "traffic_dna.png", 72, 136, 1136, 384)
takeaway_cards(s, [
    ("All-day retail (n=44)", "Keeps 86% weekend volume (77% on weekend mornings). Highest mall density (3.02 / 500 m) and dense urban core POIs (4.89)."),
    ("Commute arterials (n=43 + 13)", "Morning arterials (n=43) peak at 07–08 h (1.15×) in lower-POI corridors (2.58). Evening/office (n=13) surge 1.45× at PM near hospitals (1.92)."),
    ("Validated structure & land use", "k=3 structure is non-random (R²=0.44, p=0.003, ARI=0.92); held-out OSM urban_core_pois differs across clusters (KW H=8.43, p=0.011)."),
])

# 14 Finding 1 (Method) - How Traffic DNA is Built & Validated ------------
s = new_slide(
    page=14, part=3,
    notes="""Part 3 · Presenter 3 [Member 3] · Target: 0:30 (7:20–7:50)
- Walk through the 4 exact steps inside cctv.dna that produce Insight 4:
  1. build_dna_features: divide each camera's 06-20 h calibrated hourly mean by its own weekday mean (removing zoom/camera bias), extract 6 temporal ratios per camera (am, midday, pm, night, weekend_keep, we_am_keep), and z-score standardize (100 x 6 matrix).
  2. model_selection: run K-Means++ (80 restarts) for k=2..6; k=3 wins on BOTH Silhouette (0.273) and 50x 85%-subsample Bootstrap ARI (0.919).
  3. structure_permutation_test: shuffle each of the 6 columns independently 300 times and re-cluster; real R^2=0.443 vs null 0.247 and Silhouette=0.273 vs null 0.136 (both p=0.0033 — 0/300 random shuffles beat us).
  4. Held-out OSM validation: zero data leakage — OSM POIs & lat/lon never enter K-Means. 10,000-perm Kruskal-Wallis confirms urban_core_pois differs across clusters (p=0.011; All-day vs Morning p=0.0024).""",
)
header(s, "Part 3 · Finding 1 (Method) · Inside Traffic DNA (cctv.dna)", "How Traffic DNA works: 6 zoom-free features → k=3 → permutation & OSM proofs", title_size=21)
dna_steps = [
    ("STEP 1 · FEATURES", "build_dna_features", "#f2f7fd", "#b8d1f0",
     "• 06–20 h hourly mean ÷ weekday mean (removes zoom)\n• 6 ratios/cam: am, midday, pm, night, weekend_keep, we_am_keep\n• Z-score standardized (100 × 6)"),
    ("STEP 2 · CLUSTERING", "model_selection", "#f1faf6", "#b7e4d0",
     "• K-Means++ (n_init=80) across k = 2..6\n• k = 3 peaks on Silhouette (0.273) & 50× 85%-subsample ARI (0.919)\n• Deterministic naming via assign_archetype_names"),
    ("STEP 3 · NULL TEST", "structure_permutation_test", "#fdf4f0", "#f4cdbd",
     "• 300 column-wise shuffles + re-run K-Means++ (k=3)\n• Real R² = 0.443 vs null 0.247 (p = 0.0033)\n• Real Sil = 0.273 vs null 0.136 (p = 0.0033)"),
    ("STEP 4 · EXTERNAL", "Held-out OSM validation", "#f6f2fd", "#d6c8f0",
     "• Zero leakage: OSM POIs & lat/lon never enter K-Means\n• 10,000-perm Kruskal-Wallis + BH FDR across 15 features\n• urban_core_pois p = 0.011 (All-day vs Morning p = 0.0024)"),
]
for i, (k_lbl, fn_lbl, fill, line, body_txt) in enumerate(dna_steps):
    x = 72 + i * 290
    box(s, x, 134, 266, 206, fill=fill, line=line)
    text(s, x + 12, 142, 242, 18, k_lbl, 9.5, MUTED, bold=True)
    text(s, x + 12, 160, 242, 24, fn_lbl, 12, INK, bold=True)
    text(s, x + 12, 188, 242, 146, body_txt.split("\n"), 10.5, INK2, spacing=4)
    if i < 3:
        text(s, x + 266, 224, 24, 24, "→", 16, MUTED, bold=True, align=PP_ALIGN.CENTER)

text(s, 72, 358, 490, 24, "Model selection across k = 2..6 (model_selection.csv)", 13, INK, bold=True)
ms_rows = [
    ("k", "Silhouette", "R²", "Boot ARI", "Cluster sizes"),
    ("2", "0.235", "0.248", "0.591", "55, 45"),
    ("3 ★", "0.273", "0.443", "0.919", "44, 43, 13"),
    ("4", "0.239", "0.522", "0.847", "41, 27, 27, 5"),
    ("5", "0.204", "0.577", "0.627", "27, 26, 23, 21, 3"),
    ("6", "0.238", "0.622", "0.592", "33, 31, 15, 10, 8, 3"),
]
mstbl = s.shapes.add_table(len(ms_rows), 5, px(72), px(386), px(496), px(252)).table
for j, w in enumerate([58, 92, 74, 92, 180]):
    mstbl.columns[j].width = px(w)
for i, row in enumerate(ms_rows):
    for j, val in enumerate(row):
        c = mstbl.cell(i, j)
        c.fill.solid()
        c.fill.fore_color.rgb = rgb("#e8f1fc" if i == 2 else (CARD if i == 0 else SURFACE))
        c.text = val
        for p in c.text_frame.paragraphs:
            for r in p.runs:
                r.font.size, r.font.name = Pt(10.5 if i == 0 else 11.5), FONT
                r.font.bold = i in (0, 2) or j == 0
                r.font.color.rgb = rgb(MUTED if i == 0 else (INK if (i == 2 or j == 0) else INK2))

text(s, 598, 358, 610, 24, "What separates the 3 archetypes? (mean DNA centroids)", 13, INK, bold=True)
cen_rows = [
    ("Archetype (n)", "AM", "Mid", "PM", "Night", "Wknd", "WE AM"),
    ("All-day retail (44)", "0.92×", "1.04×", "1.10×", "0.76×", "86%", "77%"),
    ("Evening office (13)", "0.83×", "0.82×", "1.45×", "1.10×", "67%", "54%"),
    ("Morning arterial (43)", "1.15×", "0.95×", "1.06×", "0.53×", "70%", "51%"),
]
ctbl = s.shapes.add_table(len(cen_rows), 7, px(598), px(386), px(610), px(164)).table
for j, w in enumerate([202, 66, 66, 68, 70, 68, 70]):
    ctbl.columns[j].width = px(w)
arch_row_colors = [MUTED, BLUE, ORANGE, GREEN]
for i, row in enumerate(cen_rows):
    for j, val in enumerate(row):
        c = ctbl.cell(i, j)
        c.fill.solid()
        c.fill.fore_color.rgb = rgb(CARD if i == 0 else SURFACE)
        c.text = val
        for p in c.text_frame.paragraphs:
            for r in p.runs:
                r.font.size, r.font.name = Pt(10.5 if i == 0 else 11.5), FONT
                r.font.bold = i == 0 or j == 0 or (i == 1 and j in (2, 5, 6)) or (i == 2 and j in (3, 4)) or (i == 3 and j == 1)
                if i == 0:
                    r.font.color.rgb = rgb(MUTED)
                elif j == 0:
                    r.font.color.rgb = rgb(arch_row_colors[i])
                else:
                    r.font.color.rgb = rgb(INK if r.font.bold else INK2)
callout(s, 598, 566, 610, 72, "Why this is rigorous: K-Means sees only the 6 temporal ratios (1 row/camera). After clustering is locked, held-out OSM POIs prove the 3 behavioral groups match real urban land use.", BLUE, "#f2f7fd")

# 15 Finding 2 - Rain levels ----------------------------------------------
s = new_slide(
    page=15, part=3,
    notes="""Part 3 · Presenter 3 [Member 3] · Target: 0:30 (7:50–8:20)
- Answer the core research question directly: ONLY heavy rain (>5 mm/h) in the same hour increases vehicle counts (+6.6% vs +1.0% dry = +5.6 pts, n=445).
- Light (-1.0%), moderate (-1.3%), and 1-hour lag (-1.2%) are indistinguishable from zero; raw uncalibrated counts agree (+7.0%).""",
)
header(s, "Part 3 · Finding 2 · Rain level and timing", "Only heavy rain, in the same hour, comes with more vehicles")
image(s, REP / "rain_levels.png", 72, 150, 700, 476, crop_top=True)
bullets(s, 800, 158, 408, 340, [
    [("Heavy rain now (>5 mm/h): +6.6%", True), (" vs usual (95% CI [+2.9, +10.0]); dry +1.0% → ", False), ("+5.6 points", True), (" (n=445).", False)],
    "Light (−1.0%) and moderate rain (−1.3%) sit within noise of zero.",
    [("Rain ", False), ("1 hour earlier", True), (": −1.2% (zero). Traffic builds during the downpour, not after it.", False)],
    "Heavy rain 2 h earlier (−4.9%, n=454) hints at clearing afterward.",
], 14)
callout(s, 800, 518, 408, 64, "Same conclusion without calibration: raw counts give +7.0% (+3.2 to +10.5%) for heavy rain.", BLUE, "#f2f7fd")

# 16 Finding 3 - Time of day + LODO ---------------------------------------
s = new_slide(
    page=16, part=3,
    notes="""Part 3 · Presenter 3 [Member 3] · Target: 0:20 (8:20–8:40)
- Show robustness: Leave-One-Day-Out confirms heavy rain stays +4.3 to +6.9 pts no matter which day is dropped.
- Point out the intriguing evening plunge at 18–20 h: driven entirely by Monday 31 Aug evening (-17.8%), which flips wet evenings from -6.5 to +3.0 pts when excluded (setup for Part 4's Longdo proof!).""",
)
header(s, "Part 3 · Finding 3 · Does it hold up?", "Heavy rain survives leaving out any day; wet evenings collapse to Mon 31 Aug")
image(s, REP / "wet_dry_by_hour.png", 72, 150, 554, 400, crop_top=True)
image(s, REP / "leave_one_day_out.png", 654, 150, 554, 400, crop_top=True)
text(s, 72, 566, 554, 60, "Wet and dry track each other until 18–20 h, where wet hours plunge — driven by 100% light-wet Mon 31 Aug evening (−17.8% vs usual).", 12.5)
text(s, 654, 566, 554, 60, [[("Heavy rain stays ", False), ("+4.3 to +6.9 pts", True), (" across all 7 drops. Dropping Mon 31 Aug flips wet evenings from ", False), ("−6.5 to +3.0 pts", True), (".", False)]], 12.5)

# 17 Finding 4 - Map ------------------------------------------------------
s = new_slide(
    page=17, part=3,
    notes="""Part 3 · Presenter 3 [Member 3] · Target: 0:20 (8:40–9:00)
- Resolve the spatial map paradox: per camera, 'any rain' averages -1.9% (59/100 cameras negative) because 85% of wet snapshots (25,924 / 30,570) are light drizzle (-1.0%), masking the 445 heavy downpours (+6.6%).
- Handoff: 'Heavy rain clearly pushes counts up citywide — next, [Member 4] will show which roads are hit hardest, where corridors reverse direction, and what really happened on Monday 31 Aug.'""",
)
header(s, "Part 3 · Finding 4 · Where", "Per camera, “any rain” looks negative because 85% of wet hours are light rain")
image(s, FIG / "camera_map.png", 72, 150, 620, 496, crop_top=True)
text(s, 730, 158, 478, 300, [
    [("The map compares ", False), ("all wet hours", True), (" with dry hours at each camera. Average: ", False), ("−1.9%", True), (", with ", False), ("59 of 100 cameras", True), (" below zero.", False)],
    [("That is not a contradiction of +5.6 pts. Of 30,570 wet snapshots, ", False), ("25,924 are light rain", True), (" (−1.0%) and only ", False), ("445 are heavy", True), (" (+6.6%), so “any wet” blends away heavy storms.", False)],
], 15, spacing=14)
callout(s, 730, 418, 478, 96, "Lesson: rain impact depends nonlinearly on intensity — pooling light drizzle with downpours hides the congestion spike.")


# ==================== PART 4: VULNERABILITY, TIDAL, SPILLOVER & LONGDO (Slides 18-21) ====================

# 18 Finding 5 - Rain Vulnerability DiD -----------------------------------
s = new_slide(
    page=18, part=4,
    notes="""Part 4 · Presenter 4 [Member 4] · Target: 0:45 (9:00–9:45)
- Walk through the Difference-in-Differences forest plot: signalized intersections (<=100 m) absorb +10.1 pts vs +4.3 mid-block (DiD +5.8), and surface roads take +6.6 pts vs -1.3 on bridges (DiD +7.9).
- Highlight our scientific honesty: BTS/MRT proximity shows zero rain buffer (p=0.958), road class shows no split (p=0.648), and interaction CIs cross zero with 445 heavy frames.""",
)
header(s, "Part 4 · Finding 5 · Infrastructure rain vulnerability (DiD)", "Signalized intersections & surface roads take 2× the heavy-rain hit", title_size=21)
image(s, REP / "rain_vulnerability.png", 72, 136, 1136, 384)
takeaway_cards(s, [
    ("Signalized & surface hotspots", "Signals (≤100 m): +10.1 pts [+4.5, +15.7] vs Mid-block +4.3 pts (DiD +5.8). Surface roads: +6.6 pts [+2.6, +10.7] vs Bridges −1.3 pts (DiD +7.9)."),
    ("Nulls that protect rigor", "BTS/MRT proximity shows zero protection (+5.8 vs +5.5 pts, p=0.958); primary highways (+5.3) vs secondary roads (+7.0) do not differ (p=0.648)."),
    ("DNA split & statistical power", "Morning-commute arterials spike +6.7 pts vs All-day retail +5.3 pts. Interaction DiD CIs cross zero (p=0.112, 0.157) with 445 heavy frames."),
])

# 19 Finding 6 - Tidal Flow -----------------------------------------------
s = new_slide(
    page=19, part=4,
    notes="""Part 4 · Presenter 4 [Member 4] · Target: 0:45 (9:45–10:30)
- Present Finding 6: 21 co-located opposite-direction camera pairs (<=100 m apart). 14 flip sign between AM and PM rush, and 7 survive Benjamini-Hochberg FDR q < 0.05 (5,000 permutations).
- Call out actionable reversible-lane corridors: Ratchadaphisek (224–225 Criminal Court, 124–125 Police Box flipping 5/5 weekdays), Silom–Naradhiwas (603–604), and river bridges (Wat Suwan, Mahai Sawan).""",
)
header(s, "Part 4 · Finding 6 · Tidal flow & directional asymmetry", "Opposite-direction cameras reveal statistically significant reversible-lane corridors", title_size=21)
image(s, REP / "tidal_flow.png", 72, 136, 1136, 384)
takeaway_cards(s, [
    ("Consistent citywide reversal", "Among 21 co-located pairs (≤100 m), 14 flip sign between AM (06–09 h) and PM (16–19 h), and 7 survive BH FDR q < 0.05 (5,000 permutations)."),
    ("Ratchadaphisek flagships", "224–225 (Criminal Court, 22 m): swing 0.270 (4/5 weekdays, q=0.004). 124–125 (Police Box, 40 m): swing 0.238, flips 5/5 weekdays (q=0.004)."),
    ("CBD & river-bridge candidates", "603–604 Silom–Naradhiwas (25 m, swing 0.225, q=0.019), 1132–1078 Wat Suwan (q=0.019), 1368–546 Lan Phra Rup (q=0.033) & 26–1195 Mahai Sawan (q=0.047)."),
])

# 20 Finding 7 - Spatial Spillover & Feed Audit ---------------------------
s = new_slide(
    page=20, part=4,
    notes="""Part 4 · Presenter 4 [Member 4] · Target: 0:45 (10:30–11:15)
- Explain Finding 7: after removing citywide hourly co-movement, local spillover decays rapidly within <=1 km (+0.065 -> +0.042 -> +0.003 beyond 1 km; Mantel p = 0.0005).
- State the honest pairwise FDR limit (0/442 individual links clear day-block FDR in 1 week) and summarize the 262 detected traffic shocks (|z| >= 2.5: 207 localized, 18 corridor, 37 citywide led by Mon 31 Aug).""",
)
header(s, "Part 4 · Finding 7 · Spatial spillover & anomaly audit", "Local congestion decays within 1 km; 262 shocks isolate Mon 31 Aug", title_size=21)
image(s, REP / "spatial_and_audit.png", 72, 136, 1136, 384)
takeaway_cards(s, [
    ("True spillover radius ≤ 1 km", "Removing citywide hours shrinks raw r (0.093 at >10 km) to local residual r: +0.065 (<0.5 km) → +0.042 (0.5–1 km) → +0.003 (1–2 km). Mantel p = 0.0005."),
    ("Honest pairwise FDR limit", "Nearest neighbors (≤2 km, n=95) show median local lag-0 r=0.057, lag-1h=0.039; 0/442 individual links clear day-block FDR <0.05 (top: 119–1112 r=0.46, q=0.32)."),
    ("262 traffic shocks (|z| ≥ 2.5)", "207 localized surges (Triam Udom 239 z=+4.87), 18 corridor, and 37 citywide shocks led by Mon 31 Aug evening (−17.8%; Cam 414 z=−7.36)."),
])

# 21 Finding 8 - Longdo Traffic Cross-Validation --------------------------
s = new_slide(
    page=21, part=4,
    notes="""Part 4 · Presenter 4 [Member 4] · Target: 0:45 (11:15–12:00)
- Close the Mon 31 Aug mystery using our Playwright Longdo Traffic dataset: CCTV tracks Longdo's GPS-probe index closely in dry hours (rho=0.88) but halves in rain (rho=0.44). On Mon 31 Aug evening Longdo rises +11.1% (6.15) while CCTV drops -17.7% — proving wet-night glare rather than empty roads.
- Highlight 3.1x higher 2026 bridge accident risk (64.9 vs 21.0/yr, p<0.001) and 11 exact CCTV shock-to-Longdo incident matches.
- Handoff: 'All of these Gold tables power our interactive dashboard. [Member 5] will now give a live demo and wrap up.'""",
)
header(s, "Part 4 · Finding 8 · Longdo Traffic cross-validation (Playwright)", "Longdo probes prove wet-night glare & expose 3.1× accident risk on bridges", title_size=21)
image(s, REP / "longdo_validation.png", 72, 136, 1136, 384)
takeaway_cards(s, [
    ("Dry vs. wet sensor proof", "CCTV tracks Longdo's GPS-probe index strongly in dry hours (ρ=0.88) but halves in rain (ρ=0.44). On Mon 31 Aug eve, Longdo rises +11.1% (6.15) while CCTV drops −17.7% — proving glare."),
    ("Bridges = 3.1× accident risk", "Bridges average 64.9 accidents/yr (≤500 m) vs 21.0 on surface (ρ=0.34, p<0.001). Traffic DNA separates 2026 road events (KW p=0.027); Mahai Sawan (167/yr) & Wat Suwan (66/yr) are also tidal corridors."),
    ("11 shock–incident matches", "11 CCTV shocks (|z|≥2.5) match Longdo incidents ≤1 km, ±1 h — Rama 9 (76 m, −48.8%), Phayathai (109 m, −48.5%), Phyathai 2 (671 m, +82.2%); signed means cancel (−1.1%, p=0.64)."),
])


# ==================== PART 5: LIVE BI DEMO, LIMITS & WRAP-UP (Slides 22-24) ====================

# 22 Dashboard & Live Demo ------------------------------------------------
s = new_slide(
    page=22, part=5,
    notes="""Part 5 · Presenter 5 [Member 5] · Target: 2:00 total (0:15 slide + 1:45 LIVE DEMO, 12:00–14:00)
- Briefly introduce the 8-tab Streamlit dashboard (backed by PyDuckLake gold locally and deployed live on Streamlit Community Cloud).
- SWITCH TO LIVE BROWSER DEMO (https://dsde-final-project-fuzcgxztsjboujcx2xfph3.streamlit.app/ or local Streamlit):
  1. Overview (20s): show KPIs (60,053 snaps, 100 cams) and toggle Weekday vs Weekend filter.
  2. Traffic DNA (25s): show the 3 archetype curves & hover Pratunam vs Sathorn.
  3. Vulnerability & Corridors (30s): show signalized DiD + top tidal pair 224–225 Ratchadaphisek.
  4. Anomalies & Camera Explorer (30s): inspect Mon 31 Aug shock / Longdo match and open the raw CCTV frame.""",
)
header(s, "Part 5 · Component 3 · BI dashboard & live demo", "Explore every camera, DNA archetype, tidal pair and snapshot live")
image(s, FIG / "dash_overview_crop.png", 72, 150, 640, 420, crop_top=True)
image(s, FIG / "dash_map_crop.png", 740, 150, 468, 202, crop_top=True)
image(s, FIG / "dash_explorer_crop.png", 740, 366, 468, 204, crop_top=True)
cap(s, 72, 576, 640, "Overview: KPIs and traffic vs rain through the week (PyDuckLake gold / Streamlit Cloud)")
cap(s, 740, 576, 468, "Camera map & camera explorer (raw CCTV frame for any snapshot)")
text(s, 72, 608, 1136, 60, [
    [("Live demo flow (1:45): ", True), ("Overview filter → Traffic DNA → Tidal & Vulnerability → Anomalies & Camera Explorer.", False)],
    [("Live URL: ", True), ("dsde-final-project-fuzcgxztsjboujcx2xfph3.streamlit.app", False), ("   ·   Local: ", False), ("uv run streamlit run src/cctv/dashboard.py", True)],
], 11.5, INK2, spacing=3)

# 23 Limits ---------------------------------------------------------------
s = new_slide(
    page=23, part=5,
    notes="""Part 5 · Presenter 5 [Member 5] · Target: 0:30 (14:00–14:30)
- Return to slides and present honest methodological limits: 1-week window (445 heavy-rain frames), gridded hourly Open-Meteo rain, counts != speed & wet-night glare confirmed by Longdo, and 2.7-vehicle human labeling floor.
- Connect to concrete next steps for BMA: full monsoon season + TMD gauges, CCTV + Longdo probe fusion, and reversible-lane pilots on Ratchadaphisek & Mahai Sawan.""",
)
header(s, "Part 5 · Limits & next steps", "A well-checked case study — honest about sample size & power")
bullets(s, 72, 154, 650, 490, [
    [("One week (445 heavy-rain snapshots):", True), (" sufficient for the main +5.6 pt effect, Mantel test, and Longdo index validation, but widens interaction DiD CIs (p=0.11–0.16) and restricts per-link day-block FDR power.", False)],
    [("Area-level hourly rain:", True), (" Open-Meteo is gridded and averages short downpours over the full hour.", False)],
    [("Counts ≠ speed & wet-night glare:", True), (" Longdo probes confirm YOLO loses recall in wet evening glare; 10-min snapshots cannot measure speed directly.", False)],
    [("Imperfect human labels & lens blur:", True), (" human disagreement averages 2.7 vehicles/frame.", False)],
], 15)
card(s, 756, 154, 452, 265, "Next steps", "Extend scraping across a full monsoon season with TMD rain gauges; fuse Longdo GPS probes with CCTV to correct wet-night glare; pilot tidal lanes on Ratchadaphisek & Mahai Sawan.", 14)

# 24 Summary --------------------------------------------------------------
s = new_slide(
    page=24, part=5,
    notes="""Part 5 · Presenter 5 [Member 5] · Target: 0:30 (14:30–15:00)
- Deliver the closing 4-pillar recap: PyDuckLake 18-step Medallion DE (41 ACID tables, 36 tests), calibrated & permutation-tested DS, live 8-tab Streamlit BI dashboard, and 5 validated Bangkok insights.
- Point viewers to the Google Drive package on myCourseVille and thank everyone!""",
)
header(s, "Part 5 · Summary", "What we built and what we learned")
for i, (t, b) in enumerate([
    ("Data engineering", "Audited 61.3k → 60,053 frames (−1,086 blank/frozen), YOLO11-L + 3 APIs + Playwright Longdo in an 18-step PyDuckLake Medallion DAG (41 ACID tables, 3 SQL views, 36 tests)."),
    ("Data science", "1,000 hand labels, cross-fitted calibration, Traffic DNA (ARI 0.92), cluster-bootstrap DiD, 5,000-perm tidal asymmetry, Mantel sync & Longdo validation."),
    ("BI dashboard", "8-tab Streamlit app (reads PyDuckLake gold locally & live on Streamlit Cloud) covering maps, OSM, DNA, tidal pairs, shocks & raw frames."),
    ("Key insights", "Heavy rain → +5.6 pts (signals +10.1). 3 DNA archetypes. 7/21 FDR tidal corridors. ≤1 km spillover. Longdo: dry ρ=0.88 → wet 0.44; bridges 3.1× accidents."),
]):
    card(s, 72 + i * 289, 154, 271, 295, t, b, 13)
text(s, 72, 480, 1136, 30, "Code, slides, live dashboard & video: see the Google Drive link on myCourseVille. Thank you!", 15)

out = HERE / "slides.pptx"
prs.save(out)
print("wrote", out)
