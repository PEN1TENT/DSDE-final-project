# Slides

`slides.html` is the 23-slide deck (1280×720), organized into **5 balanced presentation parts (~3 min each = 15 min total)**. `slides.pdf` is the file to submit.

See [PRESENTATION_SCOPE.md](PRESENTATION_SCOPE.md) for the full 5-person division, slide-by-slide pacing, handoff cues, and the 1:45 live dashboard demo script.

```bash
uv run python reports/slides/make_figures.py   # camera map, hourly profile, vehicle mix, example frames
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new --no-pdf-header-footer \
  --print-to-pdf=reports/slides/slides.pdf "file://$PWD/reports/slides/slides.html"
```

The report charts come from `uv run python -m cctv.charts` (or `uv run python -m cctv.pipeline --only charts --force`). The `fig/dash_*_crop.png` files are screenshots of the Streamlit dashboard; retake them by hand if the dashboard changes.
Fill in the 5 member names on **Slides 1 & 3** before exporting.

## Editable copy for the team

`slides.pptx` has the same 23 slides as native text boxes and shapes (charts are images) **plus per-slide presenter speaker notes**.
Open it in PowerPoint, Google Slides or Keynote, or import it into Canva (Create → Import file).

```bash
uv run --with python-pptx python reports/slides/build_pptx.py
```

Once the team edits the `.pptx` by hand, treat it as the master and export the PDF from it.
