"""Draws the website's own artwork and writes web/src/lib/art.ts:
  TEMPLE — the login page: the Nalanda Mahavihara with letters flying in from every village.
  GATE   — the shutter: the brick gateway of Nalanda with the Dharma chakra on the seam.
Run:  python3 web/scripts/make_art.py"""
import json, math
from pathlib import Path

INK, TER, MAD, IND, SAF, LEAF = "#33210F", "#C3532D", "#93312B", "#2C4B8F", "#E9A21B", "#4F7C3A"
PAPER = "#FBF4E2"


def f(n):
    return f"{n:.1f}".rstrip("0").rstrip(".")


def path(d, stroke=INK, sw=1.8, fill="none", fo=1, d0=0.0, dd=1.2, still=False, extra=""):
    cls = "" if still else ' class="d' + (" f" if fill != "none" else "") + '" pathLength="1"'
    style = "" if still else f' style="--d:{d0}s;--dd:{dd}s;--fo:{fo}"'
    fo_attr = f' fill-opacity="{fo}"' if still and fill != "none" else ""
    return (f'<path{cls} d="{d}" stroke="{stroke}" stroke-width="{sw}" fill="{fill}"{fo_attr}{style}{extra} '
            f'stroke-linecap="round" stroke-linejoin="round"/>')


def circle(cx, cy, r, stroke=INK, sw=1.6, fill="none", fo=1, d0=0.0, dd=1.0, still=False):
    cls = "" if still else ' class="d' + (" f" if fill != "none" else "") + '" pathLength="1"'
    style = "" if still else f' style="--d:{d0}s;--dd:{dd}s;--fo:{fo}"'
    fo_attr = f' fill-opacity="{fo}"' if still and fill != "none" else ""
    return f'<circle{cls} cx="{f(cx)}" cy="{f(cy)}" r="{f(r)}" stroke="{stroke}" stroke-width="{sw}" fill="{fill}"{fo_attr}{style}/>'


def bez(p0, p1, p2, p3, t):
    u = 1 - t
    return (u**3 * p0[0] + 3*u*u*t * p1[0] + 3*u*t*t * p2[0] + t**3 * p3[0],
            u**3 * p0[1] + 3*u*u*t * p1[1] + 3*u*t*t * p2[1] + t**3 * p3[1])


def tang(p, t):
    a, b = bez(*p, max(t - .01, 0)), bez(*p, min(t + .01, 1))
    return math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))


def petal(x, y, ang, ln, w, fill, d0, fo=.75):
    tx, ty = x + ln * math.cos(ang), y + ln * math.sin(ang)
    mx, my = (x + tx) / 2, (y + ty) / 2
    nx, ny = -math.sin(ang), math.cos(ang)
    return path(f"M{f(x)},{f(y)} Q{f(mx + nx * w)},{f(my + ny * w)} {f(tx)},{f(ty)} Q{f(mx - nx * w)},{f(my - ny * w)} {f(x)},{f(y)}Z",
                INK, 1.2, fill, fo, d0, .8)


def arch(x, y_base, w, h, d0, fill="none", fo=.3, sw=1.4):
    """a round-headed niche standing on y_base"""
    r = w / 2
    return path(f"M{f(x)},{f(y_base)} V{f(y_base - h + r)} A{f(r)},{f(r)} 0 0 1 {f(x + w)},{f(y_base - h + r)} V{f(y_base)}Z", INK, sw, fill, fo, d0, .7)


def envelope(x, y, rot, s, d0, bob):
    g = []
    g.append(path("M-30,-20 H30 V20 H-30Z", INK, 2, "#FFFBF0", 1, d0, .8))
    g.append(path("M-30,-20 L0,4 L30,-20", INK, 1.8, "none", 1, d0 + .2, .6))
    g.append(path("M-30,20 L-9,1 M30,20 L9,1", INK, 1.1, "none", .7, d0 + .3, .6))
    g.append(circle(0, 4, 7.5, INK, 1.4, TER, .95, d0 + .4, .5))
    g.append(circle(0, 4, 2.6, INK, 1, SAF, 1, d0 + .5, .3))
    return (f'<g transform="translate({f(x)},{f(y)}) rotate({f(rot)}) scale({s})"><g class="bob" style="--b:{bob}s">'
            + "".join(g) + "</g></g>")


def lotus(cx, cy, r, d0):
    e = []
    for ring, (ln, fill, n, off) in enumerate(((r, "#E7A3A0", 8, 0), (r * .66, TER, 8, math.pi / 8))):
        for i in range(n):
            a = off + i * 2 * math.pi / n
            e.append(petal(cx, cy, a, ln, ln * .34, fill, d0 + ring * .15 + i * .03, .7 if ring else .55))
    e.append(circle(cx, cy, r * .17, INK, 1.2, SAF, 1, d0 + .5, .4))
    return "".join(e)


def temple() -> str:
    e = []
    cx = 300
    # a soft halo behind the temple
    e.append(circle(cx, 410, 168, TER, 1.1, "none", 1, 0.1, 1.6))
    e.append(f'<circle class="fade" cx="{cx}" cy="410" r="160" fill="{SAF}" fill-opacity=".14" style="--d:0.3s"/>')
    # birds
    for bx, by, d0 in ((70, 236, 3.0), (112, 212, 3.15), (452, 224, 3.05), (500, 252, 3.2)):
        e.append(path(f"M{bx},{by} q9,-9 18,0 q9,-9 18,0", INK, 1.5, "none", .8, d0, .7))
    # courtyard arcades on both sides
    for x0, side in ((24, 1), (476, -1)):
        e.append(path(f"M{x0},596 H{x0 + 100} V646 H{x0}Z", INK, 1.8, PAPER, .95, 0.6, .9))
        for i in range(3):
            e.append(arch(x0 + 10 + i * 30, 646, 22, 40, 1.0 + i * .1, IND, .25))
        e.append(path(f"M{x0},596 H{x0 + 100}", TER, 3, "none", .8, 1.1, .6))
    # staircase and the five terraces
    tiers = [(116, 484, 604, 646), (148, 452, 548, 604), (184, 416, 492, 548), (220, 380, 440, 492), (254, 346, 396, 440)]
    for k, (x0, x1, y0, y1) in enumerate(tiers):
        e.append(path(f"M{x0},{y1} V{y0} H{x1} V{y1}Z", INK, 2, PAPER, 1, .5 + k * .18, .9))
        # brick courses
        courses = "".join(f"M{x0 + 3},{y} H{x1 - 3}" for y in range(int(y0 + 12), int(y1 - 4), 12))
        e.append(path(courses, TER, .8, "none", .35, .8 + k * .18, 1.0))
        e.append(path(f"M{x0 - 6},{y0} H{x1 + 6}", TER, 3.2, "none", .85, .7 + k * .18, .7))
        n = 5 - k
        gap = (x1 - x0) / (n + 1)
        for i in range(n):
            nx = x0 + gap * (i + 1) - 10
            if k and n % 2 and i == n // 2:
                continue   # the stairs run through the middle
            e.append(arch(nx, y1 - 5, 20, 28 if k < 3 else 24, 1.6 + k * .15, IND, .28, 1.3))
            e.append(circle(nx + 10, y1 - 20, 2.6, INK, 1, SAF, 1, 1.9 + k * .15, .3))
    e.append(path("M272,646 L284,440 M328,646 L316,440", INK, 1.8, "none", 1, 1.4, 1.2))
    e.append(path("".join(f"M{f(272 + (646 - y) * .0583)},{y} H{f(328 - (646 - y) * .0583)}" for y in range(634, 444, -14)), INK, 1.2, "none", .85, 1.6, 1.2))
    # dome, railing, umbrellas and finial
    e.append(path("M262,396 Q300,298 338,396Z", INK, 2, TER, .35, 2.6, 1.0))
    e.append(path("M286,344 H314 V330 H286Z", INK, 1.8, PAPER, 1, 3.0, .6))
    for y, w in ((322, 24), (312, 17), (303, 11)):
        e.append(path(f"M{300 - w},{y} H{300 + w}", INK, 3, "none", 1, 3.2, .5))
    e.append(path("M300,300 V278", INK, 2, "none", 1, 3.4, .4))
    e.append(circle(300, 273, 5, INK, 1.4, SAF, 1, 3.5, .4))
    e.append(path("M300,282 q16,-2 20,6 q-12,2 -20,-2", INK, 1.2, TER, .9, 3.6, .5))
    # the pond
    for i, y in enumerate((668, 684, 700)):
        d = f"M40,{y} " + "q15,-8 30,0 t30,0 " * 9
        e.append(path(d, IND if i != 1 else TER, 1.4, "none", .75, 0.5 + i * .15, 1.5))
    for lx, ly, r, d0 in ((150, 686, 22, 3.0), (300, 694, 26, 3.15), (450, 686, 22, 3.3)):
        e.append(path(f"M{lx - r - 12},{ly + 6} Q{lx},{ly + 15} {lx + r + 12},{ly + 6} Q{lx},{ly - 5} {lx - r - 12},{ly + 6}Z", INK, 1.2, LEAF, .55, d0 - .2, .6))
        e.append(lotus(lx, ly, r, d0))
    # letters flying in from the villages, along dotted paths
    left = ((46, 584), (40, 440), (120, 340), (252, 330))
    right = ((554, 584), (560, 440), (480, 340), (348, 330))
    for p in (left, right):
        d = f"M{p[0][0]},{p[0][1]} C{p[1][0]},{p[1][1]} {p[2][0]},{p[2][1]} {p[3][0]},{p[3][1]}"
        e.append(f'<path class="fade dots" d="{d}" fill="none" stroke="{TER}" stroke-width="2.2" stroke-linecap="round" stroke-dasharray="1 9" style="--d:2.2s"/>')
    for p, ts, base, flip in ((left, (.2, .46, .72), 3.4, 1), (right, (.24, .5, .76), 3.7, -1)):
        for j, t in enumerate(ts):
            x, y = bez(*p, t)
            rot = tang(p, t) * .35 - 8 * flip
            e.append(envelope(x, y, rot, [1.0, .8, .62][j] * .92, base + j * .22, 6 + j * 1.3))
    return '<svg viewBox="0 150 600 600" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Nalanda Mahavihara with letters arriving">' + "".join(e) + "</svg>"


def gate() -> str:
    W, H = 1000, 700
    e = []
    # brick wall, running bond
    rows = range(-1, 27)
    hor = "".join(f"M-20,{y * 28} H1020" for y in rows)
    ver = []
    for r in rows:
        off = 32 if r % 2 else 0
        for x in range(-64 + off, 1040, 64):
            ver.append(f"M{x},{r * 28} v28")
    e.append('<defs><radialGradient id="gv" cx=".5" cy=".5" r=".72"><stop offset=".55" stop-color="#33210F" stop-opacity="0"/><stop offset="1" stop-color="#33210F" stop-opacity=".2"/></radialGradient></defs>')
    e.append(path(hor, TER, 1.1, "none", still=True, extra=' stroke-opacity=".28"'))
    e.append(path("".join(ver), TER, 1.1, "none", still=True, extra=' stroke-opacity=".28"'))
    e.append(f'<rect x="-20" y="-20" width="1040" height="740" fill="url(#gv)"/>')
    # the arch: a pointed doorway, inner field lighter than the wall
    def arch_path(inset):
        cx, half, spring, rr = 500, 300 - inset, 440, 300 - inset
        top = spring - rr * 1.15
        return (f"M{cx - half},760 V{spring} C{cx - half},{spring - rr * .55} {cx - half * .45},{top + 70} {cx},{top} "
                f"C{cx + half * .45},{top + 70} {cx + half},{spring - rr * .55} {cx + half},{spring} V760Z")
    e.append(path(arch_path(0), INK, 3, "#FBF4E2", 1, still=True))
    e.append(path(arch_path(14), TER, 1.6, "none", still=True))
    e.append(path(arch_path(28), INK, 1.2, "none", still=True, extra=' stroke-opacity=".6"'))
    # bronze studs along the inner edge of the arch, like the studded doors of old gateways
    cxa, half2, spring2, rr2 = 500, 300 - 21, 440, 300 - 21
    top2 = spring2 - rr2 * 1.15
    segs = [((cxa - half2, 760), (cxa - half2, spring2))]
    pts = []
    def lerp(p, q, t): return (p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t)
    for t in [i / 40 for i in range(41)]:
        pts.append(lerp((cxa - half2, 760), (cxa - half2, spring2), t))
    P = [(cxa - half2, spring2), (cxa - half2, spring2 - rr2 * .55), (cxa - half2 * .45, top2 + 70), (cxa, top2)]
    for t in [i / 80 for i in range(1, 81)]:
        pts.append(bez(*P, t))
    acc, last = 0.0, pts[0]
    studs = []
    for p in pts[1:]:
        acc += math.dist(p, last); last = p
        if acc >= 34:
            acc = 0; studs.append(p)
    for (x, y) in studs:
        if y < top2 + 46 and abs(x - 500) < 40:
            continue
        for xx in (x, 1000 - x):
            e.append(circle(xx, y, 5.2, INK, 1.3, SAF, 1, still=True))
    # keystone lotus bud at the top of the arch
    ky = 440 - 300 * 1.15
    e.append(path(f"M500,{f(ky + 34)} C470,{f(ky + 10)} 474,{f(ky - 18)} 500,{f(ky - 34)} C526,{f(ky - 18)} 530,{f(ky + 10)} 500,{f(ky + 34)}Z", INK, 2, TER, .85, still=True))
    e.append(path(f"M500,{f(ky + 30)} C486,{f(ky + 8)} 488,{f(ky - 14)} 500,{f(ky - 26)}", INK, 1.2, "none", still=True))
    # the Dharma chakra on the seam
    cx, cy, R = 500, 376, 168
    e.append(circle(cx, cy, R + 16, TER, 1.4, "none", still=True))
    e.append(circle(cx, cy, R, INK, 3, "#F7EDD6", 1, still=True))
    e.append(circle(cx, cy, R - 14, INK, 1.4, "none", still=True))
    for i in range(12):          # a ring of lotus petals around the wheel
        a = i * math.pi / 6 + math.pi / 12
        px, py = cx + (R + 18) * math.cos(a), cy + (R + 18) * math.sin(a)
        d = f"M{f(px)},{f(py)} Q{f(cx + (R + 36) * math.cos(a - .07))},{f(cy + (R + 36) * math.sin(a - .07))} {f(cx + (R + 64) * math.cos(a))},{f(cy + (R + 64) * math.sin(a))} Q{f(cx + (R + 36) * math.cos(a + .07))},{f(cy + (R + 36) * math.sin(a + .07))} {f(px)},{f(py)}Z"
        e.append(path(d, INK, 1.2, IND if i % 2 else TER, .7, still=True))
    spokes, dots = [], []
    for i in range(24):
        a = i * math.pi / 12
        spokes.append(f"M{f(cx + 26 * math.cos(a))},{f(cy + 26 * math.sin(a))} L{f(cx + (R - 14) * math.cos(a))},{f(cy + (R - 14) * math.sin(a))}")
        b = a + math.pi / 24
        dots.append(f"M{f(cx + (R - 7) * math.cos(b))},{f(cy + (R - 7) * math.sin(b))} l0.1,0.1")
    e.append(path("".join(spokes), INK, 2, "none", still=True))
    e.append(path("".join(dots), TER, 5, "none", still=True))
    for i in range(24):          # a small petal on every spoke, like the tips on the wheel at Sarnath
        a = i * math.pi / 12
        px, py = cx + (R - 44) * math.cos(a), cy + (R - 44) * math.sin(a)
        e.append(path(f"M{f(px)},{f(py)} L{f(px + 12 * math.cos(a + .35))},{f(py + 12 * math.sin(a + .35))} L{f(px + 24 * math.cos(a))},{f(py + 24 * math.sin(a))} L{f(px + 12 * math.cos(a - .35))},{f(py + 12 * math.sin(a - .35))}Z", INK, 1, IND if i % 2 else TER, .75, still=True))
    e.append(circle(cx, cy, 26, INK, 2.2, SAF, 1, still=True))
    e.append(circle(cx, cy, 10, INK, 1.4, INK, 1, still=True))
    # a ribbon of lotuses under the wheel, and the stone steps
    for i, x in enumerate(range(360, 660, 40)):
        e.append(path(f"M{x},636 q-10,-18 0,-30 q10,12 0,30Z", INK, 1.4, TER if i % 2 else IND, .7, still=True))
    for i, x in enumerate(range(340, 680, 68)):      # small niches with a lamp, like a gateway's lower panel
        e.append(path(f"M{x},740 V706 A22,22 0 0 1 {x + 44},706 V740Z", INK, 1.6, IND, .18, still=True))
        e.append(path(f"M{x + 22},724 q-6,-8 0,-16 q6,8 0,16Z", INK, 1, SAF, 1, still=True))
    e.append(path("M240,690 H760", TER, 2.4, "none", still=True))
    e.append(path("".join(f"M{x},690 l8,-9 l8,9" for x in range(240, 760, 16)), TER, 1.2, "none", still=True, extra=' stroke-opacity=".7"'))
    for k in range(0):
        e.append(path(f"M{300 - 20 * k},{674 + k * 26} H{700 + 20 * k}", INK, 2, "none", still=True, extra=' stroke-opacity=".55"'))
    return f'<svg viewBox="0 0 {W} {H}" preserveAspectRatio="xMidYMid slice" xmlns="http://www.w3.org/2000/svg">' + "".join(e) + "</svg>"


out = Path(__file__).resolve().parent.parent / "src/lib/art.ts"
out.write_text("// Generated by web/scripts/make_art.py — the login temple and the shutter's gateway.\n"
               f"export const TEMPLE = {json.dumps(temple())};\nexport const GATE = {json.dumps(gate())};\n")
print("wrote", out)
