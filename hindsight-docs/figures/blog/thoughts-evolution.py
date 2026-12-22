import sys
OUT = sys.argv[1]
W, X0, S, G = 1200, 48, 30, 6          # width, left margin, square size, gap
TH = {
 "light": dict(bg="#ffffff", text="#09090b", mute="#71717a", faint="#a1a1aa", line="#e4e4e7",
               step="#e4e4e7", req="#a1a1aa", lit="#0074d9", soft="#e6f3ff", softs="#0074d9", fail="#dc2626"),
 "dark":  dict(bg="#111113", text="#fafafa", mute="#a1a1aa", faint="#71717a", line="#27272a",
               step="#27272a", req="#52525b", lit="#3396e8", soft="#0c2a4a", softs="#3396e8", fail="#f87171"),
}
REQ = {0, 10, 20}
LANES = [
 ("THE AGENT ASKS", "memory tools, RAG", {7, 17, 27}, set(), {6, 16, 26},
  "It searches only after a test has failed, and only for what it thinks to ask."),
 ("INJECTED UP FRONT", "one recall per user message", {0, 10, 20}, set(), {16, 26},
  "Memory arrives with each request. Nothing reaches the work in between."),
 ("THOUGHTS", "follows the work", {1, 5, 11, 15, 21, 24}, {3, 8, 13, 18, 23, 28}, set(),
  "Hindsight checks as the work goes. Most checks send nothing; the ones that matter arrive mid-task."),
]
SANS = "Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"
MONO = "'JetBrains Mono', ui-monospace, 'SF Mono', Menlo, monospace"
def cell(x, y, kind, t, s=S):
    if kind == "soft":
        return f'<rect x="{x}" y="{y}" width="{s}" height="{s}" fill="{t["soft"]}" stroke="{t["softs"]}" stroke-width="1.5" stroke-dasharray="3 3"/>'
    return f'<rect x="{x}" y="{y}" width="{s}" height="{s}" fill="{t[kind]}"/>'
def svg(mode):
    t = TH[mode]; o = []
    H = 606
    o.append(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">')
    o.append('<style>@import url("https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700&amp;family=JetBrains+Mono:wght@600&amp;display=swap");</style>')
    o.append(f'<rect width="{W}" height="{H}" fill="{t["bg"]}"/>')
    o.append(f'<text x="{X0}" y="64" font-family="{SANS}" font-size="36" font-weight="700" fill="{t["text"]}">When memory reaches the agent</text>')
    o.append(f'<text x="{X0}" y="100" font-family="{SANS}" font-size="19" fill="{t["mute"]}">The same session, three ways: three tasks, 30 steps each way.</text>')
    # legend
    lx = X0
    for kind, label in [("req", "user request"), ("step", "agent step"), ("fail", "test failed"), ("lit", "memory in the agent's context"), ("soft", "a check that sent nothing")]:
        o.append(cell(lx, 128, kind, t, 18))
        o.append(f'<text x="{lx + 28}" y="143" font-family="{SANS}" font-size="16" fill="{t["mute"]}">{label}</text>')
        lx += 28 + len(label) * 8.6 + 28
    # task axis
    ax = 196
    for k in range(3):
        x = X0 + k * 10 * (S + G)
        o.append(f'<text x="{x}" y="{ax}" font-family="{MONO}" font-size="14" font-weight="600" letter-spacing="1" fill="{t["faint"]}">TASK {k+1}</text>')
        o.append(f'<line x1="{x}" y1="{ax+8}" x2="{x + 10*(S+G) - G}" y2="{ax+8}" stroke="{t["line"]}" stroke-width="1"/>')
    y = 236
    for name, sub, lit, soft, fail, note in LANES:
        o.append(f'<text x="{X0}" y="{y}" font-family="{MONO}" font-size="16" font-weight="600" letter-spacing="1.2" fill="{t["text"]}">{name}</text>')
        o.append(f'<text x="{X0 + len(name)*11.2 + 14}" y="{y}" font-family="{SANS}" font-size="17" fill="{t["mute"]}">{sub}</text>')
        cy = y + 16
        for i in range(30):
            kind = "lit" if i in lit else "soft" if i in soft else "fail" if i in fail else "req" if i in REQ else "step"
            o.append(cell(X0 + i * (S + G), cy, kind, t))
        o.append(f'<text x="{X0}" y="{cy + S + 28}" font-family="{SANS}" font-size="17" fill="{t["mute"]}">{note}</text>')
        y += 132
    o.append('</svg>')
    return "\n".join(o)
open(f"{OUT}/thoughts-evolution.svg", "w").write(svg("light"))
open(f"{OUT}/thoughts-evolution-dark.svg", "w").write(svg("dark"))
