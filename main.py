"""Deny Everything: an editorial cartoon of a golden retriever who has
absolutely no idea what happened to the sofa cushion.

Pure standard library: a tiny scanline rasterizer (ellipses, polygons,
round-capped strokes, a stroke font) renders at 2x and box-filters down,
then a hand-written PNG encoder saves /output/entry.png.
Deterministic: all scatter comes from a fixed-seed RNG.
"""
import math
import os
import random
import struct
import zlib

SIZE = 1024
SS = 2  # supersampling factor


def hexc(h):
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


INK = hexc("2a1a10")
WALL = hexc("f4e4c6")
WALL_STRIPE = hexc("ecd7b2")
FLOOR = hexc("b97f4c")
FLOOR_LINE = hexc("9a6438")
SOFA = hexc("2f7d86")
SOFA_DARK = hexc("1f5960")
SOFA_LIGHT = hexc("4aa0a8")
LEG = hexc("4a2c18")
GOLD = hexc("e3a447")
GOLD_DARK = hexc("c27a2c")
CREAM = hexc("f7dca6")
WHITE = hexc("ffffff")
FLUFF_SHADE = hexc("e4e8ec")
NOSE = hexc("2a1a10")
COLLAR = hexc("d43b33")
HOLE = hexc("123a3f")


class Canvas:
    def __init__(self, size, ss, bg):
        self.ss = ss
        self.W = self.H = size * ss
        self.px = bytearray(bytes(bg) * (self.W * self.H))

    # -- primitive span fill (device pixels) --
    def _span(self, y, a, b, cb):
        if a < 0:
            a = 0
        if b > self.W:
            b = self.W
        if b > a:
            o = 3 * (y * self.W)
            self.px[o + 3 * a:o + 3 * b] = cb * (b - a)

    def rect(self, x0, y0, x1, y1, col):
        s = self.ss
        cb = bytes(col)
        for y in range(max(0, int(y0 * s)), min(self.H, int(y1 * s))):
            self._span(y, int(x0 * s), int(x1 * s), cb)

    def ellipse(self, cx, cy, rx, ry, col, rot=0.0):
        s = self.ss
        cx, cy, rx, ry = cx * s, cy * s, rx * s, ry * s
        if rx <= 0 or ry <= 0:
            return
        c, sn = math.cos(rot), math.sin(rot)
        ix, iy = 1.0 / (rx * rx), 1.0 / (ry * ry)
        A = c * c * ix + sn * sn * iy
        Bk = 2 * c * sn * (ix - iy)
        Ck = sn * sn * ix + c * c * iy
        hh = math.sqrt(rx * rx * sn * sn + ry * ry * c * c)
        cb = bytes(col)
        for y in range(max(0, int(cy - hh)), min(self.H, int(cy + hh) + 1)):
            v = y + 0.5 - cy
            B = Bk * v
            C = Ck * v * v - 1
            d = B * B - 4 * A * C
            if d < 0:
                continue
            r = math.sqrt(d)
            u0 = (-B - r) / (2 * A)
            u1 = (-B + r) / (2 * A)
            self._span(y, int(cx + u0 + 0.5), int(cx + u1 + 0.5), cb)

    def circle(self, cx, cy, r, col):
        self.ellipse(cx, cy, r, r, col)

    def poly(self, pts, col):
        s = self.ss
        P = [(x * s, y * s) for x, y in pts]
        edges = []
        n = len(P)
        for i in range(n):
            x0, y0 = P[i]
            x1, y1 = P[(i + 1) % n]
            if y0 == y1:
                continue
            if y0 > y1:
                x0, y0, x1, y1 = x1, y1, x0, y0
            edges.append((y0, y1, x0, (x1 - x0) / (y1 - y0)))
        if not edges:
            return
        ymin = max(0, int(min(e[0] for e in edges)))
        ymax = min(self.H - 1, int(max(e[1] for e in edges)) + 1)
        cb = bytes(col)
        for y in range(ymin, ymax + 1):
            yc = y + 0.5
            xs = [x0 + (yc - y0) * k for (y0, y1, x0, k) in edges if y0 <= yc < y1]
            if len(xs) < 2:
                continue
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self._span(y, int(xs[i] + 0.5), int(xs[i + 1] + 0.5), cb)

    def line(self, p0, p1, w, col):
        (x0, y0), (x1, y1) = p0, p1
        dx, dy = x1 - x0, y1 - y0
        L = math.hypot(dx, dy)
        h = w / 2.0
        if L > 0:
            nx, ny = -dy / L * h, dx / L * h
            self.poly([(x0 + nx, y0 + ny), (x1 + nx, y1 + ny),
                       (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)], col)
        self.circle(x0, y0, h, col)
        self.circle(x1, y1, h, col)

    def polyline(self, pts, w, col, closed=False):
        seq = list(pts) + ([pts[0]] if closed else [])
        for a, b in zip(seq, seq[1:]):
            self.line(a, b, w, col)

    def shape(self, pts, col, ow=6, ink=INK):
        """Filled polygon with a cartoon outline."""
        self.poly(pts, col)
        self.polyline(pts, ow, ink, closed=True)

    def oval(self, cx, cy, rx, ry, col, rot=0.0, ow=6, ink=INK):
        """Filled ellipse with a cartoon outline."""
        self.ellipse(cx, cy, rx + ow / 2, ry + ow / 2, ink, rot)
        self.ellipse(cx, cy, rx - ow / 2, ry - ow / 2, col, rot)

    def blob(self, circles, col, ow=6, ink=INK):
        """Union of circles with a single outline around the union."""
        for x, y, r in circles:
            self.circle(x, y, r + ow / 2, ink)
        for x, y, r in circles:
            self.circle(x, y, r - ow / 2, col)

    def downsample(self):
        s = self.ss
        if s == 1:
            return bytes(self.px)
        W = self.W
        w = W // s
        out = bytearray(w * w * 3)
        px = self.px
        row = W * 3
        for y in range(w):
            r0 = px[(2 * y) * row:(2 * y + 1) * row]
            r1 = px[(2 * y + 1) * row:(2 * y + 2) * row]
            o = y * w * 3
            for i in range(0, row, 6):
                out[o] = (r0[i] + r0[i + 3] + r1[i] + r1[i + 3] + 2) >> 2
                out[o + 1] = (r0[i + 1] + r0[i + 4] + r1[i + 1] + r1[i + 4] + 2) >> 2
                out[o + 2] = (r0[i + 2] + r0[i + 5] + r1[i + 2] + r1[i + 5] + 2) >> 2
                o += 3
        return bytes(out)


def ellipse_pts(cx, cy, rx, ry, a0=0.0, a1=2 * math.pi, n=48):
    return [(cx + rx * math.cos(a0 + (a1 - a0) * i / n),
             cy + ry * math.sin(a0 + (a1 - a0) * i / n)) for i in range(n + 1)]


def rrect(x0, y0, x1, y1, r, n=8):
    pts = []
    for cx, cy, a in ((x1 - r, y0 + r, -math.pi / 2), (x1 - r, y1 - r, 0.0),
                      (x0 + r, y1 - r, math.pi / 2), (x0 + r, y0 + r, math.pi)):
        for i in range(n + 1):
            t = a + (math.pi / 2) * i / n
            pts.append((cx + r * math.cos(t), cy + r * math.sin(t)))
    return pts


# ---------------------------------------------------------------- stroke font
GLYPHS = {
    "A": [[(0, 6), (2, 0), (4, 6)], [(0.8, 3.8), (3.2, 3.8)]],
    "C": [[(4, 1), (3, 0), (1, 0), (0, 1), (0, 5), (1, 6), (3, 6), (4, 5)]],
    "H": [[(0, 0), (0, 6)], [(4, 0), (4, 6)], [(0, 3), (4, 3)]],
    "I": [[(2, 0), (2, 6)], [(1, 0), (3, 0)], [(1, 6), (3, 6)]],
    "N": [[(0, 6), (0, 0), (4, 6), (4, 0)]],
    "O": [[(1, 0), (3, 0), (4, 1), (4, 5), (3, 6), (1, 6), (0, 5), (0, 1), (1, 0)]],
    "S": [[(4, 1), (3, 0), (1, 0), (0, 1), (0, 2), (1, 3), (3, 3), (4, 4),
           (4, 5), (3, 6), (1, 6), (0, 5)]],
    "T": [[(0, 0), (4, 0)], [(2, 0), (2, 6)]],
    "U": [[(0, 0), (0, 5), (1, 6), (3, 6), (4, 5), (4, 0)]],
    "W": [[(0, 0), (1, 6), (2, 2), (3, 6), (4, 0)]],
    "?": [[(0, 1), (1, 0), (3, 0), (4, 1), (4, 2), (2, 3.5), (2, 4.3)], [(2, 5.9), (2, 6)]],
    " ": [],
}


def text_width(s, sc):
    return len(s) * 6 * sc - 2 * sc


def draw_text(cv, s, cx, top, sc, w, col=INK):
    x = cx - text_width(s, sc) / 2
    for ch in s:
        for stroke in GLYPHS[ch]:
            cv.polyline([(x + gx * sc, top + gy * sc) for gx, gy in stroke], w, col)
        x += 6 * sc


# ---------------------------------------------------------------- the scene
def fluff_puff(rng, x, y, r, k=6):
    """A cloud of overlapping circles: one tuft of cushion stuffing."""
    circles = [(x, y, r)]
    for _ in range(k):
        a = rng.uniform(0, 2 * math.pi)
        d = rng.uniform(0.45, 0.85) * r
        circles.append((x + math.cos(a) * d, y + math.sin(a) * d * 0.8,
                        r * rng.uniform(0.45, 0.75)))
    return circles


def draw_puff(cv, rng, x, y, r, k=6, ow=5):
    circles = fluff_puff(rng, x, y, r, k)
    cv.blob(circles, WHITE, ow)
    # a soft shaded crescent low-right so the fluff reads as volume
    cv.circle(x + r * 0.18, y + r * 0.22, r * 0.62, FLUFF_SHADE)
    cv.circle(x - r * 0.04, y - r * 0.02, r * 0.62, WHITE)


def draw_room(cv):
    for x in range(0, SIZE, 64):
        cv.rect(x, 0, x + 28, 860, WALL_STRIPE)
    cv.rect(0, 860, SIZE, SIZE, FLOOR)
    for y in (900, 950, 1000):
        cv.rect(0, y, SIZE, y + 4, FLOOR_LINE)
    cv.rect(0, 856, SIZE, 864, INK)


def draw_sofa(cv):
    cv.shape(rrect(90, 290, 934, 700, 60), SOFA)              # back
    cv.shape(rrect(200, 330, 506, 650, 40), SOFA_LIGHT)       # back cushions
    cv.shape(rrect(518, 330, 824, 650, 40), SOFA_LIGHT)
    cv.shape(rrect(150, 780, 874, 852, 20), SOFA_DARK)        # base
    for x in (190, 800):                                       # legs
        cv.shape([(x, 850), (x + 36, 850), (x + 30, 890), (x + 6, 890)], LEG, 5)
    cv.shape(rrect(40, 470, 205, 860, 70), SOFA)              # arms
    cv.shape(rrect(819, 470, 984, 860, 70), SOFA)
    cv.shape(rrect(650, 640, 840, 815, 34), SOFA_LIGHT)       # intact cushion
    cv.polyline([(662, 760), (828, 760)], 4, SOFA)            # its tidy piping


def draw_burst_cushion(cv, rng):
    cv.shape(rrect(185, 640, 650, 815, 34), SOFA_LIGHT)
    cv.polyline([(197, 760), (638, 760)], 4, SOFA)            # front edge
    # the ripped seam: a jagged dark wound right across the cushion front
    top, bot = [], []
    x = 200
    while x <= 632:
        top.append((x, 772 - rng.uniform(0, 12)))
        bot.append((x, 804 + rng.uniform(0, 12)))
        x += 18
    cv.shape(top + bot[::-1], HOLE, 5)
    # torn flaps of fabric curling away from the wound
    for (fx, fy) in top[1::3]:
        cv.shape([(fx - 9, fy + 2), (fx + 10, fy + 2), (fx + 3, fy - 18)], SOFA_LIGHT, 4)
    for (fx, fy) in bot[2::3]:
        cv.shape([(fx - 9, fy - 2), (fx + 10, fy - 2), (fx + 4, fy + 18)], SOFA_LIGHT, 4)


def draw_evidence_marker(cv, x, y):
    """A yellow crime-scene evidence tent, numbered 1."""
    cv.shape([(x - 34, y), (x + 34, y), (x + 22, y - 74), (x - 22, y - 74)], hexc("f6c400"), 5)
    cv.polyline([(x - 8, y - 56), (x + 2, y - 64), (x + 2, y - 12)], 7, INK)
    cv.line((x - 10, y - 12), (x + 14, y - 12), 7, INK)




def draw_dog(cv, dx):
    # tail: resting, unbothered, on the intact cushion
    cv.oval(dx + 175, 730, 105, 30, GOLD, rot=-0.18)
    cv.oval(dx + 262, 712, 34, 22, GOLD, rot=-0.4)
    # haunches
    cv.oval(dx - 100, 700, 88, 72, GOLD)
    cv.oval(dx + 100, 700, 88, 72, GOLD)
    # body / proud puffed chest
    cv.oval(dx, 585, 128, 168, GOLD)
    # a big fluffy chest ruff, puffed out with pride
    cv.blob([(dx, 515, 70), (dx - 45, 555, 54), (dx + 45, 555, 54),
             (dx - 22, 610, 48), (dx + 22, 610, 48), (dx, 655, 38),
             (dx - 60, 505, 40), (dx + 60, 505, 40)], CREAM, 5)
    # front legs and paws, primly together, feathered at the back
    for lx in (dx - 50, dx + 50):
        cv.shape(rrect(lx - 28, 600, lx + 28, 765, 24), GOLD)
        cv.oval(lx, 768, 40, 21, GOLD)
        cv.line((lx - 12, 760), (lx - 12, 780), 4, INK)
        cv.line((lx + 12, 760), (lx + 12, 780), 4, INK)
    # collar with a little tag
    cv.shape([(dx - 92, 438), (dx + 92, 438), (dx + 86, 466), (dx - 86, 466)], COLLAR, 5)
    cv.oval(dx, 478, 16, 16, hexc("f6c400"), ow=4)
    # long feathered ears (behind the head)
    for side in (-1, 1):
        ex = dx + side * 110
        # wavy, feathered ear: an ellipse with a scalloped fringe along its tip
        fringe = [(ex + side * 22 + k * -side * 14, 440 + (k % 2) * 10, 20) for k in range(4)]
        cv.blob([(ex, 375, 0)] + fringe, GOLD_DARK, 5)
        cv.oval(ex, 380, 50, 92, GOLD_DARK, rot=-side * 0.35)
        for fx, fy, r in fringe:
            cv.circle(fx, fy, r - 2.5, GOLD_DARK)
        cv.ellipse(ex, 380, 47, 89, GOLD_DARK, -side * 0.35)
    # head
    cv.oval(dx, 345, 118, 104, GOLD)
    # muzzle
    cv.oval(dx, 408, 66, 46, CREAM)
    # half-lidded, sideways "who, me?" eyes
    for ex in (dx - 46, dx + 46):
        ey = 330
        cv.oval(ex, ey, 24, 17, WHITE, ow=5)
        cv.circle(ex + 10, ey + 4, 9, INK)
        cv.circle(ex + 13, ey + 1, 3, WHITE)
        lid = ellipse_pts(ex, ey, 27, 20, math.pi, 2 * math.pi, 24)
        cv.poly(lid + [(ex + 27, ey - 1), (ex - 27, ey - 1)], GOLD)
        cv.line((ex - 26, ey - 1), (ex + 26, ey - 1), 5, INK)
    # eyebrows: raised, serene
    cv.polyline([(dx - 70, 296), (dx - 46, 288), (dx - 24, 294)], 5, INK)
    cv.polyline([(dx + 24, 294), (dx + 46, 288), (dx + 70, 296)], 5, INK)
    # nose
    cv.ellipse(dx, 386, 24, 16, NOSE)
    cv.ellipse(dx - 7, 381, 7, 4, hexc("6b5a50"))
    # smug closed-mouth smirk
    cv.polyline([(dx - 34, 424), (dx - 10, 432), (dx + 14, 430), (dx + 34, 418)], 5, INK)
    cv.line((dx, 402), (dx, 428), 4, INK)
    # the evidence: a ragged scrap of sofa fabric dangling from the corner of his mouth
    cv.shape([(dx + 26, 420), (dx + 44, 412), (dx + 62, 428), (dx + 92, 448),
              (dx + 98, 470), (dx + 86, 462), (dx + 82, 482), (dx + 70, 468),
              (dx + 58, 474), (dx + 52, 448)], SOFA_LIGHT, 4)
    cv.polyline([(dx + 50, 428), (dx + 84, 456)], 3, SOFA)


def draw_bubble(cv, dx):
    bx, by = 760, 150
    cv.ellipse(bx, by, 214, 104, INK)
    cv.poly([(bx - 120, by + 60), (bx - 40, by + 80), (dx + 95, 300)], INK)
    cv.ellipse(bx, by, 206, 96, WHITE)
    cv.poly([(bx - 112, by + 58), (bx - 48, by + 74), (dx + 104, 290)], WHITE)
    draw_text(cv, "WHAT", bx, by - 66, 9, 9)
    draw_text(cv, "CUSHION?", bx, by + 8, 8, 9)


def render():
    rng = random.Random(1602)
    cv = Canvas(SIZE, SS, WALL)
    draw_room(cv)
    draw_sofa(cv)
    draw_burst_cushion(cv, rng)
    dx = 420
    # fluff erupting up from behind the dog
    for _ in range(14):
        draw_puff(cv, rng, rng.uniform(205, 640), rng.uniform(600, 690), rng.uniform(26, 44))
    draw_dog(cv, dx)
    # fluff gushing out of the torn seam and spilling to the floor
    for _ in range(10):
        draw_puff(cv, rng, rng.uniform(210, 630), rng.uniform(800, 850), rng.uniform(22, 36))
    for _ in range(14):
        draw_puff(cv, rng, rng.uniform(30, 1000), rng.uniform(890, 1000), rng.uniform(18, 36))
    draw_evidence_marker(cv, 712, 960)
    for x, y in ((120, 460), (900, 450), (700, 640), (860, 560), (610, 300),
                 (260, 230), (90, 330), (560, 520)):
        draw_puff(cv, rng, x, y, rng.uniform(14, 24), k=5, ow=4)
    # the incriminating tufts on the dog himself
    draw_puff(cv, rng, dx + 36, 248, 26, ow=5)
    draw_puff(cv, rng, dx + 14, 372, 14, k=4, ow=4)
    draw_puff(cv, rng, dx - 128, 330, 18, k=4, ow=4)
    draw_bubble(cv, dx)
    return cv.downsample()


def write_png(path, rgb, w, h):
    raw = bytearray()
    stride = w * 3
    for y in range(h):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]

    def chunk(t, data):
        c = struct.pack(">I", len(data)) + t + data
        return c + struct.pack(">I", zlib.crc32(t + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 9))
    png += chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    rgb = render()
    write_png(os.path.join(out_dir, "entry.png"), rgb, SIZE, SIZE)


if __name__ == "__main__":
    main()
