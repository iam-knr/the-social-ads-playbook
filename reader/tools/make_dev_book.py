"""Builds a small stand-in book so the reader can run and be tested locally.

The real book is produced by the private `build.py` in the content repo; it is
never committed here. This script creates `dist/web` with a handful of pages and
the screenshots they embed, plus the SIFT fingerprint file, so every flow
(sign-in, reading, watermarked shots, screenshot matching, notes) works offline.

    python tools/make_dev_book.py dist/web dist/web/fingerprints.npz
"""
import json
import os
import random
import sys

from PIL import Image, ImageDraw, ImageFont

CHAPTERS = [
    ("index.html", "Contents", ["chapter-1.html", "chapter-2.html", "chapter-3.html", "back-cover.html"]),
    ("chapter-1.html", "Chapter 1: The Starting Point", []),
    ("chapter-2.html", "Chapter 2: Doing the Work", []),
    ("chapter-3.html", "Chapter 3: What Comes Next", []),
    ("back-cover.html", "Back cover", []),
]
SHOT_COUNT = 8
SHOT_SIZE = (1200, 800)


def font(size):
    for name in ("DejaVuSans-Bold.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def make_shot(path, index):
    """A textured screen: enough edges and blobs for SIFT to find features."""
    rng = random.Random(index * 7919 + 13)
    im = Image.new("RGB", SHOT_SIZE, (247, 244, 238))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, SHOT_SIZE[0], 64], fill=(28, 34, 48))
    d.text((24, 18), f"Instrument panel {index + 1}", font=font(26), fill=(255, 255, 255))
    for _ in range(90):
        x, y = rng.randrange(20, SHOT_SIZE[0] - 140), rng.randrange(90, SHOT_SIZE[1] - 60)
        w, h = rng.randrange(25, 130), rng.randrange(14, 46)
        col = tuple(rng.randrange(40, 210) for _ in range(3))
        if rng.random() < 0.5:
            d.rectangle([x, y, x + w, y + h], fill=col)
        else:
            d.ellipse([x, y, x + w, y + h], fill=col)
    for row in range(14):
        d.text((30, 100 + row * 46), f"{rng.randrange(1000, 99999)}  value {rng.randrange(0, 999)}",
               font=font(22), fill=(30, 30, 40))
    im.save(path, "PNG")


def page(title, body):
    links = "".join(f'<li><a href="{h}">{h}</a></li>' for h in CHAPTERS[0][2])
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} | Sample book</title>
<style>body{{font:17px/1.7 Georgia,serif;max-width:760px;margin:40px auto;padding:0 20px;color:#222}}
img{{max-width:100%;border:1px solid #ddd;border-radius:8px;margin:18px 0}}h1{{font-size:1.8em}}</style>
</head><body><h1>{title}</h1>{links if 'Contents' in title else ''}{body}
<p><a href="index.html">Contents</a></p></body></html>"""


def build_previews(preview_dir):
    """Free sample chapters, stored outside the book so no reader overlay applies."""
    os.makedirs(preview_dir, exist_ok=True)
    chapters = [
        ("preview-1", "Sample chapter: the first move",
         "Why starting badly beats not starting.",
         "<p>Most people wait for the whole plan before they do anything. The readers who "
         "finish are the ones who start with one page, one figure, one hour.</p>"
         "<p>This sample chapter shows the shape of every chapter in the book: a claim, "
         "the evidence behind it, and the one thing to try before the next chapter.</p>"
         "<h2>Try this first</h2><p>Pick the chapter you would normally skip. Read its first "
         "paragraph. That paragraph is usually where the real topic hides.</p>"),
        ("preview-2", "Sample chapter: notes that stay useful",
         "How the reader keeps your notes next to the page.",
         "<p>A note is only worth keeping if you can find it again. Every chapter in the "
         "reader has its own note panel, saved as you type, with the images you paste in.</p>"
         "<p>Notes travel with your account, not your device, so switching laptops does not "
         "lose a morning of thinking.</p>"),
    ]
    manifest = []
    for slug, title, teaser, body in chapters:
        with open(os.path.join(preview_dir, slug + ".html"), "w", encoding="utf-8") as fh:
            fh.write(f"<h1>{title}</h1>{body}")
        manifest.append({"slug": slug, "title": title.replace("Sample chapter: ", "").capitalize(), "teaser": teaser})
    with open(os.path.join(preview_dir, "index.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2)
    return manifest


def main(out_dir, fp_path, preview_dir=None):
    preview_dir = preview_dir or os.path.join(os.path.dirname(os.path.abspath(out_dir)), "preview")
    shots_dir = os.path.join(out_dir, "assets", "shots")
    os.makedirs(shots_dir, exist_ok=True)
    for i in range(SHOT_COUNT):
        make_shot(os.path.join(shots_dir, f"shot-{i + 1:02d}.png"), i)

    for i, (name, title, _links) in enumerate(CHAPTERS):
        body = ""
        if name.startswith("chapter"):
            body = (f"<p>This is placeholder body text for the sample book. Replace it by running the "
                    f"real build.</p><p>The figure below is what the screenshot matcher fingerprints.</p>"
                    f'<img src="assets/shots/shot-{i + 1:02d}.png" alt="Figure {i + 1}">')
        with open(os.path.join(out_dir, name), "w", encoding="utf-8") as fh:
            fh.write(page(title, body))

    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from app import matcher
    n = matcher.fingerprint_dir(shots_dir, fp_path)
    chapters = build_previews(preview_dir)
    print(f"dev book: {len(CHAPTERS)} pages, {n} shots -> {out_dir}\n"
          f"fingerprints -> {fp_path}\npreviews: {len(chapters)} -> {preview_dir}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "dist/web",
         sys.argv[2] if len(sys.argv) > 2 else "dist/web/fingerprints.npz")
