"""Small in-memory commit cache with bounded concurrency."""

import copy
import hashlib
import threading
import time
from datetime import datetime, timezone

from . import RULE_VERSION
from .analysis import analyze, redact
from .demo import demo_files
from .github import ScanError, download_snapshot, parse_repository, snapshot_metadata


class ScanService:
    def __init__(self):
        self.cache = {}
        self.lock = threading.Lock()
        self.slots = threading.BoundedSemaphore(2)

    def _remember(self, key, report):
        with self.lock:
            if len(self.cache) >= 12:
                self.cache.pop(min(self.cache, key=lambda k: self.cache[k][0]))
            self.cache[key] = (time.monotonic(), copy.deepcopy(report))

    def demo(self):
        metadata = {"fullName": "demo/checkout-kit", "url": "", "commit": "demo", "branch": "main", "source": "demo", "description": "内置合成样例，不对应真实 GitHub 仓库"}
        report = analyze(demo_files(), metadata)
        report["reportId"] = "demo"
        report["fromCache"] = False
        report["checkedAt"] = report["generatedAt"]
        self._remember("demo", report)
        return report

    def scan(self, url):
        owner, repo = parse_repository(url)
        if not self.slots.acquire(blocking=False):
            raise ScanError("已有两项分析正在执行，请稍后重试。", "busy", 429, 10)
        try:
            metadata, deadline = snapshot_metadata(owner, repo)
            key = hashlib.sha256((owner.lower() + "/" + repo.lower() + ":" + metadata["commit"] + ":" + RULE_VERSION).encode()).hexdigest()[:24]
            checked = datetime.now(timezone.utc).isoformat()
            with self.lock:
                cached = self.cache.get(key)
                if cached and time.monotonic() - cached[0] < 600:
                    result = copy.deepcopy(cached[1])
                    result.update({"fromCache": True, "checkedAt": checked})
                    return result
            files, coverage = download_snapshot(metadata, deadline)
            coverage["skipped"] = [{"path": redact(x["path"]), "reason": x["reason"]} for x in coverage["skipped"]]
            report = analyze(files, metadata, coverage)
            report.update({"reportId": key, "fromCache": False, "checkedAt": checked})
            self._remember(key, report)
            return report
        finally:
            self.slots.release()

    def get_report(self, key):
        with self.lock:
            cached = self.cache.get(key)
            if not cached or time.monotonic() - cached[0] > 600:
                raise ScanError("报告已过期，请重新分析后生成 AI 建议。", "report_expired", 404)
            return copy.deepcopy(cached[1])
