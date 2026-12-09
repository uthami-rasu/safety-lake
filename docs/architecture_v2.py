"""Safety Events Data Lake: architecture diagram v2 (after the architecture review, 200 cameras).

Render:  cd docs && uv run --with diagrams --with pillow python architecture.py   ->  architecture.png
Icons: AWS Architecture Icons shipped in the `diagrams` package. Layout is hand-placed on a grid.
v1 (before review) is kept as architecture-v1.png / architecture_v1.py. What changed and why: architecture.md.
"""
import os

import diagrams
from PIL import Image, ImageDraw, ImageFont

ICONS = os.path.abspath(os.path.join(os.path.dirname(diagrams.__file__), "..", "resources"))
FONT = "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"
BOLD = "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"

S = 2                       # draw at 2x, downscale at the end for smooth lines
W, H = 2360, 1910
ICON = 100
R = ICON / 2 + 6            # gap between an icon centre and an arrow end

HOT, COLD, META, ORCH, GREY, INK, SUB = "#c7361b", "#1a6fd6", "#0d8a7d", "#7b3fb0", "#8a8f98", "#232f3e", "#545b64"

img = Image.new("RGB", (W * S, H * S), "white")
d = ImageDraw.Draw(img)


def font(size, bold=False):
    return ImageFont.truetype(BOLD if bold else FONT, size * S)


def text(x, y, s, size=16, bold=False, color=INK, center=False):
    f = font(size, bold)
    w = d.textlength(s, font=f) / S
    d.text(((x - w / 2 if center else x) * S, y * S), s, font=f, fill=color)


def lane(x0, y0, x1, y1, fill, outline, title, color, title_x=None):
    d.rounded_rectangle([x0 * S, y0 * S, x1 * S, y1 * S], radius=18 * S, fill=fill, outline=outline, width=2 * S)
    text(title_x or x0 + 18, y0 + 12, title, 18, True, color)


def node(x, y, icon, label):
    """Icon centred on (x, y); first label line bold, the rest grey, centred below."""
    im = Image.open(os.path.join(ICONS, icon)).convert("RGBA").resize((ICON * S, ICON * S), Image.LANCZOS)
    img.paste(im, (int((x - ICON / 2) * S), int((y - ICON / 2) * S)), im)
    for i, line in enumerate(label.split("\n")):
        text(x, y + ICON / 2 + 6 + i * 22, line, 16, i == 0, INK if i == 0 else SUB, center=True)


def label_bottom(y, lines):
    return y + ICON / 2 + 6 + lines * 22 + 6


def _seg(p, q, color, width, pattern):
    (x0, y0), (x1, y1) = p, q
    if pattern is None:
        d.line([(x0 * S, y0 * S), (x1 * S, y1 * S)], fill=color, width=width * S)
        return
    dash, gap = pattern
    length = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
    if not length:
        return
    ux, uy, t = (x1 - x0) / length, (y1 - y0) / length, 0.0
    while t < length:
        e = min(t + dash, length)
        d.line([((x0 + ux * t) * S, (y0 + uy * t) * S), ((x0 + ux * e) * S, (y0 + uy * e) * S)], fill=color, width=width * S)
        t = e + gap


DASHED, DOTTED = (12, 9), (4, 6)


def arrow(points, color, label=None, pattern=None, width=3, at=0, dx=0, dy=-28, head=True):
    for p, q in zip(points, points[1:]):
        _seg(p, q, color, width, pattern)
    if head:
        (x0, y0), (x1, y1) = points[-2], points[-1]
        n = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
        ux, uy, k = (x1 - x0) / n, (y1 - y0) / n, 14
        a = (x1 - ux * k - uy * k * 0.55, y1 - uy * k + ux * k * 0.55)
        b = (x1 - ux * k + uy * k * 0.55, y1 - uy * k - ux * k * 0.55)
        d.polygon([(x1 * S, y1 * S), (a[0] * S, a[1] * S), (b[0] * S, b[1] * S)], fill=color)
    if label:
        (ax, ay), (bx, by) = points[at], points[at + 1]
        f = font(14)
        w = d.textlength(label, font=f) / S
        cx, cy = (ax + bx) / 2 + dx, (ay + by) / 2 + dy
        d.rounded_rectangle([(cx - w / 2 - 6) * S, (cy - 2) * S, (cx + w / 2 + 6) * S, (cy + 21) * S], radius=6 * S,
                            fill="white")
        text(cx - w / 2, cy, label, 14, color=color)


def note(x0, y0, x1, lines, color):
    h = 16 + len(lines) * 22
    d.rounded_rectangle([x0 * S, y0 * S, x1 * S, (y0 + h) * S], radius=10 * S, fill="white", outline=color, width=1 * S)
    for i, line in enumerate(lines):
        text(x0 + 14, y0 + 8 + i * 22, line, 15, i == 0, color if i == 0 else SUB)


# ------------------------------------------------------------------ grid
C = {0: 140, 1: 370, 2: 610, 3: 850, 4: 1090, 5: 1330, 6: 1570, 7: 1810, 8: 2040, 9: 2250}
Y_HOT, Y_HOT2 = 228, 420
Y_META = 668
Y_COLD, Y_SUB = 928, 1150
Y_ORCH = 1446
Y_X = 1730

# ------------------------------------------------------------------ title + legend
text(40, 22, "Safety Events Data Lake on AWS  ·  v2", 32, True)
text(40, 70, "200 CCTV cameras (10 sites × 20)  ·  ~20 events/s  ·  ~0.9 GB/day  ·  weapon alert < 1 min  ·  "
             "daily reports  ·  raw kept 1 year, unchangeable", 17, color=SUB)
for i, (color, pattern, name) in enumerate([(HOT, None, "real-time"), (COLD, None, "batch data"),
                                            (META, DOTTED, "metadata / access"), (ORCH, DASHED, "orchestration"),
                                            (GREY, DASHED, "lifecycle / failure / occasional")]):
    x = 40 + i * 300
    _seg((x, 115), (x + 38, 115), color, 3, pattern)
    text(x + 48, 104, name, 15)

# ------------------------------------------------------------------ lanes
lane(500, 140, 2330, 548, "#fdf0ed", "#efc2b8", "REAL-TIME PATH  ·  weapon alert in under 1 minute", HOT)
lane(500, 572, 2330, 786, "#ebf7f5", "#b5ded8", "METADATA & ACCESS  ·  schemas and permissions only, no data flows here", META)
lane(500, 808, 2330, 1282, "#eef4fd", "#bcd3f2", "BATCH PATH  ·  data lake, daily", COLD, title_x=700)
lane(500, 1342, 2330, 1584, "#f6eefb", "#d9c2ea", "ORCHESTRATION  ·  every day 01:00", ORCH)
lane(40, 1612, 2330, 1872, "#f5f6f7", "#d5d9de", "CROSS-CUTTING  ·  applies to every component", INK)

# ------------------------------------------------------------------ source + ingestion
Y_IN = 668
node(C[0], Y_IN, "aws/iot/iot-camera.png", "200 CCTV cameras\nsimulated (Python)\n--cameras 200")
node(C[1], Y_IN, "aws/analytics/kinesis-data-streams.png", "Kinesis Streams\n1 shard\n7-day replay")
arrow([(C[0] + R, Y_IN), (C[1] - R, Y_IN)], INK, "JSON events", dy=-30)

# ------------------------------------------------------------------ real-time path
node(C[2], Y_HOT, "aws/compute/lambda.png", "Lambda\nonly type = weapon\n(event-source filter)")
node(C[4], Y_HOT, "aws/integration/simple-notification-service-sns.png", "SNS\nsafety-alerts topic")
node(C[5], Y_HOT, "onprem/client/users.png", "Safety team\nSMS / email")
node(C[2], Y_HOT2 + 20, "aws/integration/simple-queue-service-sqs.png", "SQS dead-letter\nfailed invocations")
node(C[3], Y_HOT2, "aws/database/dynamodb.png", "DynamoDB\nalert dedupe\ncamera + 5-min window")

arrow([(C[1] + 30, Y_IN - R), (C[2] - R, Y_HOT + 20)], HOT)
arrow([(C[2] + R, Y_HOT - 14), (C[4] - R, Y_HOT - 14)], HOT, "publish if new", dy=-28)
arrow([(C[4] + R, Y_HOT - 14), (C[5] - R, Y_HOT - 14)], HOT, "notify", dy=-28)
arrow([(C[2] + R - 6, Y_HOT + 34), (C[3] - R + 8, Y_HOT2 - 30)], HOT, "seen already?", dx=40, dy=-26)
arrow([(C[2] - 34, label_bottom(Y_HOT, 3) - 4), (C[2] - 34, Y_HOT2 + 20 - R)], GREY, pattern=DASHED)
text(C[2] - 22, label_bottom(Y_HOT, 3) + 6, "on failure", 14, color=GREY)

note(1460, 176, 2300, ["Production note", "Real cameras would publish through AWS IoT Core",
                       "(X.509 certificate per camera, IoT rule -> Kinesis),",
                       "never with IAM access keys on the device."], HOT)
note(1460, 330, 2300, ["Hot-path alarm", "Kinesis IteratorAge > 30 s  ->  ops-alerts",
                       "(alerts are getting late)"], HOT)

# ------------------------------------------------------------------ metadata & access
node(C[4], Y_META - 8, "aws/analytics/glue-data-catalog.png", "Glue Data Catalog\ntable schemas, defined in Terraform")
node(C[7], Y_META - 8, "aws/analytics/lake-formation.png", "Lake Formation\nwho may query which table")

# ------------------------------------------------------------------ batch path
node(C[2], Y_COLD, "aws/analytics/kinesis-data-firehose.png", "Firehose\nJSON to Parquet\npartition date / hour")
node(C[3], Y_COLD, "aws/storage/simple-storage-service-s3.png", "S3  raw/\nObject Lock 1 year\nversioned")
node(C[4], Y_COLD, "aws/analytics/glue.png", "Glue ETL (PySpark)\nclean · dedupe\ndata-quality check")
node(C[5], Y_COLD, "aws/storage/simple-storage-service-s3.png", "S3  curated/\nIceberg table\nsite = column")
node(C[6], Y_COLD, "aws/analytics/athena.png", "Athena\nSQL · workgroup\nscan limit")
node(C[7], Y_COLD, "aws/storage/simple-storage-service-s3.png", "S3  reports/\ndaily aggregates")
node(C[8], Y_COLD, "aws/analytics/quicksight.png", "Dashboard\nQuickSight (prod)\nGrafana (local)")
node(C[9], Y_COLD, "onprem/client/users.png", "Managers")

node(C[2], Y_SUB, "aws/storage/simple-storage-service-s3.png", "S3  errors/\nfailed conversions")
node(C[3], Y_SUB, "aws/storage/s3-glacier.png", "Glacier Instant Retrieval\nafter 90 d, still readable\ndelete at 365 d")
node(C[5], Y_SUB, "aws/analytics/emr.png", "EMR Serverless\nbackfill exercise\n(not needed at 200 cams)")

arrow([(C[1] + R + 4, Y_IN + 12), (C[2] - R, Y_COLD - 20)], COLD)
arrow([(C[2] + R, Y_COLD), (C[3] - R, Y_COLD)], COLD, "write")
arrow([(C[3] + R, Y_COLD), (C[4] - R, Y_COLD)], COLD, "read")
arrow([(C[4] + R, Y_COLD), (C[5] - R, Y_COLD)], COLD, "merge")
arrow([(C[5] + R, Y_COLD), (C[6] - R, Y_COLD)], COLD, "query")
arrow([(C[6] + R, Y_COLD), (C[7] - R, Y_COLD)], COLD, "daily UNLOAD")
arrow([(C[7] + R, Y_COLD), (C[8] - R, Y_COLD)], COLD, "reads")
arrow([(C[8] + R, Y_COLD), (C[9] - R, Y_COLD)], COLD)

lb = label_bottom(Y_COLD, 3)
arrow([(C[2], lb), (C[2], Y_SUB - R)], GREY, "bad records", pattern=DASHED, dx=-62, dy=-12)
arrow([(C[3], lb), (C[3], Y_SUB - R)], GREY, "lifecycle", pattern=DASHED, dx=-52, dy=-12)
arrow([(C[3] + 80, lb - 6), (C[5] - R, Y_SUB + 10)], GREY, "backfill", pattern=DASHED, dx=110, dy=-4)
arrow([(C[5], Y_SUB - R), (C[5], lb)], GREY, pattern=DASHED)

# metadata links (dotted): catalog serves Firehose, Glue and Athena; Lake Formation guards Athena
cat_l, cat_r, cat_b = C[4] - R, C[4] + R, label_bottom(Y_META - 8, 2) - 4
arrow([(cat_l, Y_META - 8), (C[2] + 30, Y_META - 8), (C[2] + 30, Y_COLD - R)], META, "schema for Parquet", DOTTED,
      at=0, dy=-26)
arrow([(C[4], cat_b), (C[4], Y_COLD - R)], META, pattern=DOTTED)
arrow([(cat_r, Y_META - 8), (C[6] - 20, Y_META - 8), (C[6] - 20, Y_COLD - R)], META, "table metadata", DOTTED,
      at=0, dy=-26)
arrow([(C[7] - R, Y_META - 8), (C[6] + 40, Y_META - 8), (C[6] + 40, Y_COLD - R)], META, "grants", DOTTED, at=0, dy=-26)

# ------------------------------------------------------------------ orchestration
x_sched, x_sfn = C[3] + 60, C[5]
node(x_sched, Y_ORCH, "aws/integration/eventbridge-scheduler.png", "EventBridge Scheduler\ncron 01:00 daily")
node(x_sfn, Y_ORCH, "aws/integration/step-functions.png", "Step Functions\nretries · catch")
node(C[7], Y_ORCH, "aws/integration/simple-notification-service-sns.png", "SNS\nops-alerts topic")
node(C[8] + 60, Y_ORCH, "onprem/client/users.png", "On-call engineer\n(not the safety team)")

arrow([(x_sched + R, Y_ORCH), (x_sfn - R, Y_ORCH)], ORCH, "start")
arrow([(x_sfn + R, Y_ORCH), (C[7] - R, Y_ORCH)], GREY, "on failure", DASHED)
arrow([(C[7] + R, Y_ORCH), (C[8] + 60 - R, Y_ORCH)], GREY, "page", DASHED)

y_bus = 1312
arrow([(x_sfn - 30, Y_ORCH - R), (x_sfn - 30, y_bus), (C[4] + 30, y_bus), (C[4] + 30, label_bottom(Y_COLD, 3))],
      ORCH, "1. run ETL", DASHED, at=1, dy=-11)
arrow([(x_sfn + 30, Y_ORCH - R), (x_sfn + 30, y_bus), (C[6] - 30, y_bus), (C[6] - 30, label_bottom(Y_COLD, 3))],
      ORCH, "2. OPTIMIZE Iceberg  ·  3. report SQL", DASHED, at=1, dx=0, dy=-11)

# ------------------------------------------------------------------ cross-cutting
items = [("aws/management/cloudwatch.png", "CloudWatch\nalarms -> ops-alerts\nfreshness · failures"),
         ("aws/security/identity-and-access-management-iam.png", "IAM\none role per component\nleast privilege"),
         ("aws/security/key-management-service.png", "KMS\nencrypt S3, Kinesis,\nSNS, SQS"),
         ("aws/management/cloudtrail.png", "CloudTrail\naudit log incl.\nS3 data events"),
         ("aws/security/secrets-manager.png", "Secrets Manager\nno keys in code"),
         ("onprem/iac/terraform.png", "Terraform\nall infra as code\nsame code: LocalStack + AWS")]
for i, (icon, label) in enumerate(items):
    node(240 + i * 380, Y_X, icon, label)

img.resize((W, H), Image.LANCZOS).save("architecture.png", optimize=True)
print("architecture.png", W, "x", H)
