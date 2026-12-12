"""Scrape NIH Pakistan IDSR weekly bulletin PDFs and parse them to CSV.

Index page: https://www.nih.org.pk/phb/weekly-bulletin

Outputs:
    data/raw/idsr/pdf/IDSR_<year>_W<week>.pdf          original bulletin
    data/raw/idsr/csv/idsr_cases_<year>_w<week>.csv    parsed, long format
    data/raw/idsr/manifest.csv                         year, epi_week, url, pdf_file, sha256, downloaded_at

CSV contract (header row, UTF-8, one row per province x district x disease x week).
Read by name by the lake Lambda (infra/lake_transform.py), so names must match:
    year        int   bulletin year
    epi_week    int   ISO epi week (1-53)
    province    str   Sindh | Khyber Pakhtunkhwa | Balochistan | ...
    district    str   district name exactly as printed (standardised later in Athena)
    disease     str   disease label exactly as printed, e.g. "AD (Non-Cholera)"
    cases       int   suspected cases
    source_pdf  str   PDF file name

Notes:
    - Each province table lists only that week's top 10 diseases, so a missing
      disease row means "not reported", not zero. Do not write zeros.
    - Be incremental: skip weeks already in the manifest (or already in S3).
    - Study scope is 2024-2025 weeks 22-48, but the weekly job keeps pulling new weeks.

Usage:
    python ingest/scrape_idsr.py --out data/raw/idsr

Parser notes:
    - PyMuPDF finds the tables. pdfplumber was too slow and memory hungry on the
      image-heavy 2024-2025 bulletins.
    - District names keep their printed spelling, except PDF glitches and names
      split over two lines (NAME_FIX / NAME_DROP below).
    - Rows the parser cannot place go to data/raw/idsr/parse_issues.csv for review.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import logging
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import pymupdf  # PyMuPDF: fast and low memory, handles the image-heavy bulletins
import requests

log = logging.getLogger(__name__)

INDEX_URL = "https://www.nih.org.pk/phb/weekly-bulletin"
BASE = "https://www.nih.org.pk"
HEADERS = {"User-Agent": "Mozilla/5.0 (flood-sentinel student project)"}

NUM = re.compile(r"[\d,]+|NR|-")
PROVINCES = {
    "kp": "KP", "khyber pakhtunkhwa": "KP", "sindh": "Sindh",
    "balochistan": "Balochistan", "baluchistan": "Balochistan", "punjab": "Punjab", "ajk": "AJK", "gb": "GB", "ict": "ICT",
}
# PDF text glitches and names split over two lines, keyed by (province, raw name) so a
# fragment like "Shaheed" is only completed in the province it belongs to. Fixed here
# because they are extraction errors, not spellings; real spelling differences are
# mapped to census names in Athena (district_name_override in athena/01_staging.sql).
NAME_FIX = {
    ("KP", "Abbotat bad"): "Abbottabad", ("KP", "Batat gram"): "Battagram",
    ("Balochistan", "Jafaf rabad"): "Jaffarabad", ("Balochistan", "Quetat"): "Quetta",
    ("Balochistan", "Que\u01a9a"): "Quetta", ("Balochistan", "(Bolan)"): "Kachhi",
    ("Balochistan", "Usta"): "Usta Muhammad",
    ("Sindh", "Thatat"): "Thatta", ("Sindh", "Tha\u01a9a"): "Thatta",
    ("Sindh", "Naushero"): "Naushero Feroze", ("Sindh", "Feroze"): "Naushero Feroze",
    ("Sindh", "Shaheed"): "Shaheed Benazirabad", ("Sindh", "Benazirabad"): "Shaheed Benazirabad",
    ("Sindh", "Central"): "Karachi Central", ("Sindh", "West"): "Karachi West",
}
# Fragments that cannot be placed, and rows that are not districts.
NAME_DROP = {"(Lower)", "(Upper)", "Tando", "Karachi", "Sindh Labs", "Sindh Private TCH",
             "Tando Allahyar Tando Muhammad Khan", "SD Peshawar", "SD Tank"}


# Ligature glyphs some bulletins use in place of letter pairs ("Abbo\u01a9abad", "distribu\u019fon").
LIGATURES = {"\u01a9": "tt", "\u019f": "ti", "\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl"}


def clean(x) -> str:
    x = x or ""
    for k, v in LIGATURES.items():
        x = x.replace(k, v)
    return re.sub(r"\s+", " ", x.replace("\n", " ")).strip()


def hjoin(a: str, b: str) -> str:
    """Join two header fragments. A word broken mid-word ("Malari" + "a") is glued back."""
    a, b = a.strip(), b.strip()
    if not a or not b:
        return a or b
    if re.search(r"[A-Za-z]$", a) and re.match(r"[a-z]", b):
        return a + b
    return f"{a} {b}"


def hclean(x) -> str:
    out = ""
    for part in (x or "").split("\n"):
        out = hjoin(out, clean(part))
    return out


# ---------------------------------------------------------------- index + download
def list_bulletins() -> list[dict]:
    html = requests.get(INDEX_URL, headers=HEADERS, timeout=60).text
    out = []
    for href, title in re.findall(r"<li><a href='([^']+)' title='Download ([^']+)'", html):
        m = re.search(r"Week\s*(\d+).*\((\d{4})\)", title)
        if not m:
            continue
        url = (href if href.startswith("http") else BASE + href).split("?")[0]
        out.append({"year": int(m.group(2)), "week": int(m.group(1)), "url": url.replace(" ", "%20")})
    return out


def download(item: dict, pdf_dir: Path) -> Path | None:
    path = pdf_dir / f"IDSR_{item['year']}_W{item['week']:02d}.pdf"
    if path.exists() and path.stat().st_size > 10_000:
        return path
    for attempt in range(3):
        try:
            r = requests.get(item["url"], headers=HEADERS, timeout=120)
            if r.status_code == 200 and r.content[:4] == b"%PDF":
                path.write_bytes(r.content)
                return path
            if r.status_code != 429 and r.status_code < 500:  # 404, or not a PDF: retrying won't help
                log.warning("skip %s: HTTP %s", path.name, r.status_code)
                return None
            log.warning("retry %s: HTTP %s", path.name, r.status_code)
        except requests.RequestException as e:
            log.warning("retry %s: %s", path.name, e)
        time.sleep(3 * (attempt + 1))
    return None


# ---------------------------------------------------------------- parsing
def parse_table(tb: list[list], province: str):
    """Turn one extracted table into (district, disease_label, cases) rows."""
    if not tb or len(tb) < 3:
        return [], []
    heads = " ".join(clean(c) for r in tb[:3] for c in r if c).lower()
    if not re.search(r"\bdistricts?\b|\bdiseases\b", heads):
        return [], []
    ncol = max(len(r) for r in tb)
    hdr, data = [], []
    for r in tb:
        raw = list(r) + [None] * (ncol - len(r))
        cells = [clean(c) for c in raw]
        ne = [c for c in cells if c]
        nums = [c for c in ne[1:] if NUM.fullmatch(c)]
        if data or (len(ne) >= 3 and len(nums) >= 0.7 * len(ne[1:])):
            data.append(cells)
        else:
            hdr.append(raw)
    cols = []
    for i in range(ncol):
        label = ""
        for h in hdr:
            label = hjoin(label, hclean(h[i]))
        cols.append(label)
    hpos = [(i, c) for i, c in enumerate(cols) if c]
    if any(re.search(r"\b(sites?|compliance|tests?|positiv\w*|reported|received|expected)\b", c, re.I)
           for _, c in hpos):
        return [], []  # reporting-compliance or lab tables, not case counts
    labels = [c for _, c in hpos]
    rows, issues = [], []
    prev, prev_vals, start, frag = None, None, 0, None

    def rename(new):  # rename the rows of the last district
        for r in rows[start:]:
            r[0] = new
        return new

    for cells in data:
        ne = [(i, c) for i, c in enumerate(cells) if c]
        if not ne:
            continue
        name = ne[0][1]
        # A name fragment on its own line. A bracketed one ("(Lower)", "(Bolan)") belongs to
        # the district above. Others are decided at the next row: they start the next
        # district when that row has values but no name ("Usta Muhammad" / "399 739 ..."),
        # join it when that row repeats the values above (a merged cell), and otherwise
        # finish the district above. In the 2024-2025 bulletins values sit on the first
        # line of a wrapped name ("Karachi 103 984 ..." / "Central"), so prepending
        # fragments to the next row would give "Central Karachi East".
        if len(ne) == 1 and not NUM.fullmatch(name):
            if name.startswith("(") and not frag and prev is not None:
                prev = rename(f"{prev} {name}")
            else:
                frag = f"{frag} {name}" if frag else name
            continue
        if name.lower().startswith("total"):
            if frag and prev is not None:
                rename(f"{prev} {frag}")
            frag = None
            break
        if NUM.fullmatch(name):  # values printed beside a district name split over lines
            if not frag:
                issues.append((province, name, "row without district name"))
                continue
            district, vals, frag = frag, ne, None
        else:
            vals = ne[1:]
            if prev is not None and same_values(prev_vals, [v for _, v in vals]):
                # A district cell merged over two text lines: PyMuPDF repeats the values.
                parts = [prev] + [x for x in (frag, name) if x and x != prev]
                prev = rename(" ".join(parts))
                frag = None
                continue
            if frag:
                if prev is not None:
                    prev = rename(f"{prev} {frag}")
                frag = None
            district = name
        if len(vals) == len(labels) - 1:
            pairs = list(zip(labels[1:], [v for _, v in vals]))
        else:  # an empty cell: match each value to the nearest header column
            hp, used, pairs = hpos[1:], set(), []
            for j, v in vals:
                cand = [(abs(p - j), n) for n, (p, _) in enumerate(hp) if n not in used]
                if not cand or min(cand)[0] > 3:
                    pairs = None
                    break
                k = min(cand)[1]
                used.add(k)
                pairs.append((hp[k][1], v))
            if pairs is None:
                issues.append((province, district, "could not align values to columns"))
                continue
        start = len(rows)
        for label, v in pairs:
            rows.append([district, label, v])
        prev, prev_vals = district, [v for _, v in vals]
    if frag and prev is not None:
        rename(f"{prev} {frag}")
    return rows, issues


def same_values(a: list | None, b: list) -> bool:
    """True if row b repeats row a's values (a merged cell extracted twice).
    Compared in order, not by column: the repeat can sit one grid column over."""
    if not a or not b or len(b) < len(a) / 2:
        return False
    if not any(v.replace(",", "").isdigit() and v.replace(",", "") != "0" for v in b):
        return False  # all zero / NR rows of neighbouring districts can match by chance
    it = iter(a)
    return all(v in it for v in b)  # b is a subsequence of a


def table_from_words(page, bbox) -> list[list]:
    """Rebuild a table from word positions. Used when find_tables merges several
    columns into one cell (e.g. '2,219 2,091 3,847' in a single cell)."""
    words = sorted(page.get_text("words", clip=bbox), key=lambda w: ((w[1] + w[3]) / 2, w[0]))
    lines = []
    for w in words:
        yc = (w[1] + w[3]) / 2
        if lines and abs(lines[-1][0] - yc) < 3:
            lines[-1][1].append(w)
        else:
            lines.append([yc, [w]])
    lines = [sorted(ws, key=lambda w: w[0]) for _, ws in lines]
    isnum = lambda s: NUM.fullmatch(s) is not None
    nnum = [sum(isnum(w[4]) for w in ws) for ws in lines]
    data_idx = [k for k, n in enumerate(nnum) if n >= 3]
    if not data_idx:
        return []
    nmax = max(nnum[k] for k in data_idx)
    # Values are right-aligned: a column is the strip ending at its values' right edge.
    full = [[w[2] for w in lines[k] if isnum(w[4])] for k in data_idx if nnum[k] == nmax]
    rights = [sum(c[j] for c in full) / len(full) for j in range(nmax)]
    step = (rights[-1] - rights[0]) / (nmax - 1) if nmax > 1 else 40

    def hcol(xc):  # header phrase centre -> column (0 = district names)
        if xc < rights[0] - step:
            return 0
        return 1 + next((j for j, r in enumerate(rights) if xc <= r + 2), nmax - 1)

    def vcol(x1):  # value right edge -> column
        return 1 + min(range(nmax), key=lambda j: abs(rights[j] - x1))

    def phrases(ws):  # words close together on a line form one phrase
        out = []
        for w in ws:
            if out and w[0] - out[-1][2] < 4:
                out[-1] = (out[-1][0], out[-1][1], w[2], w[3], out[-1][4] + " " + w[4])
            else:
                out.append(tuple(w[:5]))
        return out

    d0 = data_idx[0]
    head = [""] * (nmax + 1)
    for ws in lines[:d0]:
        for p in phrases(ws):
            j = hcol((p[0] + p[2]) / 2)
            head[j] = hjoin(head[j], p[4])
    table = [head]
    for ws in lines[d0:]:
        row = [""] * (nmax + 1)
        for w in ws:
            j = 0 if not isnum(w[4]) else vcol(w[2])
            row[j] = f"{row[j]} {w[4]}".strip()
        table.append(row)
    return table


def parse_pdf(path: Path):
    doc = pymupdf.open(path)
    rows, issues = [], []
    for page in doc:
        text = clean(page.get_text())  # also undoes ligatures ("distribu\u019fon")
        if not re.search(r"Table\s*\d+\s*:\s*District", text, re.I):
            continue
        m = re.search(
            r"Table\s*\d+\s*:\s*District[- ]?wise distribution.*?week\s*\d+\s*,?\s*(?:\d{4}\s*,?\s*)?"
            r"(KP|Khyber Pakhtunkhwa|Sindh|Balochistan|Baluchistan|Punjab|AJK|GB|ICT)\b",
            text, re.I | re.S,
        )
        p = m.group(1) if m else next(  # whole words only: "ICT" must not match "DISTRICT"
            (k for k in ["Khyber Pakhtunkhwa", "Sindh", "Balochistan", "Baluchistan", "Punjab", "AJK", "ICT", "GB"]
             if re.search(rf"\b{k}\b", text[:400])), "?")
        province = PROVINCES.get(p.lower(), p)
        if province == "?":
            log.warning("%s page %d: province not found", path.name, page.number + 1)
        for t in page.find_tables().tables:
            tb = t.extract()
            heads = " ".join(clean(c) for r in tb[:3] for c in r if c).lower()
            packed = any(re.search(r"\d\s+\d", c or "") for r in tb[1:] for c in r[1:])
            if packed and re.search(r"\bdistricts?\b", heads):
                tb = table_from_words(page, t.bbox)  # several columns merged into one cell
            r, i = parse_table(tb, province)
            rows += [[province] + x for x in r]
            issues += i
    doc.close()
    return rows, issues


# ---------------------------------------------------------------- main
MANIFEST_COLS = ["year", "epi_week", "url", "pdf_file", "csv_file", "rows", "sha256", "downloaded_at"]


def read_manifest(path: Path) -> dict:
    if not path.exists():
        return {}
    with open(path, newline="", encoding="utf-8") as f:
        return {(int(r["year"]), int(r["epi_week"])): r for r in csv.DictReader(f)}


def write_week_csv(rows, year, week, pdf_name, csv_dir: Path) -> tuple[Path, int, list]:
    """Write one week's CSV. Returns (path, rows written, conflicts); conflicts are
    (province, district, issue) for cells read twice with different values."""
    out, seen, conflicts = [], {}, []
    for province, district, label, cases in rows:
        district = NAME_FIX.get((province, district), district)
        if district in NAME_DROP:
            continue
        c = cases.replace(",", "")
        if not c.isdigit():           # "NR" or "-": not reported, never write a zero
            continue
        key = (province, district, label)
        if key in seen:               # same cell picked up twice: keep the first
            if seen[key] != int(c):
                conflicts.append((province, district,
                                  f"duplicate with different value: {seen[key]} vs {int(c)} ({label})"))
            continue
        seen[key] = int(c)
        out.append([year, week, province, district, label, int(c), pdf_name])
    path = csv_dir / f"idsr_cases_{year}_w{week:02d}.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["year", "epi_week", "province", "district", "disease", "cases", "source_pdf"])
        w.writerows(out)
    return path, len(out), conflicts


def scrape(out, years=None, weeks=None, latest=0, force=False) -> dict:
    """Download and parse bulletins not yet in the manifest. Returns a run summary.

    Only weeks that parsed to at least one row are recorded in the manifest, so a failed
    download or an unreadable layout is retried on the next run."""
    out = Path(out)
    pdf_dir, csv_dir = out / "pdf", out / "csv"
    pdf_dir.mkdir(parents=True, exist_ok=True)
    csv_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = out / "manifest.csv"
    manifest = read_manifest(manifest_path)

    items = sorted(list_bulletins(), key=lambda x: (x["year"], x["week"]))
    listed = len(items)
    if not items:
        raise RuntimeError(f"no bulletins found on {INDEX_URL}; the page layout may have changed")
    if years:
        items = [x for x in items if x["year"] in years]
    if weeks:
        items = [x for x in items if weeks[0] <= x["week"] <= weeks[1]]
    if latest:
        items = items[-latest:]
    todo = [x for x in items if force or (x["year"], x["week"]) not in manifest]
    log.info("%d bulletins listed, %d selected, %d new", listed, len(items), len(todo))

    results = []
    issues_path = out / "parse_issues.csv"
    new_issues = not issues_path.exists()
    with open(issues_path, "a", newline="", encoding="utf-8") as fi:
        wi = csv.writer(fi)
        if new_issues:
            wi.writerow(["year", "epi_week", "province", "district_raw", "issue"])
        for it in todo:
            result = {"year": it["year"], "week": it["week"], "rows": 0, "issues": 0}
            results.append(result)
            pdf = download(it, pdf_dir)
            if not pdf:
                result["status"] = "download_failed"
                continue
            rows, issues = parse_pdf(pdf)
            csv_path, n, conflicts = write_week_csv(rows, it["year"], it["week"], pdf.name, csv_dir)
            issues += conflicts
            for prov, dist, why in issues:
                wi.writerow([it["year"], it["week"], prov, dist, why])
            result.update(rows=n, issues=len(issues), status="ok" if n else "empty")
            log.info("%s: %d rows, %d issues", pdf.name, n, len(issues))
            if n == 0:
                log.error("%s: no district tables found, check the layout; will retry next run", pdf.name)
                continue
            manifest[(it["year"], it["week"])] = {
                "year": it["year"], "epi_week": it["week"], "url": it["url"],
                "pdf_file": pdf.name, "csv_file": csv_path.name, "rows": n,
                "sha256": hashlib.sha256(pdf.read_bytes()).hexdigest(),
                "downloaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            }

    with open(manifest_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=MANIFEST_COLS)
        w.writeheader()
        for k in sorted(manifest):
            w.writerow(manifest[k])
    log.info("manifest: %d weeks -> %s", len(manifest), manifest_path)

    newest = max(manifest, default=None)
    return {"listed": listed, "selected": len(items), "new": len(todo), "weeks": results,
            "manifest_weeks": len(manifest),
            "latest_week": f"{newest[0]}-W{newest[1]:02d}" if newest else None}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default="data/raw/idsr")
    ap.add_argument("--years", type=int, nargs="*", default=None,
                    help="limit to these years (default: all listed bulletins)")
    ap.add_argument("--weeks", type=int, nargs=2, default=None, metavar=("FROM", "TO"))
    ap.add_argument("--latest", type=int, default=0, help="only the N most recent bulletins")
    ap.add_argument("--force", action="store_true", help="re-parse weeks already in the manifest")
    a = ap.parse_args(argv)
    scrape(a.out, years=a.years, weeks=a.weeks, latest=a.latest, force=a.force)
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    raise SystemExit(main())
