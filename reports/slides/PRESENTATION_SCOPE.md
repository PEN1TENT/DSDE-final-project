# 5-Part Presentation Scope & Script Guide (15 Minutes)

**Course:** 2110403 Data Science and Data Engineering (DSDE-CEDT) — Final Project 2026/1
**Project:** *Does rain make Bangkok roads look more congested?* (Group: **Jarn Touz**)
**Target Video Length:** **15:00** (**~3:00 per member**, 5 presenters, 24 slides + live dashboard demo)
**Submission Checklist (per project brief):**
1. Explanation of the data used + additional data sources (3 APIs + 1 Playwright interactive SPA).
2. Breakdown of all 4 components (DE, DS, BI Dashboard, Insights) + architecture diagram showing how they interconnect.
3. Live demo showcasing interesting results from the data analysis.
4. Deliverables: YouTube video (unlisted/public, shared in Discord `#project-showroom`) + Google Drive link on myCourseVille with source code & `slides.pdf`.

---

## Team Division Overview

| Part | Presenter | Slides | Time | Core Ownership & Story Arc |
|---|---|---:|---:|---|
| **Part 1** | `[Member 1]` | Slides 1–6 | **3:00** | Hook & headline answer, 5-part roadmap, 5 data sources, **PyDuckLake Medallion Lakehouse** (18-step DAG) & 2-stage feed audit |
| **Part 2** | `[Member 2]` | Slides 7–10 | **3:00** | Computer vision (YOLO11-L), 1,000-frame human golden set, detector bake-off & cross-fitted calibration, zoom-free statistical design |
| **Part 3** | `[Member 3]` | Slides 11–17 | **3:00** | Citywide traffic patterns, weekend vs weekday, **Traffic DNA (k=3) + method**, heavy-rain impact (**+5.6 pts**), LODO robustness & per-camera map |
| **Part 4** | `[Member 4]` | Slides 18–21 | **3:00** | Infrastructure rain vulnerability (**DiD**), reversible-lane **tidal corridors (7/21 FDR)**, **≤1 km** spillover + 262 shocks & **Longdo cross-validation** |
| **Part 5** | `[Member 5]` | Slides 22–24 + Demo | **3:00** | **Live 8-tab Streamlit dashboard demo** (~1:45), honest limitations & next steps, 4-component wrap-up |

---

## Detailed Scope per Presenter

### Part 1 — Problem, Data Sources & PyDuckLake Data Engineering
- **Owner:** `[Member 1]` · **Slides 1–6** · **Target: 3:00** (0:00 – 3:00)
- **What you own:** Opening hook, the bottom-line answer up front, all data sources (highlighting the required web scraping / Playwright task), the end-to-end **PyDuckLake Medallion Lakehouse** architecture, and how two-stage image auditing protects downstream analytics.
- **Slide-by-slide pacing:**
  - **Slide 1 (0:15):** Introduce team Jarn Touz, project title, and scope (100 BMA cameras, 1 week, 61,319 raw → 60,053 audited snapshots).
  - **Slide 2 (0:35):** Give the headline answer immediately — heavy rain adds **+5.6 pts** of vehicles in the same hour; removing **1,086 corrupted frames** unlocks 5 validated insights (Traffic DNA, rain DiD, 7/21 tidal pairs, ≤1 km spillover, and Longdo glare proof).
  - **Slide 3 (0:15):** Briefly preview the 5 parts and introduce teammates.
  - **Slide 4 (0:40):** Walk through the 6 inputs — BMA CCTV + **4 external sources** (Playwright headless scraper for Longdo Traffic SPA + 3 APIs: Open-Meteo, Overpass OSM, sunrise-sunset.org) + 1,000 hand labels. Mention offline caching in `data/raw/external/`.
  - **Slide 5 (0:40):** Walk left-to-right through the **PyDuckLake Medallion Lakehouse**: `bronze` (13 raw/external tables) → `silver` (2 audited/calibrated tables) → `gold` (25 analytical/mart tables + 3 SQL views) → `meta.pipeline_runs`. One command (`cctv.pipeline`) runs all **18 stages** incrementally with ACID snapshot commits and time travel.
  - **Slide 6 (0:35):** Highlight the two-stage feed audit — **507 blank** (504 morning whiteouts) + **579 watermark-frozen** frames whose moving timestamp watermark fooled MD5 hashes (caught via `center_mad < 1.0`). Show the payoff: heavy-rain gap sharpens from `+3.7 → +5.6 pts`, DNA ARI rises `0.85 → 0.92`, backed by **36 pytest tests**.
- **Handoff to Part 2:** *"Now that our Bronze and Silver feeds are audited and clean, [Member 2] will explain how we turned those pixels into calibrated counts and validated them statistically."*
- **How to customize further:** Fill in all 5 member names on Slides 1 & 3; optionally record a 10-second terminal snippet of `uv run python -m cctv.lake status` or `--dry-run` as B-roll.

---

### Part 2 — Computer Vision, Golden-Set Calibration & Statistical Method
- **Owner:** `[Member 2]` · **Slides 7–10** · **Target: 3:00** (3:00 – 6:00)
- **What you own:** Component 2 methodology — proving our vehicle counts are trustworthy despite 352×288 low-resolution CCTV frames and rain glare, and explaining the exact statistical machinery behind every p-value in the deck.
- **Slide-by-slide pacing:**
  - **Slide 7 (0:35):** Compare dry morning vs wet evening YOLO11-L detections. Point out glare and wet-road reflections on the right — why raw off-the-shelf detections cannot be trusted blindly.
  - **Slide 8 (0:45):** Explain the **1,000-frame stratified golden set** (12 strata × 75 + 100 zero-detection frames), labeled blind by **5 teammates (240 frames each)** using our Docker + Tailscale Funnel web app. Highlight the noise floor: **199 double-counted frames** show humans disagree by **2.7 vehicles/frame**.
  - **Slide 9 (0:50):** Show the detector bake-off (`yolo11 s/m/l/x` at 640/960/1280 px). The baseline detector missed **63%** of vehicles, worst in wet night. **`yolo11l @ 640 px, conf 0.05`** wins (MAE 4.9). Explain **cross-fitted calibration** per lighting × rain × vehicle class, and state the honest caveat that late-wet (34 frames) stays noisy — so we verify every headline on raw counts too.
  - **Slide 10 (0:50):** Explain the zoom-free baseline formula: `excess = log(1 + count) − mean log(1 + count)` within `(camera, hour, weekday/weekend)`. Explain why this removes camera angle/zoom bias, how rain tiers & lags (0h/1h/2h) are defined, and how we prevent false positives (2,000 camera-day cluster bootstraps, 5,000 tidal / 2,000 Mantel permutations, Benjamini-Hochberg FDR).
- **Handoff to Part 3:** *"With calibrated counts and zoom-free baselines ready, [Member 3] will share what Bangkok's daily rhythms, Traffic DNA archetypes, and heavy-rain tests actually revealed."*
- **How to customize further:** Add a quick screenshot of the team's Docker labeling web app if you still have one, or highlight a specific hard frame you personally labeled.

---

### Part 3 — City Rhythms, Traffic DNA & Core Rain Impact
- **Owner:** `[Member 3]` · **Slides 11–17** · **Target: 3:00** (6:00 – 9:00)
- **What you own:** First half of Component 4 (Insights) — temporal patterns, weekday vs weekend land-use splits, unsupervised Traffic DNA clustering **and its 4-step pipeline**, and the full story of the core research question (*Does rain increase congestion?*).
- **Slide-by-slide pacing:**
  - **Slide 11 (0:20):** Establish baseline rhythms — weekday evening peak at **17:00** (~23.0 veh/frame), morning peak at **08:00** (~19.1), weekends **−22%** and flatter; cars dominate detections while motorcycles are under-detected.
  - **Slide 12 (0:25):** Contrast weekend behavior by land use — CBD office zones empty out (Narathiwas & Sathorn **35–38%**, Chitralada **39%**), while mall areas keep **81%** vs **72%** without malls (permutation **p = 0.005**; Phra Athit **117%**, Pratunam **100%**).
  - **Slide 13 (0:30):** Present **Finding 1: Traffic DNA (k=3)** — unsupervised clustering separates Bangkok into **All-day retail (n=44)**, **Morning-commute arterials (n=43)**, and **Evening/office corridors (n=13)**.
  - **Slide 14 (0:35):** Walk through **How Traffic DNA works (`cctv.dna`)**: `build_dna_features` (6 zoom-free ratios per camera, z-scored 100×6) → `model_selection` (K-Means++ `k=2..6`, `k=3` wins on Silhouette `0.273` & 50× 85%-subsample ARI `0.919`) → `structure_permutation_test` (300 column shuffles, real R² `0.443` vs null `0.247`, `p=0.0033`) → **held-out OSM validation** (zero data leakage, 10,000-perm KW `p=0.011`).
  - **Slide 15 (0:30):** Answer the headline question (**Finding 2**) — **only heavy rain (>5 mm/h) in the same hour** raises vehicle counts (**+6.6%** vs **+1.0%** dry → **+5.6 pts**, n=445). Light (−1.0%), moderate (−1.3%), and 1 h lag (−1.2%) are within noise; raw uncalibrated counts agree (+7.0%).
  - **Slide 16 (0:20):** Prove robustness (**Finding 3**) — Leave-One-Day-Out keeps heavy rain at **+4.3 to +6.9 pts** across all 7 drops, while exposing that the apparent wet-evening dip comes entirely from **Monday 31 Aug** (−17.8%; dropping it flips wet evenings from −6.5 to +3.0 pts).
  - **Slide 17 (0:20):** Resolve the per-camera map paradox (**Finding 4**) — "any rain" averages **−1.9%** across cameras simply because **85%** of wet snapshots (25,924 / 30,570) are light drizzle; pooling light and heavy rain hides the storm surge.
- **Handoff to Part 4:** *"So heavy rain clearly pushes counts up citywide — but which exact roads get hit hardest, where do corridors reverse direction, and what really happened on Monday 31 Aug evening? [Member 4] takes it from here."*
- **How to customize further:** Highlight 1–2 familiar Bangkok landmarks from the map (e.g., Pratunam, Sathorn, Siam) that the audience will immediately recognize.

---

### Part 4 — Infrastructure Vulnerability, Tidal Corridors, Spillover & Longdo Validation
- **Owner:** `[Member 4]` · **Slides 18–21** · **Target: 3:00** (9:00 – 12:00)
- **What you own:** Second half of Component 4 (Insights) — the deepest spatial, causal-style DiD, network, anomaly, and external GPS-probe cross-validation findings.
- **Slide-by-slide pacing:**
  - **Slide 18 (0:45):** **Finding 5 — Infrastructure Rain Vulnerability (DiD):** Signalized intersections (≤100 m) jump **+10.1 pts** vs +4.3 mid-block (DiD +5.8); surface roads jump **+6.6 pts** vs −1.3 on bridges (DiD +7.9). Call out the **honest null results** (BTS/MRT proximity p = 0.958; road class p = 0.648; wide interaction CIs with 445 heavy frames) — scientific rigor scores big points.
  - **Slide 19 (0:45):** **Finding 6 — Tidal Flow & Reversible Lanes:** Across **21 co-located opposite-direction pairs** (≤100 m), **14 flip sign** AM↔PM and **7 survive Benjamini-Hochberg FDR q < 0.05** (5,000 permutations). Name the actionable reversible-lane candidates: **Ratchadaphisek** (`224–225` Criminal Court, `124–125` Police Box flipping 5/5 weekdays), **Silom–Naradhiwas** (`603–604`), and river bridges (**Wat Suwan**, **Mahai Sawan**).
  - **Slide 20 (0:45):** **Finding 7 — Spatial Spillover & 262 Traffic Shocks:** After removing citywide hourly co-movement, local congestion decays sharply within **≤1 km** (`r = +0.065` <0.5 km → `+0.042` 0.5–1 km → `+0.003` 1–2 km, **Mantel p = 0.0005**), while honestly noting 0/442 individual pairs clear day-block FDR in 1 week. Summarize the **262 shocks** (`|z| ≥ 2.5`: 207 localized, 18 corridor, 37 citywide led by Mon 31 Aug).
  - **Slide 21 (0:45):** **Finding 8 — Longdo Traffic Cross-Validation (Playwright):** Close the mystery of Mon 31 Aug! CCTV tracks Longdo's GPS-probe Traffic Index closely in dry hours (**ρ = 0.88**) but halves in rain (**ρ = 0.44**); on Mon 31 Aug evening Longdo *rises* **+11.1% (6.15)** while CCTV *drops* **−17.7%** — proving **wet-night glare**, not empty roads. Also highlight **3.1× higher 2026 accident density on bridges** (64.9 vs 21.0/yr, p < 0.001) and **11 exact shock–incident matches** (≤1 km, ±1 h).
- **Handoff to Part 5:** *"All of these tables and models live inside our interactive dashboard. [Member 5] will now give a live walkthrough and wrap up our takeaways."*
- **How to customize further:** Point to the exact subplot panels as you speak (use a screen pointer or highlight box during video recording).

---

### Part 5 — Live BI Dashboard Demo, Limitations & Wrap-Up
- **Owner:** `[Member 5]` · **Slides 22–24 + Live Demo** · **Target: 3:00** (12:00 – 15:00)
- **What you own:** Component 3 (BI Dashboard) **live demo**, honest limitations + practical BMA recommendations, and the closing summary.
- **Slide-by-slide & Demo pacing:**
  - **Slide 22 (0:15):** Introduce the 8-tab Streamlit dashboard (reads directly from `PyDuckLake gold` locally and is deployed publicly on Streamlit Community Cloud so anyone can explore without running the pipeline).
  - **LIVE DEMO (1:45):** Switch screen to the live app (`https://dsde-final-project-fuzcgxztsjboujcx2xfph3.streamlit.app/` or local `uv run streamlit run src/cctv/dashboard.py` showing `Backend: PyDuckLake gold` in the sidebar):
    1. **Overview tab (20s):** Point to the KPIs (`60,053` audited snapshots, `100` cameras) and toggle a sidebar filter (e.g., *Weekday* vs *Weekend*) to show real-time updates.
    2. **Traffic DNA tab (25s):** Show the 3 archetype curves & map — hover over a retail camera (Pratunam) vs an office corridor (Sathorn).
    3. **Vulnerability & Corridors tab (30s):** Show the signalized-intersection DiD chart and the top tidal pair (`224–225` Ratchadaphisek Criminal Court).
    4. **Anomalies & Camera Explorer tabs (30s):** Click a Mon 31 Aug evening shock or Longdo incident match, then open **Camera Explorer** to inspect the actual raw CCTV image frame (proving glare / real congestion visually).
  - **Slide 23 (0:30):** Present honest limitations — 1-week sample (445 heavy-rain frames limits interaction power), gridded hourly Open-Meteo rain, counts ≠ speed + wet-night glare, and 2.7-vehicle human labeling floor. Highlight concrete next steps (full monsoon season + TMD gauges, CCTV + Longdo probe fusion, Ratchadaphisek & Mahai Sawan tidal pilots).
  - **Slide 24 (0:30):** Deliver the 4-component closing summary (PyDuckLake 18-step DE + 36 tests, calibrated DS & statistical rigor, live 8-tab BI dashboard, and 5 headline insights) and thank the audience.
- **How to customize further:** Pre-open the live Streamlit URL in a clean browser window (1280×720 or 1920×1080, bookmarks bar hidden) before recording so the app is already warm and loads instantly.

---

## Quick Checklist Before Recording & Submitting

- [ ] Replace `[Member 1]` – `[Member 5]` on **Slide 1** and **Slide 3** (in `reports/slides/slides.html` + `reports/slides/build_pptx.py`, or directly in PowerPoint/Google Slides/Canva).
- [ ] Re-export `slides.pdf` after adding names (see `reports/slides/README.md`).
- [ ] Do one timed rehearsal across all 5 speakers to stay cleanly between **14:00 and 15:00**.
- [ ] Verify the live dashboard link works before recording Part 5: `https://dsde-final-project-fuzcgxztsjboujcx2xfph3.streamlit.app/` (or run locally with `uv run streamlit run src/cctv/dashboard.py`).
- [ ] Upload video to YouTube (Unlisted/Public), post in Discord `#project-showroom`, and submit Google Drive link (with "Anyone with the link can view") on myCourseVille by **Sun 6 Dec 2026**.
