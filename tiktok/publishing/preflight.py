"""Read-only publishing dependency audit. Never print secret values or response bodies."""
import os
import sys
import tempfile
from pathlib import Path
from native import Instagram
from run import State, verify_connections, check_rights
from download_archive import download


def audit():
    failures = []
    def check(name, func):
        try:
            func()
        except Exception as exc:
            print(f"FAIL {name}: {type(exc).__name__}")
            failures.append(name)
        else:
            print(f"PASS {name}")
    check("MEDIA_RIGHTS_VERIFIED", check_rights)
    check("BUFFER_API_KEY / TikTok read", lambda: verify_connections(only="tiktok"))
    check("BUFFER_API_KEY / Facebook read", lambda: verify_connections(only="facebook"))
    check("META_PAGE_ACCESS_TOKEN / Instagram identity", lambda: Instagram(os.environ.get("META_PAGE_ACCESS_TOKEN")).verify())
    def ledger():
        # Read an intentionally nonexistent name; a 404 is not enough to prove
        # access, so check the branch via a known nonsecret historical receipt.
        s = State()
        if not s.read("2026-12-07-slot1-weekly-verified"):
            raise ValueError("Ledger evidence unavailable")
    check("GITHUB_TOKEN / publishing ledger read", ledger)
    def archive():
        if not os.environ.get("FPL_DATA_READ_TOKEN"):
            print("FPL_DATA_READ_TOKEN not configured; testing built-in token fallback")
        with tempfile.TemporaryDirectory() as d:
            path=Path(d) / "archive.json.gz"
            download(path)
            # Use the same strict consumer contract as the affected video.
            import importlib.util
            reader=Path(__file__).resolve().parents[1]/"day1_video2"/"archive_reader.py"
            spec=importlib.util.spec_from_file_location("shorts_archive_reader",reader)
            module=importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            archive=module.load(path)
            print("Verified archive generated_at:",archive["generated_at"])
    check("FPL_DATA_READ_TOKEN / archive access", archive)
    print("Read-only checks do not certify every future write scope or scheduler availability.")
    return failures


if __name__ == "__main__":
    sys.exit(bool(audit()))
