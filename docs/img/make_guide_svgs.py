"""Draws the diagrams of docs/HOW-IT-WORKS.md (same look as architecture.svg). Run: python docs/img/make_guide_svgs.py"""
from pathlib import Path
from html import escape

OUT = Path(__file__).parent
BG, BOX, TXT, SUB, ARROW = "#1a1a1a", "#222b33", "#f8f8f8", "#cfe", "#9ab"
GREEN, CYAN, YELLOW, ORANGE, RED, PURPLE = "#39ff14", "#00e5ff", "#ffe600", "#ff9f1c", "#ff4d4d", "#c77dff"


def svg(name, w, h, title, body):
    head = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
            'font-family="Tahoma, Verdana, sans-serif">\n<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" '
            f'markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10z" fill="{ARROW}"/></marker></defs>\n'
            f'<rect width="{w}" height="{h}" rx="14" fill="{BG}"/>\n'
            f'<text x="30" y="42" fill="{TXT}" font-size="22" font-weight="bold">{escape(title)}</text>\n')
    (OUT / name).write_text(head + "\n".join(body) + "\n</svg>\n", encoding="utf-8")


def box(x, y, w, h, colour, title, lines=(), step=None):
    cx = x + w / 2
    out = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="{BOX}" stroke="{colour}" stroke-width="2"/>']
    t = f"{step} · {title}" if step else title
    out.append(f'<text x="{cx}" y="{y + 28}" fill="{colour}" font-size="16" font-weight="bold" text-anchor="middle">{escape(t)}</text>')
    for i, line in enumerate(lines):
        out.append(f'<text x="{cx}" y="{y + 52 + i * 19}" fill="{SUB}" font-size="13" text-anchor="middle">{escape(line)}</text>')
    return out


def arrow(x1, y1, x2, y2, label=None, dash=False):
    d = ' stroke-dasharray="6 5"' if dash else ""
    out = [f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{ARROW}" stroke-width="2"{d} marker-end="url(#a)"/>']
    if label:
        out.append(f'<text x="{(x1 + x2) / 2}" y="{(y1 + y2) / 2 - 7}" fill="{ARROW}" font-size="12" text-anchor="middle">{escape(label)}</text>')
    return out


def note(x, y, text, colour=ARROW, size=13, anchor="start"):
    return [f'<text x="{x}" y="{y}" fill="{colour}" font-size="{size}" text-anchor="{anchor}">{escape(text)}</text>']


# 1. Setup: once per install, then once per box
b = []
b += note(30, 72, "Once per install", YELLOW, 15)
b += box(30, 85, 220, 130, YELLOW, "Firebase", ["new project", "Google sign-in only", "add your site domain"], 1)
b += box(285, 85, 220, 130, YELLOW, ".env", ["copy .env.example", "your email + Firebase", "values (never committed)"], 2)
b += box(540, 85, 200, 130, YELLOW, "The lock", ["npm run rules:deploy", "only your email", "gets in"], 3)
b += box(775, 85, 195, 130, YELLOW, "The page", ["connect the repo in", "Cloudflare Workers", "push to main = deploy"], 4)
b += arrow(250, 150, 283, 150) + arrow(505, 150, 538, 150) + arrow(740, 150, 773, 150)
b += note(30, 262, "Once per box (each PC or server that runs Claude Code)", CYAN, 15)
b += box(30, 275, 220, 130, CYAN, "Clone + .env", ["git clone this repo", "copy .env from a", "box that works"], 5)
b += box(285, 275, 220, 130, CYAN, "Tunnel", ["Cloudflare Tunnel:", "your box address", "to 127.0.0.1:8793"], 6)
b += box(540, 275, 430, 130, CYAN, "setup-box (one script)", ["installs the bridge, signs you in, makes the SQLite file,",
                                                            "adds the inbox to Claude Code, starts the service,",
                                                            "waits until the box shows under Bridge health"], 7)
b += arrow(250, 340, 283, 340) + arrow(505, 340, 538, 340)
b += note(30, 452, "Optional", PURPLE, 15)
b += box(30, 465, 300, 105, PURPLE, "Phone push", ["push-setup on one box,", "Add to Home Screen, Turn on"])
b += box(350, 465, 300, 105, PURPLE, "Question box hook", ["Claude's own question box", "goes to the inbox too"])
b += box(670, 465, 300, 105, PURPLE, "hayaku avatar", ["desktop badge: status,", "SEND, NEED, MENU"])
svg("guide-setup.svg", 1000, 600, "Install and setup: 7 steps", b)

# 2. Daily loop: a session asks, you answer from anywhere
b = []
b += box(30, 80, 200, 120, GREEN, "Claude Code", ["works on your box", "needs a decision"], 1)
b += box(280, 80, 200, 120, YELLOW, "Inbox", ["question, approval,", "suggestion or result"], 2)
b += box(530, 80, 200, 120, CYAN, "Your phone", ["push: tap opens", "the item"], 3)
b += box(780, 80, 190, 120, ORANGE, "You answer", ["pick an option", "or write a note"], 4)
b += arrow(230, 140, 278, 140, "asks") + arrow(480, 140, 528, 140, "push") + arrow(730, 140, 778, 140, "tap")
b += [f'<path d="M875 200 V255 H130 V202" fill="none" stroke="{ARROW}" stroke-width="2" marker-end="url(#a)"/>']
b += note(500, 248, "the answer goes back; the session goes on (a closed session is resumed)", ARROW, 13, "middle")
b += note(30, 300, "Four kinds of inbox item", TXT, 16)
for i, (c, t, d) in enumerate([(YELLOW, "Question", "options, one recommended"), (RED, "Approval", "Allow or Deny a tool call"),
                               (PURPLE, "Suggestion", "accept or decline"), (GREEN, "Result", "review: pass or note")]):
    b += box(30 + i * 240, 315, 220, 80, c, t, [d])
svg("guide-daily.svg", 1000, 420, "Every day: a session asks, you answer", b)

# 3. Plans: phases, versions, steps
b = []
phases = [("explore", CYAN, "no step runs"), ("build", GREEN, "steps run"), ("verify", YELLOW, "checks"),
          ("remove", ORANGE, "old code out"), ("optimize", PURPLE, "measure, tune"), ("done", "#9f9", "closed label")]
for i, (p, c, d) in enumerate(phases):
    b += box(30 + i * 160, 80, 140, 90, c, p, [d])
    if i:
        b += arrow(30 + i * 160 - 20, 125, 30 + i * 160 - 2, 125)
b += note(500, 196, "Only you move the phase (buttons on the plan page)", ARROW, 13, "middle")
b += box(30, 220, 300, 175, TXT, "A plan = six parts", ["goal", "summary", "rules", "lessons", "leftover · steps"])
b += box(350, 220, 300, 175, YELLOW, "Versions", ["each round of questions", "and your answers makes", "a new version", "reopen an answer: a new branch", "List or Graph view"])
b += box(670, 220, 300, 175, GREEN, "Steps", ["a card per step", "Run step: the plan's session", "works on it", "Office Now: Run all · Stop all", "next · now · done · failed"])
svg("guide-plan.svg", 1000, 420, "Plans: rounds of questions, then steps", b)

# 4. Office: the town is your work
b = []
b += box(30, 80, 220, 110, GREEN, "Town", ["one house", "per project"])
b += box(275, 80, 220, 110, CYAN, "House floor", ["one floor per plan,", "grouped by state"])
b += box(520, 80, 220, 110, YELLOW, "Worker", ["one AI agent", "per live run"])
b += box(765, 80, 205, 110, RED, "Red !", ["the house needs you:", "a question or result"])
b += arrow(250, 135, 273, 135) + arrow(495, 135, 518, 135)
b += note(30, 230, "The order dock (every level)", TXT, 16)
dock = [("+ Session", "start Claude in a folder"), ("+ Plan", "start a plan"), ("live · held · failed", "counts; a tap lists them"),
        ("Now", "each run: Open · Stop")]
for i, (t, d) in enumerate(dock):
    b += box(30 + i * 240, 245, 220, 85, ORANGE, t, [d])
b += note(30, 370, "Also: walkers = sessions with no plan · Galaxy theme = the same data as space · H hides the HUD · ≡ holds time and weather", ARROW, 13)
svg("guide-office.svg", 1000, 395, "Office: see and drive all work in one picture", b)
# 5. Keyboard: Ctrl + Space, then go anywhere
b = []
b += note(30, 72, "Go to any place: four moves", TXT, 16)
b += box(30, 85, 220, 120, YELLOW, "Ctrl + Space", ["the box opens:", "tabs and actions", "type to sort them"], 1)
b += box(275, 85, 220, 120, GREEN, "Enter or Tab", ["opens the marked row", "Up, Down move the mark", "Esc closes"], 2)
b += box(520, 85, 220, 120, CYAN, "Item popup", ["the tab's own list:", "pick a plan, a run,", "an inbox item"], 3)
b += box(765, 85, 205, 120, ORANGE, "Hold Tab", ["sections fold, numbered", "1 to 9 opens one", "Tab moves inside it"], 4)
b += arrow(250, 145, 273, 145) + arrow(495, 145, 518, 145) + arrow(740, 145, 763, 145)
b += note(30, 250, "Or type a code in the same box (Enter runs it)", TXT, 16)
codes = [("/r prompt", "start a session"), ("/p prompt", "start a plan"), ("/a 2", "answer a question"),
         ("/s message", "message a session"), ("/o name", "open a project, plan, session")]
for i, (t, d) in enumerate(codes):
    b += box(30 + i * 190, 265, 180, 80, PURPLE, t, [d])
b += note(30, 378, "/h history · /u plan limits · /rp report · /v switch view · /? help · !! the last command again · @word picks the target", ARROW, 13)
b += note(30, 420, "More keys", TXT, 16)
more = [("Ctrl + Backspace", "the item popup again"), ("Ctrl + Up / Down", "one screen up or down"),
        ("Ctrl + Shift + Space", "Personal / Agent governor"), ("?", "every key; change them in Settings")]
for i, (t, d) in enumerate(more):
    b += box(30 + i * 240, 435, 220, 80, RED if i == 3 else CYAN, t, [d])
b += note(30, 548, "Window under 900 px or a phone: the ☰ button opens the same box", ARROW, 13)
svg("guide-keys.svg", 1000, 570, "Keyboard: Ctrl + Space, then go anywhere", b)
print("ok")
