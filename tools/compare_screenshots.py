"""Compares the laptop screenshots that tools/compare_screenshots.mjs took (#179).

    python tools/compare_screenshots.py <out dir>

For every page and width: main against main shot again (the rendering noise) and main against this
branch, in changed pixels, with the box they sit in. Prints a Markdown table for the run's summary,
and saves a side-by-side picture (main | branch) of each changed box next to the screenshots.

The port calls sets (#207) are not main against the branch: they compare two pages of this branch that
are meant to differ, in the listed places only, so they get their own table with the changed area, and
do not count for the verdict on main.
"""

import sys
from pathlib import Path

from PIL import Image, ImageChops


def changed(a: Image.Image, b: Image.Image):
    """(changed pixels, box), or (None, "heights differ") when the pages are not the same size."""
    if a.size != b.size:
        return None, f"size {a.size[0]}×{a.size[1]} vs {b.size[0]}×{b.size[1]}"
    mask = ImageChops.difference(a, b).convert("L").point(lambda v: 255 if v else 0)
    return mask.histogram()[255], mask.getbbox()


def side_by_side(a: Image.Image, b: Image.Image, box, file: Path) -> None:
    pad = 20
    left, top, right, bottom = box
    crop = (max(0, left - pad), max(0, top - pad), min(a.size[0], right + pad), min(a.size[1], bottom + pad))
    one, two = a.crop(crop), b.crop(crop)
    out = Image.new("RGB", (one.size[0] * 2 + 10, one.size[1]), "white")
    out.paste(one, (0, 0))
    out.paste(two, (one.size[0] + 10, 0))
    out.save(file)


# #207: what each comparison of two branch pages should show, and nothing else.
EXPECTED = {
    "port-calls-vs-ships": "the same day with ships, then with port calls: only the ship layer, the ship filter, the "
                           "ship legend and the Ships slots' text may change; the slots keep place and width",
    "details-closed-vs-none": "the port calls page without the Details toggle, then with it closed: only the "
                              "\"Details\" line (and what it moves down) may change",
}


def main(out: Path) -> int:
    rows, worst, expected = [], 0, []
    for page_dir in sorted((out / "laptop").glob("*/*/*")):
        set_name, width, page = page_dir.parts[-3:]
        if set_name in EXPECTED:
            a, b = (Image.open(page_dir / f"{name}.png").convert("RGB") for name in ("before", "after"))
            diff, box = changed(a, b)
            if diff:
                side_by_side(a, b, box, page_dir / "diff.png")
            area = box if diff is None else (f"x {box[0]}–{box[2]}, y {box[1]}–{box[3]}" if diff else "none")
            expected.append(f"| {set_name} | {width} | {diff if diff is not None else '—'} | {area} |")
            continue
        before, again, after = (Image.open(page_dir / f"{name}.png").convert("RGB")
                                for name in ("before", "before-again", "after"))
        noise, _ = changed(before, again)
        diff, box = changed(before, after)
        if diff is None:
            verdict, area = "**different**", box
            worst = max(worst, 2)
        elif diff == 0:
            verdict, area = "identical", ""
        else:
            side_by_side(before, after, box, page_dir / "diff.png")
            within = noise is not None and diff <= noise
            verdict = "within main's own noise" if within else "**different**"
            area = f"x {box[0]}–{box[2]}, y {box[1]}–{box[3]}"
            worst = max(worst, 1 if within else 2)
        rows.append(f"| {set_name} | {width} | {page} | {noise if noise is not None else '?'} | "
                    f"{diff if diff is not None else '—'} | {verdict} | {area} |")
    print("### Laptop screenshots: main against this branch (#179)\n")
    print("| Site | Width | Page | main vs main again (noise, px) | main vs branch (px) | Verdict | Changed area |")
    print("|---|---|---|---|---|---|---|")
    print("\n".join(rows))
    summary = {0: "Every page is pixel-identical.", 1: "No change beyond main's own rendering noise.",
               2: "Some pages differ: see the side-by-side pictures (diff.png) in the screenshots artifact."}
    print(f"\n**{summary[worst]}**\n")
    if expected:
        print("### Port calls (#207): two pages of this branch, meant to differ in the listed places only\n")
        for name, meaning in EXPECTED.items():
            print(f"- **{name}**: {meaning}.")
        print("\n| Comparison | Width | Changed px | Changed area (full page) |")
        print("|---|---|---|---|")
        print("\n".join(expected))
        print("\nSide-by-side pictures of each changed area: diff.png next to the screenshots.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
