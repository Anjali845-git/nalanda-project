"""Draws the website's own Mithila artwork (the Tree of Life for the login page and the lattice gate
for the shutter) and writes web/src/lib/art.ts.   Run:  python3 web/scripts/make_art.py"""
import json, math
from pathlib import Path

INK, TER, MAD, IND, SAF, LEAF = "#33210F", "#C3532D", "#93312B", "#2C4B8F", "#E9A21B", "#4F7C3A"
CYCLE = [TER, LEAF, IND, SAF, MAD]


def f(n):
    return f"{n:.1f}".rstrip("0").rstrip(".")


def path(d, stroke=INK, sw=2.2, fill="none", fo=1, d0=0.0, dd=1.2, still=False):
    cls = "" if still else ' class="d' + (" f" if fill != "none" else "") + '" pathLength="1"'
    style = "" if still else f' style="--d:{d0}s;--dd:{dd}s;--fo:{fo}"'
    fo_attr = f' fill-opacity="{fo}"' if still and fill != "none" else ""
    return (f'<path{cls} d="{d}" stroke="{stroke}" stroke-width="{sw}" fill="{fill}"{fo_attr}{style} '
            f'stroke-linecap="round" stroke-linejoin="round"/>')


def circle(cx, cy, r, stroke=INK, sw=2, fill="none", fo=1, d0=0.0, dd=1.0, still=False):
    cls = "" if still else ' class="d' + (" f" if fill != "none" else "") + '" pathLength="1"'
    style = "" if still else f' style="--d:{d0}s;--dd:{dd}s;--fo:{fo}"'
    fo_attr = f' fill-opacity="{fo}"' if still and fill != "none" else ""
    return f'<circle{cls} cx="{f(cx)}" cy="{f(cy)}" r="{f(r)}" stroke="{stroke}" stroke-width="{sw}" fill="{fill}"{fo_attr}{style}/>'


def bez(p0, p1, p2, p3, t):
    u = 1 - t
    return (u**3 * p0[0] + 3*u*u*t * p1[0] + 3*u*t*t * p2[0] + t**3 * p3[0],
            u**3 * p0[1] + 3*u*u*t * p1[1] + 3*u*t*t * p2[1] + t**3 * p3[1])


def tangent(p0, p1, p2, p3, t):
    a, b = bez(p0, p1, p2, p3, max(t - .01, 0)), bez(p0, p1, p2, p3, min(t + .01, 1))
    return math.atan2(b[1] - a[1], b[0] - a[0])


def leaf(x, y, ang, ln, w, fill, d0, sw=1.7):
    tx, ty = x + ln * math.cos(ang), y + ln * math.sin(ang)
    mx, my = (x + tx) / 2, (y + ty) / 2
    nx, ny = -math.sin(ang), math.cos(ang)
    c1, c2 = (mx + nx * w, my + ny * w), (mx - nx * w, my - ny * w)
    d = f"M{f(x)},{f(y)} Q{f(c1[0])},{f(c1[1])} {f(tx)},{f(ty)} Q{f(c2[0])},{f(c2[1])} {f(x)},{f(y)}Z"
    rib = f"M{f(x)},{f(y)} L{f(x + ln * .8 * math.cos(ang))},{f(y + ln * .8 * math.sin(ang))}"
    return path(d, INK, sw, fill, .88, d0, .9) + path(rib, INK, 1.1, "none", 1, d0 + .15, .6)


def mirror(pts):
    return [(600 - x, y) for x, y in pts]


# ───────────────────────── Tree of Life (login page) ─────────────────────────
def tree() -> str:
    e = []
    # ground: three rows of waves and roots
    for i, y in enumerate((752, 768, 784)):
        d = f"M50,{y}" + " q15,-9 30,0 t30,0" * 8 + " t30,0" * 0
        d = f"M50,{y} " + "q15,-9 30,0 t30,0 " * 8
        e.append(path(d, IND if i != 1 else TER, 2, "none", 1, 0.1 + i * .15, 1.4))
    e.append(path("M282,728 C262,742 232,748 196,750", INK, 2.6, "none", 1, .2, .8))
    e.append(path("M318,728 C338,742 368,748 404,750", INK, 2.6, "none", 1, .2, .8))
    # trunk: two edges, hatching between them
    e.append(path("M282,728 C284,650 287,560 291,466", INK, 3.4, "none", 1, .3, 1.4))
    e.append(path("M318,728 C316,650 313,560 309,466", INK, 3.4, "none", 1, .3, 1.4))
    hatch = "".join(f"M{f(286 + (466 - y) * -.02)},{y} L{f(314 - (466 - y) * -.02)},{y + 7}" for y in range(490, 720, 20))
    e.append(path(hatch, TER, 1.5, "none", .9, .8, 1.6))
    # branches (left; right is the mirror image)
    L = [  # (p0, p1, p2, p3)
        ((290, 600), (236, 596), (186, 572), (146, 528)),
        ((292, 534), (246, 520), (206, 486), (178, 432)),
        ((296, 484), (262, 446), (240, 398), (236, 340)),
    ]
    crown = ((300, 470), (300, 400), (300, 300), (300, 232))
    ends = []
    for k, (p0, p1, p2, p3) in enumerate(L):
        for side in (1, -1):
            q = [p0, p1, p2, p3] if side == 1 else [(600 - x, y) for x, y in (p0, p1, p2, p3)]
            d = f"M{f(q[0][0])},{f(q[0][1])} C{f(q[1][0])},{f(q[1][1])} {f(q[2][0])},{f(q[2][1])} {f(q[3][0])},{f(q[3][1])}"
            e.append(path(d, INK, 3, "none", 1, .9 + k * .3, 1.1))
            # leaves along the branch
            for j, t in enumerate((.35, .55, .75)):
                x, y = bez(*q, t)
                a = tangent(*q, t)
                for s in (-1, 1):
                    e.append(leaf(x, y, a + s * 1.0, 26 + k * 2, 8, CYCLE[(k + j + (s > 0)) % 5], 1.5 + k * .3 + j * .12))
            ends.append((q[3], tangent(*q, 1)))
    d = f"M300,470 C300,400 300,300 300,232"
    e.append(path(d, INK, 3, "none", 1, 1.1, 1.2))
    for t in (.3, .5, .7):
        x, y = bez(*crown, t)
        for s in (-1, 1):
            e.append(leaf(x, y, -math.pi / 2 + s * .9, 30, 9, CYCLE[int(t * 10 + (s > 0)) % 5], 1.8 + t))
    # fruit at every branch end
    for k, ((x, y), a) in enumerate(ends):
        e.append(circle(x, y, 11, INK, 2, SAF if k % 2 else TER, .95, 2.0 + k * .08, .6))
        e.append(circle(x, y, 4, INK, 1.4, INK, 1, 2.3 + k * .08, .4))
        for s in (-1, 1):
            e.append(leaf(x, y, a + s * .55, 34, 9, CYCLE[(k + (s > 0)) % 5], 2.1 + k * .08))
    # the crown flower
    cx, cy = 300, 200
    for i in range(12):
        a = i * math.pi / 6
        e.append(leaf(cx + 24 * math.cos(a), cy + 24 * math.sin(a), a, 34, 10, IND if i % 2 else TER, 2.4 + i * .04))
    e.append(circle(cx, cy, 25, INK, 2.2, SAF, 1, 2.9, .8))
    e.append(circle(cx, cy, 15, INK, 1.6, TER, 1, 3.0, .7))
    e.append(circle(cx, cy, 6, INK, 1.4, INK, 1, 3.1, .5))
    # sun and moon
    sx, sy = 92, 118
    e.append(circle(sx, sy, 32, INK, 2.2, SAF, 1, 2.6, .9))
    e.append(circle(sx, sy, 44, TER, 1.6, "none", 1, 2.7, 1.0))
    e.append(path("".join(f"M{f(sx + 50 * math.cos(i * math.pi / 8))},{f(sy + 50 * math.sin(i * math.pi / 8))} L{f(sx + 62 * math.cos(i * math.pi / 8))},{f(sy + 62 * math.sin(i * math.pi / 8))}" for i in range(16)), TER, 1.8, "none", 1, 2.9, 1.0))
    mx, my = 508, 118
    e.append(path(f"M{mx + 8},{my - 38} A38,38 0 0 0 {mx + 8},{my + 38} A52,52 0 0 1 {mx + 8},{my - 38} Z", INK, 2.2, IND, .9, 2.6, 1.1))
    for dx, dy in ((-44, -26), (-52, 4), (-40, 34)):
        e.append(circle(mx + dx - 6, my + dy, 3, SAF, 1.4, SAF, 1, 3.2, .4))
    # two parrots, facing each other on the middle branches
    def parrot(x, y, flip, d0):
        g = []
        g.append(path("M4,-4 C-22,12 -46,42 -60,80 C-32,62 -8,36 16,6 Z", INK, 2, IND, .85, d0 + .3, .9))
        g.append(path("M12,2 C-6,28 -20,54 -22,86 C0,62 14,36 26,8 Z", INK, 2, TER, .85, d0 + .35, .9))
        g.append(path("M0,0 C-8,-32 12,-60 36,-58 C60,-56 68,-30 54,-10 C46,0 22,6 0,0 Z", INK, 2.4, LEAF, .88, d0, 1.1))
        g.append(path("M14,-34 C28,-18 42,-16 52,-26", INK, 1.8, "none", 1, d0 + .5, .7))
        g.append(path("M18,-24 C30,-12 42,-10 50,-18", SAF, 1.6, "none", 1, d0 + .55, .7))
        g.append(circle(42, -66, 17, INK, 2.2, LEAF, .88, d0 + .2, .8))
        g.append(circle(36, -62, 7, SAF, 1.2, SAF, .9, d0 + .6, .4))
        g.append(path("M54,-70 q16,2 11,19 q-9,-5 -11,-14 z", INK, 1.8, TER, 1, d0 + .5, .6))
        g.append(circle(45, -70, 3, INK, 1, INK, 1, d0 + .7, .3))
        t = f"translate({x},{y})" + (" scale(-1,1)" if flip else "") + " scale(.9)"
        return f'<g transform="{t}">' + "".join(g) + "</g>"
    e.append(parrot(166, 436, False, 2.7))
    e.append(parrot(434, 436, True, 2.9))
    return '<svg viewBox="0 0 600 800" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Tree of life">' + "".join(e) + "</svg>"


# ───────────────────────── Lattice gate (the shutter) ─────────────────────────
def gate() -> str:
    W, H, step = 1000, 700, 72
    e = []
    dia, inner, dots = [], [], []
    for r in range(-1, 9):
        for c in range(-1, 15):
            cx, cy = 500 + (c - 6.5) * step, 350 + (r - 3.5) * step
            h = step / 2
            dia.append(f"M{f(cx)},{f(cy - h)} L{f(cx + h)},{f(cy)} L{f(cx)},{f(cy + h)} L{f(cx - h)},{f(cy)}Z")
            k = h * .55
            inner.append(f"M{f(cx)},{f(cy - k)} L{f(cx + k)},{f(cy)} L{f(cx)},{f(cy + k)} L{f(cx - k)},{f(cy)}Z")
            dots.append(f"M{f(cx - 3.5)},{f(cy)} a3.5,3.5 0 1,0 7,0 a3.5,3.5 0 1,0 -7,0")
    e.append(path("".join(dia), INK, 1.7, "none", still=True))
    e.append(path("".join(inner), TER, 1.5, "none", still=True))
    e.append(path("".join(dots), SAF, 1, SAF, 1, still=True))
    # alternate diamonds get a soft fill so the lattice reads as carved stone
    fills = []
    for r in range(-1, 9):
        for c in range(-1, 15):
            if (r + c) % 2:
                continue
            cx, cy = 500 + (c - 6.5) * step, 350 + (r - 3.5) * step
            k = step * .27
            fills.append(f"M{f(cx)},{f(cy - k)} L{f(cx + k)},{f(cy)} L{f(cx)},{f(cy + k)} L{f(cx - k)},{f(cy)}Z")
    e.append(path("".join(fills), INK, 0, IND, .22, still=True))
    # sawtooth bands, top and bottom
    for y0, up in ((120, True), (580, False)):
        a, b = [], []
        for i, x in enumerate(range(-20, 1040, 36)):
            tri = (f"M{x},{y0 + 26} L{x + 18},{y0} L{x + 36},{y0 + 26}Z" if up else f"M{x},{y0} L{x + 18},{y0 + 26} L{x + 36},{y0}Z")
            (a if i % 2 else b).append(tri)
        e.append(f'<rect x="-20" y="{y0 + (26 if up else -2)}" width="1040" height="2" fill="{INK}"/>')
        e.append(path("".join(a), INK, 1.4, TER, .9, still=True))
        e.append(path("".join(b), INK, 1.4, IND, .85, still=True))
    # the column of medallions along the seam
    e.append(f'<rect x="466" y="-40" width="68" height="780" fill="#F7EDD6" stroke="{INK}" stroke-width="2.4"/>')
    e.append(f'<rect x="474" y="-40" width="52" height="780" fill="none" stroke="{TER}" stroke-width="1.4"/>')
    for i, y in enumerate(range(10, 700, 84)):
        e.append(circle(500, y, 25, INK, 2, IND if i % 2 else TER, .9, still=True))
        e.append(circle(500, y, 15, INK, 1.4, "#F7EDD6", 1, still=True))
        e.append(circle(500, y, 6, INK, 1.2, SAF, 1, still=True))
        e.append(path("".join(f"M{f(500 + 31 * math.cos(a))},{f(y + 31 * math.sin(a))} l{f(4 * math.cos(a))},{f(4 * math.sin(a))}" for a in [i * math.pi / 4 for i in range(8)]), INK, 2, "none", still=True))
        if y + 42 < 700:
            e.append(path(f"M500,{y + 33} l9,9 l-9,9 l-9,-9Z", INK, 1.6, SAF, 1, still=True))
    return f'<svg viewBox="0 0 {W} {H}" preserveAspectRatio="xMidYMid slice" xmlns="http://www.w3.org/2000/svg">' + "".join(e) + "</svg>"


out = Path(__file__).resolve().parent.parent / "src/lib/art.ts"
out.write_text("// Generated by web/scripts/make_art.py — the login Tree of Life and the shutter's lattice gate.\n"
               f"export const TREE = {json.dumps(tree())};\nexport const GATE = {json.dumps(gate())};\n")
print("wrote", out)
