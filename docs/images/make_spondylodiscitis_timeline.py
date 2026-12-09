"""docs/images/spondylodiscitis-timeline.svg - one synthetic patient (seed 7)
of the spondylodiscitis scenario under the three scripted policies: what
happened when, and how it ended. Synthetic data, a placeholder clinical model
- no clinical evidence. Regenerate: PYTHONPATH=src python docs/images/make_spondylodiscitis_timeline.py"""

import os

from planspiel import core
from planspiel.scenarios import spondylodiscitis as sc
from planspiel.scenarios.spondylodiscitis_policies import POLICIES

SEED = 7
LANES = (("mri_now", "MRI at once"), ("mri_12h", "MRI after 12 h"), ("no_mri", "no MRI"))
# categorical slots 1-4 of the default palette (validated: CVD dE 9.1, normal 22.9);
# each kind also has its own marker shape, and the key events carry a label
KIND = {"order": ("#2a78d6", "circle"), "result": ("#eb6834", "square"),
        "treatment": ("#1baf7a", "diamond"), "event": ("#eda100", "triangle")}
INK, MUTED, GRID, SURFACE = "#1a1a19", "#6b6a63", "#e4e3dd", "#fcfcfb"
W, LEFT, RIGHT, TOP, LANE_H = 1000, 150, 230, 80, 110
HOURS = 72


def events(name):
    final, _ = core.run(sc.initial_state(SEED, patients=1), POLICIES[name], sc)
    pid, p = next(iter(final["patients"].items()))
    out = ([(o["at"] / 60, "order", f"{o['what']} ordered") for o in p["orders"]]
           + [(r["released_at"] / 60, "result", "MRI report" if r["what"] == "mri" else "labs")
              for r in p["results"]]
           + [(t["at"] / 60, "treatment", t["what"]) for t in p["treatments"]]
           + [(e["at"] / 60, "event", e["what"]) for e in p["events"]
              if e["what"] not in ("admitted", "decompression", "MRI performed")])
    return sorted(out), sc.outcome(final, pid)


def x(h):
    return LEFT + h / HOURS * (W - LEFT - RIGHT)


def marker(kind, cx, cy):
    color, shape = KIND[kind]
    ring = f'stroke="{SURFACE}" stroke-width="2"'
    if shape == "circle":
        return f'<circle cx="{cx:.1f}" cy="{cy}" r="6" fill="{color}" {ring}/>'
    if shape == "square":
        return f'<rect x="{cx - 5.5:.1f}" y="{cy - 5.5}" width="11" height="11" rx="2" fill="{color}" {ring}/>'
    if shape == "diamond":
        return (f'<polygon points="{cx:.1f},{cy - 7} {cx + 7:.1f},{cy} {cx:.1f},{cy + 7} {cx - 7:.1f},{cy}" '
                f'fill="{color}" {ring}/>')
    return (f'<polygon points="{cx:.1f},{cy - 7} {cx + 7:.1f},{cy + 6} {cx - 7:.1f},{cy + 6}" '
            f'fill="{color}" {ring}/>')


def label(text, cx, cy, up=True):
    y = cy - 14 if up else cy + 24
    return (f'<text x="{cx:.1f}" y="{y}" text-anchor="middle" font-size="12" fill="{INK}">{text}</text>')


def main():
    height = TOP + LANE_H * len(LANES) + 70
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{height}" viewBox="0 0 {W} {height}" '
           f'font-family="-apple-system, Segoe UI, Helvetica, Arial, sans-serif">',
           f'<rect width="{W}" height="{height}" fill="{SURFACE}"/>',
           f'<text x="24" y="32" font-size="17" font-weight="600" fill="{INK}">One synthetic patient, three '
           f'policies - lumbar spondylodiscitis with epidural abscess</text>',
           f'<text x="24" y="52" font-size="12" fill="{MUTED}">Planspiel, scenario spondylodiscitis, seed {SEED}, '
           f'72 h - labs and antibiotics at 0.8 h in all three; synthetic data, placeholder clinical model, '
           f'no clinical evidence</text>']
    axis_y = TOP + LANE_H * len(LANES)
    for h in range(0, HOURS + 1, 12):                       # recessive grid and axis
        svg.append(f'<line x1="{x(h):.1f}" y1="{TOP}" x2="{x(h):.1f}" y2="{axis_y}" stroke="{GRID}" stroke-width="1"/>')
        svg.append(f'<text x="{x(h):.1f}" y="{axis_y + 18}" text-anchor="middle" font-size="11" '
                   f'fill="{MUTED}">{h} h</text>')
    for i, (name, title) in enumerate(LANES):
        cy = TOP + LANE_H * i + LANE_H // 2
        items, outcome = events(name)
        end = max([t for t, _, _ in items] + [0])
        svg.append(f'<text x="24" y="{cy + 4}" font-size="13" font-weight="600" fill="{INK}">{title}</text>')
        svg.append(f'<line x1="{x(0):.1f}" y1="{cy}" x2="{x(HOURS):.1f}" y2="{cy}" stroke="{GRID}" stroke-width="2"/>')
        svg.append(f'<line x1="{x(0):.1f}" y1="{cy}" x2="{x(end):.1f}" y2="{cy}" stroke="{MUTED}" stroke-width="2"/>')
        stack = {}                                          # same moment: stacked, none hidden
        for t, kind, _what in items:
            n = stack.get(round(t, 1), 0)
            stack[round(t, 1)] = n + 1
            svg.append(marker(kind, x(t), cy - 15 * n))
        # selective direct labels: the decisive moments, not every point
        labelled = [(t, w) for t, k, w in items if w in ("MRI report", "decompression")
                    or w.startswith("neurological deterioration")]
        for j, (t, w) in enumerate(labelled):
            short = w.replace("neurological deterioration to ", "deterioration ")
            up = j % 2 == 0
            lift = 15 * (stack.get(round(t, 1), 1) - 1) if up else 0
            svg.append(label(f"{short} {t:.1f} h", x(t), cy - lift, up=up))
        neuro = outcome["neuro_grade"]
        verdict = ("decompressed" if outcome["decompressed"] else "not decompressed")
        svg.append(f'<text x="{W - RIGHT + 24}" y="{cy - 2}" font-size="13" font-weight="600" '
                   f'fill="{INK}">{verdict}</text>')
        svg.append(f'<text x="{W - RIGHT + 24}" y="{cy + 15}" font-size="12" fill="{MUTED}">'
                   f'neurological grade {neuro} at 72 h</text>')
    ly = axis_y + 46                                        # legend: shape + colour + word
    for k, (kind, text) in enumerate((("order", "order"), ("result", "result released"),
                                      ("treatment", "treatment"), ("event", "deterioration"))):
        lx = LEFT + k * 160
        svg.append(marker(kind, lx, ly))
        svg.append(f'<text x="{lx + 14}" y="{ly + 4}" font-size="12" fill="{INK}">{text}</text>')
    svg.append("</svg>")
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "spondylodiscitis-timeline.svg")
    with open(path, "w") as f:
        f.write("\n".join(svg) + "\n")
    print(path)


if __name__ == "__main__":
    main()
