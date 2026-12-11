#!/usr/bin/env python3
"""deck.py: build, check and export a presentation of the presentation skill.

Needs Python 3.8+ and any Chromium-based browser (Chrome, Edge, Chromium, Brave),
on Windows, macOS or Linux. No Node.js, no npm (Node is only used for LaTeX equations).
Optional: fontTools (font subsetting), PyMuPDF (PDF metadata), python-pptx (PPTX export).

  python deck.py doctor                     what is installed, which browser is used
  python deck.py new <dir> [--theme T]      start a deck from the starter skeleton
  python deck.py build <dir> [options]      data -> charts -> visuals -> index.html -> checks
                                            -> screenshots + contact sheet -> PDF -> notes
      --only 7 11      screenshot only these slides (after a local fix)
      --no-shots       skip the screenshots       --no-pdf   skip the PDF
      --pptx           also export a .pptx (slides as images, notes in the notes field)
      --full-fonts     embed whole fonts instead of the characters used
  python deck.py check <dir>                automatic checks only (fast)
  python deck.py notes <dir>                speaker notes -> build/notes.md + notes.docx

A deck directory holds deck.json, slides.html, and optionally charts/, data/, canvases/,
equations.json. Everything generated goes to <dir>/build/.
"""
import base64
import concurrent.futures as cf
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from html.parser import HTMLParser
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent                      # .claude/skills/presentation
SKILLS = SKILL.parent                    # .claude/skills
sys.path.insert(0, str(HERE))
import charts  # noqa: E402

STAGE_W, STAGE_H = 1280, 720
VIS_W, VIS_H = 1920, 1080


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def say(*a):
    print(*a, flush=True)


def die(msg):
    say("error:", msg)
    sys.exit(1)


# =============================================================== browser
def find_browser():
    env = os.environ.get("CHROME_PATH") or os.environ.get("CHROMIUM_PATH")
    if env and Path(env).exists():
        return env
    cands = []
    if os.name == "nt":
        for base in filter(None, [os.environ.get("PROGRAMFILES"), os.environ.get("PROGRAMFILES(X86)"),
                                  os.environ.get("LOCALAPPDATA")]):
            cands += [Path(base) / "Google/Chrome/Application/chrome.exe",
                      Path(base) / "Microsoft/Edge/Application/msedge.exe",
                      Path(base) / "Chromium/Application/chrome.exe",
                      Path(base) / "BraveSoftware/Brave-Browser/Application/brave.exe"]
    elif sys.platform == "darwin":
        for app in ["Google Chrome", "Chromium", "Microsoft Edge", "Brave Browser"]:
            for base in ["/Applications", str(Path.home() / "Applications")]:
                cands.append(Path(base) / f"{app}.app/Contents/MacOS/{app}")
    for name in ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
                 "microsoft-edge", "microsoft-edge-stable", "brave-browser", "chrome"]:
        w = shutil.which(name)
        if w:
            cands.append(Path(w))
    for root in [Path("/opt/pw-browsers"), Path.home() / ".cache/ms-playwright",
                 Path(os.environ.get("LOCALAPPDATA", "")) / "ms-playwright"]:
        if root.is_dir():
            for d in sorted(root.glob("chromium-*"), reverse=True):
                cands += [d / "chrome-linux/chrome", d / "chrome-win/chrome.exe",
                          d / "chrome-mac/Chromium.app/Contents/MacOS/Chromium"]
    for c in cands:
        if c and Path(c).exists():
            return str(c)
    return None


_BROWSER = None


def browser():
    global _BROWSER
    if _BROWSER is None:
        _BROWSER = find_browser()
        if not _BROWSER:
            die("no Chromium-based browser found. Install Chrome, Edge or Chromium, "
                "or set CHROME_PATH to its executable.")
    return _BROWSER


def chrome(args, timeout=180):
    """Run one headless browser command with a throwaway profile; return stdout bytes."""
    prof = tempfile.mkdtemp(prefix="deck-chrome-")
    base = [browser(), "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
            "--no-default-browser-check", "--force-color-profile=srgb", "--allow-file-access-from-files",
            f"--user-data-dir={prof}", "--virtual-time-budget=4000", "--run-all-compositor-stages-before-draw"]
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        base.append("--no-sandbox")
    try:
        r = subprocess.run(base + args, capture_output=True, timeout=timeout)
        return r.stdout
    finally:
        shutil.rmtree(prof, ignore_errors=True)


def url(path, query="", frag=""):
    return Path(path).resolve().as_uri() + (f"?{query}" if query else "") + (f"#{frag}" if frag else "")


def screenshot(page, png, w, h, query="", frag="", scale=1):
    png = Path(png).resolve()
    if png.exists():
        png.unlink()
    chrome([f"--window-size={w},{h}", f"--force-device-scale-factor={scale}",
            f"--screenshot={png}", url(page, query, frag)])
    if not png.exists():
        die(f"the browser did not write {png.name}")
    return png


def print_pdf(page, pdf, query="static"):
    pdf = Path(pdf).resolve()
    if pdf.exists():
        pdf.unlink()
    chrome(["--no-pdf-header-footer", "--print-to-pdf-no-header", f"--print-to-pdf={pdf}",
            url(page, query)], timeout=300)
    if not pdf.exists():
        die("the browser did not write the PDF")
    return pdf


def dump_dom(page, w, h, query=""):
    # the window frame takes some pixels: make it larger so the whole page is in the viewport
    return chrome([f"--window-size={w + 120},{h + 160}", "--dump-dom", url(page, query)]).decode("utf-8", "replace")


# =============================================================== deck config
def load_deck(d):
    d = Path(d).resolve()
    cfg_p = d / "deck.json"
    if not cfg_p.exists():
        die(f"{cfg_p} not found (start with: python deck.py new {d})")
    cfg = json.loads(cfg_p.read_text(encoding="utf-8"))
    cfg.setdefault("lang", "en")
    cfg.setdefault("wpm", 130)
    cfg.setdefault("author", "")
    cfg.setdefault("footer", cfg.get("title", ""))
    theme = SKILLS / cfg.get("theme", "metropolis-deck")
    if not (theme / "reference/deck-template.html").exists():
        die(f"theme {cfg.get('theme')} not found in {SKILLS}")
    return d, cfg, theme


def parse_ranges(spec, n):
    """'1-11, 14' -> {1..11, 14}"""
    out = set()
    for part in str(spec).split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            out.update(range(int(a), (int(b) if b.strip() else n) + 1))
        else:
            out.add(int(part))
    return out


# =============================================================== fonts
def fonts_css(theme, subset_text=None):
    mf = theme / "fonts/fonts.manifest.json"
    css, saved = "", 0
    for f in json.loads(mf.read_text(encoding="utf-8")):
        raw = (theme / "fonts" / f["file"]).read_bytes()
        data, kind = raw, "truetype"
        if subset_text is not None:
            sub = subset_font(raw, subset_text)
            if sub:
                saved += len(raw) - len(sub)
                data, kind = sub, "woff"
        b = base64.b64encode(data).decode()
        mime = "font/woff" if kind == "woff" else "font/ttf"
        css += (f"@font-face{{font-family:'{f['family']}';font-style:{f.get('style', 'normal')};"
                f"font-weight:{f['weight']};font-display:block;"
                f"src:url(data:{mime};base64,{b}) format('{kind}');}}\n")
    return css, saved


def subset_font(raw, text):
    try:
        from fontTools import subset
        from fontTools.ttLib import TTFont
    except ImportError:
        return None
    import io
    import logging
    logging.getLogger("fontTools").setLevel(logging.ERROR)   # tables it cannot subset are simply dropped
    opts = subset.Options()
    opts.flavor = "woff"
    opts.layout_features = ["*"]
    opts.name_IDs = ["*"]
    opts.notdef_outline = True
    font = TTFont(io.BytesIO(raw))
    s = subset.Subsetter(opts)
    s.populate(text=text)
    s.subset(font)
    buf = io.BytesIO()
    font.flavor = "woff"
    font.save(buf)
    return buf.getvalue()


# always kept in a subset: ASCII, Latin-1, common typography, runtime UI strings
BASE_CHARS = ("".join(chr(c) for c in range(32, 127)) + "".join(chr(c) for c in range(160, 256)) +
              "·•…’‘“”«»€£¥°×÷−±≈≤≥→←↑↓‹›–—ŒœŸ₀₁₂₃₄₅₆₇₈₉⁰¹²³⁴⁵⁶⁷⁸⁹✓✗")


def page_text(markup):
    t = re.sub(r"<(script|style)\b.*?</\1>", " ", markup, flags=re.S | re.I)
    attrs = " ".join(re.findall(r'(?:alt|aria-label|title)="([^"]*)"', t))
    t = re.sub(r"<[^>]+>", " ", t)
    return html.unescape(t + " " + attrs)


# =============================================================== template
def inject_before_body_end(page, snippet):
    """Insert before the LAST </body> (scripts may contain the string '</body>')."""
    k = page.rfind("</body>")
    return page[:k] + snippet + page[k:] if k >= 0 else page + snippet

def split_template(tpl):
    """Template -> (head, tail): everything around the example slides."""
    if "<!--SLIDES:BEGIN-->" in tpl:
        a = tpl.index("<!--SLIDES:BEGIN-->")
        b = tpl.index("<!--SLIDES:END-->") + len("<!--SLIDES:END-->")
        return tpl[:a], tpl[b:]
    m = re.search(r'<div id="stage">', tpl)
    e = re.search(r'</div>(\s*<!--[^>]*-->)?\s*<div id="progress">', tpl)
    if not m or not e:
        die("cannot find the slides region of the template (add <!--SLIDES:BEGIN--> / <!--SLIDES:END-->)")
    return tpl[:m.end()], tpl[e.start():]


def assemble(d, cfg, theme, slides_html, full_fonts=False):
    tpl = (theme / "reference/deck-template.html").read_text(encoding="utf-8")
    head, tail = split_template(tpl)
    runtime_js = (SKILL / "reference/runtime.js").read_text(encoding="utf-8")
    runtime_css = (SKILL / "reference/runtime.css").read_text(encoding="utf-8")
    tail = re.sub(r"<script>.*?</script>", lambda m: "<script>\n" + runtime_js + "</script>", tail, count=1, flags=re.S)
    if "<script>" not in tail:
        tail = inject_before_body_end(tail, f"<script>\n{runtime_js}</script>\n")
    lang = html.escape(cfg["lang"])
    head = re.sub(r'<html lang="[^"]*"', f'<html lang="{lang}"', head, count=1)
    head = re.sub(r"<title>.*?</title>", f"<title>{html.escape(cfg.get('title', 'Presentation'))}</title>", head,
                  count=1, flags=re.S)
    meta = (f'<meta name="author" content="{html.escape(cfg["author"])}">\n'
            f'<meta name="deck-wpm" content="{cfg["wpm"]}">\n')
    head = head.replace("<title>", meta + "<title>", 1)
    head = head.replace("</head>", f"<style id=\"deck-runtime\">\n{runtime_css}</style>\n</head>", 1)
    page = head + "\n" + slides_html + "\n" + tail
    text = None if full_fonts else page_text(page) + BASE_CHARS
    css, saved = fonts_css(theme, text)
    if not full_fonts and saved == 0:
        say("  fonts: fontTools not installed, whole fonts embedded (pip install fonttools to subset)")
    elif saved:
        say(f"  fonts: subset to the characters used, {saved / 1e6:.1f} MB saved")
    return page.replace("/*FONTS*/", css, 1)


SECTION_RE = re.compile(r"<section\b[^>]*>.*?</section>", re.S | re.I)


def read_slides(d):
    return re.sub(r"<!--.*?-->", "", (d / "slides.html").read_text(encoding="utf-8"), flags=re.S)


def prepare_slides(d, cfg, imgs, eqs):
    src = read_slides(d)
    sections = SECTION_RE.findall(src)
    n = len(sections)
    if not n:
        die("slides.html contains no <section class=\"slide\">")
    speakers = {}
    for who, rng in (cfg.get("speakers") or {}).items():
        for k in parse_ranges(rng, n):
            speakers[k] = who
    out = []
    for k, sec in enumerate(sections, 1):
        if k in speakers and "data-speaker=" not in sec[:300]:
            sec = sec.replace("<section", f'<section data-speaker="{html.escape(speakers[k])}"', 1)
        if k == 1 and " active" not in sec[:200]:
            sec = re.sub(r'class="slide', 'class="slide active', sec, count=1)
        out.append(sec)
    body = "\n\n".join(out)

    def chart(m):
        name = m.group(1)
        p = d / "charts" / f"{name}.json"
        if not p.exists():
            die(f"{{{{CHART:{name}}}}}: charts/{name}.json not found")
        return charts.render(json.loads(p.read_text(encoding="utf-8")), d)

    body = re.sub(r"\{\{CHART:([\w.-]+)\}\}", chart, body)
    body = re.sub(r"\{\{IMG:([\w.-]+)\}\}", lambda m: imgs.get(m.group(1)) or die(
        f"{{{{IMG:{m.group(1)}}}}}: no canvases/{m.group(1)}.html and no assets/{m.group(1)}.png"), body)
    body = re.sub(r"\{\{EQ:([\w.-]+)\}\}", lambda m: eqs.get(m.group(1)) or die(
        f"{{{{EQ:{m.group(1)}}}}}: not in equations.json"), body)
    for k, v in {"TITLE": cfg.get("title", ""), "AUTHOR": cfg.get("author", ""),
                 "FOOTER": cfg.get("footer", ""), "TOTAL": f"{n:02d}"}.items():
        body = body.replace("{{%s}}" % k, html.escape(v))
    return body, n


def slide_index_of_images(d):
    """name -> slide number, for {{IMG:name}} used on a full-bleed slide."""
    src = read_slides(d)
    idx = {}
    for k, sec in enumerate(SECTION_RE.findall(src), 1):
        for name in re.findall(r"\{\{IMG:([\w.-]+)\}\}", sec):
            idx.setdefault(name, k)
    return idx, len(SECTION_RE.findall(src))


# =============================================================== visuals
def build_visuals(d, cfg, theme, build):
    """Render canvases/*.html (1920x1080) to build/assets/*.png, with tokens filled in.
    Tokens: /*FONTS*/ {{TITLE}} {{AUTHOR}} {{TOTAL}} {{SLIDE:name}} (slide number of a visual)."""
    imgs, pages = {}, []
    idx, n = slide_index_of_images(d)
    cdir, adir = d / "canvases", build / "assets"
    adir.mkdir(parents=True, exist_ok=True)
    fonts, _ = fonts_css(theme, None)
    if cdir.is_dir():
        outdir = build / "canvases"
        outdir.mkdir(exist_ok=True)
        jobs = []
        for f in sorted(cdir.glob("*.html")):
            t = f.read_text(encoding="utf-8").replace("/*FONTS*/", fonts)
            t = re.sub(r"\{\{SLIDE:([\w.-]+)\}\}", lambda m: f"{idx.get(m.group(1), 0):02d}", t)
            for k, v in {"TITLE": cfg.get("title", ""), "AUTHOR": cfg.get("author", ""),
                         "TOTAL": f"{n:02d}"}.items():
                t = t.replace("{{%s}}" % k, html.escape(v))
            page = outdir / f.name
            page.write_text(t, encoding="utf-8")
            pages.append(page)
            jobs.append((page, adir / (f.stem + ".png")))
        with cf.ThreadPoolExecutor(4) as ex:
            list(ex.map(lambda j: screenshot(j[0], j[1], VIS_W, VIS_H), jobs))
        say(f"  visuals: {len(jobs)} rendered")
    for p in list((d / "assets").glob("*.png")) + list((d / "assets").glob("*.jpg")) + list(adir.glob("*.png")):
        mime = "image/jpeg" if p.suffix == ".jpg" else "image/png"
        imgs[p.stem] = f"data:{mime};base64," + base64.b64encode(p.read_bytes()).decode()
    return imgs, pages


def build_equations(d, build):
    p = d / "equations.json"
    if not p.exists():
        return {}
    eqs = json.loads(p.read_text(encoding="utf-8"))
    out = build / "eq"
    stamp = out / ".hash"
    h = hashlib.sha1(p.read_bytes()).hexdigest()
    if not (stamp.exists() and stamp.read_text() == h):
        node = shutil.which("node")
        if not node:
            die("equations.json needs Node.js and mathjax@3 (npm i mathjax@3). "
                "For a simple fraction, write it in HTML instead (see the .formula layout).")
        out.mkdir(parents=True, exist_ok=True)
        tmp = out / "eqs.json"
        tmp.write_text(json.dumps({f"{k}.svg": v for k, v in eqs.items()}), encoding="utf-8")
        # mathjax may be installed in the deck folder or the current folder (npm i mathjax@3)
        paths = [os.environ.get("NODE_PATH", ""), str(d / "node_modules"), str(Path.cwd() / "node_modules")]
        env = dict(os.environ, NODE_PATH=os.pathsep.join(p for p in paths if p))
        r = subprocess.run([node, str(HERE / "tex2svg.js"), str(tmp), str(out)], capture_output=True, text=True, env=env)
        if r.returncode:
            die("tex2svg failed:\n" + r.stdout + r.stderr)
        stamp.write_text(h)
    return {k: (out / f"{k}.svg").read_text(encoding="utf-8") for k in eqs}


# =============================================================== checks
def run_checks(page, w, h):
    probe = Path(page).with_name("." + Path(page).stem + ".qa.html")
    js = (HERE / "checks.js").read_text(encoding="utf-8")
    t = Path(page).read_text(encoding="utf-8")
    probe.write_text(inject_before_body_end(t, f"<script>\n{js}</script>\n"), encoding="utf-8")
    try:
        dom = dump_dom(probe, w, h, "qa")
    finally:
        probe.unlink(missing_ok=True)
    m = re.findall(r'<pre id="qa-report" style="display: none;">(.*?)</pre>', dom, re.S)
    if not m:
        return [{"slide": 0, "level": "error", "kind": "checks", "msg": "the checks did not run (page error?)", "text": ""}]
    return json.loads(html.unescape(m[-1]))


def report(findings, label):
    order = {"error": 0, "warn": 1, "info": 2}
    findings.sort(key=lambda f: (f["slide"], order.get(f["level"], 3)))
    counts = {k: sum(f["level"] == k for f in findings) for k in order}
    say(f"  checks ({label}): {counts['error']} errors, {counts['warn']} warnings, {counts['info']} notes")
    # the same finding on the same kind of element (a footer, a kicker) is printed once
    groups = {}
    for f in findings:
        if f["level"] == "info":
            continue
        groups.setdefault((f["level"], f["kind"], f["msg"], f["text"]), []).append(f["slide"])
    merged = {}
    for (lvl, kind, msg, text), slides in groups.items():
        k2 = (lvl, kind, msg) if kind == "contrast" else (lvl, kind, msg, text)
        m = merged.setdefault(k2, {"slides": [], "text": text})
        m["slides"] += slides
    for k2, m in sorted(merged.items(), key=lambda kv: (min(kv[1]["slides"]), order[kv[0][0]])):
        sl = sorted(set(m["slides"]))
        where = "deck" if sl == [0] else "slide" + ("s " if len(sl) > 1 else " ") + ", ".join(f"{s:02d}" for s in sl if s)
        txt = f'  [{m["text"]}]' if m["text"] else ""
        say(f"    {k2[0]:5} {where}  {k2[1]}: {k2[2]}{txt}")
    return counts


def check(d, cfg, build, visual_pages=()):
    deck = build / "index.html"
    found = run_checks(deck, STAGE_W, STAGE_H)
    counts = report(found, "slides")
    vis = []
    for p in visual_pages:
        for f in run_checks(p, VIS_W, VIS_H):
            f["msg"] = f"{p.stem}: " + f["msg"]
            vis.append(f)
    if visual_pages:
        c2 = report(vis, "visuals")
        counts = {k: counts[k] + c2[k] for k in counts}
    (build / "qa").mkdir(exist_ok=True)
    (build / "qa/report.json").write_text(json.dumps(found + vis, indent=1, ensure_ascii=False), encoding="utf-8")
    suspects = sorted({f["slide"] for f in found if f["slide"] and (f["level"] == "error" or
                       (f["level"] == "warn" and f["kind"] != "contrast"))})
    if suspects:
        say("  look first at slides: " + " ".join(f"{s:02d}" for s in suspects))
    return counts, suspects


# =============================================================== screenshots
def shots(build, n, only=None):
    qa = build / "qa"
    qa.mkdir(exist_ok=True)
    nums = only or list(range(1, n + 1))
    deck = build / "index.html"
    with cf.ThreadPoolExecutor(4) as ex:
        list(ex.map(lambda k: screenshot(deck, qa / f"s{k:02d}.png", STAGE_W, STAGE_H, "static", str(k)), nums))
    rows = (n + 3) // 4
    screenshot(deck, qa / "sheet.png", 16 + 4 * 336, 16 + rows * 196, "sheet")
    say(f"  screenshots: {len(nums)} slides in build/qa/, contact sheet build/qa/sheet.png")


# =============================================================== pdf
def pdf_metadata(pdf, title, author):
    try:
        try:
            import pymupdf as fitz
        except ImportError:
            import fitz
        doc = fitz.open(pdf)
        meta = dict(doc.metadata or {})
        meta.update(title=title, author=author, creator="presentation skill (deck.py)", producer=meta.get("producer", ""))
        doc.set_metadata(meta)
        tmp = str(pdf) + ".tmp"
        doc.save(tmp, garbage=3, deflate=True)
        doc.close()
        os.replace(tmp, pdf)
        return True
    except ImportError:
        pass
    # no PyMuPDF: append an incremental update with a new /Info dictionary
    data = Path(pdf).read_bytes()
    tail = data[-4096:].decode("latin-1")
    m_root = re.findall(r"/Root\s+(\d+\s+\d+\s+R)", tail)
    m_size = re.findall(r"/Size\s+(\d+)", tail)
    m_sx = re.findall(r"startxref\s+(\d+)", tail)
    if not (m_root and m_size and m_sx):
        return False

    def pdfstr(s):
        return "<FEFF" + s.encode("utf-16-be").hex().upper() + ">"
    size = int(m_size[-1])
    off = len(data) + 1
    obj = (f"\n{size} 0 obj\n<< /Title {pdfstr(title)} /Author {pdfstr(author)} "
           f"/Creator {pdfstr('presentation skill (deck.py)')} >>\nendobj\n")
    xref_at = off + len(obj) - 1
    upd = obj + (f"xref\n0 1\n0000000000 65535 f \n{size} 1\n{off:010d} 00000 n \n"
                 f"trailer\n<< /Size {size + 1} /Root {m_root[-1]} /Info {size} 0 R /Prev {m_sx[-1]} >>\n"
                 f"startxref\n{xref_at}\n%%EOF\n")
    Path(pdf).write_bytes(data + upd.encode("latin-1"))
    return True


def make_pdf(build, cfg, n):
    out = build / (cfg.get("output_name") or "deck")
    pdf = print_pdf(build / "index.html", out.with_suffix(".pdf"))
    data = pdf.read_bytes()
    pages = len(re.findall(rb"/Type\s*/Page[^s]", data))
    ok = pdf_metadata(pdf, cfg.get("title", ""), cfg.get("author", ""))
    flag = "" if pages == n else f"  <-- {n} slides expected"
    say(f"  pdf: {pdf.name}, {pages} pages{flag}{'' if ok else ' (metadata not written)'}")
    return pdf


# =============================================================== notes
class _Text(HTMLParser):
    """Notes HTML -> plain text; <span class="cue"> becomes [cue]; <p>/<br>/<li> become breaks."""

    def __init__(self):
        super().__init__()
        self.parts, self.cue = [], 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("p", "br", "li", "div"):
            self.parts.append("\n")
        if tag == "li":
            self.parts.append("- ")
        if "cue" in (a.get("class") or "").split():
            self.cue += 1
            self.parts.append("[")
        elif self.cue:
            self.cue += 1

    def handle_endtag(self, tag):
        if self.cue:
            self.cue -= 1
            if self.cue == 0:
                self.parts.append("]")
        if tag in ("p", "li", "div"):
            self.parts.append("\n")

    def handle_data(self, data):
        self.parts.append(re.sub(r"\s+", " ", data))

    def text(self):
        t = "".join(self.parts)
        return "\n".join(l.strip() for l in t.split("\n") if l.strip()) if t.strip() else ""


def to_text(fragment):
    p = _Text()
    p.feed(fragment)
    return p.text()


def slide_info(deck_html):
    info = []
    for k, sec in enumerate(SECTION_RE.findall(deck_html), 1):
        notes = re.search(r'<aside class="notes"[^>]*>(.*?)</aside>', sec, re.S)
        sp = re.search(r'data-speaker="([^"]*)"', sec[:400])
        body = re.sub(r'<aside class="notes".*?</aside>', "", sec, flags=re.S)
        h = re.search(r"<h[123][^>]*>(.*?)</h[123]>", body, re.S)
        alt = re.search(r'<img[^>]*alt="([^"]*)"', body)
        title = to_text(h.group(1)).replace("\n", " ") if h else (html.unescape(alt.group(1)) if alt else f"Slide {k}")
        text = to_text(notes.group(1)) if notes else ""
        spoken = re.sub(r"\[[^\]]*\]", " ", text)
        info.append({"n": k, "title": title, "speaker": html.unescape(sp.group(1)) if sp else "",
                     "notes": text, "words": len(spoken.split())})
    return info


def mmss(s):
    s = int(round(s))
    return f"{s // 60}:{s % 60:02d}"


def export_notes(build, cfg):
    info = slide_info((build / "index.html").read_text(encoding="utf-8"))
    wpm = float(cfg["wpm"])
    for s in info:
        s["sec"] = s["words"] / wpm * 60
    total = sum(s["sec"] for s in info)
    by = {}
    for s in info:
        by[s["speaker"] or "-"] = by.get(s["speaker"] or "-", 0) + s["sec"]
    lines = [f"# {cfg.get('title', '')}", "",
             f"Estimated length: {mmss(total)} at {wpm:.0f} words per minute"
             + (f" (target {cfg['minutes']} min)" if cfg.get("minutes") else ""), ""]
    if len(by) > 1:
        lines += ["| Speaker | Slides | Time |", "|---|---|---|"]
        for who, sec in by.items():
            nums = [s["n"] for s in info if (s["speaker"] or "-") == who]
            lines.append(f"| {who} | {nums[0]}-{nums[-1]} | {mmss(sec)} |")
        lines.append("")
    for s in info:
        who = f" · {s['speaker']}" if s["speaker"] else ""
        lines += [f"## {s['n']:02d} · {s['title']}{who} · ~{mmss(s['sec'])}", "",
                  s["notes"] or "_(no notes)_", ""]
    (build / "notes.md").write_text("\n".join(lines), encoding="utf-8")
    write_docx(build / "notes.docx", cfg, info, total, by, wpm)
    say(f"  notes: build/notes.md + build/notes.docx, about {mmss(total)} in total")
    warn = []
    if cfg.get("minutes") and abs(total / 60 - cfg["minutes"]) > 0.1 * cfg["minutes"]:
        warn.append(f"the notes last {mmss(total)}, the target is {cfg['minutes']} min")
    if len(by) > 1:
        lo, hi = min(by.values()), max(by.values())
        if hi > 0 and (hi - lo) / hi > 0.2:
            warn.append("speaking time is unbalanced: " + ", ".join(f"{k} {mmss(v)}" for k, v in by.items()))
    empty = [s["n"] for s in info if not s["notes"]]
    if empty and len(empty) < len(info):
        warn.append("slides without notes: " + " ".join(f"{k:02d}" for k in empty))
    for w in warn:
        say("    warn  " + w)
    return info


def _x(s):
    return html.escape(s, quote=False)


def write_docx(path, cfg, info, total, by, wpm):
    """Minimal .docx with the standard library (title, table of speakers, one block per slide)."""
    def run(t, bold=False, size=None, color=None, italic=False):
        pr = ("<w:b/>" if bold else "") + ("<w:i/>" if italic else "") + \
             (f'<w:color w:val="{color}"/>' if color else "") + (f'<w:sz w:val="{size}"/>' if size else "")
        return f'<w:r><w:rPr>{pr}</w:rPr><w:t xml:space="preserve">{_x(t)}</w:t></w:r>'

    def para(*runs, space=120):
        return f'<w:p><w:pPr><w:spacing w:after="{space}"/></w:pPr>{"".join(runs)}</w:p>'

    def text_runs(t):
        out = []
        for part in re.split(r"(\[[^\]]*\])", t):
            if part.startswith("[") and part.endswith("]"):
                out.append(run(part, bold=True, color="B35C00", italic=True))
            elif part:
                out.append(run(part))
        return out

    body = [para(run(cfg.get("title", ""), bold=True, size=36), space=60),
            para(run(f"Estimated length {mmss(total)} ({wpm:.0f} words per minute)", color="666666"))]
    if len(by) > 1:
        body.append(para(run("  ·  ".join(f"{k}: {mmss(v)}" for k, v in by.items()), color="666666")))
    for s in info:
        who = f"  ·  {s['speaker']}" if s["speaker"] else ""
        body.append(para(run(f"{s['n']:02d}  {s['title']}", bold=True, size=26),
                         run(f"{who}  ·  ~{mmss(s['sec'])}", color="888888", size=22), space=60))
        for line in (s["notes"] or "(no notes)").split("\n"):
            body.append(para(*text_runs(line)))
    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
           + "".join(body) +
           '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1134" w:right="1134" w:bottom="1134" '
           'w:left="1134" w:header="567" w:footer="567" w:gutter="0"/></w:sectPr></w:body></w:document>')
    ct = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
          '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
          '</Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
            '</Relationships>')
    core = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/">'
            f'<dc:title>{_x(cfg.get("title", ""))} (notes)</dc:title><dc:creator>{_x(cfg.get("author", ""))}</dc:creator>'
            '</cp:coreProperties>')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("_rels/.rels", rels)
        z.writestr("docProps/core.xml", core)
        z.writestr("word/document.xml", doc)


# =============================================================== pptx
def export_pptx(build, cfg, n):
    try:
        from pptx import Presentation
        from pptx.util import Emu
    except ImportError:
        say("  pptx: skipped, python-pptx is not installed (pip install python-pptx)")
        return None
    img = build / "pptx"
    img.mkdir(exist_ok=True)
    deck = build / "index.html"
    with cf.ThreadPoolExecutor(4) as ex:
        list(ex.map(lambda k: screenshot(deck, img / f"s{k:02d}.png", STAGE_W, STAGE_H, "static", str(k), scale=2),
                    range(1, n + 1)))
    info = slide_info(deck.read_text(encoding="utf-8"))
    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(12192000), Emu(6858000)
    blank = prs.slide_layouts[6]
    for s in info:
        sl = prs.slides.add_slide(blank)
        sl.shapes.add_picture(str(img / f"s{s['n']:02d}.png"), 0, 0, prs.slide_width, prs.slide_height)
        sl.shapes[0].name = s["title"][:60]
        if s["notes"]:
            sl.notes_slide.notes_text_frame.text = s["notes"]
    prs.core_properties.title = cfg.get("title", "")
    prs.core_properties.author = cfg.get("author", "")
    out = build / ((cfg.get("output_name") or "deck") + ".pptx")
    prs.save(out)
    say(f"  pptx: {out.name} ({n} slides as images, notes included)")
    return out


# =============================================================== commands
def cmd_build(d, args):
    d, cfg, theme = load_deck(d)
    build = d / "build"
    build.mkdir(exist_ok=True)
    say(f"deck: {cfg.get('title', d.name)}  ·  theme {theme.name}  ·  browser {Path(browser()).name}")
    imgs, vis_pages = build_visuals(d, cfg, theme, build)
    eqs = build_equations(d, build)
    body, n = prepare_slides(d, cfg, imgs, eqs)
    page = assemble(d, cfg, theme, body, "--full-fonts" in args)
    (build / "index.html").write_text(page, encoding="utf-8")
    say(f"  index.html: {n} slides, {len(page.encode()) / 1e6:.1f} MB, single file")
    counts, suspects = check(d, cfg, build, vis_pages)
    only = [int(a) for a in args if a.isdigit()]
    if "--no-shots" not in args:
        shots(build, n, only or None)
    if "--no-pdf" not in args:
        make_pdf(build, cfg, n)
    export_notes(build, cfg)
    if "--pptx" in args:
        export_pptx(build, cfg, n)
    say("done." + (f" {counts['error']} errors to fix." if counts["error"] else ""))
    return 1 if counts["error"] else 0


def cmd_check(d, args):
    d, cfg, theme = load_deck(d)
    build = d / "build"
    if not (build / "index.html").exists():
        die("build the deck first")
    vis = sorted((build / "canvases").glob("*.html")) if (build / "canvases").is_dir() else []
    counts, _ = check(d, cfg, build, vis)
    return 1 if counts["error"] else 0


def cmd_notes(d, args):
    d, cfg, theme = load_deck(d)
    export_notes(d / "build", cfg)
    return 0


def cmd_new(d, args):
    d = Path(d).resolve()
    if d.exists() and any(d.iterdir()):
        die(f"{d} is not empty")
    shutil.copytree(SKILL / "reference/starter", d, dirs_exist_ok=True)
    if "--theme" in args:
        t = args[args.index("--theme") + 1]
        p = d / "deck.json"
        cfg = json.loads(p.read_text(encoding="utf-8"))
        cfg["theme"] = t
        p.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    say(f"new deck in {d}: edit deck.json and slides.html, then python deck.py build {d}")
    return 0


def cmd_doctor(d, args):
    b = find_browser()
    say("python      ", sys.version.split()[0])
    say("browser     ", b or "NOT FOUND (install Chrome, Edge or Chromium, or set CHROME_PATH)")
    say("node        ", shutil.which("node") or "not found (only needed for LaTeX equations)")
    for mod, why in [("fontTools", "font subsetting, smaller HTML"), ("pymupdf", "PDF metadata (a fallback exists)"),
                     ("pptx", "PPTX export")]:
        try:
            __import__(mod)
            say(f"{mod:12}", "ok")
        except ImportError:
            if mod == "pymupdf":
                try:
                    __import__("fitz")
                    say(f"{mod:12}", "ok")
                    continue
                except ImportError:
                    pass
            say(f"{mod:12}", f"not installed (optional: {why})")
    say("themes      ", " ".join(sorted(p.parent.parent.name for p in SKILLS.glob("*/reference/deck-template.html"))))
    return 0 if b else 1


def main(argv):
    if len(argv) < 2 or argv[1] in ("-h", "--help"):
        say(__doc__)
        return 0
    cmd, rest = argv[1], argv[2:]
    if cmd == "doctor":
        return cmd_doctor(None, rest)
    if not rest:
        die(f"usage: deck.py {cmd} <deck-dir>")
    fn = {"build": cmd_build, "check": cmd_check, "notes": cmd_notes, "new": cmd_new}.get(cmd)
    if not fn:
        die(f"unknown command {cmd}")
    return fn(rest[0], rest[1:])


if __name__ == "__main__":
    sys.exit(main(sys.argv))
