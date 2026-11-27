"""Opt-in live smoke checks. Only sanitized reports are persisted."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from repo_ready.github import ScanError
from repo_ready.service import ScanService


def main():
    service = ScanService()
    destination = Path(__file__).resolve().parents[1] / "docs" / "evidence"
    destination.mkdir(parents=True, exist_ok=True)
    summary = []
    for url in ("https://github.com/pallets/click", "https://github.com/expressjs/express"):
        try:
            report = service.scan(url)
            repeated = service.scan(url)
            assert repeated["fromCache"], "same commit should use cached analysis"
            assert repeated["repository"]["commit"] == report["repository"]["commit"]
            name = report["repository"]["fullName"].replace("/", "-")
            (destination / (name + ".json")).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            summary.append({"repository": report["repository"]["fullName"], "commit": report["repository"]["commit"],
                            "score": report["score"], "status": report["status"], "files": report["coverage"]["scannedFiles"],
                            "findings": len(report["findings"]), "complete": report["coverage"]["complete"], "cacheVerified": True})
        except (ScanError, AssertionError) as error:
            summary.append({"repository": url, "error": str(error)})
    (destination / "live-summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return int(any("error" in row for row in summary))


if __name__ == "__main__":
    raise SystemExit(main())
