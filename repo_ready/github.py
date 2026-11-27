"""Bounded GitHub snapshot retrieval. No clone, extraction, or target execution."""

import io
import json
import os
import re
import stat
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

MAX_ARCHIVE = 20 * 1024 * 1024
MAX_EXPANDED = 40 * 1024 * 1024
MAX_FILES = 2000
MAX_FILE = 1024 * 1024
EXCLUDED = {".git", "node_modules", "vendor", ".venv", "venv", "__pycache__", "dist", "build", ".next", "coverage"}
BINARY_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".woff", ".woff2", ".ttf", ".mp4", ".mp3", ".zip", ".gz", ".exe", ".dll", ".so", ".pyc"}


class ScanError(Exception):
    def __init__(self, message, code="scan_failed", status=422, retry_after=None):
        super().__init__(message)
        self.code = code
        self.status = status
        self.retry_after = retry_after


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def parse_repository(value):
    if not isinstance(value, str) or len(value) > 300:
        raise ScanError("请输入公开 GitHub 仓库链接。", "invalid_url", 400)
    try:
        parsed = urllib.parse.urlsplit(value.strip())
        if parsed.scheme != "https" or parsed.netloc.lower() != "github.com" or parsed.query or parsed.fragment:
            raise ValueError()
        parts = parsed.path.rstrip("/").split("/")
        if len(parts) != 3 or parts[0] or not all(parts[1:]):
            raise ValueError()
        owner, repo = parts[1:]
        if repo.endswith(".git"):
            repo = repo[:-4]
        if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})", owner) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", repo) or repo in {".", ".."}:
            raise ValueError()
        return owner, repo
    except ValueError:
        raise ScanError("仅支持 https://github.com/所有者/仓库 的公开仓库主页，不支持分支、文件、查询参数或其他域名。", "invalid_url", 400) from None


def fetch(url, limit, token=None, deadline=None):
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname not in {"api.github.com", "codeload.github.com"}:
        raise ScanError("上游地址不在允许列表中。", "unsafe_upstream")
    headers = {"User-Agent": "RepoReady/1.0", "Accept": "application/vnd.github+json"}
    if parsed.hostname == "api.github.com":
        headers["X-GitHub-Api-Version"] = "2022-11-28"
        if token:
            headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.build_opener(NoRedirect()).open(request, timeout=15) as response:
            if int(response.headers.get("Content-Length", "0")) > limit:
                raise ScanError("仓库或响应超过体积限制，请选择较小的仓库。", "too_large")
            chunks = []
            total = 0
            while True:
                if deadline and time.monotonic() > deadline:
                    raise ScanError("分析超过 90 秒时限，请稍后重试。", "timeout", 504)
                chunk = response.read(min(65536, limit + 1 - total))
                if not chunk:
                    break
                total += len(chunk)
                if total > limit:
                    raise ScanError("仓库压缩包超过 20 MiB 限制。", "too_large")
                chunks.append(chunk)
            return b"".join(chunks)
    except urllib.error.HTTPError as error:
        if error.code in {403, 429}:
            reset = error.headers.get("X-RateLimit-Reset", "")
            retry = error.headers.get("Retry-After", "60")
            try:
                retry = max(1, int(reset) - int(time.time())) if reset else max(1, int(retry))
            except ValueError:
                retry = 60
            raise ScanError("GitHub 拒绝访问或请求额度受限；请稍后重试，或由服务端配置 GITHUB_TOKEN。", "upstream_limited", 429, retry) from None
        if error.code == 404:
            raise ScanError("仓库不存在、非公开，或尚无提交；请确认链接。", "not_found", 404) from None
        if error.code == 401:
            raise ScanError("服务端 GitHub 凭据无效，请检查 GITHUB_TOKEN。", "upstream_auth", 502) from None
        raise ScanError("GitHub 上游请求失败，请稍后重试。", "upstream_error", 502) from None
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        raise ScanError("无法连接 GitHub 或连接超时，请检查服务端网络后重试。", "network_error", 502) from None


def snapshot_metadata(owner, repo):
    deadline = time.monotonic() + 90
    base = "https://api.github.com/repos/" + owner + "/" + repo
    token = os.environ.get("GITHUB_TOKEN")
    info = json.loads(fetch(base, 1024 * 1024, token, deadline))
    if info.get("private") is not False:
        raise ScanError("仅允许分析公开仓库。", "private_repository", 403)
    branch = info.get("default_branch", "")
    if not branch:
        raise ScanError("仓库没有默认分支。", "empty_repository")
    commit = json.loads(fetch(base + "/commits/" + urllib.parse.quote(branch, safe=""), 1024 * 1024, token, deadline))
    sha = commit.get("sha", "")
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ScanError("GitHub 返回无效的 commit 标识。", "invalid_commit", 502)
    full_name = info.get("full_name", owner + "/" + repo)
    # Keep identity from validated input, not an arbitrary upstream URL.
    return {"fullName": full_name, "url": "https://github.com/" + owner + "/" + repo,
            "owner": owner, "name": repo, "branch": branch, "commit": sha,
            "description": str(info.get("description") or "")[:300], "source": "github"}, deadline


def read_archive(data):
    files = {}
    skipped = []
    excluded = 0
    total_bytes = 0
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            members = archive.infolist()
            if len(members) > 12000:
                raise ScanError("压缩包条目超过 12000 项，请缩小仓库。", "too_many_files")
            if sum(m.file_size for m in members) > MAX_EXPANDED:
                raise ScanError("仓库展开体积超过 40 MiB 限制。", "too_large")
            roots = {m.filename.split("/", 1)[0] for m in members}
            if len(roots) != 1:
                raise ScanError("仓库压缩包目录结构异常。", "invalid_archive")
            total_files = 0
            for member in members:
                if member.is_dir():
                    continue
                total_files += 1
                parts = member.filename.replace("\\", "/").split("/")
                path = "/".join(parts[1:])
                if not path or ".." in parts or any(":" in p for p in parts) or member.filename.startswith(("/", "\\")):
                    raise ScanError("压缩包包含不安全路径。", "unsafe_archive")
                if any(part in EXCLUDED for part in parts[1:-1]):
                    excluded += 1
                    continue
                if stat.S_ISLNK(member.external_attr >> 16):
                    skipped.append({"path": path, "reason": "符号链接未跟随"})
                    continue
                suffix = os.path.splitext(path)[1].lower()
                if suffix in BINARY_EXT:
                    skipped.append({"path": path, "reason": "非文本资源"})
                    continue
                if member.file_size > MAX_FILE or len(files) >= MAX_FILES:
                    skipped.append({"path": path, "reason": "超过单文件 1 MiB 或 2000 文本文件限制"})
                    continue
                with archive.open(member) as stream:
                    raw = stream.read(MAX_FILE + 1)
                total_bytes += len(raw)
                if len(raw) > MAX_FILE or total_bytes > MAX_EXPANDED:
                    raise ScanError("读取内容超过限制。", "too_large")
                try:
                    if b"\0" in raw[:8192]:
                        raise UnicodeDecodeError("utf-8", raw, 0, 1, "binary")
                    text = raw.decode("utf-8-sig")
                except UnicodeDecodeError:
                    skipped.append({"path": path, "reason": "非 UTF-8 文本或二进制文件"})
                    continue
                if path in files:
                    raise ScanError("压缩包包含重复路径。", "invalid_archive")
                files[path] = text
            # Binary assets are outside the text scanner's scope, not a truncation of text coverage.
            incomplete = any(s["reason"] != "非文本资源" for s in skipped)
            return files, {"complete": not incomplete, "totalFiles": total_files, "scannedFiles": len(files),
                           "excludedFiles": excluded, "skipped": skipped, "scannedBytes": total_bytes}
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, EOFError, OSError):
        raise ScanError("无法读取 GitHub 仓库压缩包。", "invalid_archive") from None


def download_snapshot(metadata, deadline):
    url = "https://codeload.github.com/{owner}/{name}/zip/{commit}".format(**metadata)
    return read_archive(fetch(url, MAX_ARCHIVE, deadline=deadline))
