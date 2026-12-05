"""Upload a local folder to s3://$S3_BUCKET/raw/<source>/, keeping file names
and sub-folder structure.

Usage:
    python ingest/upload_to_s3.py --src data/raw/pakdata --source pakdata
    python ingest/upload_to_s3.py --src data/raw/idsr --source idsr --skip-existing
    python ingest/upload_to_s3.py --src data/raw/idsr --source idsr --dry-run

Reads AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, AWS_REGION and S3_BUCKET from .env.

State files (manifest.csv, parse_issues.csv) are uploaded last, and only if every
other file uploaded. The manifest lists the weeks that are done, so it must never
reach S3 ahead of the data it describes.
"""
from __future__ import annotations

import argparse
import hashlib
import logging
import mimetypes
import os
import sys
from pathlib import Path

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from dotenv import load_dotenv

log = logging.getLogger(__name__)

STATE_FILES = ("manifest.csv", "parse_issues.csv")


def iter_files(src: Path):
    for p in sorted(src.rglob("*")):
        if p.is_file() and not p.name.startswith("."):
            yield p


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def upload_folder(src, bucket: str, source: str, prefix: str = "raw", skip_existing: bool = False,
                  dry_run: bool = False, s3=None) -> dict:
    """Upload every file under src to s3://bucket/prefix/source/<relative path>.
    Returns counts: uploaded, skipped, failed, withheld (state files held back after a failure)."""
    src = Path(src)
    s3 = s3 or boto3.client("s3", region_name=os.getenv("AWS_REGION"))

    # Compare our own sha256 metadata, not the ETag: multipart uploads (> 8 MB) have
    # ETags that are not an MD5 of the file, and a size check misses same-size edits.
    def exists_same_content(key: str, digest: str) -> bool:
        try:
            return s3.head_object(Bucket=bucket, Key=key).get("Metadata", {}).get("sha256") == digest
        except ClientError:
            return False

    files = list(iter_files(src))
    state = [p for p in files if p.parent == src and p.name in STATE_FILES]
    data = [p for p in files if p not in state]
    counts = {"uploaded": 0, "skipped": 0, "failed": 0, "withheld": 0}

    def put(path: Path):
        rel = path.relative_to(src).as_posix()
        key = f"{prefix.strip('/')}/{source.strip('/')}/{rel}"
        if dry_run:
            log.info("[dry-run] %s -> s3://%s/%s", path, bucket, key)
            return
        digest = sha256(path)
        if skip_existing and exists_same_content(key, digest):
            counts["skipped"] += 1
            return
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        try:
            s3.upload_file(str(path), bucket, key,
                           ExtraArgs={"ContentType": content_type, "Metadata": {"sha256": digest}})
            log.info("uploaded %s -> s3://%s/%s", path, bucket, key)
            counts["uploaded"] += 1
        except (BotoCoreError, ClientError) as exc:
            log.error("FAILED %s: %s", path, exc)
            counts["failed"] += 1

    for path in data:
        put(path)
    if counts["failed"]:
        counts["withheld"] = len(state)
        log.error("%d upload(s) failed; not uploading %s so the next run retries",
                  counts["failed"], ", ".join(p.name for p in state) or "state files")
    else:
        for path in state:
            put(path)

    log.info("done: %(uploaded)d uploaded, %(skipped)d skipped, %(failed)d failed, %(withheld)d withheld",
             counts)
    return counts


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--src", required=True, help="local folder to upload")
    parser.add_argument("--source", required=True, help="source name, e.g. idsr or pakdata")
    parser.add_argument("--prefix", default="raw", help="top-level S3 prefix (default: raw)")
    parser.add_argument("--dry-run", action="store_true", help="print keys, do not upload")
    parser.add_argument("--skip-existing", action="store_true",
                        help="skip files whose key already exists in S3 with the same sha256")
    args = parser.parse_args(argv)

    load_dotenv()
    bucket = os.getenv("S3_BUCKET")
    if not bucket:
        log.error("S3_BUCKET is not set (check .env)")
        return 1

    src = Path(args.src)
    if not src.is_dir():
        log.error("Folder not found: %s", src)
        return 1

    # boto3 picks up AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY from the environment.
    counts = upload_folder(src, bucket, args.source, prefix=args.prefix,
                           skip_existing=args.skip_existing, dry_run=args.dry_run)
    return 1 if counts["failed"] else 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    sys.exit(main())
