"""Copy docs/architecture.png and draw red boxes round what each step builds -> guide/images/stepN.png

Run (again after architecture.png changes):  uv run --with pillow python guide/mark_steps.py
New step: add a line to STEPS. If icons move in docs/architecture.py, update NODES.
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
BOLD = "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"
RED = "#ff0000"

# icon centre x, y (same grid as docs/architecture.py) and half the box width, kept clear of the arrow labels
NODES = {
    "cameras": (140, 668, 75),
    "kinesis": (370, 668, 68),
    "firehose": (610, 928, 91),
    "s3-raw": (850, 928, 91),
    "glacier": (850, 1150, 108),
    "iam": (620, 1730, 102),
    "kms": (1000, 1730, 92),
    "cloudtrail": (1380, 1730, 92),
    "terraform": (2140, 1730, 120),
}

STEPS = {
    1: ("first Terraform resource", ["terraform"]),
    2: ("KMS key + Kinesis stream", ["kinesis", "kms"]),
    3: ("event generator", ["cameras"]),
    5: ("raw storage with Firehose", ["firehose", "s3-raw", "glacier", "iam", "cloudtrail"]),
}

for step, (title, names) in STEPS.items():
    img = Image.open(ROOT / "docs/architecture.png").convert("RGB")
    d = ImageDraw.Draw(img)
    for name in names:
        x, y, half = NODES[name]
        d.rounded_rectangle([x - half, y - 56, x + half, y + 132], radius=14, outline=RED, width=6)

    # title tag in the empty top-right corner
    big, small = ImageFont.truetype(BOLD, 30), ImageFont.truetype(BOLD, 19)
    head = f"STEP {step}: {title}"
    w = max(d.textlength(head, font=big), 420) + 48
    d.rounded_rectangle([2330 - w, 18, 2330, 112], radius=16, fill=RED)
    d.text((2330 - w + 24, 24), head, font=big, fill="white")
    d.text((2330 - w + 24, 72), "red box = what you build in this step", font=small, fill="white")

    out = ROOT / f"guide/images/step{step}.png"
    img.quantize(256, dither=Image.Dither.NONE).save(out, optimize=True)
    print(out.relative_to(ROOT), out.stat().st_size // 1024, "KB")
