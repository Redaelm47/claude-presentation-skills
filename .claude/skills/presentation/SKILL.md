---
name: presentation
description: THE entry point for any presentation, slides or deck request. Asks the few questions that shape the deck (theme, language, audience, length, speakers, formats), then produces a complete 16:9 HTML deck (single self-contained file, keyboard navigation, speaker notes and speaker view, PDF export, optional PPTX) with large, clear SVG diagrams, charts generated from data files, real LaTeX equations, zero em dashes, automatic layout checks and a mandatory visual QA loop. Works on Windows, macOS and Linux with Python and any Chromium-based browser. Always use this skill when the user asks for a presentation.
---

# Presentation: theme router + shared production rules

This skill is the **process**. The **visual style** comes from a separate theme, chosen up front.
Output: a single self-contained HTML file (fonts and visuals embedded), a PDF, the speaker
notes (.md and .docx), and on request a .pptx.

## 0. The brief (first step, always)

Ask only what the request does not already say, with AskUserQuestion (up to 4 questions per
call, so two calls at most). Never guess a theme.

1. **Theme**, one line per theme:

| Theme (skill) | Look | When |
|---|---|---|
| `metropolis-deck` | Light: off-white, dark teal, single orange accent, Fira Sans, flat. The modern engineer's beamer. | Lecture hall, course, defense, bright room |
| `3b1b-deck` | Dark: pure black, CMU Serif (the LaTeX font), centered manim-style scenes, blue #58C4DD + yellow #FFFF00. The look of 3Blue1Brown videos. | Video, projection, mathematical topic |
| `3b1b-light-deck` | Light: the same manim grammar on white paper (printed book), red-pen emphasis (red_e). | Bright room but 3b1b spirit, handout |
| `3b1b-gray-deck` | Slate: manim's default gray background #333333, white text, red emphasis red_c #FC6255. | In between: dark but soft, dimmed room |

2. **Language** of the slides (sets `lang` and the navigation labels).
3. **Audience and length**: who listens, how many minutes. Count about one content slide per
   45 to 60 seconds of talk, separators excluded.
4. **Speakers**: how many, and who presents which part. Balance the speaking time.
5. **What must be handed in**: PDF only, PPTX (many teachers ask for one), a recorded
   video, a page limit or a template imposed by the teacher.

Then **read in full** the chosen theme's `SKILL.md`, its `reference/deck-template.html`
(the canonical CSS and diagram primitives) and, if it exists, `reference/layouts.html`
(ready-made slide layouts). Do not reinvent the CSS.

To add a theme: see CONTRIBUTING.md (theme contract), then add it to the table above.

## 1. Tools (once per session)

```bash
python .claude/skills/presentation/scripts/deck.py doctor
```

Needs **Python 3.8+** and **any Chromium-based browser** (Chrome, Edge, Chromium, Brave),
found automatically on Windows, macOS and Linux, or set `CHROME_PATH`. Nothing to install
with npm. Optional: `pip install fonttools` (fonts subset to the characters used, the HTML
shrinks from ~2.5 MB to ~0.4 MB), `python-pptx` (PPTX export), `pymupdf` (PDF metadata; a
fallback exists). **Node.js is only needed for LaTeX** (`npm i mathjax@3`).

The Node scripts (`render.js`, `qa.js`, `pdf.js`, `tex2svg.js`, `mkfonts.js`) still work with
`playwright-core` for those who prefer them, but `deck.py` is the supported path.

## 2. The deck directory

```bash
python .claude/skills/presentation/scripts/deck.py new talk/ --theme metropolis-deck
```

```
talk/
  deck.json        title, author, lang, footer, minutes, wpm, speakers {"Ana": "1-9", "Ben": "10-18"}
  slides.html      only the <section class="slide"> elements, in order
  data/*.csv|json  every number shown in a chart
  charts/*.json    one spec per chart: {{CHART:name}} in a slide
  canvases/*.html  cover, section and end visuals (1920x1080): {{IMG:name}} in a slide
  equations.json   optional LaTeX: {{EQ:name}} in a slide (needs Node)
  build/           everything generated (index.html, deck.pdf, notes, qa/)
```

Placeholders in slides: `{{FOOTER}}`, `{{TITLE}}`, `{{AUTHOR}}`, `{{TOTAL}}`. **Never type a
slide number**: `<span class="snum"></span>` (metropolis) or `<div class="pageno"></div>`
(3b1b) are filled at runtime, and a canvas says `{{SLIDE:section-results}} / {{TOTAL}}`.

## 3. Deck structure

- About one content slide per minute: cover · context · problem · separator · technical core
  (diagrams) · separator · results (charts) · separator · impact · limitations · end.
- Each slide has one job, stated by its title. If two slides have the same title, merge them
  or say what differs.

## 4. Writing rules (non-negotiable)

- **NEVER an em dash "—" or an en dash "–"** in visible text: use ":", "·", a comma or two
  sentences. The automatic checks fail on them.
- **Titles say what the slide shows**, in plain words. No slogan, no teaser. A title must be
  **true for everything on the slide**: "Same model, same quality" is wrong if one of the two
  tasks loses accuracy. Two lines at most; no word left alone on the last line (the checks
  flag both).
- **Minimal text**: at most 4 short bullets (light themes) or one narration line (3b1b
  themes). Never a paragraph: what does not fit goes in the speaker notes.
- **Vary the bullet form.** `<b>Term</b>: explanation` is one option, not a template: a plain
  sentence with the key word in bold often reads better. A slide where every bullet has a
  colon looks generated.
- **Factual and sourced**: exact numbers from the paper or the data, a source under every
  chart, nothing rounded in a way that changes the meaning.

## 5. Technical diagrams (native SVG in the slides)

- **LARGE and readable, without overflowing**: they fill the available space
  (viewBox ~540 wide, height per density). Labels ≥ 14px in the viewBox,
  generous boxes (~50px tall), arrows ≥ 24px so the head can breathe.
  If a diagram looks small or cramped in the screenshot: enlarge boxes and fonts,
  NOT the viewBox. Nothing touches the edges or the footer.
- **Orthogonal routing only** (vertical/horizontal + elbows), never an approximate
  diagonal; detours go around on the right.
- **Arrows**: shared markers defined once in the template's hidden
  `<svg id="defs-svg">` (`#ah` neutral, `#ahO` accent, `#ahB` secondary).
- **Contrast**: never light text on a light fill nor dark on dark (checked automatically).
- Give every figure an `aria-label` that says what it shows.
- Primitive colors (`.d-box`, `.d-attn`, `.fl`, ...) come from the theme.

## 6. Charts: generated from data, never drawn by hand

Put the numbers in `data/`, describe the chart in `charts/<name>.json`, write
`{{CHART:<name>}}` in the slide. `scripts/charts.py` (its header is the full reference)
draws `hbar`, `vbar` (single or grouped) and `line` charts with computed scales and round
ticks, axes, gridlines, value labels with a halo (a reference line never strikes a value),
reference lines whose labels never collide, a legend that wraps inside the frame,
points outside the axis range clipped (not flattened onto the edge), and the source line.

```json
{"type": "hbar", "data": "data/p95.csv", "caption": "p95 latency in ms, lower is better",
 "format": "{:.0f} ms", "highlight": "vLLM", "refs": [{"value": 300, "label": "SLA 300 ms"}],
 "source": "k6 runs, results/load/*.json"}
```

- **`source` is required.** A chart that is only a sketch says `"illustrative": true` and is
  stamped "illustrative, not to scale". Never invent "schematic" heights for real quantities.
- A non-zero axis start (`"min"`) is announced under the chart automatically.
- One series = no legend; two or more = legend. The highlighted value carries the theme
  accent, the rest stays neutral. Colors come from the theme's `--chart-*` variables.

## 7. Equations

- **A simple fraction or product needs no LaTeX**: write it in HTML with the theme's
  `.formula` card and `.frac` / `.den` (see `layouts.html`, layout L5).
- Real LaTeX: `equations.json` = `{"attn": "\\mathrm{softmax}(QK^T/\\sqrt{d_k})V"}` and
  `{{EQ:attn}}` in the slide. `deck.py` compiles it with MathJax once and caches the SVG
  (Node, plus `npm i mathjax@3` run in the deck folder). Generate the JSON from code with `String.raw` or a Python raw string
  (`\;` gets swallowed otherwise).
- SVG uses `currentColor`; key terms colored via `\textcolor[RGB]{r,g,b}{X}`.
- **No accented text inside `\text{}`**: put annotations in HTML below the equation.

## 8. Cover, section and end visuals

1. Write a short design philosophy in the deck's language (the canvas-design skill helps).
2. Write one HTML page per visual in `canvases/` (1920x1080), starting from the theme's
   `reference/build-canvases-example.js` or the starter's `canvases/`. Use the tokens
   `/*FONTS*/` (theme fonts, nothing to install), `{{TITLE}}`, `{{AUTHOR}}`, `{{TOTAL}}`,
   `{{SLIDE:<name>}}`.
3. Data motifs **clip** what leaves the frame (`clip-path`); they never clamp values to the
   edge (clamping draws fake plateaus).
4. `deck.py` renders them at every build, embeds them in base64 and runs the same checks on
   them: a title that grows to three lines is caught. Decorative text that overflows on
   purpose (a giant ghost numeral) carries `class="qa-ok"`.

## 9. Speaker notes, several speakers, video

- **Every slide gets `<aside class="notes">`**: what is said, in full sentences, in the
  speaker's language. Stage directions go in `<span class="cue">point at the orange bar</span>`:
  shown in the speaker view, not counted in the timing.
- **Speakers**: `"speakers": {"Ana": "1-9", "Ben": "10-18"}` in deck.json. The build prints the
  time per speaker (words / `wpm`) and warns when the split is unbalanced (> 20 %) or the
  total misses `minutes` by more than 10 %.
- **Speaker view**: key **S** opens a window with the notes, cues, timers and the next title.
- **Exports**: `build/notes.md` and `build/notes.docx` (one block per slide, speaker, time).
- **Recorded video**: read `reference/recording.md` and give its checklist to the user.

## 10. Build, check, look (MANDATORY, no exceptions)

```bash
python .claude/skills/presentation/scripts/deck.py build talk/             # everything
python .claude/skills/presentation/scripts/deck.py build talk/ --only 7 11  # after a local fix
python .claude/skills/presentation/scripts/deck.py build talk/ --pptx       # + PowerPoint
```

One command goes from data to charts, visuals, `index.html`, checks, screenshots, PDF and
notes. Then:

1. **Read the automatic checks** and fix every error: text past the edge or clipped, text
   boxes overlapping, a line running through a label, contrast below 2:1 (warning below
   3:1), title on more than 3 lines or with a lone last word, more than 4 bullets, missing
   alt text, image not loaded, `{{…}}` left, em or en dash. `build/qa/report.json` has the
   details. A warning the theme accepts by design (a muted footer) may stay.
2. **Look at `build/qa/sheet.png`** (all slides on one image) for rhythm, balance and
   anything odd. Then **open every slide image `build/qa/sNN.png` at least once** (Read
   tool): overlaps, clipped text, undersized elements, contrast, margins, footer. The checks
   point at the slides to see first; they do not replace looking.
3. **Iterate**: fix, rebuild with `--only` the slides you touched, look again, until zero
   defects. Never ship an unseen slide. Same for the visuals in `build/assets/`.
4. Check the PDF line of the build: one page per slide, title and author in the metadata.

Screenshots and PDF use `?static` (no transitions), so a slide is never caught half-faded.

## 11. Delivery

Give `build/index.html` (one file, opens offline), `build/deck.pdf`, `build/notes.docx`
(and `deck.pptx` if asked), with the keys: ← → Space navigate, F fullscreen, S speaker view,
P print, `#8` opens slide 8. Manual PDF from Chrome: Ctrl/Cmd+P, landscape, margins None,
background graphics on.
