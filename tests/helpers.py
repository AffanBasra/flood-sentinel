"""Test helpers: S3 key listing and a synthetic IDSR bulletin PDF."""
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
BUCKET = "test-bucket"


def s3_keys(client, prefix=""):
    resp = client.list_objects_v2(Bucket=BUCKET, Prefix=prefix)
    return sorted(o["Key"] for o in resp.get("Contents", []))


def make_bulletin_pdf(path: Path, province="Sindh", week=30, year=2025, rows=None, title=None) -> Path:
    """Write a one-page PDF with a ruled district table, laid out like an IDSR bulletin."""
    rows = rows or [["Districts", "Malaria", "AD (Non-Cholera)", "Typhoid"],
                    ["Dadu", "120", "1,234", "NR"],
                    ["Hyderabad", "5", "6", "7"],
                    ["Total", "125", "1240", "7"]]
    title = title or f"Table 3: District wise distribution of cases, week {week}, {year} {province}"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((40, 40), title, fontsize=9)
    x = [40, 160, 260, 380, 480]
    y0, h = 60, 20
    for i, r in enumerate(rows):
        for j, c in enumerate(r):
            page.insert_text((x[j] + 3, y0 + i * h + 14), c, fontsize=9)
    for i in range(len(rows) + 1):
        page.draw_line((x[0], y0 + i * h), (x[-1], y0 + i * h))
    for xx in x:
        page.draw_line((xx, y0), (xx, y0 + len(rows) * h))
    doc.save(path)
    doc.close()
    return path
