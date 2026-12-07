"""Download the original private gzip archive without any binary-to-text conversion."""
import base64
import gzip
import hashlib
import json
import os
import sys
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError

URL = "https://api.github.com/repos/mukundacity-glitch/MY-FPL-DATA/contents/independent_data/archive/latest.json.gz?ref=main"

def decode_archive(metadata):
    if metadata.get("encoding") != "base64" or metadata.get("type") != "file":
        raise ValueError("Expected GitHub base64 file response")
    raw = base64.b64decode("".join(metadata["content"].split()), validate=True)
    if len(raw) != metadata["size"]:
        raise ValueError("Archive size mismatch")
    blob = hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()
    if blob != metadata["sha"]:
        raise ValueError("Original Git blob checksum mismatch")
    parsed = json.loads(gzip.decompress(raw))
    if parsed.get("schema_version") != 1:
        raise ValueError("Unsupported original archive schema")
    return raw

def download(destination):
    token = os.environ.get("FPL_DATA_READ_TOKEN") or os.environ.get("GH_TOKEN")
    if not token:
        raise ValueError("Private archive read token missing")
    request = Request(URL, headers={"Authorization":"Bearer "+token,
        "Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28",
        "User-Agent":"FPL-SHORTS-1-archive-reader"})
    try:
        with urlopen(request, timeout=45) as response:
            metadata = json.load(response)
    except HTTPError as error:
        raise RuntimeError(f"Private archive access HTTP {error.code}") from None
    raw = decode_archive(metadata)
    target = Path(destination)
    temporary = target.with_name(target.name+".tmp")
    temporary.write_bytes(raw)
    temporary.replace(target)
    print(f"Original private archive verified: {len(raw)} bytes, blob {metadata['sha']}")
    # Production retains its own current-time freshness and deadline checks.

if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: download_archive.py DESTINATION")
    download(sys.argv[1])
