"""Compares the laptop screenshots that tools/compare_screenshots.mjs took (#179).

    python tools/compare_screenshots.py <out dir>

For every page and width: main against main shot again (the rendering noise) and main against this
branch, in changed pixels, with the box they sit in. Prints a Markdown table for the run's summary,
and saves a side-by-side picture (main | branch) of each changed box next to the screenshots.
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


def main(out: Path) -> int:
    rows, worst = [], 0
    for page_dir in sorted((out / "laptop").glob("*/*/*")):
        set_name, width, page = page_dir.parts[-3:]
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
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
