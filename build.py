#!/usr/bin/env python3
"""Build Elias's site into docs/ (served by GitHub Pages).

Content lives in content/:
  site.yaml                         name, bio, links, base_url
  papers/<slug>.md                  frontmatter + paper text
  courses/<slug>.yaml               title, term, summary
  courses/<slug>/<seminar>/         one folder per seminar or topic:
      index.md                      frontmatter (title, date, summary, notebooklm, paper) + optional notes
      podcast.(mp3|m4a|wav)         NotebookLM Audio Overview  -> audio player
      video.(mp4|webm)              NotebookLM Video Overview  -> video player
      infographic.(png|jpg|webp)    -> image, also used as the link preview
      slides.pdf / *.pdf            -> download links
      study-guide.md, briefing.md   -> rendered under the media

Run:  python3 build.py
"""
import datetime, html, json, os, re, shutil, subprocess, math
import markdown, yaml
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.abspath(__file__))
C = os.path.join(ROOT, "content")
PREVIEW = os.environ.get("PREVIEW") == "1"
OUT = os.path.join(ROOT, "preview" if PREVIEW else "docs")
E = html.escape
MONTHS = "January February March April May June July August September October November December".split()

def read_front(path):
    s = open(path, encoding="utf-8").read()
    if s.startswith("---"):
        _, fm, body = s.split("---", 2)
        return yaml.safe_load(fm) or {}, body.strip()
    return {}, s.strip()

def nice_date(d):
    if not d: return ""
    d = d if isinstance(d, datetime.date) else datetime.date.fromisoformat(str(d))
    return f"{MONTHS[d.month-1]} {d.year}"

def iso(d): return str(d) if d else ""

def day_date(d):
    if not d: return ""
    d = d if isinstance(d, datetime.date) else datetime.date.fromisoformat(str(d))
    return f"{d.day} {MONTHS[d.month-1][:3]} {d.year}"

# ---------- markdown for papers ----------
HEAD_WORDS = r"(introduction|conclusion|conclusions|references|bibliography|works cited|abstract|discussion)"
def promote_headings(md):
    out = []
    lines = md.splitlines()
    for i, ln in enumerate(lines):
        s = ln.strip()
        if re.fullmatch(r">\s*\*\*[^*]+\*\*", s): s = s.lstrip("> ").strip()  # bold heading pandoc put in a blockquote
        prev_blank = i == 0 or not lines[i-1].strip()
        next_blank = i == len(lines)-1 or not lines[i+1].strip()
        bare = s.strip("*_ ").replace("\\.", ".")
        is_head = False
        if prev_blank and next_blank and 0 < len(bare) < 110 and not s.startswith(("|", ">", "-", "[")):
            if re.fullmatch(HEAD_WORDS + r"[:.]?", bare, re.I): is_head = True
            elif re.match(r"^\d+(\.\d+)*\.?\s+\S", bare) and not bare.endswith((".", ",", ";")): is_head = True
            elif s.startswith("**") and s.endswith("**") and not bare.endswith("."): is_head = True
        if is_head:
            level = "###" if re.match(r"^\d+\.\d+", bare) else "##"
            out.append(f"{level} {bare.rstrip(':')}")
        else:
            out.append(ln)
    return "\n".join(out)

MD_EXT = ["extra", "footnotes", "sane_lists", "smarty"]
def render_paper(md):
    md = promote_headings(md)
    h = markdown.markdown(md, extensions=MD_EXT)
    # wrap references section
    m = re.search(r"<h2[^>]*>\s*(References|Bibliography|Works Cited)\s*</h2>", h, re.I)
    if m:
        h = h[:m.start()] + '<section class="refs">' + h[m.start():] + "</section>"
    # AI-use statement styling
    h = re.sub(r"(<h2[^>]*>\s*Statement on (the )?[Uu]se of (Gen)?AI[^<]*</h2>)", r'<hr>\1', h)
    return h

def render_md(md): return markdown.markdown(md, extensions=MD_EXT)

# ---------- load ----------
site = yaml.safe_load(open(os.path.join(C, "site.yaml"), encoding="utf-8"))
PODCASTS = site.get("podcasts", True)  # false = build without audio files (small Pages deploy)
# Audio on Cloudflare R2: when set, players stream from <audio_base_url>/<course>/<seminar>/<file>
# and audio is not copied into docs/ (keeps the Pages deploy small). Upload keys are printed by the build.
AUDIO_BASE = (site.get("audio_base_url") or "").rstrip("/")
import hashlib
CSS_V = hashlib.md5(open(os.path.join(ROOT, "src", "style.css"), "rb").read()).hexdigest()[:8]  # cache-busts style.css after each change
if AUDIO_BASE: PODCASTS = True
R2_KEYS = []
BASE = (site.get("base_url") or "").rstrip("/")

courses = {}
for f in sorted(os.listdir(os.path.join(C, "courses"))):
    if f.endswith(".yaml"):
        slug = f[:-5]
        courses[slug] = dict(slug=slug, seminars=[], papers=[], **yaml.safe_load(open(os.path.join(C, "courses", f), encoding="utf-8")))

papers = []
for f in sorted(os.listdir(os.path.join(C, "papers"))):
    if f.endswith(".md"):
        meta, body = read_front(os.path.join(C, "papers", f))
        meta["slug"] = f[:-3]; meta["body"] = body
        meta["minutes"] = max(1, round(meta.get("words", len(body.split())) / 230))
        papers.append(meta)
        if meta.get("course") in courses: courses[meta["course"]]["papers"].append(meta)
papers.sort(key=lambda p: str(p.get("date", "")), reverse=True)

AUDIO = (".mp3", ".m4a", ".wav", ".aac", ".ogg"); VIDEO = (".mp4", ".webm", ".mov"); IMG = (".png", ".jpg", ".jpeg", ".webp")

# ---------- lean media (storage step 1) ----------
# Sources are normalised in place, once, so content/ and docs/ hold identical small files
# (git stores identical files once). Originals stay archived in the vault.
AUDIO_KBPS = 48   # mono speech; ~21 MB per hour
IMG_MAX_W = 2000; IMG_Q = 86

def _probe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
                        "stream=channels,bit_rate", "-of", "csv=p=0", path], capture_output=True, text=True)
    try:
        ch, br = r.stdout.strip().split(",")[:2]; return int(ch), int(br)
    except Exception: return None, None

def slim_media(sdir):
    for f in sorted(os.listdir(sdir)):
        src = os.path.join(sdir, f); base, ext = os.path.splitext(f); ext = ext.lower()
        if ext in AUDIO:
            ch, br = _probe(src)
            if ext == ".mp3" and ch == 1 and br and br <= (AUDIO_KBPS + 4) * 1000: continue
            tmp = os.path.join(sdir, base + ".tmp.mp3")
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", src, "-map", "0:a:0", "-ac", "1",
                            "-b:a", f"{AUDIO_KBPS}k", "-map_metadata", "0", tmp], check=True)
            os.remove(src); os.replace(tmp, os.path.join(sdir, base + ".mp3"))
            print(f"  slimmed audio  {f} -> {AUDIO_KBPS} kbps mono")
        elif ext in IMG:
            im = Image.open(src)
            if ext in (".jpg", ".jpeg") and im.width <= IMG_MAX_W: continue
            if im.width > IMG_MAX_W: im = im.resize((IMG_MAX_W, round(im.height * IMG_MAX_W / im.width)), Image.LANCZOS)
            im.convert("RGB").save(os.path.join(sdir, base + ".jpg"), quality=IMG_Q, optimize=True)
            if ext != ".jpg": os.remove(src)
            print(f"  slimmed image  {f} -> {base}.jpg")
seminars = []
for cslug, c in courses.items():
    cdir = os.path.join(C, "courses", cslug)
    if not os.path.isdir(cdir): continue
    for s in sorted(os.listdir(cdir)):
        sdir = os.path.join(cdir, s)
        if not os.path.isdir(sdir): continue
        meta, notes = read_front(os.path.join(sdir, "index.md")) if os.path.exists(os.path.join(sdir, "index.md")) else ({}, "")
        slim_media(sdir)
        files = sorted(os.listdir(sdir))
        sem = dict(slug=s, course=cslug, dir=sdir, notes=notes, files=files, **meta)
        sem.setdefault("title", s.replace("-", " ").title())
        sem["audio"] = [f for f in files if f.lower().endswith(AUDIO)]
        # Audio kept only on R2 (not in git): index.md front matter  r2_audio: {deep-dive-long.mp3: 38}  (file: minutes)
        for f in (meta.get("r2_audio") or {}):
            if f not in sem["audio"]: sem["audio"].append(f)
        sem["video"] = [f for f in files if f.lower().endswith(VIDEO)]
        sem["images"] = [f for f in files if f.lower().endswith(IMG)]
        sem["pdfs"] = [f for f in files if f.lower().endswith(".pdf")]
        sem["docs"] = [f for f in files if f.lower().endswith(".md") and f != "index.md"]
        if "brief.yaml" in files:  # Classroom v2: at-a-glance brief, course arc, quiz
            sem.update(yaml.safe_load(open(os.path.join(sdir, "brief.yaml"), encoding="utf-8")) or {})
        if "prep.yaml" in files:  # Classroom quiz-prep edition: map, tables, flashcards, practice, mock quiz
            sem["prep"] = yaml.safe_load(open(os.path.join(sdir, "prep.yaml"), encoding="utf-8")) or {}
        c["seminars"].append(sem); seminars.append(sem)
for c in courses.values(): c["seminars"].sort(key=lambda s: str(s.get("date", "")), reverse=True)
seminars.sort(key=lambda s: str(s.get("date", "")), reverse=True)

# ---------- output helpers ----------
if os.path.exists(OUT): shutil.rmtree(OUT)
os.makedirs(OUT)
shutil.copytree(os.path.join(ROOT, "src"), OUT, dirs_exist_ok=True)
open(os.path.join(OUT, ".nojekyll"), "w").close()

FONT_T = os.path.join(ROOT, "tools/fonts/Newsreader-600.woff")
FONT_B = os.path.join(ROOT, "tools/fonts/Inter-Regular.otf")
FONT_S = os.path.join(ROOT, "tools/fonts/Inter-SemiBold.otf")
def og_card(path, kicker, title, sub=""):
    W, H = 1200, 630
    img = Image.new("RGB", (W, H), "#FFFCF0"); d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 14, H], fill="#24837B")
    d.text((80, 80), kicker.upper(), font=ImageFont.truetype(FONT_S, 26), fill="#24837B")
    size = 74
    while True:
        f = ImageFont.truetype(FONT_T, size); words = title.split(); lines, cur = [], ""
        for w in words:
            t = (cur + " " + w).strip()
            if d.textlength(t, font=f) > W - 160: lines.append(cur); cur = w
            else: cur = t
        lines.append(cur)
        if len(lines) <= 3 or size <= 50: break
        size -= 6
    y = 140
    for ln in lines: d.text((80, y), ln, font=f, fill="#100F0F"); y += int(size * 1.15)
    if sub:
        fs = ImageFont.truetype(FONT_B, 30); line = sub if d.textlength(sub, font=fs) < W - 160 else sub[:70] + "…"
        d.text((80, y + 18), line, font=fs, fill="#6F6E69")
    d.line([80, H - 110, W - 80, H - 110], fill="#DAD8CE", width=2)
    d.text((80, H - 85), site["name"], font=ImageFont.truetype(FONT_S, 30), fill="#100F0F")
    d.text((W - 80, H - 85), "Leiden University", font=ImageFont.truetype(FONT_B, 28), fill="#6F6E69", anchor="ra")
    os.makedirs(os.path.dirname(path), exist_ok=True); img.save(path, optimize=True)

SITEMAP = []
def page(rel, title, desc, body, og=None, depth=0, kind="website", head=""):
    up = "../" * depth
    if rel != "404.html": SITEMAP.append(rel)
    url = (f"{BASE}/" + (rel[:-len("index.html")] if rel.endswith("index.html") else rel)) if BASE else ""
    og_img = f"{BASE}/{og}" if (BASE and og) else (f"{up}{og}" if og else "")
    full = f"{title} · {site['name']}" if title != site["name"] else title
    doc = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{E(full)}</title><meta name="description" content="{E(desc)}">
<meta property="og:type" content="{kind}"><meta property="og:title" content="{E(title)}"><meta property="og:description" content="{E(desc)}">
<meta property="og:site_name" content="{E(site['name'])}">{f'<meta property="og:url" content="{url}">' if url else ''}
{f'<meta property="og:image" content="{og_img}"><meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">' if og_img else ''}
<meta name="twitter:card" content="summary_large_image">
{f'<link rel="canonical" href="{url}">' if url else ''}{head}
<link rel="icon" href="{up}favicon.svg"><link rel="stylesheet" href="{up}style.css?v={CSS_V}">
</head><body>
<header class="top"><a class="home" href="{up}index.html">{E(site['name'])}</a><nav><a href="{up}classroom/index.html">Classroom</a><a href="{up}index.html#papers">Papers</a><a href="{up}index.html#courses">Courses</a><a href="{up}index.html#about">About</a></nav></header>
<main>{body}</main>
<footer class="foot"><span>© {datetime.date.today().year} {E(site['name'])}</span>{''.join(f'<a href="{E(l["url"])}">{E(l["label"])}</a>' for l in site.get("links", []) if l.get("url"))}</footer>
<script src="{up}site.js" defer></script>
</body></html>"""
    if PREVIEW and rel == "index.html":
        doc = doc.split("<head>",1)[1]
        doc = doc.replace('<meta name="viewport" content="width=device-width,initial-scale=1">','<meta name="claude:viewport-fit-sides" content="cover">')
        doc = doc.replace("</head><body>","").replace("</body></html>","")
    p = os.path.join(OUT, rel); os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "w", encoding="utf-8").write(doc)

def share_btn(): return '<button class="share" data-share>Share link</button>'

def own_excerpt(p, n=160):
    """First words of the paper's own text (its abstract or opening), never the AI summary."""
    t = re.sub(r"[*_#>`]", "", p.get("body", ""))
    t = re.sub(r"^\s*(Abstract\s*:?|Introduction)\s*", "", t.strip(), flags=re.I)
    t = re.sub(r"\s+", " ", t).strip()
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + "…"

STRANDS = [("legitimacy", "Legitimacy & authority"), ("norway", "Norway in the world"), ("mind", "Freedom & the mind")]
def paper_item(p, up="", show_course=True):
    sub = f'<span class="sub">{E(p["subtitle"])}</span>' if p.get("subtitle") else ""
    c = courses.get(p.get("course"), {})
    return f'''<li><a href="{up}papers/{p["slug"]}/index.html"><span class="t">{E(p["title"])}</span>{sub}
<span class="meta">{(E(c.get("title","")) + " · ") if show_course else ""}{nice_date(p.get("date"))} · {p["minutes"]} min read</span></a></li>'''

def seminar_item(s, up="", show_course=True):
    c = courses[s["course"]]
    bits = []
    if (s.get("prep") or {}).get("kind") == "exam": bits += ["Exam practice", f'{sum(len(a.get("questions", [])) for a in s["prep"]["exam"]["archetypes"])} questions', "Model answers", "Simulator"]
    elif s.get("prep"): bits += ["Quiz prep", f'{len(s["prep"].get("mcq", []))} questions', "Flashcards", "Mock quiz"]
    if s.get("brief"): bits.append("Brief")
    if s["audio"]: bits.append("Podcast")
    if s["video"]: bits.append("Video")
    if s["images"]: bits.append("Infographic")
    if s.get("quiz") and not s.get("prep"): bits.append("Quiz")
    if s["docs"] and not s.get("brief"): bits.append("Notes")
    return f'''<li><a href="{up}courses/{s["course"]}/{s["slug"]}/index.html"><span class="t">{E(s["title"])}</span>
<span class="meta">{" · ".join(x for x in [E(c["title"]) if show_course else "", (c.get("unit","Week") + " " + str(s["week"])) if s.get("week") else "", day_date(s.get("date")) if s.get("date") else ""] + bits if x)}</span></a></li>'''

# ---------- media processing ----------
def publish_seminar_media(s, dest):
    # Sources are already lean (slim_media); copy bytes as-is so git deduplicates them.
    os.makedirs(dest, exist_ok=True)
    out = {"audio": [], "video": [], "images": [], "pdfs": []}
    for k in ("audio", "images", "video", "pdfs"):
        if k == "audio" and not PODCASTS: continue  # podcasts paused: keep the deploy small (site.yaml podcasts: false)
        if k == "audio" and AUDIO_BASE:  # streamed from R2, not copied into docs/
            for f in s[k]: R2_KEYS.append(f'{s["course"]}/{s["slug"]}/{f}'); out[k].append(f)
            continue
        for f in s[k]: shutil.copy(os.path.join(s["dir"], f), dest); out[k].append(f)
    return out

def audio_duration(path):
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path], capture_output=True, text=True)
        return f"{math.ceil(float(r.stdout.strip())/60)} min"
    except Exception: return ""


# ---------- Classroom v2 blocks ----------
def li(items): return "".join(f"<li>{E(str(x))}</li>" for x in items or [])

def glance_html(s):
    b = s.get("brief") or {}
    if not b: return ""
    concepts = "".join(f'<details class="chip"><summary>{E(k.get("term",""))}</summary><p>{E(k.get("def",""))}{(" <span class=who>— " + E(k["who"]) + "</span>") if k.get("who") else ""}</p></details>' for k in b.get("key_concepts", []))
    cases = "".join(f'<li><b>{E(c.get("name",""))}</b> <span class="who">{E(c.get("reading",""))}</span><br><span class="d">{E(c.get("detail",""))}</span></li>' for c in b.get("cases", []))
    reads = "".join(f'<tr><td class="who">{E(str(r.get("author","")))} ({E(str(r.get("year","")))})</td><td><b>{E(r.get("title",""))}</b>{((" · pp. " if str(r["pages"])[:1].isdigit() else " · ") + E(str(r["pages"]))) if r.get("pages") else ""}<br><span class="d">{E(r.get("one_line",""))}</span></td></tr>' for r in b.get("readings", []))
    arc = s.get("course_arc") or []
    arc_html = ""
    if arc:
        nowi = next((i for i, a in enumerate(arc) if a.get("now")), -1)
        # weeks that already have their own page in this course become links (seminar page preferred over quiz prep)
        pages = {}
        for x in sorted(seminars, key=lambda x: bool(x.get("prep")), reverse=True):
            if x["course"] == s["course"] and x.get("date"): pages[str(x["date"])] = x["slug"]
        dots = ""
        for i, a in enumerate(arc):
            state = "now" if i == nowi else ("past" if nowi >= 0 and i < nowi else "next")
            inner = f'<span class="num">{E(str(a.get("week","")))}</span><span class="tp">{E(str(a.get("topic","")))}</span>'
            slug = pages.get(str(a.get("date", "")))
            if state == "now":
                dots += f'<li class="now" aria-current="page" title="This seminar">{inner}</li>'
            elif slug:
                dots += f'<li class="{state} has"><a href="../{slug}/index.html" title="Open: {E(str(a.get("topic","")))}">{inner}</a></li>'
            else:
                dots += f'<li class="{state}" title="{E(str(a.get("topic","")))}">{inner}</li>'
        arc_html = f'<div class="arc-wrap"><h3>Where this fits in the course</h3>{f"<p>{E(s["context"])}</p>" if s.get("context") else ""}<div class="arc-scroller"><button type="button" class="arc-btn prev" aria-label="Earlier weeks">‹</button><ol class="arc" tabindex="0" aria-label="Course weeks">{dots}</ol><button type="button" class="arc-btn next" aria-label="Later weeks">›</button></div></div>'
    return f"""<section id="step-1" class="step">
<h2><span class="n">1</span> At a glance <span class="hint">30 seconds</span></h2>
<div class="glance">
<div class="g-card"><h3>Key questions</h3><ol>{li(b.get("key_questions"))}</ol></div>
<div class="g-card"><h3>Key concepts</h3><div class="chips">{concepts}</div><p class="hint">Tap a concept for its definition.</p></div>
<div class="g-card"><h3>What you get out of it</h3><ul>{li(b.get("takeaways"))}</ul></div>
<div class="g-card"><h3>Cases and evidence</h3><ul class="cases">{cases}</ul></div>
</div>
{f'<h3>The readings</h3><table class="reads">{reads}</table>' if reads else ""}
{arc_html}
</section>"""

def quiz_html(s):
    q = s.get("quiz") or []
    if not q: return ""
    items = []
    for i, it in enumerate(q, 1):
        if it.get("type") == "mc":
            opts = "".join(f'<button type="button" class="opt" data-ok="{1 if j == it.get("answer") else 0}">{E(str(o))}</button>' for j, o in enumerate(it.get("options", [])))
            items.append(f'<li class="qz mc"><p class="q">{E(it["q"])}</p><div class="opts">{opts}</div><p class="why" hidden>{E(it.get("why",""))}</p></li>')
        else:
            items.append(f'<li class="qz short"><p class="q">{E(it["q"])}</p><textarea rows="3" placeholder="Your answer in two or three sentences"></textarea><button type="button" class="reveal">Show model answer</button><p class="why" hidden>{E(it.get("model",""))}</p></li>')
    n_mc = sum(1 for it in q if it.get("type") == "mc")
    return f"""<section id="step-3" class="step">
<h2><span class="n">3</span> Test your understanding</h2>
<p class="hint">{n_mc} quick questions, then {len(q) - n_mc} to answer in your own words. Nothing is saved or sent.</p>
<ol class="quiz" data-total="{n_mc}">{"".join(items)}</ol>
<p class="score" hidden></p>
</section>"""

def steps_nav(s):
    if not s.get("brief"): return ""
    return """<ol class="steps-nav"><li><a href="#step-1"><b>1</b> Read the brief</a></li><li><a href="#step-2"><b>2</b> """ + ("Listen" if s.get("audio") else "Look") + """</a></li>""" +("""<li><a href="#step-3"><b>3</b> Test yourself</a></li>""" if s.get("quiz") else "") + "</ol>"


# ---------- Classroom quiz-prep edition ----------
PREP_TABS = [("plan", "Plan"), ("map", "Map"), ("tables", "Tables"), ("cards", "Flashcards"), ("practice", "Practice"),
             ("mock", "Mock quiz"), ("explain", "Explain it"), ("traps", "Traps"), ("listen", "Listen & look")]

def prep_html(s, c, media_blocks, docs_html):
    P = s["prep"]; qz = P.get("quiz", {})
    def esc(x): return E(str(x))
    weeks = P.get("weeks", [])
    facts = "".join(f'<div><span class="k">{k}</span><span class="v">{esc(v)}</span></div>' for k, v in
                    [("When", qz.get("when", "")), ("Format", qz.get("format", "")), ("Weight", qz.get("weight", "")), ("Covers", qz.get("scope", ""))])
    SEL = ' aria-selected="true"'
    tabs = "".join(f'<button type="button" role="tab" data-tab="{k}"{SEL if i == 0 else ""}>{v}</button>' for i, (k, v) in enumerate(PREP_TABS))
    plan = "".join(f'<li><b>{esc(p["when"])}</b><span>{esc(p["do"])}</span></li>' for p in P.get("plan", []))
    wk_opts = "".join(f'<button type="button" data-w="{w["n"]}">Week {w["n"]}</button>' for w in weeks)
    wk_opts_p = wk_opts.replace('data-w="1"', 'data-w="1" aria-pressed="true"', 1)
    progress = "".join(f'<div class="pw" data-w="{w["n"]}"><span class="pl">Week {w["n"]} · {esc(w["title"])}</span><span class="bar2"><i></i></span><span class="pn">not started</span></div>' for w in weeks)
    # map
    mp = ""
    for w in weeks:
        rds = ""
        for r in w["readings"]:
            chips = "".join(f'<details class="chip"><summary>{esc(t)}</summary><p>{esc(d)}</p></details>' for t, d in r["concepts"])
            rds += f'<details class="rd"><summary><span class="who">{esc(r["who"])}</span><span class="what">{esc(r["what"])}</span></summary><p class="claim">{esc(r["claim"])}</p><div class="chips">{chips}</div></details>'
        mp += f'<h2 class="wk"><span class="n">{w["n"]}</span> {esc(w["title"])} <span class="hint">{esc(w["date"])}</span></h2>{rds}'
    tbl = ""
    for t in P.get("tables", []):
        head = "".join(f"<th>{esc(h)}</th>" for h in t["head"])
        rows = "".join("<tr>" + "".join(f"<td>{esc(x)}</td>" for x in r) + "</tr>" for r in t["rows"])
        tbl += f'<h3>{esc(t["title"])}</h3><div class="tw"><table class="pt"><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table></div>'
    traps = "".join(f'<li><b>{esc(x["a"])}</b><span>{esc(x["b"])}</span></li>' for x in P.get("traps", []))
    shorts = ""
    for i, q in enumerate(P.get("short", []), 1):
        chk = "".join(f'<li><label><input type="checkbox"> {esc(x)}</label></li>' for x in q.get("check", []))
        shorts += f'<li class="sa" data-w="{q["w"]}"><p class="q"><span class="tag">Week {q["w"]}</span> {esc(q["q"])}</p><textarea rows="5" placeholder="Answer in your own words first — 4 to 6 sentences."></textarea><button type="button" class="reveal2">Show model answer</button><div class="model" hidden><p>{esc(q["model"])}</p><p class="hint">Did your answer…</p><ul class="chk">{chk}</ul></div></li>'
    listen = media_blocks or (P.get("listen_note") and f'<p class="hint">{esc(P["listen_note"])}</p>') or '<p class="hint">The NotebookLM podcasts and infographics for this edition are on their way.</p>'
    data = json.dumps({"mcq": P.get("mcq", []), "cards": P.get("cards", []), "quizdate": qz.get("date", ""), "key": f'prep-{s["course"]}-{s["slug"]}'}, ensure_ascii=False).replace("</", "<\\/")
    return f"""<div class="quizfacts">{facts}<div class="cd"><span class="k">Countdown</span><span class="v" data-countdown></span></div></div>
<nav class="ptabs" role="tablist">{tabs}</nav>
<section class="ptab" id="tab-plan"><h2>Your progress</h2><div class="progress">{progress}</div><p class="hint">Progress is saved in this browser only. Nothing is sent anywhere.</p>
<h2>A plan for the weekend</h2><ol class="plan">{plan}</ol>
<h2>How to use this page</h2><p>Start with the <a href="#map" data-go="map">Map</a> to see each reading's argument and concepts. Lock in the <a href="#tables" data-go="tables">Tables</a> — they carry a large share of the likely questions. Drill <a href="#cards" data-go="cards">Flashcards</a>, then <a href="#practice" data-go="practice">Practice</a> by week (instant feedback and explanations). When you score 80%+ everywhere, sit a <a href="#mock" data-go="mock">Mock quiz</a> under time pressure. <a href="#explain" data-go="explain">Explain it</a> trains the deeper understanding that makes multiple-choice easy; <a href="#traps" data-go="traps">Traps</a> lists the distinctions examiners love.</p></section>
<section class="ptab" id="tab-map" hidden><p class="hint">Tap a reading to open it, then tap a concept for its definition.</p>{mp}</section>
<section class="ptab" id="tab-tables" hidden><p class="hint">Five tables that compress the course. If you can reproduce these from memory, most questions answer themselves.</p>{tbl}</section>
<section class="ptab" id="tab-cards" hidden><div class="filters" data-for="cards"><button type="button" data-w="0" aria-pressed="true">All weeks</button>{wk_opts}<button type="button" data-again>Only 'again'</button><button type="button" data-shuffle>Shuffle</button></div>
<div class="fc" tabindex="0"><div class="fc-in"><div class="fc-f"></div><div class="fc-b"></div></div></div>
<div class="fc-ctl"><button type="button" data-fc="again">Again</button><button type="button" data-fc="flip" class="pri">Flip</button><button type="button" data-fc="got">Got it</button></div><p class="hint fc-n"></p><p class="hint">Keyboard: space flips, ← again, → got it.</p></section>
<section class="ptab" id="tab-practice" hidden><div class="filters" data-for="practice">{wk_opts_p}<button type="button" data-w="0">All weeks</button></div><p class="hint">Pick an answer to see why it is right or wrong. Your score per week feeds the progress bars.</p><ol class="pq-list"></ol><p class="pscore"></p><button type="button" class="pri" data-reset-practice>Reset this set</button></section>
<section class="ptab" id="tab-mock" hidden><div class="mock-start"><p>30 questions drawn at random from all three weeks, 30 minutes, no feedback until you submit — like the real thing.</p><button type="button" class="pri" data-mock-start>Start mock quiz</button></div><div class="mock-result" hidden></div><div class="mock-run" hidden><p class="timer" data-timer></p><ol class="mq-list"></ol><button type="button" class="pri" data-mock-submit>Submit</button></div></section>
<section class="ptab" id="tab-explain" hidden><p class="hint">Write first, then compare. These are the questions behind the multiple-choice items.</p><ol class="sa-list">{shorts}</ol></section>
<section class="ptab" id="tab-traps" hidden><p class="hint">Pairs that look alike and the one-line rule for telling them apart.</p><ul class="traps">{traps}</ul></section>
<section class="ptab" id="tab-listen" hidden>{listen}{docs_html}</section>
<script type="application/json" id="prep-data">{data}</script>"""

# ---------- Classroom exam-practice edition (open questions): prep.yaml with  kind: exam ----------
EXAM_TABS = [("start", "Start"), ("skeletons", "Skeletons"), ("tools", "Tools"), ("worked", "Worked examples"),
             ("bank", "Question bank"), ("sim", "Exam simulator"), ("traps", "Traps"), ("listen", "Listen")]

def exam_html(s, c, media_blocks, docs_html):
    X = s["prep"]["exam"]; A = X["archetypes"]; F = X.get("facts", {})
    def esc(x): return E(str(x))
    def paras(t): return "".join(f"<p>{esc(p.strip())}</p>" for p in re.split(r"\n\s*\n", str(t or "").strip()) if p.strip())
    def md(t): return '<div class="xmd">' + render_md(str(t or "")) + "</div>"
    def chips(terms): return "".join(f"<i>{esc(t)}</i>" for t in terms or [])
    SEL = ' aria-selected="true"'
    tabs = "".join(f'<button type="button" role="tab" data-tab="{k}"{SEL if i == 0 else ""}>{v}</button>' for i, (k, v) in enumerate(EXAM_TABS))
    facts = "".join(f'<div><span class="k">{k}</span><span class="v">{esc(v)}</span></div>' for k, v in
                    [("When", F.get("when", "")), ("Format", F.get("format", "")), ("Covers", F.get("scope", "")), ("Tests", F.get("tests", ""))])
    nq = sum(len(a.get("questions", [])) for a in A)
    jump = lambda pre: '<p class="xjump">' + "".join(f'<a href="#{pre}-{esc(a["id"])}">{esc(a["id"])} · {esc(a["title"])}</a>' for a in A if (pre != "tl" or a.get("tool")) and (pre != "wk" or a.get("worked")) and (pre != "tr" or a.get("traps"))) + "</p>"
    printbtn = '<button type="button" class="reveal2 noprint" data-print>Print this tab</button>'
    # master skeleton
    M = X.get("master") or {}
    master = ""
    if M:
        steps = "".join(f'<li><b>{esc(m["name"])}</b><span class="ask">{esc(m["ask"])}</span><details><summary>Options from the readings</summary><p>{esc(m["options"])}</p><p class="src">{esc(m["source"])}</p></details></li>' for m in M.get("steps", []))
        master = f'<section class="arch"><h2>{esc(M.get("title", "Master skeleton"))}</h2><p class="hook">{esc(M.get("hook", ""))}</p><ul class="moves">{steps}</ul></section>'
    # skeletons / tools / worked / traps per archetype
    sk = tl = wk = tr = ""
    for a in A:
        aid = esc(a["id"]); head = f'<span class="n">{aid}</span> {esc(a["title"])}'
        like = f' <span class="hint">{esc(a["likelihood"])}</span>' if a.get("likelihood") else ""
        moves = "".join(f'<li><b>{esc(m["name"])}</b><span>{esc(m["do"])}</span><span class="terms">{chips(m.get("terms"))}</span><span class="why"><em>Why it earns marks:</em> {esc(m.get("why", ""))}</span><span class="src">{esc(m.get("source", ""))}</span></li>' for m in a["skeleton"]["moves"])
        reads = f'<details><summary>Readings behind this type</summary><ul>{li(a.get("readings"))}</ul></details>' if a.get("readings") else ""
        sk += f'<section class="arch" id="sk-{aid}"><h2>{head}{like}</h2><p class="asks">{esc(a.get("asks", ""))}</p>{f"<p>{esc(a["why_it_matters"])}</p>" if a.get("why_it_matters") else ""}<p class="hook">{esc(a["skeleton"]["hook"])}</p><ul class="moves">{moves}</ul>{reads}</section>'
        if a.get("tool"):
            cards = ""
            for cd in a.get("cards", []):
                proc = "".join(f'<li><b>{esc(p["step"])}</b><span>{esc(p["do"])}</span><span class="terms">{chips(p.get("terms"))}</span><span class="src">{esc(p.get("source", ""))}</span></li>' for p in cd.get("procedure", []))
                cards += (f'<details class="rd xcard"><summary><span class="who">Technique card</span><span class="what">{esc(str(cd["title"]).capitalize())}</span></summary><div class="xin">'
                          f'<h4>Choose it when</h4>{md(cd.get("choose_when"))}<h4>Types</h4>{md(cd.get("types"))}<h4>Procedure</h4><ul class="moves">{proc}</ul>'
                          f'<h4>Biases and remedies</h4>{md(cd.get("biases"))}<h4>Ethics</h4>{md(cd.get("ethics"))}<h4>Examples from the readings</h4>{md(cd.get("example"))}</div></details>')
            tl += f'<section class="arch" id="tl-{aid}"><h2>{head}</h2><h3>{esc(a["tool"]["title"])}</h3>{md(a["tool"]["md"])}{cards}</section>'
        w = a.get("worked")
        if w:
            notes = "".join(f'<li><b>{esc(n["what"])}</b><span>{esc(n["why"])}</span></li>' for n in w.get("notes", []))
            wk += (f'<section class="arch" id="wk-{aid}"><h2>{head}</h2><div class="xprompt">{paras(w["question"])}{f"<blockquote>{paras(w["text"])}</blockquote>" if w.get("text") else ""}</div>'
                   f'<p class="hint">Plan your own answer first. Then open the bare pass, then the top answer, and find the differences yourself before you read the notes.</p>'
                   f'<details class="ans pass"><summary>A bare pass · grade {esc(w.get("pass_grade", "6"))}</summary>{paras(w["pass_answer"])}</details>'
                   f'<details class="ans top"><summary>A top answer · grade {esc(w.get("top_grade", "9"))}</summary>{paras(w["top_answer"])}</details>'
                   f'<details class="ans"><summary>What the top answer does that the pass does not</summary><ul class="traps">{notes}</ul></details></section>')
        if a.get("traps"):
            tr += f'<section class="arch" id="tr-{aid}"><h2>{head}</h2><ul class="traps">' + "".join(f'<li><b>{esc(x["a"])}</b><span>{esc(x["b"])}</span><span class="src">{esc(x.get("source", ""))}</span></li>' for x in a["traps"]) + "</ul></section>"
    plan = "".join(f'<li><b>{esc(p["when"])}</b><span>{esc(p["do"])}</span></li>' for p in X.get("plan", []))
    lo, hi = (X.get("words") or [300, 600])[:2]
    listen = (f'<h2>Audio: the hosts design studies aloud</h2><p class="hint">Paste this prompt into NotebookLM (Audio Overview, customise, long) with all course readings selected. The finished episode appears here when it is uploaded.</p>'
              f'<pre class="prompt-text" id="audio-prompt" style="white-space:pre-wrap;overflow-wrap:anywhere;max-width:100%">{esc(X.get("audio_prompt", "").strip())}</pre><button type="button" class="reveal2" data-copy="#audio-prompt">Copy prompt</button>' if X.get("audio_prompt") else "") + (media_blocks or "")
    qs = [dict(q, arch=a["id"], archTitle=a["title"], hook=a["skeleton"]["hook"]) for a in A for q in a.get("questions", [])]
    data = json.dumps({"qs": qs, "archs": [[a["id"], a["title"]] for a in A if a.get("questions")], "date": X.get("date", ""), "start": X.get("start", "09:00"),
                       "minutes": X.get("minutes", 120), "draw": X.get("draw", 3), "words": [lo, hi], "course": c["title"],
                       "key": f'exam-{s["course"]}-{s["slug"]}'}, ensure_ascii=False).replace("</", "<\\/")
    return f"""<div class="quizfacts">{facts}<div class="cd"><span class="k">Countdown</span><span class="v" data-countdown></span></div></div>
<nav class="ptabs" role="tablist">{tabs}</nav>
<section class="ptab" id="tab-start"><h2>What a top answer does</h2><ol class="topmarks">{li(X.get("top_marks"))}</ol>
<h2>40 minutes per question</h2><ul>{li(X.get("timing"))}</ul>
<h2>How to use this page</h2>{md(X.get("how"))}
<h2>Day by day to the exam</h2><ol class="plan">{plan}</ol>
<h2>Your weak moves</h2><p class="hint">Every time you mark an answer with the rubric, the moves where you lost points are counted here. Saved in this browser only.</p><div class="weak" data-weak></div>
<h2>Your marked answers</h2><div class="xhist" data-hist></div></section>
<section class="ptab" id="tab-skeletons" hidden><p class="hint">One skeleton per question type: the moves of a top answer, in order, with the exact terms and where they come from. Learn the hook, then write the moves from memory. {printbtn}</p>{jump("sk")}{master}{sk}</section>
<section class="ptab" id="tab-tools" hidden><p class="hint">One decision tool per question type. Every row carries its source. {printbtn}</p>{jump("tl")}{tl}</section>
<section class="ptab" id="tab-worked" hidden><p class="hint">One question per type, answered twice with the course's own examples: once for a bare pass, once for top marks.</p>{jump("wk")}{wk}</section>
<section class="ptab" id="tab-bank" hidden><p class="hint">{nq} exam questions on fresh cases. Write your answer first ({lo}–{hi} words), then open the model answer and mark yourself with the rubric.</p><div class="filters" data-for="bank"></div><div class="xq-list"></div></section>
<section class="ptab" id="tab-sim" hidden><div class="sim" data-sim></div></section>
<section class="ptab" id="tab-traps" hidden><p class="hint">Points that are easy to confuse, and the rule that resolves each one.</p>{jump("tr")}{tr}</section>
<section class="ptab" id="tab-listen" hidden>{listen}{docs_html}</section>
<script type="application/json" id="exam-data">{data}</script>"""

# ---------- pages ----------
# papers
for p in papers:
    c = courses.get(p.get("course"), {})
    rel = f"papers/{p['slug']}/index.html"
    og = f"og/paper-{p['slug']}.png"; og_card(os.path.join(OUT, og), c.get("title", "Paper"), p["title"], p.get("subtitle", ""))
    listen = ""
    related = [s for s in seminars if s.get("paper") == p["slug"]]
    if related:
        listen = '<aside class="listen">Also: ' + ", ".join(f'<a href="../../courses/{s["course"]}/{s["slug"]}/index.html">{E(s["title"])}</a>' for s in related) + "</aside>"
    others = [q for q in papers if q["slug"] != p["slug"]][:3]
    body = f'''<article class="paper">
<p class="kicker">{E(c.get("title",""))} · Leiden University · {nice_date(p.get("date"))}</p>
<h1>{E(p["title"])}</h1>{f'<p class="subtitle">{E(p["subtitle"])}</p>' if p.get("subtitle") else ""}
<div class="bar"><span>{p.get("words",0):,} words · {p["minutes"]} min read</span><span class="actions">{share_btn()}{"" if PREVIEW else "<button data-print>Save as PDF</button>"}</span></div>
{listen}
<div class="prose">{render_paper(p["body"])}</div>
</article>
<section class="more"><h2>More papers</h2><ul class="list">{"".join(paper_item(q, "../../") for q in others)}</ul></section>'''
    d = str(p.get("date", ""))[:10].replace("-", "/")
    sch = (f'\n<meta name="citation_title" content="{E(p["title"] + (((" " if p["title"].rstrip()[-1:] in "?!" else ": ") + p["subtitle"]) if p.get("subtitle") else ""))}">'
           f'<meta name="citation_author" content="{E(site.get("citation_author", "Næss, Elias Andreas"))}">'
           + (f'<meta name="citation_publication_date" content="{d}">' if d else "")
           + '<meta name="citation_technical_report_institution" content="Leiden University"><meta name="citation_language" content="en">'
           + (f'<meta name="citation_abstract_html_url" content="{BASE}/papers/{p["slug"]}/">' if BASE else ""))
    page(rel, p["title"], own_excerpt(p, 200), body, og, depth=2, kind="article", head=sch)

# seminars
for s in seminars:
    c = courses[s["course"]]
    dest_rel = f"courses/{s['course']}/{s['slug']}"
    media = publish_seminar_media(s, os.path.join(OUT, dest_rel))
    og = f"og/seminar-{s['course']}-{s['slug']}.png"
    if media["images"]:
        im = Image.open(os.path.join(OUT, dest_rel, media["images"][0])); im = im.convert("RGB")
        ratio = 1200 / 630; w, h = im.size
        if w / h > ratio: nw = int(h * ratio); im = im.crop(((w - nw)//2, 0, (w + nw)//2, h))
        else: nh = int(w / ratio); im = im.crop((0, 0, w, nh))
        os.makedirs(os.path.join(OUT, "og"), exist_ok=True); im.resize((1200, 630)).save(os.path.join(OUT, og), quality=85)
    else:
        og_card(os.path.join(OUT, og), c["title"], s["title"], "Seminar notes")
    blocks = []
    pp = os.path.join(s["dir"], "podcast-prompt.txt")
    ptxt = open(pp, encoding="utf-8").read().strip() if os.path.exists(pp) else ""
    # AI transparency: a small collapsed box under each podcast with the exact prompt given to NotebookLM
    prompt_box = (f'<details class="prompt"><summary>Prompt behind this podcast</summary><div class="prompt-box"><p class="hint">The instructions given to Google NotebookLM, together with this seminar\'s readings{" (the same prompt for both versions)" if len(media["audio"]) > 1 else ""}. Shown as written.</p><pre class="prompt-text" style="white-space:pre-wrap;overflow-wrap:anywhere;max-width:100%">{E(ptxt)}</pre></div></details>') if ptxt else ""
    for a in media["audio"]:
        dur = audio_duration(os.path.join(s["dir"], a)) if os.path.exists(os.path.join(s["dir"], a)) else (f'{(s.get("r2_audio") or {}).get(a)} min' if (s.get("r2_audio") or {}).get(a) else "")
        a_src = f'{AUDIO_BASE}/{s["course"]}/{s["slug"]}/{a}' if AUDIO_BASE else a
        stem = os.path.splitext(a)[0].lower()
        custom = (s.get("labels") or {}).get(stem)
        label = custom or {"deep-dive-long": "Deep-dive podcast · long version", "deep-dive-standard": "Deep-dive podcast · standard version"}.get(stem, "Deep-dive podcast" if len(media["audio"]) == 1 else stem.replace("-", " ").capitalize())
        blocks.append(f'<figure class="media audio"><figcaption>🎧 {label}{(" · " + dur) if dur else ""}</figcaption><audio controls preload="metadata" src="{a_src}"></audio>{"" if PREVIEW else f'<a class="dl" href="{a_src}" download>Download</a>'}{prompt_box}</figure>')
    if not PODCASTS and s["audio"]:
        n_a = len(s["audio"])
        blocks.append(f'<figure class="media audio"><figcaption>🎧 {n_a} deep-dive podcast{"s" if n_a != 1 else ""} for this seminar</figcaption><p class="hint">The podcasts are moving to faster hosting and will be back here shortly.</p></figure>')
    for v in media["video"]:
        blocks.append(f'<figure class="media"><figcaption>Video overview</figcaption><video controls preload="metadata" src="{v}"></video></figure>')
    for i in media["images"]:
        n_img = len(media["images"]); idx = media["images"].index(i) + 1
        cap = os.path.splitext(i)[0].replace("-", " ").capitalize() if not i.startswith("infographic") else ("Infographic" + (f" {idx} of {n_img}" if n_img > 1 else ""))
        note = (s.get("image_notes") or {}).get(os.path.splitext(i)[0])
        note_html = f'<p class="hint"><strong>Note:</strong> {E(note)}</p>' if note else ""
        blocks.append(f'<figure class="media img"><a href="{i}" target="_blank" rel="noopener"><img src="{i}" alt="{E(s["title"])} — {E(cap)}" loading="lazy"></a><figcaption>{E(cap)} · tap to open full size</figcaption>{note_html}</figure>')
    docs = "".join(f'<section class="prose notes">{render_md(open(os.path.join(s["dir"], d), encoding="utf-8").read())}</section>' for d in s["docs"])
    pdfs = "".join(f'<li><a href="{f}">{E(os.path.splitext(f)[0].replace("-", " ").title())} (PDF)</a></li>' for f in media["pdfs"])
    extra = []
    if s.get("notebooklm"): extra.append(f'<li><a href="{E(s["notebooklm"])}">Open the NotebookLM notebook</a></li>')
    if s.get("paper"):
        pp = next((q for q in papers if q["slug"] == s["paper"]), None)
        if pp: extra.append(f'<li><a href="../../../papers/{pp["slug"]}/index.html">Read my paper: {E(pp["title"])}</a></li>')
    links = (pdfs + "".join(extra))
    listen = "".join(blocks)
    if s.get("brief"):
        step2 = "Listen and look" if (media["audio"] or s["audio"]) else "Look"
        hint2 = '<p class="hint">Two takes on the same readings: pick the length that fits your commute.</p>' if len(media["audio"]) > 1 else ""
        listen = f'<section id="step-2" class="step"><h2><span class="n">2</span> {step2}</h2>{hint2}{listen}</section>'
    if (s.get("prep") or {}).get("kind") == "exam":
        body = f'''<article class="seminar prep exam">
<p class="kicker"><a href="../../../classroom/index.html">The Classroom</a> · <a href="../index.html">{E(c["title"])}</a> · Exam practice{(" · " + day_date(s.get("date"))) if s.get("date") else ""}</p>
<h1>{E(s["title"])}</h1>{f'<p class="lead">{E(s["summary"])}</p>' if s.get("summary") else ""}
<div class="bar"><span>Exam practice · open questions</span><span class="actions">{share_btn()}</span></div>
{exam_html(s, c, "".join(blocks), "")}
<p class="credit">Skeletons, tools, questions and model answers are written with Claude from the course readings and checked against them page by page; they are my own study material, not the examiner's. The real exam questions will differ. AI-generated material can contain mistakes: check anything important against the original texts. Not affiliated with the course.</p>
</article>'''
        page(f"{dest_rel}/index.html", s["title"], s.get("summary") or "Exam practice", body, og, depth=3, kind="article")
        continue
    if s.get("prep"):
        docs_html = "".join(f'<details class="nlm"><summary>NotebookLM study guide · tap to open</summary><section class="prose notes">{render_md(open(os.path.join(s["dir"], d), encoding="utf-8").read())}</section></details>' for d in s["docs"])
        body = f'''<article class="seminar prep">
<p class="kicker"><a href="../../../classroom/index.html">The Classroom</a> · <a href="../index.html">{E(c["title"])}</a> · Quiz prep{(" · " + day_date(s.get("date"))) if s.get("date") else ""}</p>
<h1>{E(s["title"])}</h1>{f'<p class="lead">{E(s["summary"])}</p>' if s.get("summary") else ""}
<div class="bar"><span>Quiz prep · Weeks 1–3</span><span class="actions">{share_btn()}</span></div>
{prep_html(s, c, "".join(blocks), docs_html)}
<p class="credit">Practice questions, flashcards, map and tables are written with Claude from the readings and syllabus; podcasts, infographics and the study guide are generated with Google NotebookLM. Everything is checked against the readings and curated by me. Study material only — not affiliated with the course.</p>
</article>'''
        page(f"{dest_rel}/index.html", s["title"], s.get("summary") or "Quiz prep", body, og, depth=3, kind="article")
        continue
    body = f'''<article class="seminar">
<p class="kicker"><a href="../../../classroom/index.html">The Classroom</a> · <a href="../index.html">{E(c["title"])}</a>{(" · " + c.get("unit","Week") + " " + str(s["week"])) if s.get("week") else ""}{(" · " + day_date(s.get("date"))) if s.get("date") else ""}</p>
<h1>{E(s["title"])}</h1>{f'<p class="lead">{E(s["summary"])}</p>' if s.get("summary") else ""}
<div class="bar"><span>Seminar materials</span><span class="actions">{share_btn()}</span></div>
{steps_nav(s)}
{glance_html(s)}
{listen}
{quiz_html(s)}
{"" if s.get("brief") else (f'<div class="prose notes">{render_md(s["notes"])}</div>' if s["notes"] else "")}
{docs}
{f'<h2>Links</h2><ul class="links">{links}</ul>' if links else ""}
<p class="credit">Podcasts and infographics are generated with Google NotebookLM from the course readings; the brief and quiz are drafted with Claude from the readings and syllabus. I curate what goes up, but AI-generated material can contain mistakes. Use these pages alongside the readings and seminars, and check anything important against the original texts.</p>
</article>'''
    page(f"{dest_rel}/index.html", s["title"], s.get("summary") or f"Seminar materials for {c['title']}", body, og, depth=3, kind="article")

# courses
live_courses = [c for c in courses.values() if c["papers"] or c["seminars"]]
def term_key(c):
    season, year = c["term"].split()[:2]; return (int(year), 1 if season == "Fall" else 0)
live_courses.sort(key=term_key, reverse=True)
for c in live_courses:
    og = f"og/course-{c['slug']}.png"; og_card(os.path.join(OUT, og), c["term"] + " · Leiden University", c["title"], c.get("summary", ""))
    body = f'''<article class="course">
<p class="kicker">{E(c["term"])} · Leiden University</p><h1>{E(c["title"])}</h1><p class="lead">{E(c.get("summary",""))}</p>
<div class="bar"><span>{" · ".join(x for x in [f'{len(c["seminars"])} seminar' + ('s' if len(c["seminars"])!=1 else '') if c["seminars"] else "", f'{len(c["papers"])} paper' + ('s' if len(c["papers"])!=1 else '') if c["papers"] else ""] if x)}</span><span class="actions">{share_btn()}</span></div>
{f'<h2>Seminar materials</h2><ul class="list">{"".join(seminar_item(s, "../../", show_course=False) for s in c["seminars"])}</ul>' if c["seminars"] else ""}
{f'<h2>My papers</h2><ul class="list">{"".join(paper_item(p, "../../", show_course=False) for p in c["papers"])}</ul>' if c["papers"] else ""}
</article>'''
    page(f"courses/{c['slug']}/index.html", c["title"], c.get("summary", ""), body, og, depth=2)

# classroom
by_course = [c for c in live_courses if c["seminars"]]
cl_body = '<article class="course"><p class="kicker">Leiden University · Seminar companions</p><h1>The Classroom</h1><p class="lead">One page per seminar: what the readings ask, the key concepts and cases, two podcast takes, and a short quiz to check you got it. Read, listen, test.</p>'
for c in by_course:
    cl_body += f'<h2>{E(c["title"])}</h2><ul class="list">{"".join(seminar_item(x, "../", show_course=False) for x in sorted(c["seminars"], key=lambda x: str(x.get("date","")), reverse=True))}</ul>'
cl_body += "</article>"
og_card(os.path.join(OUT, "og/classroom.png"), "Leiden University", "The Classroom", "Seminar briefs, podcasts and quizzes")
page("classroom/index.html", "The Classroom", "Seminar briefs, podcasts and quizzes for Leiden courses.", cl_body, "og/classroom.png", depth=1)

# home
og_card(os.path.join(OUT, "og/home.png"), "Scholarship", site["name"], site.get("tagline", ""))
strand_html = ""
for key, label in STRANDS:
    items = [p for p in papers if p.get("strand") == key]
    if items: strand_html += f'<h3>{label}</h3><ul class="list">{"".join(paper_item(p) for p in items)}</ul>'
featured = [p for p in papers if p.get("featured")]
course_html = "".join(f'''<li><a href="courses/{c["slug"]}/index.html"><span class="t">{E(c["title"])}</span><span class="meta">{E(c["term"])}{(" · " + str(len(c["papers"])) + (" papers" if len(c["papers"])!=1 else " paper")) if c["papers"] else ""}{(" · " + str(len(c["seminars"])) + (" seminars" if len(c["seminars"])!=1 else " seminar")) if c["seminars"] else ""}</span></a></li>''' for c in live_courses)
links = " · ".join(f'<a href="{E(l["url"])}">{E(l["label"])}</a>' for l in site.get("links", []) if l.get("url"))
body = f'''<section class="intro">
<h1>{E(site["name"])}</h1><p class="tagline">{E(site.get("tagline",""))}</p>
</section>
{f'<section id="seminars"><h2>The Classroom <a class="more-link" href="classroom/index.html">All seminars →</a></h2><p class="section-lede">A companion page for each seminar: a brief of the readings, two podcast takes and a short quiz.</p><ul class="list">{"".join(seminar_item(s) for s in seminars[:6])}</ul></section>' if seminars else ""}
<section id="featured"><h2>Selected papers</h2><div class="cards">{"".join(f"""<a class="card" href="papers/{p['slug']}/index.html"><span class="k">{E(courses.get(p['course'],{}).get('title',''))}</span><span class="t">{E(p['title'])}</span><span class="s">{E(own_excerpt(p, 150))}</span></a>""" for p in featured)}</div></section>
<section id="papers"><h2>All papers</h2>{strand_html}</section>
<section id="courses"><h2>Courses</h2><ul class="list">{course_html}</ul></section>
<section id="about" class="about"><h2>About</h2><p class="bio">{E(site.get("bio",""))}</p>{f'<p class="links">{links}</p>' if links else ""}</section>'''
page("index.html", site["name"], site.get("tagline", ""), body, "og/home.png", depth=0)

# 404
page("404.html", "Not found", "Page not found", f'<article><h1>Not here</h1><p class="lead">This page has moved or never existed. <a href="{(BASE + "/") if BASE else "index.html"}">Go to the home page</a>.</p></article>')
# sitemap.xml + robots.txt (search engines)
if BASE and not PREVIEW:
    today = datetime.date.today().isoformat()
    def loc(r): return f"{BASE}/" if r == "index.html" else f"{BASE}/{r[:-len('index.html')] if r.endswith('/index.html') else r}"
    sm = "".join(f"<url><loc>{E(loc(r))}</loc><lastmod>{today}</lastmod></url>" for r in sorted(set(SITEMAP)))
    open(os.path.join(OUT, "sitemap.xml"), "w", encoding="utf-8").write(f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{sm}</urlset>\n')
    open(os.path.join(OUT, "robots.txt"), "w", encoding="utf-8").write(f"User-agent: *\nAllow: /\nSitemap: {BASE}/sitemap.xml\n")
print(f"Built {len(papers)} papers, {len(seminars)} seminar pages, {len(live_courses)} courses → docs/")
if R2_KEYS:
    print(f"Audio streams from {AUDIO_BASE} — make sure these are uploaded to R2 (same paths):")
    for k in R2_KEYS: print("  " + k)
