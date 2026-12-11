<div align="center">

# claude-presentation-skills

**Presentation skills for [Claude Code](https://claude.com/claude-code).**

Ask for a deck, pick a theme, get a single-file 16:9 HTML presentation:
real LaTeX equations, hand-tuned SVG diagrams, charts generated from your data,
speaker notes with a speaker view, automatic layout checks, and a pixel-perfect
PDF export (PPTX on request). Runs on Windows, macOS and Linux with Python and
the Chrome or Edge you already have.

[Themes](#themes) · [Quick start](#quick-start) · [Usage](#usage) · [How it works](#how-it-works) · [Layout](#repository-layout) · [Add a theme](#add-a-theme) · [License](#license)

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Claude Code](https://img.shields.io/badge/Claude%20Code-skill-D97757)](https://claude.com/claude-code)
[![Themes](https://img.shields.io/badge/themes-4-EB811B)](#themes)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen)](CONTRIBUTING.md)

</div>

---

## Themes

Four carefully engineered themes, each a faithful reconstruction of a real
visual language:

| | |
|:---:|:---:|
| ![Metropolis theme](docs/previews/metropolis.png) | ![3b1b dark theme](docs/previews/3b1b-dark.png) |
| **`metropolis-deck`** · the modern engineer's beamer | **`3b1b-deck`** · 3Blue1Brown, pure black |
| ![3b1b light theme](docs/previews/3b1b-light.png) | ![3b1b gray theme](docs/previews/3b1b-gray.png) |
| **`3b1b-light-deck`** · the manim grammar, printed on paper | **`3b1b-gray-deck`** · the manim slate, red emphasis |

| Theme | Look | Best for |
|---|---|---|
| `metropolis-deck` | Off-white, dark teal, single orange accent, Fira Sans, flat and rigorous | Lectures, courses, defenses, bright rooms |
| `3b1b-deck` | Pure black, CMU Serif (the LaTeX font), centered manim scenes, blue + yellow | Videos, projection, mathematical topics |
| `3b1b-light-deck` | The same manim grammar on white paper, red-pen emphasis | Bright rooms with a 3b1b spirit, handouts |
| `3b1b-gray-deck` | manim's default `#333333` slate, white text, red emphasis | Dark but soft, dimmed rooms |

## Quick start

Copy the skills into your project (or into `~/.claude/skills/` to have them
everywhere):

```bash
git clone https://github.com/Redaelm47/claude-presentation-skills.git
cp -r claude-presentation-skills/.claude/skills/* your-project/.claude/skills/
```

Then, in Claude Code:

> Make me a 15-slide presentation on X

The `presentation` skill triggers, asks what it needs (theme, language, length,
speakers, formats to hand in), and builds the deck.

Requirements: **Python 3.8+** and **a Chromium-based browser** (Chrome, Edge,
Chromium). Check with `python .claude/skills/presentation/scripts/deck.py doctor`.
Optional: `pip install fonttools python-pptx pymupdf` (smaller HTML, PPTX export,
PDF metadata). Node.js is only needed for LaTeX equations (MathJax).

## Usage

A deck is a small directory (`deck.json`, `slides.html`, `data/`, `charts/`,
`canvases/`), started with `deck.py new talk/`. One command builds everything:

```bash
python .claude/skills/presentation/scripts/deck.py build talk/
```

- **`build/index.html`**: the whole deck as **one self-contained file** (fonts
  subset and embedded, visuals embedded, no server, no external requests).
- **`build/deck.pdf`**: one 16:9 page per slide, title and author in the metadata.
- **`build/notes.md` + `notes.docx`**: the speaker notes, with the estimated time
  per slide and per speaker. `--pptx` adds a PowerPoint file with the notes.
- **`build/qa/`**: the automatic check report, one screenshot per slide and a
  contact sheet of the whole deck.

Navigation inside a deck:

| Key | Action |
|---|---|
| **→** / **Space** / click | Next slide |
| **←** | Previous slide |
| **F** | Fullscreen |
| **S** | Speaker view (notes, cues, timers, next slide) |
| **P** | Print / export to PDF |
| URL `#8` | Deep link to slide 8 |
| URL `?static` / `?sheet` | No transitions / all slides on one page |

Manual PDF export from Chrome: **Ctrl/Cmd+P**, landscape, margins *None*,
*Background graphics* checked.

## How it works

The skill set is split into a **process** and **styles**:

- **`presentation`** is the router and the shared production rules: the brief,
  deck structure, writing rules, SVG diagram standards (orthogonal routing,
  contrast), charts drawn from data files, LaTeX compiled to SVG at build time
  (MathJax), speaker notes, and a **mandatory QA loop**: automatic checks
  (overflow, overlaps, lines through labels, contrast, title length, dashes,
  leftover placeholders), then every slide is screenshotted and inspected
  before delivery, iterated until zero defects.
- **Each theme** is a style card + a canonical `deck-template.html` (CSS,
  navigation, print layout, diagram primitives) + its fonts. The build copies
  the template and replaces the content, so every deck inherits the exact
  visual grammar of its theme.

Build tooling (used by the skill, not by the viewer): `deck.py` (Python standard
library) drives the installed browser in headless mode for rendering, checks,
screenshots and PDF. `charts.py` turns data into SVG charts. A shared runtime
(`runtime.js`, `runtime.css`) gives every theme the same navigation, numbering
and speaker view. Node.js with `mathjax@3` is only used for LaTeX.

## Repository layout

```
.claude/skills/
├── presentation/            # the router: process, rules, build scripts
│   ├── scripts/             # deck.py · charts.py · checks.js (+ Node: tex2svg, render, qa, pdf)
│   └── reference/           # runtime.js/.css · starter/ deck · recording.md
├── metropolis-deck/         # one directory per theme (+ reference/layouts.html):
├── 3b1b-deck/               #   SKILL.md (style card)
├── 3b1b-light-deck/         #   reference/deck-template.html (canonical impl.)
└── 3b1b-gray-deck/          #   fonts/ + fonts.manifest.json
docs/previews/               # theme preview images (this README)
```

## Add a theme

Create `.claude/skills/<name>-deck/` following the theme contract (style
`SKILL.md`, `reference/deck-template.html` with `/*FONTS*/` and the
`<!--SLIDES:BEGIN-->` / `<!--SLIDES:END-->` markers, `--chart-*` colors,
`reference/build-canvases-example.js`, `fonts/` + manifest), then register it
in the router table of `.claude/skills/presentation/SKILL.md`.
See [CONTRIBUTING.md](CONTRIBUTING.md) for the details.

## License

[MIT](LICENSE). The bundled fonts (CMU Serif, Fira Sans) remain under their
original license, the [SIL Open Font License 1.1](https://openfontlicense.org).
