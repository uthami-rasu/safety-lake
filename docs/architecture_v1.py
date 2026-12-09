"""Safety Events Data Lake: architecture diagram (fixed layout, official AWS icons).

Render:  cd docs && uv run --with diagrams --with pillow python architecture.py   ->  architecture.png
Icons come from the `diagrams` package (AWS Architecture Icons). Layout is hand-placed on a grid so lines never cross.
"""
import os

import diagrams
from PIL import Image, ImageDraw, ImageFont

ICONS = os.path.abspath(os.path.join(os.path.dirname(diagrams.__file__), "..", "resources"))
FONT = "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"
BOLD = "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"

S = 2                        # draw at 2x, downscale at the end for smooth lines
W, H = 2360, 1480
ICON = 104

HOT, COLD, ORCH, GREY, INK = "#c7361b", "#1a6fd6", "#7b3fb0", "#8a8f98", "#232f3e"

img = Image.new("RGB", (W * S, H * S), "white")
d = ImageDraw.Draw(img)


def font(size, bold=False):
    return ImageFont.truetype(BOLD if bold else FONT, size * S)


def box(x0, y0, x1, y1, fill, outline, title=None, title_color=INK):
    d.rounded_rectangle([x0 * S, y0 * S, x1 * S, y1 * S], radius=18 * S, fill=fill, outline=outline, width=2 * S)
    if title:
        d.text(((x0 + 18) * S, (y0 + 12) * S), title, font=font(19, True), fill=title_color)


def node(x, y, icon, label):
    """Icon centred on (x, y), label lines centred below it."""
    im = Image.open(os.path.join(ICONS, icon)).convert("RGBA").resize((ICON * S, ICON * S), Image.LANCZOS)
    img.paste(im, (int((x - ICON / 2) * S), int((y - ICON / 2) * S)), im)
    for i, line in enumerate(label.split("\n")):
        f = font(17, bold=(i == 0))
        w = d.textlength(line, font=f)
        d.text((x * S - w / 2, (y + ICON / 2 + 8 + i * 23) * S), line, font=f, fill=INK if i == 0 else "#545b64")


def _dash(p, q, color, width, dash=12, gap=9):
    (x0, y0), (x1, y1) = p, q
    length = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
    if length == 0:
        return
    ux, uy, t = (x1 - x0) / length, (y1 - y0) / length, 0.0
    while t < length:
        e = min(t + dash, length)
        d.line([((x0 + ux * t) * S, (y0 + uy * t) * S), ((x0 + ux * e) * S, (y0 + uy * e) * S)], fill=color, width=width * S)
        t = e + gap


def arrow(points, color, label=None, dashed=False, width=3, label_at=0, label_dx=0, label_dy=-28):
    """Polyline through `points` with an arrowhead at the end; optional label at segment `label_at`."""
    for p, q in zip(points, points[1:]):
        if dashed:
            _dash(p, q, color, width)
        else:
            d.line([(p[0] * S, p[1] * S), (q[0] * S, q[1] * S)], fill=color, width=width * S)
    (x0, y0), (x1, y1) = points[-2], points[-1]
    length = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
    ux, uy = (x1 - x0) / length, (y1 - y0) / length
    size = 15
    left = (x1 - ux * size - uy * size * 0.55, y1 - uy * size + ux * size * 0.55)
    right = (x1 - ux * size + uy * size * 0.55, y1 - uy * size - ux * size * 0.55)
    d.polygon([(x1 * S, y1 * S), (left[0] * S, left[1] * S), (right[0] * S, right[1] * S)], fill=color)
    if label:
        (ax, ay), (bx, by) = points[label_at], points[label_at + 1]
        f = font(15)
        w = d.textlength(label, font=f)
        cx, cy = (ax + bx) / 2 + label_dx, (ay + by) / 2 + label_dy
        d.rounded_rectangle([cx * S - w / 2 - 6 * S, cy * S - 2 * S, cx * S + w / 2 + 6 * S, (cy + 22) * S],
                            radius=6 * S, fill="white")
        d.text((cx * S - w / 2, cy * S), label, font=f, fill=color)


# ---------------------------------------------------------------- layout grid
C = {0: 140, 1: 370, 2: 610, 3: 850, 4: 1090, 5: 1330, 6: 1570, 7: 1810, 8: 2040, 9: 2250}
Y_HOT, Y_MID, Y_COLD, Y_SUB, Y_ORCH, Y_X = 240, 425, 610, 830, 1068, 1340

# title
d.text((40 * S, 26 * S), "Safety Events Data Lake on AWS", font=font(34, True), fill=INK)
d.text((40 * S, 76 * S), "1,000 CCTV cameras  ·  ~100 events/s  ·  ~4 GB/day  ·  weapon alert < 1 min  ·  "
       "daily reports  ·  raw kept 1 year", font=font(18), fill="#545b64")

# swimlanes
box(500, 130, 2330, 360, "#fdf0ed", "#efc2b8", "REAL-TIME PATH  ·  alert in under 1 minute", HOT)
box(500, 490, 2330, 955, "#eef4fd", "#bcd3f2", "BATCH PATH  ·  data lake, daily", COLD)
box(500, 985, 2330, 1212, "#f6eefb", "#d9c2ea", "ORCHESTRATION  ·  every day", ORCH)
box(40, 1236, 2330, 1460, "#f5f6f7", "#d5d9de", "CROSS-CUTTING  ·  on every component", INK)

# source + ingestion (between the two lanes)
node(C[0], Y_MID, "aws/iot/iot-camera.png", "CCTV cameras\n1,000 simulated\nPython generator")
node(C[1], Y_MID, "aws/analytics/kinesis-data-streams.png", "Kinesis\nData Streams")

# real-time path
node(C[2], Y_HOT, "aws/compute/lambda.png", "Lambda\nkeep weapon events")
node(C[3], Y_HOT, "aws/integration/simple-notification-service-sns.png", "SNS\nalert topic")
node(C[4], Y_HOT, "onprem/client/users.png", "Safety team\nSMS / email")

# batch path
node(C[2], Y_COLD, "aws/analytics/kinesis-data-firehose.png", "Firehose\nJSON to Parquet\npartition date / site")
node(C[3], Y_COLD, "aws/storage/simple-storage-service-s3.png", "S3  raw/\nevents as delivered")
node(C[4], Y_COLD, "aws/analytics/glue.png", "Glue ETL (PySpark)\nclean · dedupe\ndata-quality check")
node(C[5], Y_COLD, "aws/storage/simple-storage-service-s3.png", "S3  curated/\nIceberg table")
node(C[6], Y_COLD, "aws/analytics/glue-data-catalog.png", "Glue Data Catalog\ntables in Terraform")
node(C[7], Y_COLD, "aws/analytics/athena.png", "Athena\nSQL")
node(C[8], Y_COLD, "aws/analytics/quicksight.png", "Dashboard\nQuickSight")
node(C[9], Y_COLD, "onprem/client/users.png", "Managers")

node(C[3], Y_SUB, "aws/storage/s3-glacier.png", "S3 Glacier\nraw after 90 days")
node(C[5], Y_SUB, "aws/analytics/emr.png", "EMR\n1-year backfill only")
node(C[6], Y_SUB, "aws/analytics/lake-formation.png", "Lake Formation\nwho sees which table")
node(C[8], Y_SUB, "aws/storage/simple-storage-service-s3.png", "S3  reports/\ndaily aggregates")

# orchestration
node(C[4] + 120, Y_ORCH, "aws/integration/eventbridge-scheduler.png", "EventBridge Scheduler\ncron: 01:00 daily")
node(C[6] - 120, Y_ORCH, "aws/integration/step-functions.png", "Step Functions\nETL, check, report\nSNS on failure")

# cross-cutting
for i, (icon, label) in enumerate([
        ("aws/management/cloudwatch.png", "CloudWatch\nalarms · logs · late data"),
        ("aws/security/identity-and-access-management-iam.png", "IAM\nleast privilege per job"),
        ("aws/security/secrets-manager.png", "Secrets Manager\nno keys in code"),
        ("onprem/iac/terraform.png", "Terraform\nall infra as code")]):
    node(330 + i * 560, Y_X, icon, label)

# ---------------------------------------------------------------- flows
r = ICON / 2 + 6
arrow([(C[0] + r, Y_MID), (C[1] - r, Y_MID)], INK, "JSON events")
arrow([(C[1] + r - 8, Y_MID - 30), (C[2] - r, Y_HOT + 20)], HOT)
arrow([(C[1] + r - 8, Y_MID + 30), (C[2] - r, Y_COLD - 20)], COLD)

arrow([(C[2] + r, Y_HOT), (C[3] - r, Y_HOT)], HOT, "publish")
arrow([(C[3] + r, Y_HOT), (C[4] - r, Y_HOT)], HOT, "notify")

arrow([(C[2] + r, Y_COLD), (C[3] - r, Y_COLD)], COLD, "write")
arrow([(C[3] + r, Y_COLD), (C[4] - r, Y_COLD)], COLD, "read")
arrow([(C[4] + r, Y_COLD), (C[5] - r, Y_COLD)], COLD, "upsert")
arrow([(C[5] + r, Y_COLD), (C[6] - r, Y_COLD)], COLD, "register")
arrow([(C[6] + r, Y_COLD), (C[7] - r, Y_COLD)], COLD, "schema")
arrow([(C[7] + r, Y_COLD), (C[8] - r, Y_COLD)], COLD)
arrow([(C[8] + r, Y_COLD), (C[9] - r, Y_COLD)], COLD)

lab = 82                                                             # label block height under an icon
arrow([(C[3], Y_COLD + r + lab - 20), (C[3], Y_SUB - r)], GREY, "lifecycle", dashed=True, label_dx=-52, label_dy=-10)
arrow([(C[3] + 85, Y_COLD + r + lab - 26), (C[5] - r, Y_SUB + 12)], GREY,
      "backfill", dashed=True, label_dx=105, label_dy=-2)
arrow([(C[5], Y_SUB - r), (C[5], Y_COLD + r + lab - 20)], GREY, dashed=True)
arrow([(C[6], Y_SUB - r), (C[6], Y_COLD + r + lab - 20)], GREY, "grants", dashed=True, label_dx=40, label_dy=-10)
arrow([(C[7] + 40, Y_COLD + r + 60), (C[7] + 40, Y_SUB), (C[8] - r, Y_SUB)], COLD, "daily report", label_at=1,
      label_dx=0, label_dy=-30)

# orchestration flows
x_sched, x_sfn = C[4] + 120, C[6] - 120
arrow([(x_sched + r, Y_ORCH), (x_sfn - r, Y_ORCH)], ORCH, "start")
arrow([(x_sfn - 30, Y_ORCH - r), (x_sfn - 30, 965), (C[4] + 30, 965), (C[4] + 30, Y_COLD + r + lab + 14)], ORCH,
      "1. run ETL", dashed=True, label_at=1, label_dy=-26)
arrow([(x_sfn + r, Y_ORCH - 20), (C[7] - 40, Y_ORCH - 20), (C[7] - 40, Y_COLD + r + 60)], ORCH,
      "2. run report SQL", dashed=True, label_at=0, label_dy=-28)

# legend (top right, next to the title)
def _solid(p, q, color, width):
    d.line([(p[0] * S, p[1] * S), (q[0] * S, q[1] * S)], fill=color, width=width * S)


for i, (color, dashed, text) in enumerate([(HOT, False, "real-time path"), (COLD, False, "batch path"),
                                           (ORCH, True, "orchestration"), (GREY, True, "occasional / governance")]):
    x = 1330 + i * 250
    (_dash if dashed else _solid)((x, 90), (x + 40, 90), color, 3)
    d.text(((x + 50) * S, 78 * S), text, font=font(16), fill=INK)

img.resize((W, H), Image.LANCZOS).save("architecture.png", optimize=True)
print("architecture.png", W, "x", H)
