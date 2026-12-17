"""Generate the low-fidelity viewer wireframes (SVG) in docs/ui/wireframes.

Run: python docs/ui/tools/build_wireframes.py
Greyscale only; ACCENT is reserved for numbered callouts and annotations.
Example content: a fictional library renovation (the toolkit is domain-agnostic).
"""
from pathlib import Path
from html import escape

OUT = Path(__file__).resolve().parent.parent / "wireframes"
OUT.mkdir(parents=True, exist_ok=True)

ACCENT = "#d9480f"
INK, MID, LINE, FILL, FILL2, SEL = "#222", "#666", "#9a9a9a", "#f3f3f3", "#e4e4e4", "#d0d0d0"
FONT = "system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif"


class Svg:
    def __init__(self, w, h, title):
        self.w, self.h, self.items = w, h, []
        self.title = title

    def rect(self, x, y, w, h, fill=FILL, stroke=LINE, rx=0, sw=1, dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.items.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}/>')

    def text(self, x, y, s, size=13, weight=400, fill=INK, anchor="start", italic=False):
        st = ' font-style="italic"' if italic else ""
        self.items.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}"{st}>{escape(s)}</text>')

    def line(self, x1, y1, x2, y2, stroke=LINE, sw=1, dash=None, arrow=False):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        a = ' marker-end="url(#arr)"' if arrow else ""
        self.items.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{stroke}" stroke-width="{sw}"{d}{a}/>')

    def poly(self, pts, fill=MID, stroke="none"):
        p = " ".join(f"{x},{y}" for x, y in pts)
        self.items.append(f'<polygon points="{p}" fill="{fill}" stroke="{stroke}"/>')

    def chip(self, x, y, s, w=None, fill="#fff", weight=400, size=12, h=24):
        w = w or int(len(s) * size * 0.58 + 18)
        self.rect(x, y, w, h, fill=fill, rx=h // 2)
        self.text(x + w / 2, y + h / 2 + size * 0.36, s, size=size, weight=weight, anchor="middle")
        return w

    def button(self, x, y, s, w=None, active=False, h=28):
        w = w or int(len(s) * 7.2 + 22)
        self.rect(x, y, w, h, fill=SEL if active else "#fff", rx=4)
        self.text(x + w / 2, y + h / 2 + 4.5, s, size=13, weight=600 if active else 400, anchor="middle")
        return w

    def callout(self, n, x, y):
        self.items.append(f'<circle cx="{x}" cy="{y}" r="11" fill="{ACCENT}"/>')
        self.text(x, y + 4.5, str(n), size=12, weight=700, fill="#fff", anchor="middle")

    def note(self, x, y, s, size=12):
        self.text(x, y, s, size=size, fill=ACCENT, italic=True)

    def save(self, name):
        head = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" viewBox="0 0 {self.w} {self.h}" font-family="{FONT}">'
                f'<title>{escape(self.title)}</title>'
                f'<defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
                f'<path d="M0,0 L10,5 L0,10 z" fill="{MID}"/></marker></defs>'
                f'<rect width="100%" height="100%" fill="#fff"/>')
        (OUT / name).write_text(head + "\n".join(self.items) + "</svg>\n", encoding="utf-8")


# ---------------------------------------------------------------- example plan
# (wbs, name, kind, sizing, prov, dur, start, finish, status, bar(start_day,end_day) or None, level)
ROWS = [
    ("1", "Northgate Library renovation", "g", "", "", "57.0", "Mon 1 Mar", "Wed 19 May", "Incomplete", (0, 80), 0),
    ("1.1", "Design and permits", "g", "", "", "35.0", "Mon 1 Mar", "Fri 16 Apr", "", (0, 47), 1),
    ("1.1.1", "Site survey", "t", "5 d", "S", "5.00", "Mon 1 Mar", "Fri 5 Mar", "", (0, 5), 2),
    ("1.1.2", "Architectural design", "t", "80 h effort", "P", "10.00", "Mon 8 Mar", "Fri 19 Mar", "", (7, 19), 2),
    ("1.1.3", "Building permit submitted", "m", "", "", "0", "Fri 19 Mar", "Fri 19 Mar", "", (19, 19), 2),
    ("1.1.4", "Permit approval wait", "t", "20 d", "S", "20.00", "Mon 22 Mar", "Fri 16 Apr", "", (21, 47), 2),
    ("1.2", "Construction", "g", "", "", "15.0", "Mon 19 Apr", "Fri 7 May", "Incomplete", (49, 68), 1),
    ("1.2.1", "Strip-out", "t", "—", "", "—", "—", "—", "Missing: sizing", None, 2),
    ("1.2.2", "Electrical rewiring", "t", "120 h effort", "P", "—", "—", "—", "Missing: people", None, 2),
    ("1.2.3", "Carpentry and shelving", "t", "15 d", "P", "15.00", "Mon 19 Apr", "Fri 7 May", "", (49, 68), 2),
    ("1.3", "Fit-out and reopening", "g", "", "", "8.0", "Mon 10 May", "Wed 19 May", "", (70, 80), 1),
    ("1.3.1", "Furniture installation", "t", "4 d", "✓", "4.00", "Mon 10 May", "Thu 13 May", "Overload", (70, 74), 2),
    ("1.3.2", "Catalogue system setup", "t", "6 d", "P", "6.00", "Wed 12 May", "Wed 19 May", "Overload", (72, 80), 2),
    ("1.3.3", "Public reopening", "m", "", "", "0", "Wed 19 May", "Wed 19 May", "", (80, 80), 2),
]
DEPS = [(2, 3), (3, 4), (4, 5), (5, 9), (9, 11), (11, 12), (12, 13)]  # row index pairs (FS / SS)
SELECTED = 8  # Electrical rewiring

W, H = 1440, 900



# extra per-row data for optional columns: effort (pd), people, cost, structure
EXTRA = {
    "1": ("57.40", "", "$41,860.00*", ""), "1.1": ("15.00", "", "$12,600.00", ""), "1.2": ("45.00", "", "$21,000.00*", ""),
    "1.3": ("9.40", "", "$8,260.00", ""), "1.1.1": ("5.00", "A. Ruiz 100%", "$4,200.00", "Technical"),
    "1.1.2": ("10.00", "A. Ruiz 100%", "$8,400.00", "Technical"), "1.1.3": ("", "", "", "Contractual"),
    "1.1.4": ("0.00", "— (waiting)", "$0.00", "Contractual"), "1.2.1": ("—", "", "—", "Technical"),
    "1.2.2": ("15.00", "Electrician ×1 (need)", "—", "Technical"), "1.2.3": ("30.00", "Carpenter ×2", "$21,000.00", "Technical"),
    "1.3.1": ("3.20", "J. Okafor 80%", "$4,480.00", "Technical"), "1.3.2": ("3.00", "J. Okafor 50%", "$3,780.00", "Technical"),
    "1.3.3": ("", "", "", "Contractual"),
}
FLAG = {"Missing: sizing": "⚠ sizing", "Missing: people": "⚠ people", "Overload": "⚠ 130%", "Incomplete": "incomplete"}
TOP = 88  # header 56 + menu bar 32


def header(s, status="Incomplete · 3 gaps", status_fill="#fff", branch="agent/estimates-v2", cn=True, project="Northgate Library renovation"):
    s.rect(0, 0, W, 56, fill=FILL2, stroke=LINE)
    s.text(20, 24, f"{project}  ⓘ", size=16, weight=700)
    s.text(20, 44, "C:\\Users\\owner\\projects\\northgate-renovation", size=11, fill=MID)
    x = 340
    if branch:
        x += s.chip(x, 16, f"Branch: {branch}", weight=600) + 10
    s.chip(x, 16, status, fill=status_fill)
    if cn:
        s.callout(1, 332, 12); s.callout(2, x - 6, 12); s.callout(3, 14, 12)


def menubar(s, open_menu=None, cn=True):
    s.rect(0, 56, W, 32, fill="#fff", stroke=LINE)
    x = 12
    for m in ["View", "Project", "Help"]:
        w = len(m) * 8 + 24
        if m == open_menu:
            s.rect(x, 58, w, 28, fill=SEL, stroke="none")
        s.text(x + 12, 77, m, size=13, weight=600 if m == open_menu else 400)
        x += w
    s.rect(1180, 60, 248, 24, fill="#fff", rx=4); s.text(1190, 77, "Find task by name or ID…   Ctrl+F", size=12, fill=MID)
    if cn:
        s.callout(4, 10, 60); s.callout(5, 1176, 58)


def statusbar(s, txt="14 nodes · 9 tasks · 2 milestones · 3 gaps   |   Plan format v0.1   |   Last change: tasks/construction.yaml at 14:31 by agent/claude"):
    s.rect(0, H - 28, W, 28, fill=FILL2, stroke=LINE)
    s.text(16, H - 10, txt, size=12, fill=MID)


def hscroll(s, x, w, thumb_from=0.0, thumb_to=0.6):
    y = H - 28 - 14
    s.rect(x, y, w, 14, fill=FILL, stroke=LINE)
    s.rect(x + 2 + thumb_from * (w - 4), y + 3, (thumb_to - thumb_from) * (w - 4), 8, fill="#aaa", stroke="none", rx=4)


def vscroll(s, y0):
    s.rect(W - 12, y0, 12, H - 28 - 14 - y0, fill=FILL, stroke=LINE)
    s.rect(W - 10, y0 + 30, 8, 220, fill="#aaa", stroke="none", rx=4)


WBS_COLS_SPLIT = [("WBS", 8), ("Name", 56), ("Sizing", 262), ("Dur (d)", 366), ("Start", 418), ("Finish", 496), ("Status", 572)]
WBS_COLS_FULL = [("WBS", 8), ("Name", 56), ("Sizing", 262), ("Source", 352), ("Dur (d)", 444), ("Effort (pd)", 504), ("Start", 584), ("Finish", 670),
                 ("People", 756), ("Cost", 930), ("Status", 1050), ("File", 1150)]


def wbs_pane(s, x0, y0, w, height, cols, rh=30, selected=SELECTED, rows=None, italic_proposed=False, marked=()):
    s.rect(x0, y0, w, 30, fill=FILL2)
    for c, cx in cols:
        s.text(x0 + cx, y0 + 20, c, size=12, weight=700, fill=MID)
    names = [c for c, _ in cols]
    for i, (wbs, name, kind, sz, prov, dur, st, fi, status, bar, lvl) in enumerate(rows or ROWS):
        y = y0 + 30 + i * rh
        if i == selected:
            s.rect(x0, y, w, rh, fill=SEL, stroke="none")
        if i in marked:
            s.rect(x0, y + 3, 4, rh - 6, fill=INK, stroke="none")
        s.line(x0, y + rh, x0 + w, y + rh, stroke="#e6e6e6")
        wt = 700 if kind == "g" else 400
        eff, ppl, cost, struct = EXTRA.get(wbs, ("", "", "", ""))
        flag = FLAG.get(status, "")
        vals = {"WBS": wbs, "Dur (d)": dur, "Start": st, "Finish": fi, "Effort (pd)": eff, "People": ppl, "Cost": cost,
                "Structure": struct, "File": "" if kind == "g" else ("tasks/design.yaml" if wbs.startswith("1.1") else "tasks/construction.yaml" if wbs.startswith("1.2") else "tasks/fitout.yaml")}
        for c, cx in cols:
            if c == "Name":
                caret = "▾ " if kind == "g" else ("◆ " if kind == "m" else "")
                s.text(x0 + 56 + lvl * 16, y + 20, caret + name, size=13, weight=wt)
            elif c == "Sizing":
                s.text(x0 + cx, y + 20, sz, size=12, italic=italic_proposed and prov == "P")
            elif c == "Source":
                s.text(x0 + cx, y + 20, {"S": "from brief", "P": "proposed", "✓": "confirmed", "O": "yours"}.get(prov, ""), size=12, fill=MID if prov != "P" else INK, weight=700 if prov == "P" else 400, italic=italic_proposed and prov == "P")
            elif c == "Status":
                s.text(x0 + cx, y + 20, flag, size=12, weight=700 if flag.startswith("⚠") else 400, fill=INK if flag.startswith("⚠") else MID)
            else:
                v = vals.get(c, "")
                s.text(x0 + cx, y + 20, v, size=12, fill=MID if c in ("WBS", "File") else INK, weight=wt if c == "Cost" else 400)
    return y0 + 30 + len(ROWS) * rh


def gantt_pane(s, gx, y0, gantt_w, height, rh=30, days=84, day0=0, selected=SELECTED, zoom_label="Week", cn=False):
    s.rect(gx, y0, gantt_w, 30, fill=FILL2)
    ppd = (gantt_w - 20) / days
    for m, d in [("March 2027", 0), ("April", 31), ("May", 61), ("June", 92)]:
        if day0 <= d < day0 + days:
            s.text(gx + 10 + (d - day0) * ppd + 4, y0 + 13, m, size=11, weight=700, fill=MID)
    for wk in range(0, days, 7):
        dd = day0 + wk
        lab = {0: "1", 7: "8", 14: "15", 21: "22", 28: "29", 35: "5", 42: "12", 49: "19", 56: "26", 63: "3", 70: "10", 77: "17"}.get(dd, "")
        s.text(gx + 10 + wk * ppd + 2, y0 + 26, lab, size=9, fill=MID)
    body_h = height - 30
    for d in range(days):
        if (day0 + d) % 7 in (5, 6):
            s.rect(gx + 10 + d * ppd, y0 + 30, ppd, body_h - 14, fill="#f6f6f6", stroke="none")
    for i, (wbs, name, kind, sz, prov, dur, st, fi, status, bar, lvl) in enumerate(ROWS):
        y = y0 + 30 + i * rh
        if i == selected:
            s.rect(gx, y, gantt_w, rh, fill=SEL, stroke="none")
        s.line(gx, y + rh, gx + gantt_w, y + rh, stroke="#e6e6e6")
        if bar:
            a, b = bar[0] - day0, bar[1] - day0
            if b < 0 or a > days:
                continue
            a = max(a, 0); b = min(b, days)
            bx, bw = gx + 10 + a * ppd, max((b - a) * ppd, 0)
            if kind == "g":
                s.rect(bx, y + 11, bw, 7, fill="#555", stroke="none")
            elif kind == "m":
                cx = bx; s.poly([(cx, y + 7), (cx + 8, y + 15), (cx, y + 23), (cx - 8, y + 15)], fill="#333")
                if cx + 150 > gx + gantt_w:
                    s.text(cx - 12, y + 20, name, size=11, fill=MID, anchor="end")
                else:
                    s.text(cx + 12, y + 20, name, size=11, fill=MID)
            else:
                s.rect(bx, y + 7, bw, 16, fill="#bdbdbd", stroke="#777", rx=2)
                if status == "Overload":
                    s.text(bx + bw + 6, y + 20, "130%", size=11, weight=700)
        elif kind == "t":
            s.text(gx + 16, y + 20, f"Not scheduled — {status.split(': ')[1]} missing", size=12, fill=MID, italic=True)
    for a, b in DEPS:
        ra, rb = ROWS[a], ROWS[b]
        if not ra[9] or not rb[9]:
            continue
        xa = gx + 10 + (ra[9][1] - day0) * ppd; ya = y0 + 30 + a * rh + 15
        xb = gx + 10 + (rb[9][0] - day0) * ppd; yb = y0 + 30 + b * rh + 15
        if xa < gx or xb > gx + gantt_w:
            continue
        s.line(xa, ya, xa + 4, ya, stroke=MID); s.line(xa + 4, ya, xa + 4, yb - 8, stroke=MID); s.line(xa + 4, yb - 8, xb, yb - 8, stroke=MID)
    hscroll(s, gx, gantt_w - 12 - 224, day0 / 120, (day0 + days) / 120)
    zoom_compact(s, gx + gantt_w - 12 - 222, H - 28 - 22, label=zoom_label)
    return ppd


def zoom_widget(s, x, y, level=1):
    """On-screen time zoom: [−] slider (Day·Week·Month·Quarter) [+] [Fit]. Width 330, height 26."""
    s.button(x, y, "−", w=26, h=26)
    sx, sw = x + 34, 190
    s.line(sx, y + 13, sx + sw, y + 13, stroke=MID, sw=2)
    for i, lab in enumerate(["Day", "Week", "Month", "Qtr"]):
        tx = sx + i * sw / 3
        s.line(tx, y + 8, tx, y + 18, stroke=MID)
        s.text(tx, y + 33, lab, size=9, fill=MID, anchor="middle")
    kx = sx + level * sw / 3
    s.items.append(f'<circle cx="{kx}" cy="{y + 13}" r="7" fill="#fff" stroke="{INK}" stroke-width="1.5"/>')
    s.button(sx + sw + 8, y, "+", w=26, h=26)
    s.button(sx + sw + 42, y, "Fit", w=40, h=26)


def zoom_compact(s, x, y, label="Week", level=1):
    """Small zoom control for the bottom-right corner: [−] slider [+] Fit, 220 x 20."""
    s.rect(x, y, 220, 22, fill=FILL2, stroke=LINE)
    s.rect(x + 4, y + 3, 16, 16, fill="#fff", rx=3); s.text(x + 12, y + 15, "−", size=12, anchor="middle")
    sx, sw = x + 26, 90
    s.line(sx, y + 11, sx + sw, y + 11, stroke=MID, sw=1.5)
    kx = sx + level * sw / 3
    s.items.append(f'<circle cx="{kx}" cy="{y + 11}" r="5" fill="#fff" stroke="{INK}" stroke-width="1.5"/>')
    s.rect(sx + sw + 6, y + 3, 16, 16, fill="#fff", rx=3); s.text(sx + sw + 14, y + 15, "+", size=12, anchor="middle")
    s.text(sx + sw + 28, y + 15, label, size=10, fill=MID)
    s.rect(x + 186, y + 3, 30, 16, fill="#fff", rx=3); s.text(x + 201, y + 15, "Fit", size=10, anchor="middle")


def legend(s, x, y):
    s.text(x, y, "◆ milestone   ▬ group span   shaded = non-working days   ⚠ = gap or overload", size=11, fill=MID)


def main_screen():
    s = Svg(W, H, "S1 — WBS + Gantt (PC)")
    header(s); menubar(s)
    end = wbs_pane(s, 0, TOP, 640, H - 28 - TOP, WBS_COLS_SPLIT)
    legend(s, 16, end + 30)
    gantt_pane(s, 640, TOP, 788, H - 28 - TOP)
    s.line(640, TOP, 640, H - 28, stroke=LINE, sw=2)
    vscroll(s, TOP + 30)
    statusbar(s)
    s.callout(6, 40, TOP + 30 + 1 * 30 + 4)
    s.callout(7, 200, TOP + 30 + SELECTED * 30 + 15)
    s.callout(8, 625, TOP + 30 + 7 * 30 + 4)
    s.callout(9, 640 + 10 + 21 * 9.15, TOP + 30 + 5 * 30)
    s.callout(10, 640 + 788 - 12 - 232, H - 28 - 30)
    s.callout(11, 700, H - 54)
    s.callout(12, W - 24, TOP + 44)
    s.callout(13, 640 + 240, TOP + 30 + SELECTED * 30 + 15)
    s.note(660, TOP + 30 + 15 * 30 + 50, "Double-click a row to open its details (S3)")
    s.callout(14, 20, H - 30)
    s.save("main-pc.svg")


def view_menu():
    s = Svg(W, H, "S1 — View menu open (PC)")
    header(s, cn=False); menubar(s, open_menu="View", cn=False)
    wbs_pane(s, 0, TOP, 640, H - 28 - TOP, WBS_COLS_SPLIT)
    gantt_pane(s, 640, TOP, 788, H - 28 - TOP)
    s.line(640, TOP, 640, H - 28, stroke=LINE, sw=2)
    statusbar(s)
    items = [("✓", "WBS + Gantt", "Ctrl+1"), ("", "WBS only", "Ctrl+2"), ("", "Gantt only", "Ctrl+3"), None,
             ("", "Loading per person", "Ctrl+4"), ("", "Team loading", "Ctrl+5"), ("", "Requirements", "Ctrl+6"), ("", "Sprint board", "Ctrl+7"), None,
             ("", "Columns…", ""), None,
             ("", "Zoom in (time)", "Ctrl+="), ("", "Zoom out (time)", "Ctrl+−"), ("", "Fit whole project", "Ctrl+0"), None,
             ("", "Expand all groups", ""), ("", "Collapse all groups", ""), ("✓", "Show dependency lines", "")]
    x, y = 12, 86
    hgt = sum(10 if i is None else 30 for i in items) + 12
    s.rect(x, y, 300, hgt, fill="#fff", stroke=INK, rx=4)
    yy = y + 6
    for it in items:
        if it is None:
            s.line(x + 8, yy + 5, x + 292, yy + 5, stroke="#ddd"); yy += 10; continue
        mk, lab, kb = it
        s.text(x + 14, yy + 20, mk, size=13, weight=700); s.text(x + 36, yy + 20, lab, size=13)
        s.text(x + 288, yy + 20, kb, size=12, fill=MID, anchor="end")
        yy += 30
    s.rect(x + 300, y + 30, 440, 300, fill="#fff", stroke="none")
    s.callout(1, x + 310, y + 50); s.note(x + 326, y + 55, "Layout: both panes, WBS only (more columns), or Gantt only")
    s.callout(2, x + 310, y + 150); s.note(x + 326, y + 155, "Loading views (S6, S7) and Requirements (S8)")
    s.callout(3, x + 310, y + 235); s.note(x + 326, y + 240, "Opens the Columns dialog (S2)")
    s.callout(4, x + 310, y + 310); s.note(x + 326, y + 315, "Shortcuts only — the zoom control is on screen in the Gantt and loading views")
    # project menu sketch
    s.text(120, 640, "Project menu:  Project info…  (also opened by clicking the project name ⓘ)", size=12, fill=MID, italic=True)
    s.save("menu-view-pc.svg")


def wbs_only():
    s = Svg(W, H, "S1 — WBS only, more columns (PC)")
    header(s, cn=False); menubar(s, cn=False)
    end = wbs_pane(s, 0, TOP, W - 12, H - 28 - TOP, WBS_COLS_FULL)
    legend(s, 16, end + 30)
    s.note(16, end + 70, "* incomplete: tasks without people or rates are not counted; shown as — rather than guessed.")
    vscroll(s, TOP + 30)
    statusbar(s)
    s.callout(1, 1300, TOP + 15)
    s.note(1080, TOP + 22 + 0, "")
    s.save("wbs-only-pc.svg")


def columns_dialog():
    s = Svg(W, H, "S2 — Columns dialog (PC)")
    header(s, cn=False); menubar(s, cn=False)
    wbs_pane(s, 0, TOP, W - 12, H - 28 - TOP, WBS_COLS_FULL)
    s.rect(0, TOP, W, H - TOP, fill="#ffffff", stroke="none"); s.items[-1] = s.items[-1].replace('fill="#ffffff"', 'fill="#ffffff" fill-opacity="0.65"')
    statusbar(s)
    x, y, w, h = 520, 130, 420, 640
    s.rect(x, y, w, h, fill="#fff", stroke=INK, rx=6, sw=1.5)
    s.text(x + 20, y + 34, "Columns", size=17, weight=700)
    s.text(x + 20, y + 56, "Choose the WBS columns to show. Applies to this folder.", size=12, fill=MID)
    cols = [("☑", "WBS number", "always"), ("☑", "Name", "always"), ("☑", "Sizing (as entered)", ""), ("☐", "Source (from brief / proposed / confirmed)", ""), ("☑", "Duration (d)", ""),
            ("☐", "Effort (person-days)", ""), ("☑", "Start", ""), ("☑", "Finish", ""), ("☐", "People / staffing", ""),
            ("☐", "Cost", ""), ("☐", "Structure (technical / contractual …)", "optional"), ("☑", "Status (gaps, overloads)", ""),
            ("☐", "Task ID", ""), ("☐", "File", "")]
    yy = y + 84
    for b, lab, note in cols:
        s.text(x + 24, yy + 18, b, size=16, fill=MID if note == "always" else INK)
        s.text(x + 50, yy + 17, lab, size=13, fill=MID if note == "always" else INK)
        s.text(x + 300, yy + 17, "⋮⋮  ▲▼", size=12, fill=MID)
        if note == "optional":
            s.callout(2, x + 372, yy + 12)
        yy += 34
    s.button(x + 20, y + h - 48, "Reset to default", w=150)
    s.button(x + w - 190, y + h - 48, "Cancel", w=80); s.button(x + w - 100, y + h - 48, "Apply", w=80, active=True)
    s.callout(1, x + w - 6, y + 92)
    s.note(x + w + 24, y + 98, "Drag ⋮⋮ or use ▲▼ to reorder")
    s.note(x + w + 24, y + 360, "Structure column only if plans use several structures (open)")
    s.save("columns-dialog-pc.svg")


def details_panel(s, x=1040, y=TOP, h=H - 28 - TOP):
    s.rect(x, y, W - x, h, fill="#fff", stroke=LINE, sw=1)
    s.rect(x, y, W - x, 44, fill=FILL2)
    s.text(x + 16, y + 28, "1.2.2  Electrical rewiring", size=15, weight=700)
    s.text(W - 24, y + 28, "✕", size=14, anchor="end")
    s.text(x + 16, y + 64, "ID T-122 · tasks/construction.yaml", size=11, fill=MID)
    yy = y + 92

    def sec(title):
        nonlocal yy
        s.text(x + 16, yy, title.upper(), size=11, weight=700, fill=MID); yy += 22

    def row(k, v, badge=None, sub=None):
        nonlocal yy
        s.text(x + 16, yy, k, size=13, fill=MID); s.text(x + 130, yy, v, size=13)
        if badge:
            bx = x + 130 + len(v) * 7.2 + 8
            s.rect(bx, yy - 12, 16, 15, fill="#fff", rx=3); s.text(bx + 8, yy, badge, size=10, weight=700, anchor="middle")
        yy += 18
        if sub:
            s.text(x + 130, yy, sub, size=11, fill=MID, italic=True); yy += 18
        yy += 4

    s.rect(x + 16, yy - 14, W - x - 32, 30, fill=FILL, rx=4)
    s.text(x + 26, yy + 5, "⚠ Not scheduled: effort task with no named people", size=13, weight=600)
    yy += 36
    sec("Inputs")
    row("Sizing", "120 h effort", None, "proposed by agent/claude · 3 Dec 2026 — not from the brief")
    row("Depends on", "FS after 1.1.4 Permit approval wait")
    row("Staffing need", "Electrician × 1", None, "from the brief: brief.md §3.2 \"licensed electrician\"")
    row("People", "— none named —")
    sec("Results")
    row("Start / finish", "—")
    row("Effort", "15.00 person-days")
    row("Cost", "— (no named people, no rate)")


def main_details():
    s = Svg(W, H, "S3 — Task details panel (PC)")
    header(s, cn=False); menubar(s, cn=False)
    wbs_pane(s, 0, TOP, 640, H - 28 - TOP, WBS_COLS_SPLIT)
    gantt_pane(s, 640, TOP, 400, H - 28 - TOP)
    s.line(640, TOP, 640, H - 28, stroke=LINE, sw=2)
    details_panel(s)
    statusbar(s)
    s.callout(1, 1044, TOP + 22)
    s.note(660, H - 60, "Opened by double-clicking a row; hidden otherwise. ✕ or Esc closes it.")
    s.save("main-pc-details.svg")


def not_shown():
    s = Svg(W, H, "S4 — Items that can't be shown (PC)")
    header(s, status="2 items not shown · 3 gaps", status_fill=SEL, cn=False); menubar(s, cn=False)
    wbs_pane(s, 0, TOP, 640, H - 28 - TOP, WBS_COLS_SPLIT)
    gantt_pane(s, 640, TOP, 788, H - 28 - TOP)
    s.line(640, TOP, 640, H - 28, stroke=LINE, sw=2)
    statusbar(s, "14 nodes · 9 tasks · 3 gaps · 2 items not shown   |   Plan format v0.1   |   Last change: calendar.yaml at 14:33 by owner")
    # popover from status chip
    x, y = 520, 46
    s.rect(x, y, 640, 150, fill="#fff", stroke=INK, rx=6, sw=1.5)
    s.poly([(x + 60, y), (x + 70, y - 8), (x + 80, y)], fill=INK)
    s.text(x + 16, y + 26, "2 items are not shown", size=14, weight=700)
    s.text(x + 16, y + 56, "tasks/construction.yaml · T-123 Carpentry and shelving", size=13, weight=600)
    s.text(x + 16, y + 74, "depends on \"T-129\", which doesn't exist — dependency ignored", size=12)
    s.text(x + 16, y + 102, "calendar.yaml · hours_per_day: 25", size=13, weight=600)
    s.text(x + 16, y + 120, "must be at most 24 — default of 8 h used until fixed", size=12)
    s.callout(1, x + 2, y + 2)
    s.rect(x, y + 156, 640, 24, fill="#fff", stroke="none")
    s.note(x + 16, y + 172, "Non-blocking: both panes keep showing everything else. Click outside to close.")
    s.save("not-shown-pc.svg")


def states():
    s = Svg(W, 760, "S4 — Status states, branch switch, empty folder (PC)")
    s.text(20, 30, "Status chip — what the owner can trust", size=16, weight=700)
    variants = [
        ("Up to date · 14:32", "#fff", "Results match the files."),
        ("↻ Recalculating…", FILL, "A file changed; results are being refreshed. Previous results stay visible."),
        ("Incomplete · 3 gaps", "#fff", "Some tasks lack inputs; they are flagged in the Status column, never guessed."),
        ("2 items not shown · 3 gaps", SEL, "Some items can't be used as written; click to see which and why (S4)."),
    ]
    y = 56
    for st, fill, expl in variants:
        s.rect(20, y, 900, 48, fill=FILL2)
        s.text(36, y + 29, "Northgate Library renovation", size=14, weight=700)
        bw_ = s.chip(290, y + 12, "Branch: agent/estimates-v2", weight=600)
        s.chip(300 + bw_, y + 12, st, fill=fill)
        s.text(950, y + 29, expl, size=12, fill=MID)
        y += 64
    s.text(20, y + 20, "Branch switch", size=16, weight=700)
    s.rect(20, y + 34, 900, 48, fill=FILL2)
    s.text(36, y + 63, "Northgate Library renovation", size=14, weight=700)
    s.chip(290, y + 46, "Branch: main", weight=700)
    s.rect(560, y + 40, 360, 36, fill="#fff", stroke=INK, rx=6)
    s.text(576, y + 63, "Now showing branch main (was agent/estimates-v2)", size=12)
    s.text(950, y + 63, "Toast for a few seconds; selection, scroll and zoom kept.", size=12, fill=MID)
    y += 110
    s.text(20, y + 10, "Empty folder — no plan found", size=16, weight=700)
    s.rect(20, y + 24, 1400, 260, fill="#fff")
    s.rect(20, y + 24, 1400, 48, fill=FILL2)
    s.text(36, y + 54, "C:\\Users\\owner\\projects\\new-folder", size=13, weight=600)
    s.text(720, y + 140, "No plan found in this folder", size=20, weight=700, anchor="middle")
    s.text(720, y + 170, "Ask an agent to create a plan, or start from the example in the format guide.", size=14, fill=MID, anchor="middle")
    s.button(620, y + 190, "Open format guide", w=200)
    s.text(720, y + 250, "The viewer keeps watching: the plan appears as soon as files are added.", size=12, fill=MID, anchor="middle", italic=True)
    s.save("states-pc.svg")


def project_info():
    s = Svg(W, H, "S5 — Project info (PC)")
    header(s, cn=False); menubar(s, open_menu="Project", cn=False)
    wbs_pane(s, 0, TOP, 640, H - 28 - TOP, WBS_COLS_SPLIT)
    gantt_pane(s, 640, TOP, 788, H - 28 - TOP)
    statusbar(s)
    x, y, w = 20, 96, 460
    rows = [("Project start", "Mon 1 Mar 2027"), ("Working days", "Mon–Fri, 09:00, 8 h per day"), ("Working days per year", "220"),
            ("Holidays", "Fri 26 Mar 2027 · Mon 31 May 2027"), ("Exceptions", "Sat 8 May 2027 — working day"),
            ("Currency", "USD"), ("Cost report unit", "person-days"), ("Plan format", "v0.1"),
            ("Folder", "C:\\Users\\owner\\projects\\northgate-renovation"), ("Branch", "agent/estimates-v2")]
    s.rect(x, y, w, 60 + len(rows) * 30 + 20, fill="#fff", stroke=INK, rx=6, sw=1.5)
    s.text(x + 16, y + 30, "Project info", size=16, weight=700)
    s.text(x + w - 16, y + 30, "✕", size=14, anchor="end")
    for i, (k, v) in enumerate(rows):
        yy = y + 64 + i * 30
        s.text(x + 16, yy, k, size=13, fill=MID); s.text(x + 190, yy, v, size=13)
    s.text(x + 16, y + 60 + len(rows) * 30 + 6, "Read-only — edit project.yaml / calendar.yaml to change.", size=11, fill=MID, italic=True)
    s.callout(1, x + 4, y + 4)
    s.save("project-info-pc.svg")


def loading():
    s = Svg(W, H, "S6 — Loading per person (PC) — M2")
    header(s, cn=False); menubar(s, cn=False)
    s.rect(0, TOP, 300, H - 28 - TOP, fill="#fff")
    s.rect(0, TOP, 300, 30, fill=FILL2); s.text(12, TOP + 20, "People and roles", size=12, weight=700, fill=MID); s.text(288, TOP + 20, "Peak", size=12, weight=700, fill=MID, anchor="end")
    ppl = [("Ana Ruiz · Architect", "100%"), ("Jo Okafor · Librarian", "130% ⚠"), ("Carpenter × 2 (role)", "100%"), ("Electrician × 1 (need, unnamed)", "—")]
    for i, (n, p) in enumerate(ppl):
        y = TOP + 30 + i * 34
        if i == 1:
            s.rect(0, y, 300, 34, fill=SEL, stroke="none")
        s.text(12, y + 22, n, size=13, weight=700 if "⚠" in p else 400, italic="need" in n)
        s.text(288, y + 22, p, size=13, weight=700 if "⚠" in p else 400, anchor="end")
    s.callout(1, 8, TOP + 28)
    s.text(12, TOP + 200, "Unnamed needs are listed but never", size=11, fill=MID, italic=True)
    s.text(12, TOP + 216, "added to anyone's loading.", size=11, fill=MID, italic=True)
    x0, y0, cw, ch = 340, TOP + 60, 1060, 380
    s.text(x0, TOP + 40, "Jo Okafor · Librarian", size=15, weight=700)
    zoom_compact(s, x0 + cw - 220, y0 + ch + 26, label="Day", level=0)
    s.callout(2, x0 + cw - 232, y0 + ch + 30)
    s.rect(x0, y0, cw, ch, fill="#fff")
    base = y0 + ch - 30
    def yv(p): return base - p * 2.2
    for p in (50, 100, 150):
        s.line(x0, yv(p), x0 + cw, yv(p), stroke=ACCENT if p == 100 else "#e6e6e6", dash="6 4" if p == 100 else None, sw=1.5 if p == 100 else 1)
        s.text(x0 - 6, yv(p) + 4, f"{p}%", size=11, fill=MID, anchor="end")
    days = ["Mon 3", "Tue 4", "Wed 5", "Thu 6", "Fri 7", "Mon 10", "Tue 11", "Wed 12", "Thu 13", "Fri 14", "Mon 17", "Tue 18", "Wed 19"]
    vals = [0, 0, 0, 0, 0, 80, 80, 130, 130, 50, 50, 50, 50]
    bw = cw / len(days)
    for i, (d, v) in enumerate(zip(days, vals)):
        bx = x0 + i * bw + 8
        if v:
            s.rect(bx, yv(v), bw - 16, base - yv(v), fill="#555" if v > 100 else "#bdbdbd", stroke="none")
            s.text(bx + (bw - 16) / 2, yv(v) - 6, f"{v}%", size=11, weight=700 if v > 100 else 400, anchor="middle")
        s.text(bx + (bw - 16) / 2, base + 18, d, size=11, fill=MID, anchor="middle")
    s.text(x0 + cw - 8, yv(100) - 6, "100% capacity", size=11, fill=ACCENT, anchor="end")
    s.callout(3, x0 + 7 * bw + 4, yv(130) - 24)
    s.rect(x0, y0 + ch + 8, cw, 14, fill=FILL, stroke=LINE); s.rect(x0 + cw * 0.62, y0 + ch + 11, cw * 0.14, 8, fill="#aaa", stroke="none", rx=4)
    s.text(x0, y0 + ch + 40, "May 2027 · weekends hidden (no capacity) · scroll left–right; zoom with − / + / slider / Fit or Ctrl+wheel", size=11, fill=MID)
    y = y0 + ch + 70
    s.text(x0, y, "Overload: 130% on Wed 12 – Thu 13 May", size=15, weight=700)
    s.rect(x0, y + 12, 700, 30, fill=FILL2)
    for t, cx in [("Task", 12), ("Allocation", 360), ("Dates", 480)]:
        s.text(x0 + cx, y + 32, t, size=12, weight=700, fill=MID)
    for i, (t, a, d) in enumerate([("1.3.1 Furniture installation", "80%", "Mon 10 – Thu 13 May"), ("1.3.2 Catalogue system setup", "50%", "Wed 12 – Wed 19 May")]):
        yy = y + 42 + i * 30
        s.text(x0 + 12, yy + 20, t, size=13); s.text(x0 + 360, yy + 20, a, size=13); s.text(x0 + 480, yy + 20, d, size=13)
        s.line(x0, yy + 30, x0 + 700, yy + 30, stroke="#e6e6e6")
    s.callout(4, x0 - 8, y + 30)
    s.text(x0 + 760, y + 32, "Summary of the period shown", size=13, weight=700)
    s.text(x0 + 760, y + 54, "average 64%  ·  peak 130%", size=13)
    s.text(x0 + 760, y + 74, "assigned work 9.4 person-days", size=13)
    statusbar(s)
    s.save("loading-pc.svg")


def team_loading():
    s = Svg(W, H, "S7 — Team loading curve (PC) — M2")
    header(s, cn=False); menubar(s, cn=False)
    x0, y0, cw, ch = 90, TOP + 70, 1300, 520
    s.text(40, TOP + 40, "Team loading — whole project", size=16, weight=700)
    s.text(330, TOP + 40, "Measure:", size=12, fill=MID)
    s.button(396, TOP + 22, "People (FTE)", w=110, active=True); s.button(510, TOP + 22, "% of team", w=96)
    s.callout(1, 392, TOP + 20)
    s.text(640, TOP + 40, "Include:", size=12, fill=MID)
    s.text(700, TOP + 40, "☑ named people   ☑ unnamed staffing needs", size=12)
    s.callout(2, 690, TOP + 20)
    zoom_compact(s, x0 + cw - 220, y0 + ch + 26, label="Month", level=2)
    s.callout(3, x0 + cw - 232, y0 + ch + 30)
    s.rect(x0, y0, cw, ch, fill="#fff")
    base = y0 + ch - 40
    maxp = 30
    def yv(p): return base - p * (ch - 70) / maxp
    for p in range(0, maxp + 1, 5):
        s.line(x0, yv(p), x0 + cw, yv(p), stroke="#e6e6e6")
        s.text(x0 - 8, yv(p) + 4, str(p), size=11, fill=MID, anchor="end")
    s.text(x0 - 40, y0 - 8, "people (FTE)", size=12, fill=MID)
    months = ["Mar 27", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec", "Jan 28", "Feb", "Mar", "Apr", "May", "Jun"]
    named = [2, 3, 5, 8, 12, 16, 20, 22, 23, 21, 18, 14, 10, 6, 3, 1]
    needs = [0, 0, 1, 2, 3, 4, 4, 5, 4, 4, 3, 2, 1, 1, 0, 0]
    n = len(months); bw = cw / n
    pts_n, pts_t = [], []
    for i, (m, a, b) in enumerate(zip(months, named, needs)):
        cx = x0 + i * bw + bw / 2
        s.rect(x0 + i * bw + 6, yv(a), bw - 12, base - yv(a), fill="#9e9e9e", stroke="none")
        if b:
            s.rect(x0 + i * bw + 6, yv(a + b), bw - 12, yv(a) - yv(a + b), fill="#fff", stroke="#777", dash="4 2")
        s.text(cx, base + 18, m, size=11, fill=MID, anchor="middle")
        pts_t.append((cx, yv(a + b)))
    s.text(x0 + 7.5 * bw, yv(28) - 6, "peak 27 FTE (Oct 2027)", size=12, weight=700, anchor="middle")
    s.callout(4, x0 + 7.5 * bw - 100, yv(28) - 10)
    s.rect(x0, y0 + ch + 8, cw, 14, fill=FILL, stroke=LINE); s.rect(x0 + 2, y0 + ch + 11, cw - 4, 8, fill="#aaa", stroke="none", rx=4)
    ly = y0 + ch + 44
    s.rect(x0, ly - 11, 14, 12, fill="#9e9e9e", stroke="none"); s.text(x0 + 20, ly, "named people", size=12)
    s.rect(x0 + 140, ly - 11, 14, 12, fill="#fff", stroke="#777", dash="4 2"); s.text(x0 + 160, ly, "unnamed staffing needs", size=12)
    s.text(x0 + 340, ly, "Bucket follows zoom: day / week / month. FTE: two people at 50% count as one.", size=12, fill=MID)
    s.note(x0, ly + 26, "Illustration uses a larger example plan than the other wireframes, to show the typical bell shape.")
    statusbar(s)
    s.save("team-loading-pc.svg")


# ---------------------------------------------------------------- requirements register (D44–D50)
# (indent, kind, id, text, origin, category, collapsed_count)  kind: title | note | req
REG_ROWS = [
    (0, "title", "", "Commercial", "RFT", "", None),
    (1, "req", "COM-001", "The contractor shall hold liability insurance of at least $5M.", "RFT", "Commercial", None),
    (1, "req", "COM-002", "Payment shall follow the milestone schedule in Annex C.", "RFT", "Commercial", None),
    (1, "note", "", "Clarify the retention percentage with the city before bidding.", "", "", None),
    (0, "title", "", "Project", "RFT", "", None),
    (1, "title", "", "Schedule", "", "", None),
    (2, "req", "PRJ-004", "Phase A shall be complete within six weeks of contract award.", "RFT", "Project", None),
    (2, "req", "PRJ-005", "The library shall reopen to the public by 1 September.", "RFT", "Project", None),
    (1, "req", "PRJ-010", "Weekly progress reports shall go to the city architect.", "RFT", "Project", None),
    (0, "title", "", "Technical", "", "", None),
    (1, "title", "", "Reading room", "", "", 6),
    (1, "req", "TEC-012", "The entrance shall be step-free.", "Design", "Technical", None),
    (1, "req", "TEC-013", "Every study desk shall have a power outlet.", "Design", "Technical", None),
    (0, "req", "TEC-031", "Emergency lighting shall cover all reading areas.", "", "", None),
    (0, "req", "TEC-032", "Shelving shall carry 150 kg per metre run.", "", "", None),
]
REG_COLS = [("ID", 34), ("Text", 128), ("Origin", 656), ("Category", 756)]
REG_TW = 900  # register width; the details panel takes the rest


def reg_toolbar(s, y, sel_count=1, cn=True):
    s.rect(0, y, REG_TW, 40, fill="#fff", stroke=LINE)
    x = 10
    x += s.button(x, y + 6, "+ Element") + 4
    w = s.button(x, y + 6, "Requirement  ▾", w=130)
    x += w + 6
    x += 10
    s.line(x, y + 8, x, y + 32); x += 12
    for lab in ["⇤ Outdent", "⇥ Indent", "↑", "↓"]:
        x += s.button(x, y + 6, lab) + 6
    x += 10
    s.line(x, y + 8, x, y + 32); x += 12
    s.button(x, y + 6, "Delete")
    s.text(REG_TW - 12, y + 25, f"{sel_count} selected" if sel_count else "", size=12, fill=MID, anchor="end")
    if cn:
        s.callout(1, 8, y + 4)


def reg_table(s, x0, y0, rows, selected=(), rh=30, cn=True, height=None, newfrom=None, editing=None):
    height = height or (H - 28 - y0)
    s.rect(x0, y0, REG_TW, height, fill="#fff")
    s.rect(x0, y0, REG_TW, 30, fill=FILL2)
    for name, cx in REG_COLS:
        s.text(x0 + cx, y0 + 20, name, size=12, weight=700, fill=MID)
    s.text(x0 + 862, y0 + 20, "+", size=16, weight=700, fill=MID)
    for cx in (650, 750, 850):
        s.line(x0 + cx, y0, x0 + cx, y0 + height, stroke="#eee")
    for i, (ind, kind, rid, txt, origin, cat, coll) in enumerate(rows):
        y = y0 + 30 + i * rh
        if i in selected:
            s.rect(x0, y, REG_TW, rh, fill=SEL, stroke="none")
        if newfrom is not None and i == newfrom:
            s.line(x0, y, x0 + REG_TW, y, stroke=MID, dash="4 3")
        s.line(x0, y + rh, x0 + REG_TW, y + rh, stroke="#eee")
        s.text(x0 + 10, y + 21, "⋮⋮", size=14, weight=700, fill="#999")
        tx = x0 + 128 + ind * 24
        if kind == "title":
            s.text(tx - 16, y + 20, "▸" if coll else "▾", size=12, fill=MID)
            s.text(tx, y + 20, txt + (f"  ({coll})" if coll else ""), size=14, weight=700)
        elif kind == "note":
            s.text(tx, y + 20, "✎ " + txt, size=13, fill=MID, italic=True)
        else:
            s.text(x0 + 34, y + 20, rid, size=12, weight=600)
            s.text(tx, y + 20, txt, size=13)
        if editing == (i, "origin"):
            s.rect(x0 + 652, y + 3, 96, rh - 6, fill="#fff", stroke=INK, sw=1.5, rx=3)
            s.text(x0 + 658, y + 20, "RF|", size=13)
        else:
            s.text(x0 + 656, y + 20, origin, size=13)
        s.text(x0 + 756, y + 20, cat, size=13)
    if cn:
        s.callout(2, x0 + 96, y0 + 46)
        s.callout(3, x0 + 652, y0 + 6); s.callout(4, x0 + 872, y0 + 6)
        s.callout(5, x0 + 130, y0 + 30 + 3 * rh + 4)


def reg_details(s, x=REG_TW, y=TOP, cn=True):
    s.rect(x, y, W - x, H - 28 - y, fill="#fff", stroke=LINE)
    s.rect(x, y, W - x, 44, fill=FILL2)
    s.text(x + 16, y + 28, "PRJ-004", size=15, weight=700)
    s.text(W - 20, y + 28, "✕", size=14, anchor="end")
    yy = y + 76
    fields = [("ID", "PRJ-004", "locked"), ("Level", "L0", ""), ("Requirement type", "Constraint", ""),
              ("Statement", "Phase A shall be complete within six weeks of contract award.", "area"),
              ("Source", "RFT-2026-114 §4.2", ""), ("Status", "Approved", ""), ("Rationale", "", "")]
    for k, v, mode in fields:
        s.text(x + 16, yy, k, size=12, fill=MID)
        if mode == "locked":
            s.text(x + 150, yy, v + "   🔒", size=13, weight=600)
            yy += 34
            continue
        hh = 56 if mode == "area" else 28
        s.rect(x + 150, yy - 18, W - x - 170, hh, fill="#fff", stroke=LINE, rx=3)
        if mode == "area":
            s.text(x + 158, yy, "Phase A shall be complete within six weeks", size=13)
            s.text(x + 158, yy + 18, "of contract award.", size=13)
        else:
            s.text(x + 158, yy, v, size=13)
        yy += hh + 12
    s.text(x + 16, yy + 6, "Origin   RFT        Category   Project", size=12, fill=MID)
    s.button(x + 16, yy + 30, "Delete requirement…")
    s.text(x + 16, H - 70, "Saved to the requirements file as you type (on leaving a field).", size=12, fill=MID, italic=True)
    if cn:
        s.callout(6, W - 48, y + 22)


def register_view():
    s = Svg(W, H, "S8 — Requirements register (PC)")
    header(s, cn=False); menubar(s, cn=False)
    reg_toolbar(s, TOP)
    reg_table(s, 0, TOP + 40, REG_ROWS, selected=(6,))
    reg_details(s)
    statusbar(s, "41 requirements · 6 titles · 1 note   |   Saved 14:32   |   Last change: requirements by owner (viewer)")
    s.callout(7, 820, H - 14)
    s.save("register-pc.svg")


def register_states():
    HH = 940
    s = Svg(W, HH, "S8 — Requirements register: editing states (PC)")
    pw, ph = 460, 420
    def panel(px, py, title):
        s.rect(px, py, pw, ph, fill="#fff", stroke=LINE, rx=6)
        s.text(px + 14, py + 24, title, size=14, weight=700)
        return px + 14, py + 40
    # a) multi-select + indent
    x, y = panel(20, 20, "a · Indent several rows at once")
    rows = [(0, "title", "Schedule"), (0, "req", "PRJ-004  Phase A within six weeks…"), (0, "req", "PRJ-005  Reopen by 1 September")]
    s.text(x + 330, y + 10, "Before", size=11, weight=700, fill=MID); s.text(x + 330, y + 120, "After", size=11, weight=700, fill=MID)
    for i, (ind, k, t) in enumerate(rows):
        yy = y + 10 + i * 28
        if i: s.rect(x, yy - 18, 200, 26, fill=SEL, stroke="none")
        s.text(x + 6, yy, t if k == "req" else t, size=12, weight=700 if k == "title" else 400)
    s.text(x + 212, y + 40, "⇥ Indent", size=13, weight=700, fill=ACCENT)
    for i, (ind, k, t) in enumerate(rows):
        yy = y + 120 + i * 28
        s.text(x + 6 + (22 if i else 0), yy, t, size=12, weight=700 if k == "title" else 400)
    s.text(x, y + 230, "Shift/Ctrl-click to select. Tab = indent, Shift+Tab = outdent,", size=12, fill=MID)
    s.text(x, y + 248, "Alt+↑/↓ = move. Rows can also be dragged by ⋮⋮.", size=12, fill=MID)
    s.text(x, y + 276, "A row can't go more than one level deeper than the row above.", size=12, fill=MID)
    s.text(x, y + 294, "Moving a title moves the rows nested under it.", size=12, fill=MID)
    # b) tag cell editing
    x, y = panel(490, 20, "b · Type a tag in a cell")
    s.rect(x, y + 10, 420, 30, fill=FILL2); s.text(x + 8, y + 30, "ID          Text", size=12, weight=700, fill=MID); s.text(x + 300, y + 30, "Origin", size=12, weight=700, fill=MID)
    s.text(x + 8, y + 64, "TEC-031  Emergency lighting…", size=12)
    s.rect(x + 296, y + 46, 110, 26, fill="#fff", stroke=INK, sw=1.5, rx=3); s.text(x + 302, y + 64, "De|", size=13)
    s.rect(x + 296, y + 74, 110, 28, fill="#fff", stroke=LINE, rx=3); s.text(x + 304, y + 93, "Design", size=12)
    s.text(x, y + 140, "Click a cell and type; Enter saves, Esc cancels.", size=12, fill=MID)
    s.text(x, y + 158, "Free text, one value per cell. Values already used in the", size=12, fill=MID)
    s.text(x, y + 176, "column are suggested as you type; any new value is accepted.", size=12, fill=MID)
    s.text(x, y + 204, "Titles and notes take tags too.", size=12, fill=MID)
    # c) add column
    x, y = panel(960, 20, "c · Add a column (+ in the header)")
    s.rect(x + 20, y + 10, 400, 150, fill="#fff", stroke=INK, rx=6, sw=1.5)
    s.text(x + 36, y + 38, "New column", size=14, weight=700)
    s.text(x + 36, y + 70, "Name", size=12, fill=MID); s.rect(x + 100, y + 54, 300, 26, fill="#fff", stroke=LINE, rx=3); s.text(x + 108, y + 72, "Responsible", size=13)
    s.button(x + 236, y + 110, "Cancel"); s.button(x + 316, y + 110, "Add", active=True)
    s.text(x, y + 200, "Column header menu (right-click): Rename, Move left,", size=12, fill=MID)
    s.text(x, y + 218, "Move right, Remove column… (removes its tags, asks first).", size=12, fill=MID)
    # d) new requirement
    x, y = panel(20, 460, "d · + Element, with its type")
    s.button(x, y + 6, "+ Element"); s.button(x + 92, y + 6, "Requirement  ▾", w=130, active=True)
    s.rect(x + 92, y + 36, 130, 110, fill="#fff", stroke=INK, rx=4)
    for i, t in enumerate(["✓ Requirement", "   Assumption", "   Title", "   Note"]):
        s.text(x + 100, y + 56 + i * 26, t, size=12, weight=700 if i == 0 else 400)
    s.rect(x, y + 156, 430, 30, fill=SEL, stroke="none")
    s.text(x + 8, y + 176, "TEC-033", size=12, weight=600); s.rect(x + 80, y + 160, 340, 22, fill="#fff", stroke=INK, sw=1.5, rx=3); s.text(x + 86, y + 176, "|", size=13)
    s.text(x, y + 212, "The type defaults to Requirement and stays as last chosen.", size=12, fill=MID)
    s.text(x, y + 230, "The new row goes below the selected row, at the same indent,", size=12, fill=MID)
    s.text(x, y + 248, "with the cursor in its text. A requirement gets a new ID", size=12, fill=MID)
    s.text(x, y + 266, "that is never reused, formed automatically (not editable yet).", size=12, fill=MID)
    # e) delete confirmation
    x, y = panel(490, 460, "e · Delete a requirement")
    s.rect(x + 10, y + 10, 410, 170, fill="#fff", stroke=INK, rx=6, sw=1.5)
    s.text(x + 26, y + 40, "Delete PRJ-010?", size=14, weight=700)
    s.text(x + 26, y + 68, "\"Weekly progress reports shall go to the city", size=12)
    s.text(x + 26, y + 86, "architect.\" is removed from the requirements file.", size=12)
    s.text(x + 26, y + 104, "Its ID will not be reused. Undo: revert the file in Git.", size=12, fill=MID)
    s.button(x + 236, y + 136, "Cancel"); s.button(x + 316, y + 136, "Delete", active=True)
    s.text(x, y + 220, "Titles and notes are deleted without asking; the rows", size=12, fill=MID)
    s.text(x, y + 238, "nested under them move up one level and are kept.", size=12, fill=MID)
    # f) save problems
    x, y = panel(960, 460, "f · Saving always works; one rare case")
    s.text(x, y + 26, "Edits are always saved: the plan files are kept writable.", size=12, weight=700)
    s.text(x, y + 50, "The only case the viewer won't save over:", size=12, fill=MID)
    y += 0
    s.rect(x, y + 84, 430, 72, fill=FILL, stroke=INK, rx=4)
    s.text(x + 10, y + 106, "⚠ TEC-013 was changed by agent/claude while you", size=12, weight=700)
    s.text(x + 10, y + 124, "were editing its statement. Your text was not saved:", size=12)
    s.text(x + 10, y + 144, "\"Every study desk shall have two power outlets.\"   Copy", size=12, fill=MID)
    s.text(x, y + 190, "Other edits of the same file are kept: the viewer only", size=12, fill=MID)
    s.text(x, y + 208, "changes the lines of the row you edited.", size=12, fill=MID)
    s.save("register-pc-states.svg")


def register_alternatives():
    s = Svg(W, 620, "S8 — Where a requirement is edited: two alternatives")
    for k, (px, title, rec) in enumerate([(20, "A · Statement: edit in the row  (chosen)", True), (740, "B · Other fields: edit in the details panel  (chosen)", True)]):
        s.rect(px, 20, 680, 580, fill="#fff", stroke=INK if rec else LINE, rx=6, sw=2 if rec else 1)
        s.text(px + 16, 48, title, size=15, weight=700, fill=ACCENT if rec else INK)
    # A
    x = 40
    s.rect(x, 70, 640, 30, fill=FILL2); s.text(x + 8, 90, "ID          Text", size=12, weight=700, fill=MID); s.text(x + 520, 90, "Origin", size=12, weight=700, fill=MID)
    s.text(x + 8, 124, "PRJ-004", size=12, weight=600)
    s.rect(x + 80, 106, 430, 66, fill="#fff", stroke=INK, sw=1.5, rx=3)
    s.text(x + 88, 124, "Phase A shall be complete within six weeks of", size=13); s.text(x + 88, 142, "contract award, including the asbestos survey.|", size=13)
    s.text(x + 88, 162, "Type ▾ Constraint    Status ▾ Approved    Level ▾ L0", size=11, fill=MID)
    s.text(x + 520, 124, "RFT", size=13)
    s.text(x + 8, 196, "PRJ-005", size=12, weight=600); s.text(x + 88, 196, "The library shall reopen to the public by 1 September.", size=13)
    for i, t in enumerate(["+ Fastest for wording fixes: double-click the text, type, Enter.",
                           "+ The register stays full width.",
                           "− The row grows while editing; long statements push rows down.",
                           "− Other fields (source, rationale…) need a second place anyway."]):
        s.text(x, 260 + i * 24, t, size=13)
    # B
    x = 760
    s.rect(x, 70, 360, 30, fill=FILL2); s.text(x + 8, 90, "ID          Text", size=12, weight=700, fill=MID)
    s.rect(x, 104, 360, 28, fill=SEL, stroke="none")
    s.text(x + 8, 124, "PRJ-004", size=12, weight=600); s.text(x + 80, 124, "Phase A shall be complete…", size=13)
    s.text(x + 8, 154, "PRJ-005", size=12, weight=600); s.text(x + 80, 154, "The library shall reopen…", size=13)
    s.rect(x + 370, 70, 290, 200, fill="#fff", stroke=LINE)
    s.text(x + 382, 94, "PRJ-004", size=14, weight=700)
    for i, (k, v) in enumerate([("Level", "L0"), ("Type", "Constraint"), ("Statement", "Phase A shall be…"), ("Status", "Approved")]):
        yy = 124 + i * 34
        s.text(x + 382, yy, k, size=11, fill=MID); s.rect(x + 450, yy - 16, 196, 24, fill="#fff", stroke=LINE, rx=3); s.text(x + 456, yy, v, size=12)
    for i, t in enumerate(["+ Every field in one place, one way of editing for all of them.",
                           "+ The register's rows keep their height; easy to scan.",
                           "+ Titles, notes and tags are still edited in place (short text).",
                           "− One extra step for a wording fix: select, then edit on the right."]):
        s.text(x, 300 + i * 24, t, size=13)
    s.note(40, 590, "Agreed: the statement (and titles, notes, tags) are edited in place in the row; type, level, source, status and the rest in the details panel.")
    s.save("register-pc-alternatives.svg")


# ---------------------------------------------------------------- sprints (round 5)
SPR_ROWS = [  # (wbs, name, kind, lvl, bars [(start_wk, end_wk, label, load)], dur, start, finish)
    ("1", "Library digital catalogue", "g", 0, [(0, 26, "", None)], "26 wk", "Mon 1 Mar", "Fri 27 Aug"),
    ("1.1", "Inception", "g", 1, [(0, 3, "", None)], "3 wk", "Mon 1 Mar", "Fri 19 Mar"),
    ("1.1.1", "Statement of work analysis", "t", 2, [(0, 2, "", None)], "10 d", "Mon 1 Mar", "Fri 12 Mar"),
    ("1.1.2", "Backlog agreed", "m", 2, [(3, 3, "", None)], "0", "Fri 19 Mar", "Fri 19 Mar"),
    ("1.2", "Development sprints · 2 wk · 2 tracks", "s", 1, [(3, 17, "", None)], "14 wk", "Mon 22 Mar", "Fri 25 Jun"),
    ("1.2.A", "Track A — Team A (3 people)", "track", 2, [(3, 5, "A1", 0.92), (5, 7, "A2", 1.0), (7, 9, "A3", 1.1), (9, 11, "A4", 0.88), (11, 13, "A5", 0.95), (13, 15, "A6", 0.96), (15, 17, "A7", 0.5)], "7 sprints", "Mon 22 Mar", "Fri 25 Jun"),
    ("1.2.B", "Track B — Team B (2 people)", "track", 2, [(3, 5, "B1", 0.75), (5, 7, "B2", 1.0), (7, 9, "B3", 0.94), (9, 11, "B4", 0.6)], "4 sprints", "Mon 22 Mar", "Fri 30 Apr"),
    ("1.3", "Verification", "g", 1, [(17, 24, "", None)], "7 wk", "Mon 28 Jun", "Fri 13 Aug"),
    ("1.3.1", "Integration testing", "t", 2, [(17, 19, "", None)], "10 d", "Mon 28 Jun", "Fri 9 Jul"),
    ("1.3.2", "Acceptance testing", "t", 2, [(19, 22, "", None)], "15 d", "Mon 12 Jul", "Fri 30 Jul"),
    ("1.3.3", "Validation", "t", 2, [(22, 24, "", None)], "10 d", "Mon 2 Aug", "Fri 13 Aug"),
    ("1.4", "Deliverables", "g", 1, [(24, 26, "", None)], "", "", ""),
    ("1.4.1", "D-01 Catalogue release 1.0", "m", 2, [(24, 24, "", None)], "0", "Fri 13 Aug", "Fri 13 Aug"),
    ("1.4.2", "D-02 User and staff documentation", "t", 2, [(24, 26, "", None)], "10 d", "Mon 16 Aug", "Fri 27 Aug"),
    ("1.5", "Go-live", "m", 1, [(26, 26, "", None)], "0", "Fri 27 Aug", "Fri 27 Aug"),
]


def sprint_gantt():
    s = Svg(W, H, "S1 — WBS + Gantt with a sprint series (PC)")
    header(s, status="Up to date · 14:32", cn=False, project="Library digital catalogue"); menubar(s, cn=False)
    rh = 30; wbs_w = 640; gx = wbs_w; gw = W - 12 - wbs_w
    s.rect(0, TOP, wbs_w, 30, fill=FILL2)
    for c, cx in [("WBS", 8), ("Name", 56), ("Dur", 380), ("Start", 446), ("Finish", 540)]:
        s.text(cx, TOP + 20, c, size=12, weight=700, fill=MID)
    s.rect(gx, TOP, gw, 30, fill=FILL2)
    weeks = 27; ppw = (gw - 20) / weeks
    for m, wk in [("March 2027", 0), ("April", 4.4), ("May", 8.7), ("June", 13.1), ("July", 17.4), ("August", 21.9)]:
        s.text(gx + 10 + wk * ppw + 2, TOP + 13, m, size=11, weight=700, fill=MID)
    for wk in range(0, weeks, 2):
        s.line(gx + 10 + wk * ppw, TOP + 18, gx + 10 + wk * ppw, TOP + 30, stroke=LINE)
    for i, (wbs, name, kind, lvl, bars, dur, st, fi) in enumerate(SPR_ROWS):
        y = TOP + 30 + i * rh
        if kind in ("s", "track"):
            s.rect(0, y, W - 12, rh, fill="#f7f7f7", stroke="none")
        s.line(0, y + rh, W - 12, y + rh, stroke="#e6e6e6")
        s.text(8, y + 20, wbs, size=12, fill=MID)
        caret = "▾ " if kind in ("g", "s") else ("◆ " if kind == "m" else ("↻ " if kind == "track" else ""))
        s.text(56 + lvl * 16, y + 20, caret + name, size=13, weight=700 if kind in ("g", "s") else 400)
        s.text(380, y + 20, dur, size=12); s.text(446, y + 20, st, size=12); s.text(540, y + 20, fi, size=12)
        for a, b, lab, load in bars:
            bx, bw = gx + 10 + a * ppw, (b - a) * ppw
            if kind in ("g", "s"):
                s.rect(bx, y + 11, bw, 7, fill="#555", stroke="none")
            elif kind == "m":
                s.poly([(bx, y + 7), (bx + 8, y + 15), (bx, y + 23), (bx - 8, y + 15)], fill="#333")
                s.text(bx + 12, y + 20, name if len(name) < 30 else name[:28] + "…", size=11, fill=MID)
            elif kind == "track":
                s.rect(bx + 1, y + 5, bw - 2, 20, fill="#fff", stroke="#777", rx=2)
                fill_w = (bw - 4) * min(load, 1.0)
                s.rect(bx + 2, y + 6, fill_w, 18, fill="#555" if load > 1 else "#bdbdbd", stroke="none", rx=2)
                s.text(bx + bw / 2, y + 19, lab + (" ⚠" if load > 1 else ""), size=11, weight=700, anchor="middle", fill="#fff" if load > 1 else INK)
            else:
                s.rect(bx, y + 7, bw, 16, fill="#bdbdbd", stroke="#777", rx=2)
    # dependency: last sprint -> integration testing
    s.line(gx + 10 + 17 * ppw, TOP + 30 + 5 * rh + 15, gx + 10 + 17 * ppw + 6, TOP + 30 + 5 * rh + 15, stroke=MID)
    s.line(gx + 10 + 17 * ppw + 6, TOP + 30 + 5 * rh + 15, gx + 10 + 17 * ppw + 6, TOP + 30 + 8 * rh + 8, stroke=MID, arrow=True)
    s.line(s and gx + 10 + 3 * ppw - 6, TOP + 30 + 3 * rh + 15, gx + 10 + 3 * ppw - 6, TOP + 30 + 5 * rh + 6, stroke=MID, arrow=True)
    s.line(0, TOP, 0, 0)
    s.line(gx, TOP, gx, H - 28, stroke=LINE, sw=2)
    end = TOP + 30 + len(SPR_ROWS) * rh
    s.text(16, end + 26, "↻ track = one row, one bar per sprint; fill = sprint load vs capacity; ⚠ = overloaded", size=11, fill=MID)
    s.text(16, end + 42, "Features inside sprints are not WBS lines — see them on the Sprint board (S9).", size=11, fill=MID)
    hscroll(s, gx, gw - 224, 0, 1); zoom_compact(s, gx + gw - 222, H - 28 - 22, label="Month", level=2)
    vscroll(s, TOP + 30)
    statusbar(s, "15 nodes · 1 sprint series · 11 sprints · 2 deliverables   |   Plan format v0.1   |   Last change: sprints.yaml at 14:31 by agent/claude")
    s.callout(1, 40, TOP + 30 + 4 * rh + 4); s.note(330, TOP + 30 + 4 * rh - 2, "")
    s.callout(2, 44, TOP + 30 + 5 * rh + 4)
    s.callout(3, gx + 10 + 9 * ppw, TOP + 30 + 5 * rh)
    s.callout(4, gx + 10 + 11 * ppw, TOP + 30 + 6 * rh + 2)
    s.callout(5, gx + 10 + 17 * ppw + 18, TOP + 30 + 7 * rh + 6)
    s.save("sprints-gantt-pc.svg")


def sprint_board():
    s = Svg(W, H, "S9 — Sprint board (PC)")
    header(s, status="Incomplete · 1 gap", cn=False, project="Library digital catalogue"); menubar(s, cn=False)
    # summary strip
    s.rect(0, TOP, W, 44, fill="#fff", stroke=LINE)
    s.text(16, TOP + 27, "Development sprints  ·  2 weeks  ·  2 tracks", size=14, weight=700)
    s.text(380, TOP + 27, "Backlog 274 pd  ·  capacity per sprint: A 24 pd, B 16 pd  ·  needed: A 7, B 4 sprints  →  development ends Fri 25 Jun", size=13)
    s.callout(1, 10, TOP + 6)
    # backlog column
    bx, by, bw = 0, TOP + 44, 330
    s.rect(bx, by, bw, H - 28 - by, fill=FILL)
    s.text(12, by + 24, "Backlog — not in a sprint", size=13, weight=700)
    s.text(bw - 12, by + 24, "38 pd", size=12, fill=MID, anchor="end")
    items = [
        ("e", "E-03 Self-service kiosk", "48 pd", ""),
        ("f", "F-31 Kiosk check-out", "13 pd", "P"),
        ("sf", "SF-311 Scan barcode", "5 pd", "P"),
        ("sf", "SF-312 Print receipt", "3 pd", "P"),
        ("sf", "SF-313 Card payment for fines", "—", ""),
        ("f", "F-32 Kiosk accessibility mode", "8 pd", "P"),
        ("e", "E-04 Staff dashboard", "21 pd", ""),
        ("f", "F-41 Daily loans report", "5 pd", "S"),
        ("f", "F-42 Overdue reminders", "8 pd", "P"),
    ]
    yy = by + 44
    for k, t, est, prov in items:
        if k == "e":
            s.text(12, yy + 16, "▾ " + t, size=12, weight=700); s.text(bw - 12, yy + 16, est, size=12, fill=MID, anchor="end"); yy += 26; continue
        x = 24 if k == "f" else 44
        s.rect(x, yy, bw - x - 10, 34, fill="#fff", rx=4)
        s.text(x + 8, yy + 21, t, size=12)
        s.text(bw - 20, yy + 21, est, size=12, weight=700 if est == "—" else 400, anchor="end")
        yy += 40
    s.callout(2, 6, by + 40)
    s.note(14, yy + 18, "SF-313 has no estimate → flagged, not counted")
    # sprint grid
    gx0 = bw + 10
    cols = [("A1 · 22 Mar–2 Apr", "B1 · 22 Mar–2 Apr"), ("A2 · 5–16 Apr", "B2 · 5–16 Apr"), ("A3 · 19–30 Apr", "B3 · 19–30 Apr"), ("A4 · 3–14 May", "B4 · 3–14 May")]
    loads = [((22, 24), (12, 16)), ((24, 24), (16, 16)), ((26.5, 24), (15, 16)), ((21, 24), (9.5, 16))]
    cards = [
        ([("F-11 Search catalogue", "8 pd"), ("F-12 Book detail page", "5 pd"), ("SF-131 Patron login", "9 pd")], [("F-21 Import legacy records", "12 pd")]),
        ([("F-14 Reserve a book", "13 pd"), ("F-15 Cancel reservation", "3 pd"), ("SF-132 Password reset", "8 pd")], [("F-22 ISBN enrichment", "8 pd"), ("F-23 Cover images", "8 pd")]),
        ([("F-16 Loan history", "8 pd"), ("F-17 Renew a loan", "5 pd"), ("F-18 Notifications", "13.5 pd")], [("F-24 Duplicate cleanup", "15 pd")]),
        ([("F-19 Reading lists", "13 pd"), ("F-20 Share a list", "8 pd")], [("F-25 Data quality report", "9.5 pd")]),
    ]
    cw = (W - 12 - gx0) / 4
    lane_h = (H - 28 - by - 40) / 2
    for li, lane in enumerate(["Track A — Team A (3)", "Track B — Team B (2)"]):
        ly = by + 40 + li * lane_h
        s.text(gx0 + 4, ly - 8 if li == 0 else ly - 2, lane, size=12, weight=700, fill=MID)
    for ci in range(4):
        cx = gx0 + ci * cw
        for li in range(2):
            ly = by + 40 + li * lane_h + 4 + li * 8
            s.rect(cx + 4, ly, cw - 8, lane_h - 22, fill="#fff", rx=6)
            name = cols[ci][li]
            used, cap = loads[ci][li]
            over = used > cap
            s.text(cx + 14, ly + 22, "Sprint " + name, size=12, weight=700)
            # load bar
            s.rect(cx + 14, ly + 32, cw - 36, 10, fill=FILL, stroke=LINE, rx=3)
            s.rect(cx + 14, ly + 32, (cw - 36) * min(used / cap, 1), 10, fill="#555" if over else "#9e9e9e", stroke="none", rx=3)
            s.text(cx + 14, ly + 58, f"{used:g} / {cap} pd" + ("  ⚠ over capacity" if over else ("  · room for %g pd" % (cap - used) if used < cap else "  · full")), size=11, weight=700 if over else 400, fill=INK if over else MID)
            for k, (t, est) in enumerate(cards[ci][li]):
                yy2 = ly + 70 + k * 40
                s.rect(cx + 14, yy2, cw - 36, 34, fill=FILL, rx=4)
                s.text(cx + 22, yy2 + 21, t, size=12)
                s.text(cx + cw - 30, yy2 + 21, est, size=12, anchor="end")
    s.callout(3, gx0 + 2 * cw + 10, by + 44)
    s.callout(4, gx0 + 3 * cw + cw - 22, by + 48)
    s.text(W - 20, by + 30, "A5 – A7, B4 → scroll right", size=11, fill=MID, anchor="end")
    statusbar(s, "Sprint board  ·  11 sprints  ·  1 overloaded  ·  1 item without estimate   |   Last change: sprints.yaml at 14:31 by agent/claude")
    s.save("sprint-board-pc.svg")



# ---------------------------------------------------------------- talking to the plan (round 7, F-09, D55–D65)
# Provenance kinds: S = from a document, P = proposed by the assistant, O = yours (stated by the owner), ✓ = confirmed (D59)
AI_ROWS = [r if r[0] != "1.1.4" else r[:4] + ("O",) + r[5:] for r in ROWS]


def ai_statusbar(s, txt, chip="7 proposed", cn=None):
    s.rect(0, H - 28, W, 28, fill=FILL2, stroke=LINE)
    s.text(16, H - 10, txt, size=12, fill=MID)
    w = s.chip(W - 140, H - 26, chip, h=24, weight=600)
    if cn:
        s.callout(cn, W - 146, H - 26)
    return W - 140, w


def proposed_alternatives():
    s = Svg(W, 640, "S10 — How proposed values stand out: two alternatives")
    for px, title, rec in [(20, "A · Italics  (agreed)", True), (740, "B · Italics and a marked box", False)]:
        s.rect(px, 20, 680, 600, fill="#fff", stroke=INK if rec else LINE, rx=6, sw=2 if rec else 1)
        s.text(px + 16, 48, title, size=15, weight=700, fill=ACCENT if rec else INK)
    rows = [("1.1.1", "Site survey", "5 d", "S"), ("1.1.2", "Architectural design", "80 h effort", "P"),
            ("1.1.4", "Permit approval wait", "20 d", "O"), ("1.2.2", "Electrical rewiring", "120 h effort", "P"),
            ("1.3.1", "Furniture installation", "4 d", "✓")]
    for k, px in enumerate((40, 760)):
        s.rect(px, 70, 640, 30, fill=FILL2)
        for c, cx in [("WBS", 8), ("Name", 60), ("Sizing", 300), ("Source", 440)]:
            s.text(px + cx, 90, c, size=12, weight=700, fill=MID)
        for i, (w, n, sz, pv) in enumerate(rows):
            y = 100 + i * 30
            s.line(px, y + 30, px + 640, y + 30, stroke="#e6e6e6")
            s.text(px + 8, y + 20, w, size=12, fill=MID); s.text(px + 60, y + 20, n, size=13)
            src = {"S": "from brief", "P": "proposed", "O": "yours", "✓": "confirmed"}[pv]
            if pv == "P" and k == 1:
                s.rect(px + 294, y + 5, 120, 21, fill="#fff", stroke=INK, rx=3, dash="3 2")
            s.text(px + 300, y + 20, sz, size=12, italic=pv == "P")
            s.text(px + 440, y + 20, src, size=12, fill=MID, italic=pv == "P")
        s.rect(px, 270, 640, 30, fill=FILL2); s.text(px + 8, 290, "ID          Text", size=12, weight=700, fill=MID)
        s.text(px + 8, 322, "TEC-012", size=12, weight=600); s.text(px + 80, 322, "The entrance shall be step-free.", size=13)
        s.text(px + 8, 352, "ASM-003", size=12, weight=600)
        if k == 1:
            s.rect(px + 74, 337, 470, 21, fill="#fff", stroke=INK, rx=3, dash="3 2")
        s.text(px + 80, 352, "The site is available from 1 March (assumed by the assistant).", size=13, italic=True)
    for i, t in enumerate(["+ Your idea; quiet: the plan still reads as a plan, not as a list of warnings.",
                           "+ Works in every view and in the details panel the same way.",
                           "+ Not colour alone; survives printing and screenshots.",
                           "− Easy to miss in a short value (\"5 d\"): the status-bar count (S10, 3) helps."]):
        s.text(40, 410 + i * 24, t, size=13)
    for i, t in enumerate(["+ Impossible to miss, even on a short value.",
                           "− Busy when most values are proposed, as after a first WBS from a brief.",
                           "− A box reads as \"editable field\" or \"error\" elsewhere in the viewer.",
                           "− More to draw in the Gantt labels and the sprint cards."]):
        s.text(760, 410 + i * 24, t, size=13)
    s.note(40, 600, "Either way: hover or the details panel says who proposed it and why; confirming a value removes the styling at once.")
    s.save("proposed-pc-alternatives.svg")


def proposed_view():
    s = Svg(W, H, "S10 — Proposed values stand out, with the list to review (PC)")
    header(s, status="Incomplete · 3 gaps", branch=None, cn=False); menubar(s, cn=False)
    cols = [c for c in WBS_COLS_FULL if c[0] not in ("Cost", "Structure", "File")]
    wbs_pane(s, 0, TOP, 1040, H - 28 - TOP, cols, rows=AI_ROWS, italic_proposed=True)
    # details panel: origin of each value (D59)
    x, y = 1040, TOP
    s.rect(x, y, W - x, H - 28 - y, fill="#fff", stroke=LINE)
    s.rect(x, y, W - x, 44, fill=FILL2)
    s.text(x + 16, y + 28, "1.2.2  Electrical rewiring", size=15, weight=700); s.text(W - 24, y + 28, "✕", size=14, anchor="end")
    yy = y + 80
    def row(k, v, origin, italic=False):
        nonlocal yy
        s.text(x + 16, yy, k, size=13, fill=MID); s.text(x + 130, yy, v, size=13, italic=italic)
        s.text(x + 130, yy + 18, origin, size=11, fill=MID, italic=True); yy += 46
    s.text(x + 16, yy - 14, "INPUTS", size=11, weight=700, fill=MID); yy += 10
    row("Sizing", "120 h effort", "Proposed by the assistant, 12 Dec 14:31:", italic=True)
    s.text(x + 130, yy - 10, "\"3 rooms × 40 h, from the floor plan\"", size=11, fill=MID, italic=True); yy += 14
    row("Depends on", "FS after 1.1.4", "Yours, 12 Dec 14:35")
    row("Staffing need", "Electrician × 1", "From the brief: brief.md §3.2")
    row("People", "— none named —", "")
    s.callout(2, x + 6, TOP + 112)
    # status-bar list of proposed values
    cx, cw = ai_statusbar(s, "14 nodes · 9 tasks · 3 gaps   |   Last change: 1.1.4 sizing, by you (chat), 14:35", cn=3)
    px, py, pw, ph = W - 470, H - 28 - 290, 460, 284
    s.rect(px, py, pw, ph, fill="#fff", stroke=INK, rx=6, sw=1.5)
    s.text(px + 16, py + 28, "7 proposed values to review", size=14, weight=700)
    items = [("1.1.2 Architectural design", "sizing 80 h effort"), ("1.2.2 Electrical rewiring", "sizing 120 h effort"),
             ("1.2.3 Carpentry and shelving", "sizing 15 d"), ("1.3.2 Catalogue system setup", "sizing 6 d"),
             ("J. Okafor", "rate $70/h"), ("ASM-003", "site available from 1 March"), ("TEC-031", "requirement text")]
    for i, (a, b) in enumerate(items):
        yy2 = py + 56 + i * 28
        s.text(px + 16, yy2, a, size=12); s.text(px + 250, yy2, b, size=12, italic=True, fill=MID)
    s.text(px + 16, py + ph - 14, "Click one to select it. To accept, tell the assistant: \"keep those\".", size=11, fill=MID, italic=True)
    s.callout(1, 336, TOP + 30 + 3 * 30 + 15)
    s.note(20, H - 60, "Proposed values in italics in every view (alternative A). Yours, from a document and confirmed look normal; the Source column and the panel tell them apart.")
    s.save("proposed-pc.svg")


def assistant_live():
    s = Svg(W, H, "S11 — The assistant changes the plan while you watch (PC)")
    header(s, status="Up to date", branch=None, cn=False); menubar(s, cn=False)
    rows = list(AI_ROWS)
    newrows = [("1.2.4", "Fire alarm testing", "t", "2 d", "P", "2.00", "Mon 10 May", "Tue 11 May", "", (70, 72), 2),
               ("1.2.5", "Building inspection", "m", "", "", "0", "Tue 11 May", "Tue 11 May", "", (72, 72), 2)]
    rows = rows[:10] + newrows + rows[10:]
    cols = [c for c in WBS_COLS_SPLIT]
    wbs_pane(s, 0, TOP, 640, H - 28 - TOP, cols, rows=rows, italic_proposed=True, marked=(10, 11, 5), selected=None)
    s.line(640, TOP, 640, H - 28, stroke=LINE, sw=2)
    s.rect(640, TOP, 788, H - 28 - TOP, fill="#fff", stroke="none")
    s.rect(640, TOP, 788, 30, fill=FILL2); s.text(660, TOP + 20, "Gantt (as S1)", size=12, weight=700, fill=MID)
    s.callout(1, 624, TOP + 30 + 10 * 30 + 15)
    s.note(660, TOP + 30 + 10 * 30 + 20, "Rows the assistant just added or changed get a mark at the left;")
    s.note(660, TOP + 30 + 10 * 30 + 38, "it fades after a minute or at your next click.")
    # toast
    tx, ty = W - 440, TOP + 16
    s.rect(tx, ty, 420, 64, fill="#fff", stroke=INK, rx=6, sw=1.5)
    s.text(tx + 14, ty + 26, "The assistant changed the plan", size=13, weight=700)
    s.text(tx + 14, ty + 46, "2 tasks added under 1.2 Construction · 1 sizing changed", size=12, fill=MID)
    s.callout(2, tx - 6, ty)
    ai_statusbar(s, "16 nodes · 11 tasks · 3 gaps   |   Last change: 1.2.4, 1.2.5 added and 1.1.4 sizing, by the assistant, 14:41", chip="9 proposed")
    s.callout(3, 300, H - 28)
    # conflict
    cx, cy = 680, 560
    s.rect(cx, cy, 700, 120, fill=FILL, stroke=INK, rx=4)
    s.text(cx + 14, cy + 26, "⚠ 1.1.4 Permit approval wait was changed by the assistant while you were editing it.", size=12, weight=700)
    s.text(cx + 14, cy + 48, "Your value was not saved:  \"15 d\"    Copy", size=12)
    s.text(cx + 14, cy + 70, "The plan shows the assistant's value (20 d). Type yours again to keep it.", size=12, fill=MID)
    s.text(cx + 14, cy + 100, "Same rule the other way: the assistant is told when you changed an item first (#252).", size=11, fill=MID, italic=True)
    s.callout(4, cx - 6, cy)
    s.save("assistant-live-pc.svg")


def ai_guide():
    s = Svg(W, H, "S12 — Work with AI page, rewritten (PC)")
    header(s, status="Up to date", branch=None, cn=False); menubar(s, cn=False)
    s.rect(0, TOP, W, H - TOP, fill="#ffffff", stroke="none"); s.items[-1] = s.items[-1].replace('fill="#ffffff"', 'fill="#ffffff" fill-opacity="0.7"')
    x, y, w, h = 300, 110, 840, 760
    s.rect(x, y, w, h, fill="#fff", stroke=INK, rx=6, sw=1.5)
    s.text(x + 28, y + 40, "Work on your plan with an AI assistant", size=20, weight=700); s.text(x + w - 24, y + 36, "✕", size=14, anchor="end")
    s.text(x + 28, y + 66, "Tell the assistant what to build or change, in plain words. It works through the planner, and you see the result here.", size=13, fill=MID)
    steps = [
        ("1  Give your assistant the planner", ["Any AI assistant that can use MCP servers can work on your plan. Add the planner to it once:",
                                                 "BOX:For example, Claude Code (in this folder):   claude mcp add planner …          Copy",
                                                 "In another assistant, add an MCP server with the same command in its settings."]),
        ("2  Say what you want", ["“Here's the brief for the office move. Build me a first WBS.”",
                                  "“Permits take 3 weeks, not 6.”    “Put Marie on design at 50%.”",
                                  "“Why does it end in June?”    “Who is overloaded in April?”",
                                  "“Tag the safety requirements ‘Regulatory’.”"]),
        ("3  Watch the plan change here", ["Changes appear as they are saved. What the assistant estimated itself is in italics:",
                                           "it is proposed, not a fact. Values you state are yours."]),
        ("4  Accept or correct", ["Correct any value by saying so. When the proposals look right, say “keep those”: they",
                                  "become confirmed. Before removing something other items depend on, the assistant asks you.",
                                  "There is no undo yet: to reverse a change, ask for the opposite change."]),
    ]
    yy = y + 110
    for t, lines in steps:
        s.text(x + 28, yy, t, size=15, weight=700); yy += 26
        for ln in lines:
            if ln.startswith("BOX:"):
                s.rect(x + 40, yy - 16, w - 80, 30, fill=FILL, rx=4); s.text(x + 52, yy + 4, ln[4:], size=12); yy += 38
            else:
                s.text(x + 40, yy, ln, size=13, fill=INK if ln.startswith("“") else MID); yy += 22
        yy += 18
    s.callout(1, x + 12, y + 110 - 6)
    s.callout(2, x + 12, y + 110 + 120)
    s.note(x + 28, y + h - 24, "No Git, diff or commit in the workflow (D60). Opened from the Work with AI button and Help › Work with AI…")
    s.save("ai-guide-pc.svg")


SCREENS = [main_screen, view_menu, wbs_only, columns_dialog, main_details, not_shown, states, project_info, loading, team_loading, register_view, register_states, register_alternatives, sprint_gantt, sprint_board,
           proposed_alternatives, proposed_view, assistant_live, ai_guide]

if __name__ == "__main__":
    for f in OUT.glob("*.svg"):
        f.unlink()
    for f in SCREENS:
        f()
    print("wrote", len(list(OUT.glob("*.svg"))), "SVG files to", OUT)
