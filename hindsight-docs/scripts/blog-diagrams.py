"""Static blog diagrams, drawn as plain SVG in the style described in hindsight-docs/DESIGN.md.

    python3 hindsight-docs/scripts/blog-diagrams.py

Writes <name>.svg and <name>-dark.svg into static/img/blog/ for every diagram below. The fonts
(Inter, JetBrains Mono) are fetched from Google Fonts, cut down to the characters each image
uses, and embedded, so the image looks the same as the page around it.
"""

import base64
import random
import urllib.parse
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "static" / "img" / "blog"

SANS = "Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"
MONO = "'JetBrains Mono', ui-monospace, 'SF Mono', Menlo, Consolas, monospace"
FACES = [("Inter", 400), ("Inter", 600), ("JetBrains Mono", 600)]
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"

PALETTE = {
    False: dict(panel="#ffffff", border="#e4e4e7", text="#18181b", muted="#71717a", faint="#a1a1aa",
                line="#d4d4d8", cell=["#e4e4e7", "#d4d4d8", "#c4c4c8"], card="#f4f4f5",
                accent="#0074d9", accent_soft="#e6f3ff"),
    True: dict(panel="#111113", border="#27272a", text="#e4e4e7", muted="#a1a1aa", faint="#71717a",
               line="#3f3f46", cell=["#27272a", "#3a3a40", "#4a4a52"], card="#1a1a1d",
               accent="#3396e8", accent_soft="#0b2338"),
}


def _font_css(chars: str) -> str:
    text = urllib.parse.quote("".join(sorted(set(chars))))
    rules = []
    for family, weight in FACES:
        css_url = f"https://fonts.googleapis.com/css2?family={family.replace(' ', '+')}:wght@{weight}&text={text}"
        css = urllib.request.urlopen(urllib.request.Request(css_url, headers={"User-Agent": UA})).read().decode()
        font_url = css.split("url(")[1].split(")")[0]
        data = urllib.request.urlopen(urllib.request.Request(font_url, headers={"User-Agent": UA})).read()
        rules.append(f"@font-face{{font-family:'{family}';font-weight:{weight};"
                     f"src:url(data:font/woff2;base64,{base64.b64encode(data).decode()}) format('woff2')}}")
    return "".join(rules)


class Canvas:
    """One image: crisp 1px lines, square corners, one accent color."""

    def __init__(self, w: int, h: int, dark: bool):
        self.w, self.h, self.c, self.parts, self.chars = w, h, PALETTE[dark], [], ""

    def text(self, x, y, s, size=12, fill=None, weight=400, anchor="start", mono=False, spacing=0.0):
        self.chars += s
        self.parts.append(
            f'<text x="{x}" y="{y}" font-family="{MONO if mono else SANS}" font-size="{size}" '
            f'font-weight="{600 if mono else weight}" letter-spacing="{spacing}" text-anchor="{anchor}" '
            f'fill="{fill or self.c["text"]}">{s}</text>')

    def label(self, x, y, name, note):
        """Section label: MONO CAPS name, then a quiet note."""
        self.text(x, y, name, 11, self.c["muted"], mono=True, spacing=1)
        self.text(x + 10 + len(name) * 7.7, y, note, 12, self.c["faint"])

    def rect(self, x, y, w, h, fill="none", stroke=None, opacity=1.0):
        s = f' stroke="{stroke}"' if stroke else ""
        o = f' opacity="{opacity}"' if opacity != 1 else ""
        self.parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}"{s}{o}/>')

    def box(self, x, y, w, h, fill=None, stroke=None):
        """A 1px outlined box, aligned to the pixel grid."""
        self.rect(x + .5, y + .5, w, h, fill or self.c["panel"], stroke or self.c["border"])

    def path(self, d, color=None):
        self.parts.append(f'<path d="{d}" fill="none" stroke="{color or self.c["line"]}" stroke-width="1"/>')

    def arrow_down(self, x, y, color=None):
        self.path(f"M{x-4} {y-6} L{x} {y} L{x+4} {y-6}", color or self.c["accent"])

    def arrow_right(self, x, y, color=None):
        self.path(f"M{x-6} {y-4} L{x} {y} L{x-6} {y+4}", color or self.c["accent"])

    def svg(self) -> str:
        return "\n".join([
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" height="{self.h}">',
            f"<style>{_font_css(self.chars)}</style>",
            f'<rect width="{self.w}" height="{self.h}" fill="{self.c["panel"]}"/>',
            *self.parts,
            f'<rect x=".5" y=".5" width="{self.w-1}" height="{self.h-1}" fill="none" stroke="{self.c["border"]}"/>',
            "</svg>"])


def agent_card(k: Canvas, x, y, w, lines, footer):
    c = k.c
    inner = 20 * len(lines) + 20
    h = 42 + inner + 40
    k.box(x, y, w, h)
    k.rect(x + 16, y + 17, 10, 10, c["text"])
    k.text(x + 34, y + 26, "Agent", 13, weight=600)
    k.rect(x + 12, y + 42, w - 24, inner, c["card"])
    for i, s in enumerate(lines):
        k.text(x + 24, y + 64 + 20 * i, s, 13)
    k.text(x + 16, y + h - 14, footer, 11, c["faint"], mono=True)
    return h


def sessions_layers(dark: bool) -> str:
    """Sessions sit on documents; learning is built from documents."""
    k = Canvas(1000, 560, dark)
    c, mx, mw = k.c, 330, 420
    ax, ay, aw = 40, 196, 220
    ah = agent_card(k, ax, ay, aw, ["Half cents round the", "wrong way."], "session chat-42")

    # sessions: every turn as a cell
    sy, cols, rows, cs, gap = 70, 30, 5, 10, 4
    k.label(mx, sy - 14, "SESSIONS", "every turn, as it arrived")
    rnd = random.Random(7)
    hits = {(4, 2), (17, 1), (23, 3)}
    for r in range(rows):
        for col in range(cols):
            x, y = mx + col * (cs + gap), sy + r * (cs + gap)
            if (col, r) in hits:
                fill = c["accent"]
            elif r == rows - 1 and col >= cols - 10:
                fill = c["accent_soft"]
            else:
                fill = c["cell"][rnd.randrange(3)]
            k.rect(x, y, cs, cs, fill)
    for col, r in hits:
        k.rect(mx + col * (cs + gap) - 3.5, sy + r * (cs + gap) - 3.5, cs + 6, cs + 6, stroke=c["accent"])
    bx0, bx1, by = mx + 20 * (cs + gap), mx + 30 * (cs + gap) - gap, sy + rows * (cs + gap) + 4
    k.path(f"M{bx0+.5} {by} V{by+6.5} H{bx1+.5} V{by}", c["accent"])

    # agent -> sessions
    k.path(f"M{ax+aw+1} {ay+70.5} H300.5 V{sy+34.5} H{mx-6}", c["accent"])
    k.arrow_right(mx - 5, sy + 34.5)
    k.text(308, sy + 110, "append", 11, c["accent"], mono=True)

    # documents: full text, a block per save
    dy, cw, ch, n = 236, 64, 76, 6
    k.label(mx, dy - 14, "DOCUMENTS", "full text, the foundation")
    gapc = (mw - n * cw) / (n - 1)
    for i in range(n):
        x, latest = mx + i * (cw + gapc), i == n - 1
        k.box(x, dy, cw, ch, c["accent_soft"] if latest else c["card"], c["accent"] if latest else c["border"])
        for j in range(5):
            lw = cw - 20 - (rnd.randrange(3) * 8 if j else 0)
            k.rect(x + 10, dy + 16 + j * 11, lw, 3, c["accent"] if latest else c["line"], 0.55 if latest else 1)
    cx = mx + (n - 1) * (cw + gapc) + cw / 2
    mid = (bx0 + bx1) / 2
    k.path(f"M{mid+.5} {by+7} V{dy-34.5} H{cx+.5:.1f} V{dy-6}", c["accent"])
    k.arrow_down(cx + .5, dy - 5)
    k.text(mid - 8, dy - 40, "every 10 turns, and when quiet", 11, c["accent"], anchor="end", mono=True)

    # learning
    ly = 400
    k.label(mx, ly - 14, "LEARNING", "built from documents")
    for i, (kind, s) in enumerate([("fact", "Half cents round down in payroll"),
                                   ("observation", "Rounding rules live in pay/rounding.py"),
                                   ("mental model", "Payroll conventions")]):
        y, new = ly + i * 38, i == 0
        k.box(mx, y, mw, 30, stroke=c["accent"] if new else c["border"])
        k.text(mx + 12, y + 19.5, kind.upper(), 10, c["accent"] if new else c["faint"], mono=True, spacing=0.8)
        k.text(mx + 120, y + 20, s, 12.5)
    k.path(f"M{cx+.5:.1f} {dy+ch+1} V{ly-6}", c["accent"])
    k.arrow_down(cx + .5, ly - 5)
    k.text(cx - 10, dy + ch + 36, "extraction (LLM)", 11, c["accent"], anchor="end", mono=True)

    # reads
    rx = mx + mw + 50
    for y0, head, sub, tag in [(sy + 34, "Search", "BM25 over the turns", "NO LLM"),
                               (ly + 49, "Recall · reflect", "what was learned", "LLM AT WRITE TIME")]:
        k.path(f"M{mx+mw+8} {y0+.5} H{rx-10}")
        k.text(rx, y0 - 8, head, 14, weight=600)
        k.text(rx, y0 + 12, sub, 12, c["muted"])
        k.text(rx, y0 + 34, tag, 10, c["accent"], mono=True, spacing=0.8)
    return k.svg()


def sessions_flow(dark: bool) -> str:
    """How a session works: appends land as turns, saves go out in batches."""
    k = Canvas(1000, 470, dark)
    c = k.c
    ax, ay, aw = 40, 60, 250
    agent_card(k, ax, ay, aw, ["id 41  user", "id 42  assistant", "id 43  tool: edit_file", "id 42  retried"],
               "returns in milliseconds")
    # the retried message is skipped
    k.path(f"M{ax+22} {ay+120.5} H{ax+132}", c["muted"])
    k.text(ax + 144, ay + 125, "stored once", 11, c["accent"], mono=True)

    # session timeline
    tx, ty, cs, gap = 360, 92, 12, 4
    k.label(tx, ty - 30, "SESSION", "chat-42 · one cell per turn")
    groups = [10, 10, 4]  # turns between saves
    x = tx
    marks = []
    rnd = random.Random(3)
    for gi, n in enumerate(groups):
        if gi == 2:  # the session goes quiet before the last save
            x += 70
        start = x
        for i in range(n):
            last_append = gi == 0 and i >= n - 3
            k.rect(x, ty, cs, cs, c["accent"] if last_append else c["cell"][rnd.randrange(3)])
            x += cs + gap
        marks.append((start, x - gap))
        x += 22
    # append arrow into the newest cells of the first batch
    k.path(f"M{ax+aw+1} {ay+40.5} H{tx-20.5} V{ty+6.5} H{tx-6}", c["accent"])
    k.arrow_right(tx - 5, ty + 6.5)
    k.text(ax + aw + 14, ay + 30, "append", 11, c["accent"], mono=True)

    # quiet gap
    q0, q1 = marks[1][1] + 22, marks[2][0] - 22
    k.path(f"M{q0+4} {ty+6.5} H{q1-4}", c["line"])
    k.text((q0 + q1) / 2, ty - 8, "quiet 10 min", 11, c["muted"], anchor="middle", mono=True)

    # brackets + save arrows into the document
    dy, dh = 250, 64
    k.label(tx, dy + dh + 28, "DOCUMENT", "session:chat-42 · full text")
    reasons = ["10 turns", "10 turns", "quiet"]
    for i, (a, b) in enumerate(marks):
        by = ty + cs + 8
        k.path(f"M{a+.5} {by} V{by+6.5} H{b+.5} V{by}", c["accent"])
        m = (a + b) / 2
        k.path(f"M{m+.5} {by+7} V{dy-6}", c["accent"])
        k.arrow_down(m + .5, dy - 5)
        k.text(m + 8, by + 44, f"save · {reasons[i]}", 11, c["accent"], mono=True)
        # the part of the document this save appended
        k.box(a, dy, b - a, dh, c["accent_soft"], c["accent"])
        for j in range(4):
            k.rect(a + 10, dy + 14 + j * 11, (b - a) - 20 - (j % 2) * 24, 3, c["accent"], 0.55)

    # retain
    ry = 372
    k.text(tx, ry + 20, "Memories are extracted from the document, like any retain.", 13)
    k.text(tx, ry + 42, "No close call: a session that ends and one that crashes look the same.", 12, c["muted"])
    return k.svg()


DIAGRAMS = {"sessions-layers": sessions_layers, "sessions-flow": sessions_flow}

if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for name, draw in DIAGRAMS.items():
        (OUT / f"{name}.svg").write_text(draw(False))
        (OUT / f"{name}-dark.svg").write_text(draw(True))
        print("wrote", name)
