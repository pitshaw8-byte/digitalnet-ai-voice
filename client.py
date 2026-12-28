"""Python 3.10+ example. Send text only to a trusted installation."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import time
import urllib.request
from urllib.parse import urlsplit
import uuid


def main():
    args = argparse.ArgumentParser()
    source = args.add_mutually_exclusive_group(required=True)
    source.add_argument("file", nargs="?", type=Path)
    source.add_argument("--job")
    opts = args.parse_args()
    base = os.environ.get("DN_BASE", "http://localhost:8080/api/v1").rstrip("/")
    url = urlsplit(base)
    if url.scheme != "https" and not (url.scheme == "http" and url.hostname in ("127.0.0.1", "localhost")):
        args.error("Use HTTPS or local HTTP")
    key = os.environ["DN_APP_KEY"]

    def request(path, body=None):
        req = urllib.request.Request(base + path)
        req.add_unredirected_header("Authorization", "Bearer " + key)
        if body is not None:
            idem = uuid.uuid4().hex
            print("Idempotency-Key", idem, flush=True)
            req.add_header("Content-Type", "application/json")
            req.add_header("Idempotency-Key", idem)
            req.data = json.dumps(body, ensure_ascii=False).encode()
        return urllib.request.urlopen(req, timeout=90)

    jid = opts.job
    if jid is None:
        with request("/jobs", {"text": opts.file.read_text(encoding="utf-8-sig")}) as resp:
            jid = json.load(resp)["id"]
    if not re.fullmatch("[0-9a-f]{32}", jid):
        args.error("Invalid job ID")
    print("Job", jid, flush=True)
    path = "/jobs/" + jid
    while True:
        with request(path) as resp:
            job = json.load(resp)
        print(job["status"], job["parts_done"], "/", job["parts_total"], flush=True)
        if job["status"] == "completed":
            break
        if job["status"] not in ("queued", "running"):
            raise SystemExit(job.get("error", "Unexpected job state"))
        time.sleep(5)
    directory = Path(jid)
    directory.mkdir(exist_ok=True)
    for ext in ("mp3", "srt", "vtt"):
        output = directory / ("voice." + ext)
        if output.exists():
            continue
        tmp = output.with_suffix("." + ext + ".part")
        with request(path + "/" + ext) as response, tmp.open("wb") as stream:
            shutil.copyfileobj(response, stream)
        tmp.replace(output)
        print(output)


if __name__ == "__main__":
    main()
