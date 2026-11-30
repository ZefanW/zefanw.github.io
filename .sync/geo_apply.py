#!/usr/bin/env python3
"""Apply the SEO/GEO/AEO additions to the synced homepage.

Run from anywhere after each homepage sync:

    python3 .sync/geo_apply.py

The script is idempotent and changes nothing visible on the page. It:
- sets a descriptive <title> and meta description;
- adds canonical, Open Graph / Twitter tags, rel="me" profile links and an
  optional Search Console verification tag between <!-- geo:head --> markers;
- adds one JSON-LD @graph (ProfilePage, Person, and each paper on the page);
- writes avatar.jpg (the sidebar photo, for previews and the Person image),
  robots.txt, sitemap.xml and llms.txt at the domain root.

Papers, topics and the bio are read from the page itself, so a new paper on
the page shows up in the JSON-LD and llms.txt on the next run.
.sync/state.json is left alone: it records what the sync pipeline pushed.
"""
import base64
import html
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
HOME = "https://zefanw.github.io/"
PID = HOME + "#person"

# Paste the content value of Search Console's HTML-tag verification here.
GOOGLE_SITE_VERIFICATION = ""

TITLE = "Zefan Wang (王泽凡) | PhD student, Tsinghua University"
DESCRIPTION = (
    "Zefan Wang (王泽凡), PhD student at Tsinghua University and research intern at "
    "Tencent Hunyuan, working on embodied agents driven by frontier models. Selected work: "
    "JustRUA, PRIME, DRIFT, AutoTriton, MiniCPM-V 4.5 and RCAgent."
)
SAME_AS = [
    "https://scholar.google.com/citations?user=TGTAeiQAAAAJ",
    "https://github.com/ZefanW",
    "https://x.com/zefan_wang_ai",
]
# Extra pages under this domain that are not covered by their own sitemap.
EXTRA_PAGES = []
# Sitemaps of project pages that keep their own.
EXTRA_SITEMAPS = [HOME + "JustRUA/sitemap.xml", HOME + "DRIFT/sitemap.xml"]

MONTHS = {m: i for i, m in enumerate(
    ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}


def text(s, md=False):
    """HTML fragment to plain text; with md=True keep links and strike-through as markdown."""
    if md:
        s = re.sub(r'<a [^>]*href="([^"]+)"[^>]*>([\s\S]*?)</a>', lambda m: f"[{m.group(2)}]({m.group(1)})", s)
        s = re.sub(r"<(s|del)>([\s\S]*?)</\1>", r"~~\2~~", s)
    s = re.sub(r"<[^>]+>", "", s)
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def parse(doc):
    body = re.sub(r"<script[\s\S]*?</script>", "", doc[doc.find("<body"):])
    bio = re.search(r'<div class="bio">([\s\S]*?)</div>', body)
    bio_paras = re.findall(r"<p>([\s\S]*?)</p>", bio.group(1)) if bio else []
    topics = []
    for art in re.findall(r'<article class="topic">([\s\S]*?)</article>', body):
        name = text(re.search(r"<h3>([\s\S]*?)</h3>", art).group(1))
        why = re.search(r'<p class="why"><span class="lab">([\s\S]*?)</span>([\s\S]*?)</p>', art)
        papers = []
        for blk in re.split(r'<div class="paper">', art)[1:]:
            h4 = re.search(r'<h4>\s*<a href="([^"]+)">([\s\S]*?)</a>\s*</h4>', blk)
            meta = re.search(r'<p class="meta">([\s\S]*?)</p>', blk)
            desc = re.search(r'</p>\s*<p>([\s\S]*?)</p>', blk)
            venues = [text(v) for v in re.findall(r"<span>([\s\S]*?)</span>", meta.group(1))] if meta else []
            links = re.findall(r'<a href="([^"]+)">([\s\S]*?)</a>', meta.group(1)) if meta else []
            papers.append(dict(url=h4.group(1), title=text(h4.group(2)), venues=venues,
                               links=[(text(t), u) for u, t in links], desc=text(desc.group(1)) if desc else ""))
        topics.append(dict(name=name, bet=text(why.group(1)) if why else "",
                           why_md=text(why.group(2), md=True) if why else "", papers=papers))
    return bio_paras, topics


def iso_month(venue):
    m = re.search(r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w* (\d{4})", venue)
    if m:
        return f"{m.group(2)}-{MONTHS[m.group(1)]:02d}"
    y = re.search(r"\b(19|20)\d{2}\b", venue)
    return y.group(0) if y else None


def graph(topics, modified):
    person = {
        "@type": "Person", "@id": PID, "name": "Zefan Wang",
        "alternateName": ["王泽凡", "Wang Zefan"], "givenName": "Zefan", "familyName": "Wang",
        "url": HOME, "image": HOME + "avatar.jpg", "jobTitle": "PhD student",
        "description": "Zefan Wang (王泽凡) is a PhD student at Tsinghua University and a research intern "
                       "at Tencent Hunyuan, working on embodied agents driven by frontier models.",
        "affiliation": [
            {"@type": "CollegeOrUniversity", "name": "Tsinghua University",
             "sameAs": "https://en.wikipedia.org/wiki/Tsinghua_University"},
            {"@type": "Organization", "name": "Tencent Hunyuan",
             "parentOrganization": {"@type": "Organization", "name": "Tencent",
                                    "sameAs": "https://en.wikipedia.org/wiki/Tencent"}},
        ],
        "knowsAbout": [t["name"] for t in topics] + ["robot-use agents", "reinforcement learning", "large language models"],
        "sameAs": SAME_AS,
    }
    works = []
    for t in topics:
        for p in t["papers"]:
            w = {"@type": "ScholarlyArticle", "@id": p["url"], "name": p["title"], "url": p["url"],
                 "author": {"@id": PID}, "about": t["name"]}
            date = next((iso_month(v) for v in p["venues"] if iso_month(v)), None)
            if date:
                w["datePublished"] = date
            pages = [u for label, u in p["links"] if label.lower().startswith("project")]
            if pages:
                w["mainEntityOfPage"] = pages[0]
            works.append(w)
    page = {"@type": "ProfilePage", "@id": HOME, "url": HOME, "name": TITLE, "inLanguage": "en",
            "dateModified": modified, "mainEntity": {"@id": PID}}
    return {"@context": "https://schema.org", "@graph": [page, person] + works}


def put_block(doc, name, body, anchor):
    pat = re.compile(re.escape(f"<!-- geo:{name} -->") + r"[\s\S]*?" + re.escape(f"<!-- /geo:{name} -->"))
    new = f"<!-- geo:{name} -->{body}<!-- /geo:{name} -->"
    if pat.search(doc):
        return pat.sub(lambda m: new, doc, count=1)
    i = doc.find(anchor)
    if i < 0:
        sys.exit(f"anchor not found: {anchor[:60]!r}")
    i += len(anchor)
    return doc[:i] + "\n" + new + doc[i:]


def write_if_changed(path, data):
    data = data.encode("utf-8") if isinstance(data, str) else data
    if not path.exists() or path.read_bytes() != data:
        path.write_bytes(data)


def main():
    path = ROOT / "index.html"
    doc = path.read_text(encoding="utf-8")
    state = json.loads((ROOT / ".sync" / "state.json").read_text(encoding="utf-8"))
    modified = state.get("synced_at", "")[:10] or None
    bio, topics = parse(doc)
    if not topics:
        sys.exit("no research topics found; the page layout may have changed")

    doc = re.sub(r"<title>[^<]*</title>", lambda m: f"<title>{html.escape(TITLE, quote=False)}</title>", doc, count=1)
    doc = re.sub(r'<meta name="description" content="[^"]*">',
                 lambda m: f'<meta name="description" content="{html.escape(DESCRIPTION)}">', doc, count=1)

    esc = lambda s: html.escape(s)
    head = [
        f'<link rel="canonical" href="{HOME}">',
        '<meta name="robots" content="index,follow,max-snippet:-1,max-image-preview:large">',
        '<meta name="author" content="Zefan Wang">',
        '<meta property="og:type" content="profile">',
        '<meta property="profile:first_name" content="Zefan">',
        '<meta property="profile:last_name" content="Wang">',
        f'<meta property="og:title" content="{esc("Zefan Wang (王泽凡)")}">',
        f'<meta property="og:description" content="{esc(DESCRIPTION)}">',
        f'<meta property="og:url" content="{HOME}">',
        f'<meta property="og:image" content="{HOME}avatar.jpg">',
        '<meta property="og:image:width" content="320">',
        '<meta property="og:image:height" content="320">',
        '<meta property="og:image:alt" content="Zefan Wang">',
        '<meta name="twitter:card" content="summary">',
        '<meta name="twitter:creator" content="@zefan_wang_ai">',
        *[f'<link rel="me" href="{u}">' for u in SAME_AS],
        f'<link rel="alternate" type="text/markdown" title="Zefan Wang for language models" href="{HOME}llms.txt">',
    ]
    if GOOGLE_SITE_VERIFICATION:
        head.append(f'<meta name="google-site-verification" content="{esc(GOOGLE_SITE_VERIFICATION)}">')
    ld = json.dumps(graph(topics, modified), ensure_ascii=False, separators=(",", ":"))
    head.append(f'<script type="application/ld+json">{ld}</script>')
    doc = put_block(doc, "head", "\n" + "\n".join(head) + "\n", re.search(r'<meta name="description"[^>]*>', doc).group(0))
    path.write_text(doc, encoding="utf-8")

    photo = re.search(r'<div class="photo"><img src="data:image/jpeg;base64,([^"]+)"', doc)
    if photo:
        write_if_changed(ROOT / "avatar.jpg", base64.b64decode(photo.group(1)))

    sitemaps = [HOME + "sitemap.xml"] + EXTRA_SITEMAPS
    write_if_changed(ROOT / "robots.txt",
                     "User-agent: *\nAllow: /\n\n" + "".join(f"Sitemap: {u}\n" for u in sitemaps))

    urls = [f"  <url>\n    <loc>{HOME}</loc>\n" + (f"    <lastmod>{modified}</lastmod>\n" if modified else "")
            + f"    <image:image><image:loc>{HOME}avatar.jpg</image:loc></image:image>\n  </url>\n"]
    urls += [f"  <url>\n    <loc>{u}</loc>\n  </url>\n" for u in EXTRA_PAGES]
    write_if_changed(ROOT / "sitemap.xml",
                     '<?xml version="1.0" encoding="UTF-8"?>\n'
                     '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
                     'xmlns:image="http://www.google.com/schemas/sitemap-image/1.1">\n'
                     + "".join(urls) + "</urlset>\n")

    lines = [
        "# Zefan Wang (王泽凡)", "",
        "> Zefan Wang (王泽凡) is a PhD student at Tsinghua University and a research intern at "
        "Tencent Hunyuan, working on embodied agents driven by frontier models.", "",
        "Homepage: " + HOME,
        "Google Scholar: " + SAME_AS[0],
        "GitHub: " + SAME_AS[1],
        "X: " + SAME_AS[2],
        "Email: zefan.wang.thu@gmail.com", "",
        "## About", "",
        "In Zefan Wang's own words, from the homepage:", "",
        *[text(p, md=True) + "\n" for p in bio],
        "## Research topics and selected work", "",
        "Each topic opens with the bet made going in. Struck-through text (~~like this~~) marks a call "
        "that turned out wrong. Paper descriptions are first-person, from the homepage.", "",
    ]
    for t in topics:
        lines += [f"### {t['name']}", "", f"{t['bet']}: {t['why_md']}", ""]
        for p in t["papers"]:
            extra = "".join(f", [{label}]({u})" for label, u in p["links"])
            lines.append(f"- [{p['title']}]({p['url']}) ({'; '.join(p['venues'])}{extra}). {p['desc']}")
        lines.append("")
    write_if_changed(ROOT / "llms.txt", "\n".join(lines).rstrip() + "\n")
    print("applied: index.html, avatar.jpg, robots.txt, sitemap.xml, llms.txt")


if __name__ == "__main__":
    main()
