"""Generate a textbook-style illustration of multipath propagation and CSI.

Panel (a) is an isometric cutaway of a furnished room: an ESP32-C5
transmitter and receiver, the line-of-sight path, a back-wall and a floor
reflection, and a reflection off a person whose fall is hinted by a faded lying
figure. Reflection points are computed in 3D with the image method and then
projected, so the geometry is consistent. Panel (b) shows, for one subcarrier,
the received channel as the phasor sum of those paths in the same colours.

Writes light and dark (``*-dark``) variants in English and Indonesian
(``*-id``). The room keeps its colours in both themes; only text and the
panel (b) card follow the theme. Styling is inline presentation attributes and
arrowheads are polygons, so PowerPoint's SVG import keeps them.

Usage:
    python3 tools/thesis/make_multipath_fig.py docs/figures/multipath
"""

import itertools
import math
import sys
from pathlib import Path

FONT = "Arial, Helvetica, sans-serif"
# Scene colours (theme independent, like a printed illustration).
S = {
    "outline": "#4a3b2c",
    "wall_left": "#efcf9f",
    "wall_back": "#f8e4c3",
    "wall_top": "#d9b98a",
    "base": "#c99a63",
    "floor": "#dba56c",
    "plank": "#b9834b",
    "slab": "#a8743f",
    "rug": "#f2cc8f",
    "rug_edge": "#e07a5f",
    "glass": "#bfe3f5",
    "frame": "#ffffff",
    "shelf": "#7aa6d6",
    "sofa": "#e07a5f",
    "wood": "#b07a4a",
    "cabinet": "#81b29a",
    "pot": "#c8553d",
    "leaf": "#5c9e5a",
    "pcb": "#1d3a5f",
    "chip": "#d5dde3",
    "callout": "#ffffff",
    "callout_ink": "#17232b",
    "los": "#0f9d8a",
    "wall": "#2f6fdb",
    "flr": "#8e44ad",
    "body": "#e4572e",
}
PERSON = {
    "skin": "#f1c27d",
    "hair": "#3b2a20",
    "shirt": "#f4b400",
    "pants": "#34495e",
    "shoe": "#222222",
}
PALETTES = {
    "light": {
        "ink": "#17232b",
        "muted": "#5b6b75",
        "axis": "#9fb0ba",
        "card": "#f3f6f8",
    },
    "dark": {
        "ink": "#e3eaee",
        "muted": "#9aa9b2",
        "axis": "#5d6f79",
        "card": "#1f2a31",
    },
}
P = PALETTES["light"]
LANG = "en"
INDONESIAN = {
    "(a) Signal paths in a room": "(a) Lintasan sinyal di ruangan",
    "(b) Sum at the receiver, one subcarrier": "(b) Penjumlahan di penerima, satu subcarrier",
    "Line of sight": "Line of sight",
    "Wall reflection": "Pantulan dinding",
    "Floor reflection": "Pantulan lantai",
    "Body reflection": "Pantulan tubuh",
    "Transmitter (TX)": "Pemancar (TX)",
    "Receiver (RX)": "Penerima (RX)",
    "fall": "jatuh",
    "colours as in (a)": "warna sesuai (a)",
    "Measured CSI H(f, t)": "CSI terukur H(f, t)",
    "Body path rotates": "Lintasan tubuh berputar",
    "as d(t) changes": "saat d(t) berubah",
    "aₖ: attenuation, τₖ: delay of path k, f: subcarrier frequency": (
        "aₖ: atenuasi, τₖ: tunda lintasan k, f: frekuensi subcarrier"
    ),
    "Static paths fix the offset; the moving body changes |H| and ∠H.": (
        "Lintasan statis menetapkan offset; tubuh bergerak mengubah |H| dan ∠H."
    ),
}

# Isometric projection of world metres (x right, y towards viewer, z up).
SCALE = 68
ORIGIN = (290, 268)
ROOM = (5.0, 4.0, 2.8)
WALL = 0.18
TX = (0.8, 2.4, 0.92)
RX = (4.3, 2.4, 0.95)
PERSON_AT = (2.6, 1.3)
PERSON_HEIGHT = 1.7
FIGURE_UNITS = 175  # height of the person drawing in its own units


def pr(x: float, y: float, z: float) -> tuple[float, float]:
    """Project a world point (metres) to SVG coordinates."""
    cos30 = math.sqrt(3) / 2
    return (
        ORIGIN[0] + (x - y) * cos30 * SCALE,
        ORIGIN[1] + (x + y) * 0.5 * SCALE - z * SCALE,
    )


def t(text: str) -> str:
    """Return the label in the current language, XML-escaped."""
    text = INDONESIAN.get(text, text) if LANG == "id" else text
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def text(
    x: float,
    y: float,
    s: str,
    *,
    size: int = 14,
    color: str | None = None,
    anchor: str = "start",
    weight: str = "normal",
    italic: bool = False,
) -> str:
    """Return a text element."""
    style = ' font-style="italic"' if italic else ""
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" font-family="{FONT}" font-size="{size}" '
        f'font-weight="{weight}" fill="{color or P["ink"]}" '
        f'text-anchor="{anchor}"{style}>{t(s)}</text>'
    )


def poly(
    points: list[tuple[float, float, float]], fill: str, *, sw: float = 1.3
) -> str:
    """Return a projected, outlined polygon from world points."""
    pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in (pr(*p) for p in points))
    return (
        f'<polygon points="{pts}" fill="{fill}" stroke="{S["outline"]}" '
        f'stroke-width="{sw}" stroke-linejoin="round"/>'
    )


def shade(color: str, factor: float) -> str:
    """Return ``color`` darkened (factor < 1) or lightened (factor > 1)."""
    rgb = [int(color[i : i + 2], 16) for i in (1, 3, 5)]
    if factor < 1:
        rgb = [round(c * factor) for c in rgb]
    else:
        rgb = [round(c + (255 - c) * (factor - 1)) for c in rgb]
    return "#" + "".join(f"{min(255, c):02x}" for c in rgb)


def box(
    x0: float, x1: float, y0: float, y1: float, z0: float, z1: float, color: str
) -> list[str]:
    """Return the three visible faces of an axis-aligned box."""
    return [
        poly(
            [(x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1)], shade(color, 0.88)
        ),
        poly(
            [(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)], shade(color, 0.74)
        ),
        poly(
            [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], shade(color, 1.12)
        ),
    ]


def line(x1: float, y1: float, x2: float, y2: float, color: str, **kw: object) -> str:
    """Return a line; ``width``, ``dash`` and ``cap`` are optional."""
    dash = kw.get("dash")
    dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
    return (
        f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
        f'stroke="{color}" stroke-width="{kw.get("width", 2)}" '
        f'stroke-linecap="{kw.get("cap", "butt")}"{dash_attr}/>'
    )


def head(
    tx: float, ty: float, ux: float, uy: float, color: str, size: float, **kw: object
) -> str:
    """Return an arrowhead polygon with its tip at (tx, ty) pointing along (ux, uy)."""
    bx, by = tx - ux * size, ty - uy * size
    px, py = -uy * size * 0.5, ux * size * 0.5
    stroke = kw.get("stroke")
    stroke_attr = (
        f' stroke="{stroke}" stroke-width="1.5" stroke-linejoin="round"'
        if stroke
        else ""
    )
    return (
        f'<polygon points="{tx:.1f},{ty:.1f} {bx + px:.1f},{by + py:.1f} '
        f'{bx - px:.1f},{by - py:.1f}" fill="{color}"{stroke_attr}/>'
    )


def arrow(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    color: str,
    *,
    width: float = 2.0,
    dash: str | None = None,
    size: float = 10.0,
) -> str:
    """Return a straight 2D arrow from (x1, y1) to (x2, y2).

    Args:
        x1: Start x.
        y1: Start y.
        x2: End x (arrow tip).
        y2: End y (arrow tip).
        color: Stroke and arrowhead colour.
        width: Stroke width.
        dash: Optional ``stroke-dasharray`` value.
        size: Arrowhead length.

    Returns:
        SVG markup for the line and its arrowhead.
    """
    length = math.hypot(x2 - x1, y2 - y1)
    ux, uy = (x2 - x1) / length, (y2 - y1) / length
    end = (x2 - ux * size * 0.8, y2 - uy * size * 0.8)
    return line(x1, y1, *end, color, width=width, dash=dash) + head(
        x2, y2, ux, uy, color, size
    )


def ray(
    points: list[tuple[float, float, float]], color: str, *, dash: str | None = None
) -> list[str]:
    """Return a haloed multi-segment ray through world points.

    Each segment gets an arrowhead at its midpoint and the last one at its end;
    intermediate points get a bounce marker.
    """
    pts = [pr(*p) for p in points]
    out = []
    for (x1, y1), (x2, y2) in itertools.pairwise(pts):
        out.append(line(x1, y1, x2, y2, "#ffffff", width=7, cap="round"))
    for i, ((x1, y1), (x2, y2)) in enumerate(itertools.pairwise(pts)):
        length = math.hypot(x2 - x1, y2 - y1)
        ux, uy = (x2 - x1) / length, (y2 - y1) / length
        last = i == len(pts) - 2
        end = (x2 - ux * 30, y2 - uy * 30) if last else (x2, y2)
        out.append(line(x1, y1, *end, color, width=3.2, dash=dash, cap="round"))
        mid = ((x1 + x2) / 2 + ux * 6, (y1 + y2) / 2 + uy * 6)
        out.append(head(*mid, ux, uy, color, 12, stroke="#ffffff"))
        if last:
            out.append(head(*end, ux, uy, color, 13, stroke="#ffffff"))
    for x, y in pts[1:-1]:
        out.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="6" fill="#ffffff" '
            f'stroke="{color}" stroke-width="3"/>'
        )
    return out


def mirror_point(
    a: tuple[float, float, float],
    b: tuple[float, float, float],
    axis: int,
    plane: float,
) -> tuple[float, float, float]:
    """Return the specular point on a plane for a path from ``a`` to ``b``.

    Args:
        a: Transmitter position.
        b: Receiver position.
        axis: Axis normal to the reflecting plane (0 = x, 1 = y, 2 = z).
        plane: Plane coordinate along that axis.

    Returns:
        The reflection point, found by mirroring ``b`` in the plane.
    """
    image = list(b)
    image[axis] = 2 * plane - b[axis]
    frac = (a[axis] - plane) / (a[axis] - image[axis])
    return tuple(a[i] + frac * (image[i] - a[i]) for i in range(3))


def person(
    x: float, y: float, k: float, transform: str = "", opacity: float = 1.0
) -> str:
    """Return an outlined person, feet at (x, y), scaled by ``k``."""
    c, o = PERSON, S["outline"]

    def limb(x1: float, y1: float, x2: float, y2: float, color: str, w: float) -> str:
        return line(x1, y1, x2, y2, o, width=w + 3, cap="round") + line(
            x1, y1, x2, y2, color, width=w, cap="round"
        )

    parts = [
        limb(-6, -72, -9, -8, c["pants"], 11),
        limb(6, -72, 9, -8, c["pants"], 11),
        f'<ellipse cx="-12" cy="-4" rx="9" ry="4.5" fill="{c["shoe"]}"/>',
        f'<ellipse cx="12" cy="-4" rx="9" ry="4.5" fill="{c["shoe"]}"/>',
        limb(-15, -130, -26, -84, c["shirt"], 9),
        limb(15, -130, 26, -84, c["shirt"], 9),
        f'<circle cx="-26" cy="-80" r="5" fill="{c["skin"]}" stroke="{o}" stroke-width="1.5"/>',
        f'<circle cx="26" cy="-80" r="5" fill="{c["skin"]}" stroke="{o}" stroke-width="1.5"/>',
        (
            f'<rect x="-18" y="-140" width="36" height="72" rx="10" fill="{c["shirt"]}" '
            f'stroke="{o}" stroke-width="1.5"/>'
        ),
        f'<circle cx="0" cy="-158" r="15" fill="{c["skin"]}" stroke="{o}" stroke-width="1.5"/>',
        f'<path d="M -15 -158 A 15 15 0 0 1 15 -160 L 12 -166 L -12 -163 Z" fill="{c["hair"]}"/>',
        f'<circle cx="-5" cy="-158" r="1.6" fill="{o}"/>',
        f'<circle cx="5" cy="-158" r="1.6" fill="{o}"/>',
        f'<path d="M -5 -151 Q 0 -147 5 -151" fill="none" stroke="{o}" stroke-width="1.4"/>',
    ]
    extra = f" {transform}" if transform else ""
    attrs = f' transform="translate({x:.1f},{y:.1f}){extra} scale({k:.3f})"'
    if opacity < 1:
        attrs += f' opacity="{opacity}"'
    return f"<g{attrs}>" + "".join(parts) + "</g>"


def radio(pos: tuple[float, float, float]) -> list[str]:
    """Return an ESP32-C5 board with antenna whose antenna midpoint is ``pos``."""
    x, y, z = pos
    out = box(x - 0.17, x + 0.17, y - 0.11, y + 0.11, z - 0.16, z - 0.1, S["pcb"])
    out += [
        poly(
            [
                (x - 0.05, y - 0.05, z - 0.1),
                (x + 0.05, y - 0.05, z - 0.1),
                (x + 0.05, y + 0.05, z - 0.1),
                (x - 0.05, y + 0.05, z - 0.1),
            ],
            S["chip"],
            sw=0.8,
        )
    ]
    ax, ay = pr(x + 0.12, y, z - 0.1)
    bx, by = pr(x + 0.12, y, z + 0.14)
    out.append(line(ax, ay, bx, by, S["outline"], width=3, cap="round"))
    return out


def callout(
    px: float, py: float, lx: float, ly: float, lines: list[str], color: str
) -> list[str]:
    """Return a rounded label box at (lx, ly) with a leader to (px, py)."""
    w = max(len(t(s)) for s in lines) * 7.4 + 20
    h = 18 * len(lines) + 10
    out = [
        line(px, py, lx + w / 2, ly + h / 2, S["outline"], width=1.3),
        (
            f'<rect x="{lx:.1f}" y="{ly:.1f}" width="{w:.1f}" height="{h}" rx="8" '
            f'fill="{S["callout"]}" stroke="{color}" stroke-width="2"/>'
        ),
    ]
    for i, s in enumerate(lines):
        out.append(
            f'<text x="{lx + 10:.1f}" y="{ly + 22 + 18 * i:.1f}" font-family="{FONT}" '
            f'font-size="13" font-weight="{"bold" if i == 0 else "normal"}" '
            f'fill="{S["callout_ink"]}">{t(s)}</text>'
        )
    return out


def room() -> list[str]:
    """Return the cutaway room: walls, floor, window, picture and rug."""
    rx, ry, rz = ROOM
    w = WALL
    out = [
        # Floor slab edge and top with planks.
        poly([(0, ry, -w), (rx, ry, -w), (rx, ry, 0), (0, ry, 0)], S["slab"]),
        poly(
            [(rx, -w, -w), (rx, ry, -w), (rx, ry, 0), (rx, -w, 0)],
            shade(S["slab"], 0.85),
        ),
        poly([(0, 0, 0), (rx, 0, 0), (rx, ry, 0), (0, ry, 0)], S["floor"]),
    ]
    yy = 0.5
    while yy < ry:
        out.append(line(*pr(0, yy, 0), *pr(rx, yy, 0), S["plank"], width=1))
        yy += 0.5
    out += [
        # Walls: inner faces, thickness on top and at the cut ends.
        poly([(0, 0, 0), (0, ry, 0), (0, ry, rz), (0, 0, rz)], S["wall_left"]),
        poly([(0, 0, 0), (rx, 0, 0), (rx, 0, rz), (0, 0, rz)], S["wall_back"]),
        poly([(0, 0, 0), (0, ry, 0), (0, ry, 0.12), (0, 0, 0.12)], S["base"]),
        poly([(0, 0, 0), (rx, 0, 0), (rx, 0, 0.12), (0, 0, 0.12)], S["base"]),
        poly([(-w, ry, -w), (0, ry, -w), (0, ry, rz), (-w, ry, rz)], S["wall_top"]),
        poly(
            [(rx, -w, -w), (rx, 0, -w), (rx, 0, rz), (rx, -w, rz)],
            shade(S["wall_top"], 0.85),
        ),
        poly([(-w, -w, rz), (0, -w, rz), (0, ry, rz), (-w, ry, rz)], S["wall_top"]),
        poly([(-w, -w, rz), (rx, -w, rz), (rx, 0, rz), (-w, 0, rz)], S["wall_top"]),
        # Window on the back wall.
        poly(
            [(3.3, 0, 1.05), (4.6, 0, 1.05), (4.6, 0, 2.25), (3.3, 0, 2.25)], S["frame"]
        ),
        poly(
            [(3.4, 0, 1.15), (3.9, 0, 1.15), (3.9, 0, 2.15), (3.4, 0, 2.15)],
            S["glass"],
        ),
        poly(
            [(4.0, 0, 1.15), (4.5, 0, 1.15), (4.5, 0, 2.15), (4.0, 0, 2.15)],
            S["glass"],
        ),
        # Picture on the left wall.
        poly(
            [(0, 0.8, 1.35), (0, 1.8, 1.35), (0, 1.8, 2.05), (0, 0.8, 2.05)], S["frame"]
        ),
        poly(
            [(0, 0.9, 1.45), (0, 1.7, 1.45), (0, 1.7, 1.95), (0, 0.9, 1.95)], "#9cc5a1"
        ),
        poly([(0, 0.95, 1.45), (0, 1.25, 1.8), (0, 1.55, 1.45)], "#5c9e5a", sw=0.8),
        # Rug.
        poly(
            [
                (1.5, 0.55, 0.01),
                (3.9, 0.55, 0.01),
                (3.9, 2.05, 0.01),
                (1.5, 2.05, 0.01),
            ],
            S["rug_edge"],
        ),
        poly(
            [
                (1.62, 0.67, 0.01),
                (3.78, 0.67, 0.01),
                (3.78, 1.93, 0.01),
                (1.62, 1.93, 0.01),
            ],
            S["rug"],
        ),
    ]
    return out


def furniture() -> list[str]:
    """Return furniture in back-to-front order."""
    out = []
    # Plant in the back corner.
    out += box(0.15, 0.5, 0.15, 0.5, 0, 0.4, S["pot"])
    for dx, dz, r in (
        (0, 0.95, 16),
        (-0.15, 0.75, 13),
        (0.2, 0.78, 13),
        (0.05, 1.15, 11),
    ):
        cx, cy = pr(0.33 + dx, 0.33, dz)
        out.append(
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r}" fill="{S["leaf"]}" '
            f'stroke="{S["outline"]}" stroke-width="1.2"/>'
        )
    # Bookshelf against the back wall, with books on its front face.
    out += box(0.75, 1.95, 0.0, 0.4, 0, 1.9, S["shelf"])
    for z in (0.6, 1.2):
        out.append(line(*pr(0.75, 0.4, z), *pr(1.95, 0.4, z), S["outline"], width=1.3))
    books = ["#e07a5f", "#f2cc8f", "#3d405b", "#81b29a", "#f4b400", "#e07a5f"]
    for row, z0 in enumerate((0.05, 0.65, 1.25)):
        x = 0.83
        for i, colour in enumerate(books[row : row + 4]):
            h = 0.42 - 0.06 * ((i + row) % 3)
            out.append(
                poly(
                    [
                        (x, 0.4, z0),
                        (x + 0.2, 0.4, z0),
                        (x + 0.2, 0.4, z0 + h),
                        (x, 0.4, z0 + h),
                    ],
                    colour,
                    sw=0.9,
                )
            )
            x += 0.25
    # Cabinet under the receiver.

    # Sofa against the left wall.
    out += box(0.0, 0.3, 0.5, 1.95, 0, 0.95, S["sofa"])
    out += box(0.3, 1.0, 0.5, 0.7, 0, 0.65, S["sofa"])
    out += box(0.3, 1.0, 0.7, 1.75, 0, 0.45, S["sofa"])
    out += box(0.3, 1.0, 1.75, 1.95, 0, 0.65, S["sofa"])
    # Side table under the transmitter.
    out += box(0.55, 1.05, 2.15, 2.65, 0.68, 0.76, S["wood"])
    for lx, ly in ((0.6, 2.6), (1.0, 2.6), (1.0, 2.2)):
        out.append(
            line(*pr(lx, ly, 0), *pr(lx, ly, 0.68), S["outline"], width=4, cap="round")
        )
        out.append(
            line(*pr(lx, ly, 0), *pr(lx, ly, 0.68), S["wood"], width=2, cap="round")
        )
    # Cabinet under the receiver.
    out += box(4.0, 4.6, 2.1, 2.7, 0, 0.8, S["cabinet"])
    out.append(line(*pr(4.3, 2.7, 0.05), *pr(4.3, 2.7, 0.75), S["outline"], width=1.2))
    return out


def propagation_panel() -> list[str]:
    """Return panel (a): the isometric room with its propagation paths."""
    k = PERSON_HEIGHT * SCALE / FIGURE_UNITS
    torso = (*PERSON_AT, 105 / FIGURE_UNITS * PERSON_HEIGHT)
    wall_pt = mirror_point(TX, RX, 1, 0.0)
    floor_pt = mirror_point(TX, RX, 2, 0.0)
    feet = pr(*PERSON_AT, 0)
    out = [text(40, 30, "(a) Signal paths in a room", size=16, weight="bold")]
    out += room()
    gx, gy = pr(3.0, 0.75, 0.05)
    out.append(person(gx, gy, k, transform="rotate(120)", opacity=0.4))
    out += furniture()
    # Depth order: the wall ray passes behind the person; LoS and floor rays
    # pass in front; the body ray ends on the torso.
    out += ray([TX, wall_pt, RX], S["wall"])
    out.append(person(*feet, k))
    out += ray([TX, floor_pt, RX], S["flr"])
    out += ray([TX, RX], S["los"])
    out += ray([TX, torso, RX], S["body"], dash="9 6")
    # Fall hint.
    hx, hy = pr(PERSON_AT[0], PERSON_AT[1], 1.55)
    ex, ey = pr(3.9, 0.75, 0.3)
    cx, cy = hx + 90, hy - 30
    length = math.hypot(ex - cx, ey - cy)
    ux, uy = (ex - cx) / length, (ey - cy) / length
    out += [
        (
            f'<path d="M {hx + 14:.1f} {hy:.1f} Q {cx:.1f} {cy:.1f} {ex - ux * 8:.1f} {ey - uy * 8:.1f}" '
            f'fill="none" stroke="{S["outline"]}" stroke-width="2" stroke-dasharray="5 4"/>'
        ),
        head(ex, ey, ux, uy, S["outline"], 10),
        (
            f'<text x="{cx + 6:.1f}" y="{cy + 18:.1f}" font-family="{FONT}" font-size="14" '
            f'font-style="italic" font-weight="bold" fill="{S["outline"]}">{t("fall")}</text>'
        ),
    ]
    bx, by = pr(*torso)
    ax, ay = pr(*TX)
    lx, ly = (ax + bx) / 2 - 20, (ay + by) / 2 + 16
    out += [
        (
            f'<rect x="{lx:.1f}" y="{ly:.1f}" width="40" height="22" rx="11" '
            f'fill="#ffffff" stroke="{S["body"]}" stroke-width="2"/>'
        ),
        (
            f'<text x="{lx + 20:.1f}" y="{ly + 16:.1f}" font-family="{FONT}" font-size="14" '
            f'font-style="italic" font-weight="bold" fill="{S["body"]}" '
            f'text-anchor="middle">d(t)</text>'
        ),
    ]
    wx, wy = pr(TX[0] + 0.12, TX[1], TX[2] + 0.14)
    for r in (10, 17, 24):
        a = math.radians(50)
        out.append(
            f'<path d="M {wx - r * math.cos(a):.1f} {wy - r * math.sin(a):.1f} '
            f'A {r} {r} 0 0 1 {wx + r * math.cos(a):.1f} {wy - r * math.sin(a):.1f}" '
            f'fill="none" stroke="{S["los"]}" stroke-width="2.4" stroke-linecap="round"/>'
        )

    out += radio(TX)
    out += radio(RX)
    out += callout(*pr(*TX), 40, 120, ["Transmitter (TX)", "ESP32-C5"], S["los"])
    out += callout(*pr(*RX), 470, 510, ["Receiver (RX)", "ESP32-C5"], S["los"])
    # Legend.
    for x, key, label, dash in (
        (40, "los", "Line of sight", None),
        (170, "wall", "Wall reflection", None),
        (330, "flr", "Floor reflection", None),
        (480, "body", "Body reflection", "6 4"),
    ):
        out.append(line(x, 630, x + 28, 630, S[key], width=4, dash=dash))
        out.append(text(x + 35, 635, label, size=13))
    return out


def phasor_panel() -> list[str]:
    """Return panel (b): phasor sum of the paths for one subcarrier."""
    ox, oy = 705, 430
    los = (ox + 150, oy - 25)
    wall = (los[0] + 70, los[1] - 60)
    flr = (wall[0] + 40, wall[1] - 50)
    radius = 66
    tip_a, ghost_a = math.radians(-35), math.radians(75)
    tip = (flr[0] + radius * math.cos(tip_a), flr[1] + radius * math.sin(tip_a))
    ghost = (flr[0] + radius * math.cos(ghost_a), flr[1] + radius * math.sin(ghost_a))
    return [
        text(
            670, 30, "(b) Sum at the receiver, one subcarrier", size=16, weight="bold"
        ),
        f'<rect x="670" y="55" width="490" height="595" rx="14" fill="{P["card"]}"/>',
        arrow(ox - 10, oy, ox + 420, oy, P["axis"], width=1.4, size=9),
        arrow(ox, oy + 10, ox, 80, P["axis"], width=1.4, size=9),
        text(
            ox + 420,
            oy + 20,
            "Re",
            size=13,
            color=P["muted"],
            anchor="end",
            italic=True,
        ),
        text(ox + 10, 92, "Im", size=13, color=P["muted"], italic=True),
        text(
            1145,
            88,
            "colours as in (a)",
            size=12,
            color=P["muted"],
            anchor="end",
            italic=True,
        ),
        arrow(ox, oy, *los, S["los"], width=3.4, size=12),
        arrow(*los, *wall, S["wall"], width=3.4, size=12),
        arrow(*wall, *flr, S["flr"], width=3.4, size=12),
        (
            f'<circle cx="{flr[0]:.1f}" cy="{flr[1]:.1f}" r="{radius}" fill="none" '
            f'stroke="{S["body"]}" stroke-width="1.6" stroke-dasharray="5 4"/>'
        ),
        arrow(*flr, *ghost, S["body"], width=1.8, dash="5 4", size=9),
        arrow(*flr, *tip, S["body"], width=3.4, size=12),
        arrow(ox, oy, *tip, P["ink"], width=4, size=15),
        text(
            tip[0] - 40,
            tip[1] - 36,
            "Measured CSI H(f, t)",
            size=14,
            weight="bold",
            anchor="end",
        ),
        text(
            flr[0] + 22,
            flr[1] + 96,
            "Body path rotates",
            size=13,
            color=S["body"],
            weight="bold",
        ),
        text(flr[0] + 22, flr[1] + 113, "as d(t) changes", size=13, color=S["body"]),
        text(
            690, 510, "H(f, t) = Σₖ aₖ(t) · exp(−j2π f τₖ(t))", size=16, weight="bold"
        ),
        text(
            690,
            536,
            "aₖ: attenuation, τₖ: delay of path k, f: subcarrier frequency",
            size=13,
            color=P["muted"],
        ),
        text(
            690,
            558,
            "Static paths fix the offset; the moving body changes |H| and ∠H.",
            size=13,
            color=P["muted"],
        ),
    ]


def figure() -> str:
    """Return the full SVG document."""
    w, h = 1180, 660

    aria = (
        t("(a) Signal paths in a room")
        + "; "
        + t("(b) Sum at the receiver, one subcarrier")
    )
    body = propagation_panel() + phasor_panel()
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" '
        f'width="{w}" height="{h}" role="img" aria-label="{aria}">\n'
        + "\n".join(body)
        + "\n</svg>\n"
    )


def main() -> None:
    """Write every language and theme variant to the output directory."""
    global P, LANG
    out_dir = Path(sys.argv[1] if len(sys.argv) > 1 else "docs/figures/multipath")
    out_dir.mkdir(parents=True, exist_ok=True)
    for lang in ("en", "id"):
        for theme in ("light", "dark"):
            LANG, P = lang, PALETTES[theme]
            suffix = ("-id" if lang == "id" else "") + (
                "-dark" if theme == "dark" else ""
            )
            path = out_dir / f"csi-multipath{suffix}.svg"
            path.write_text(figure(), encoding="utf-8")
            print(path)


if __name__ == "__main__":
    main()
