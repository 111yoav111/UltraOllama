"""Writes docs/images/benchmarks.svg, the README's chart, from the measured numbers in docs/BENCHMARKS.md.

Run it from anywhere after a new measurement: python scripts/readme_chart.py
"""

from __future__ import annotations

from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "docs" / "images" / "benchmarks.svg"
W, H = 1000, 340
BAR, LABEL_W, SCALE_W = 26, 196, 200

DESCRIPTION = (
    "Left: gpt-oss 20B, a 13.8 GB build, on a laptop with 7.4 GB of RAM. The laptop alone would page the model "
    "from disk at about 0.3 tokens per second (estimated); with a desktop RTX 3060 helping over Wi-Fi it ran at "
    "5.7 tokens per second, about 17 times faster, so the hub uses split mode. The laptop: Intel Core i3-1115G4, "
    "integrated graphics, 7.4 GB RAM, on Wi-Fi; the desktop: Intel Core i7-11700F, RTX 3060 12 GB, 15.3 GB RAM, "
    "wired. Right: a 30B MoE model that fits "
    "the hub's GPU plus RAM ran at 21 to 26 tokens per second on Ollama alone and 8 to 10 split with a 2-core "
    "laptop helper on Wi-Fi; the hub measured this and kept Ollama."
)

STYLE = """<style>
  svg { --surface: #fcfcfb; --ink: #0b0b0b; --ink2: #52514e; --muted: #77766f;
        --grid: #e4e3dd; --use: #2a78d6; --alt: #b4b2a9; }
  @media (prefers-color-scheme: dark) {
    svg { --surface: #1a1a19; --ink: #f0efec; --ink2: #c3c2b7; --muted: #9a998f;
          --grid: #33332f; --use: #3987e5; --alt: #6b6a63; }
  }
  text { font-family: -apple-system, "Segoe UI", Helvetica, Arial, sans-serif; fill: var(--ink); }
  .t { font-size: 17px; font-weight: 650; }
  .s { font-size: 12.5px; fill: var(--ink2); }
  .row { font-size: 13.5px; font-weight: 600; }
  .val { font-size: 13.5px; font-weight: 650; }
  .tick { font-size: 11.5px; fill: var(--muted); }
  .note { font-size: 13px; fill: var(--ink2); font-style: italic; }
  .leg { font-size: 12.5px; fill: var(--ink2); }
  .hw { font-size: 11.5px; fill: var(--muted); }
  .grid { stroke: var(--grid); stroke-width: 1; }
  .use { fill: var(--use); }
  .alt { fill: var(--alt); }
  .range { opacity: .45; }
</style>"""


def bar(x0: float, x1: float, y: int, h: int, cls: str, round_end: bool = True, r: int = 4) -> str:
    """A horizontal bar from the baseline; its data end is rounded (4 px)."""
    if x1 - x0 < r or not round_end:
        return f'<rect class="{cls}" x="{x0:.1f}" y="{y}" width="{max(x1 - x0, 1):.1f}" height="{h}"/>'
    return (
        f'<path class="{cls}" d="M{x0:.1f},{y} H{x1 - r:.1f} Q{x1:.1f},{y} {x1:.1f},{y + r} '
        f'V{y + h - r} Q{x1:.1f},{y + h} {x1 - r:.1f},{y + h} H{x0:.1f} Z"/>'
    )


def panel(
    px: int, title: str, sub: str, rows: list[tuple], vmax: float, ticks: list[int], note: str, hardware: list[str]
) -> list[str]:
    """One measurement: a title, a bar per engine (a lighter tail for a range of runs), the axis and a note."""
    top = 98
    out = [f'<text class="t" x="{px}" y="44">{title}</text>', f'<text class="s" x="{px}" y="66">{sub}</text>']
    x0 = px + LABEL_W

    def sx(v: float) -> float:
        return x0 + v / vmax * SCALE_W

    axis_y = top + len(rows) * 52 - 8
    for t in ticks:
        out.append(f'<line class="grid" x1="{sx(t):.1f}" y1="{top - 10}" x2="{sx(t):.1f}" y2="{axis_y}"/>')
        out.append(f'<text class="tick" x="{sx(t):.1f}" y="{axis_y + 18}" text-anchor="middle">{t}</text>')
    out.append(f'<text class="tick" x="{x0 + SCALE_W + 12}" y="{axis_y + 18}">tokens/s</text>')
    for i, (label, label2, lo, hi, cls, value) in enumerate(rows):
        y = top + i * 52
        out.append(f'<text class="row" x="{px}" y="{y + 12}">{label}</text>')
        out.append(f'<text class="s" x="{px}" y="{y + 28}">{label2}</text>')
        if lo == hi:
            out.append(bar(x0, sx(hi), y, BAR, cls))
        else:
            out.append(bar(sx(lo) + 2, sx(hi), y, BAR, cls + " range"))
            out.append(bar(x0, sx(lo), y, BAR, cls, round_end=False))
        out.append(f'<text class="val" x="{sx(hi) + 8:.1f}" y="{y + 18}">{value}</text>')
    out.append(f'<text class="note" x="{px}" y="{axis_y + 50}">{note}</text>')
    for i, line in enumerate(hardware):
        out.append(f'<text class="hw" x="{px}" y="{axis_y + 74 + i * 17}">{line}</text>')
    return out


def chart() -> str:
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
        'role="img" aria-labelledby="t d">',
        '<title id="t">Measured speeds: pooling where it helps, Ollama where it does not</title>',
        f'<desc id="d">{DESCRIPTION}</desc>',
        STYLE,
        f'<rect width="{W}" height="{H}" rx="14" style="fill: var(--surface)"/>',
    ]
    parts += panel(
        28,
        "A model too big for one PC",
        "gpt-oss 20B (13.8 GB) on a laptop with 7.4 GB of RAM",
        [
            ("Laptop alone", "pages from disk (estimated)", 0.3, 0.3, "alt", "~0.3"),
            ("+ a desktop's RTX 3060", "over Wi-Fi, split mode", 5.7, 5.7, "use", "5.7  (17x)"),
        ],
        6,
        [0, 2, 4, 6],
        "Split mode wins: the hub uses it.",
        [
            "Hub: laptop, Intel Core i3-1115G4, integrated graphics, 7.4 GB RAM, Wi-Fi (~90 Mbit/s)",
            "Helper: desktop, Intel Core i7-11700F, RTX 3060 12 GB, 15.3 GB RAM, wired",
        ],
    )
    parts += panel(
        528,
        "A model that already fits",
        "30B MoE in the hub's GPU + RAM, one 2-core helper on Wi-Fi",
        [
            ("Ollama alone", "the hub's GPU + RAM", 21, 26, "use", "21-26"),
            ("Split mode", "+ the laptop helper", 8, 10, "alt", "8-10"),
        ],
        30,
        [0, 10, 20, 30],
        "Split mode is slower: the hub measured it and kept Ollama.",
        [
            "Hub: the desktop (RTX 3060 12 GB, 15.3 GB RAM), wired",
            "Helper: the laptop (2 cores, no GPU lent), ~2 GB of RAM over Wi-Fi",
        ],
    )
    legend_y = H - 26
    parts += [
        f'<rect class="use" x="28" y="{legend_y}" width="12" height="12" rx="3"/>',
        f'<text class="leg" x="46" y="{H - 16}">what the hub uses</text>',
        f'<rect class="alt" x="180" y="{legend_y}" width="12" height="12" rx="3"/>',
        f'<text class="leg" x="198" y="{H - 16}">the alternative it measured</text>',
        f'<text class="leg" x="{W - 28}" y="{H - 16}" text-anchor="end">'
        "Measured on real hardware (ranges: 2-3 runs). Details: docs/BENCHMARKS.md</text>",
        "</svg>",
    ]
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    OUT.write_text(chart(), encoding="utf-8")
