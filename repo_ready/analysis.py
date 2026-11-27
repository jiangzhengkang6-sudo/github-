"""Deterministic checks. Repository contents are data, never executable code."""

import hashlib
import json
import re
import tomllib
from datetime import datetime, timezone
from pathlib import PurePosixPath

from . import RULE_VERSION

MAX_FINDINGS = 500
CATEGORIES = ("documentation", "dependencies", "portability", "security")
LABELS = {"documentation": "文档与启动", "dependencies": "依赖完整性", "portability": "跨平台兼容", "security": "敏感信息"}
SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}
TEMPLATES = re.compile(r"(^|[._-])(example|sample|template|dist|defaults?)([._-]|$)", re.I)
PLACEHOLDER = re.compile(r"example|sample|placeholder|your[-_ ]|replace|changeme|dummy|redacted|xxx|<|\$\{|process\.env|os\.(?:getenv|environ)", re.I)
TOKEN_PATTERNS = (
    ("secret.openai", "疑似 sk- API 密钥", re.compile(r"\bsk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{20,}")),
    ("secret.tencent", "疑似 AKID 访问密钥", re.compile(r"\bAKID[A-Za-z0-9]{16,}")),
    ("secret.aws", "疑似 AWS 访问标识", re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b")),
    ("secret.github", "疑似 GitHub 访问令牌", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})")),
    ("secret.bearer", "硬编码 Bearer 凭据", re.compile(r"\bBearer[ \t]+[A-Za-z0-9_~.+/=-]{16,}", re.I)),
    ("secret.private_key", "疑似私钥内容", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |ENCRYPTED )?PRIVATE KEY-----")),
)
GENERIC_SECRET = re.compile(r"(?i)\b(?:api[_-]?key|access[_-]?token|client[_-]?secret|password|secret[_-]?key)\b[\"']?\s*[:=]\s*[\"']([^\"'\r\n]{12,})[\"']")
WINDOWS_PATH = re.compile(r"(?<![A-Za-z0-9])(?:[A-Za-z]:[\\/](?:[^\s\"'<>`;,)}\]]+)|\\\\[A-Za-z0-9_.-]+\\[^\s\"'<>`;,)}\]]+)")
UNIX_PATH = re.compile(r"(?<![\w:/])/(?:Users|home|opt|tmp|var|etc|mnt|srv|usr|data|workspace)/[^\s\"'<>`;,)}\]]+")
DOC_EXT = {".md", ".rst", ".txt", ".adoc"}


def is_template(path):
    return bool(TEMPLATES.search(PurePosixPath(path).name))


def redact(value):
    """Redact recognized tokens even in non-security evidence and file paths."""
    value = str(value)
    for _, _, pattern in TOKEN_PATTERNS:
        value = pattern.sub("[REDACTED]", value)
    return GENERIC_SECRET.sub(lambda m: m.group(0).replace(m.group(1), "[REDACTED]"), value)


def analyze(files, metadata=None, coverage=None):
    metadata = metadata or {}
    coverage = dict(coverage or {"complete": True, "totalFiles": len(files), "scannedFiles": len(files), "skipped": [], "excludedFiles": 0})
    findings = []
    checks = []
    finding_keys = set()
    overflow = False

    def add(rule, category, severity, title, path=None, line=None, evidence="", advice=""):
        nonlocal overflow
        key = (rule, path, line)
        if key in finding_keys:
            return
        finding_keys.add(key)
        if len(findings) >= MAX_FINDINGS:
            overflow = True
            return
        identifier = hashlib.sha256(repr(key).encode()).hexdigest()[:12]
        safe_path = redact(path) if path else None
        findings.append({"id": identifier, "rule": rule, "category": category, "severity": severity,
                         "title": title, "path": safe_path, "line": line,
                         "evidence": redact(evidence)[:240], "advice": advice,
                         "linkable": safe_path == path if path else False})

    def check(identifier, category, title, passed, detail):
        checks.append({"id": identifier, "category": category, "title": title, "passed": bool(passed), "detail": detail})

    readmes = [p for p in files if PurePosixPath(p).name.lower().split(".")[0] == "readme" and "/" not in p]
    readme = files[readmes[0]] if readmes else ""
    check("readme.exists", "documentation", "根目录 README", bool(readme.strip()), readmes[0] if readmes else "未找到根目录 README")
    if not readme.strip():
        add("readme.missing", "documentation", "high", "缺少有效的根目录 README", advice="补充项目用途、运行环境、依赖安装和启动命令。")
    install = bool(re.search(r"(?:npm|pnpm|yarn|pip|poetry|uv|bundle|composer)\s+(?:install|i\b|sync)|go\s+(?:mod|run)|cargo\s+(?:build|run)|mvn\s|gradle\s|安装|依赖安装", readme, re.I))
    startup_docs = bool(re.search(r"(?:npm|pnpm|yarn)\s+(?:run\s+)?(?:start|dev|serve)|python\s|uvicorn\s|flask\s+run|docker\s+compose|cargo\s+run|go\s+run|启动|运行方式", readme, re.I))
    check("readme.install", "documentation", "依赖安装说明", install, "按关键词检查，需结合项目类型复核")
    check("readme.start", "documentation", "启动说明", startup_docs, "按关键词检查，不代表启动已验证")
    if readme and not install:
        add("readme.install", "documentation", "medium", "README 缺少清晰的安装说明", readmes[0], advice="写明环境版本与可复制的安装步骤；无依赖项目应明确注明。")
    if readme and not startup_docs:
        add("readme.start", "documentation", "medium", "README 缺少清晰的启动说明", readmes[0], advice="提供启动命令、必要配置和访问地址。")

    manifests = []
    launchers = []
    ecosystem = set()

    def check_filename(path):
        name = PurePosixPath(path).name.lower()
        suffix = PurePosixPath(path).suffix.lower()
        if suffix in {".bat", ".cmd", ".ps1", ".vbs"}:
            add("windows.script", "portability", "medium", "发现 Windows 专用脚本", path, evidence=suffix + " 文件", advice="确认是否为可选脚本，并提供 shell、Python 或跨平台替代入口。")
        if (name == ".env" or name.startswith(".env.")) and not is_template(path):
            add("secret.env_file", "security", "high", "环境配置文件已入库", path, evidence="仅报告文件存在，不展示配置内容", advice="确认是否含真实凭据；移出版本库、加入 .gitignore，并轮换已泄露的密钥。")
        if name.endswith((".p12", ".pfx", ".key")):
            add("secret.key_file", "security", "high", "发现疑似密钥文件", path, advice="人工确认是否含私钥；如果真实有效，立即撤销并清理历史记录。")

    # Filename risks remain relevant even when a file cannot be decoded or is oversized.
    for item in coverage.get("skipped", []):
        if item.get("path"):
            check_filename(item["path"])
    for path, content in files.items():
        check_filename(path)
        name = PurePosixPath(path).name.lower()
        parent = str(PurePosixPath(path).parent)
        if name == "package.json":
            manifests.append(path)
            ecosystem.add("Node.js")
            try:
                package = json.loads(content)
                if not isinstance(package, dict):
                    raise ValueError("manifest must be an object")
                scripts = package.get("scripts", {})
                if not isinstance(scripts, dict):
                    raise ValueError("scripts must be an object")
                for key in ("start", "dev", "serve", "preview"):
                    if isinstance(scripts.get(key), str) and scripts[key].strip():
                        launchers.append({"path": path, "command": "npm run " + key})
                locks = [str(PurePosixPath(parent) / n) for n in ("package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lock", "bun.lockb")]
                ancestor = PurePosixPath(path).parent
                while str(ancestor) != ".":
                    ancestor = ancestor.parent
                    locks.extend(str(ancestor / n) for n in ("package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lock"))
                if not any(p in files for p in locks):
                    add("dependency.lock", "dependencies", "low", "Node.js 项目未发现锁文件", path, advice="提交与包管理器一致的锁文件，提升依赖复现性。")
            except (ValueError, TypeError):
                add("manifest.invalid", "dependencies", "high", "package.json 结构无效", path, advice="修正 JSON 语法与 scripts 字段类型后重试。")
        elif name == "pyproject.toml":
            manifests.append(path)
            ecosystem.add("Python")
            try:
                project = tomllib.loads(content)
                if project.get("project", {}).get("scripts") or project.get("tool", {}).get("poetry", {}).get("scripts"):
                    launchers.append({"path": path, "command": "已声明 Python 项目入口"})
            except (ValueError, AttributeError, TypeError):
                add("manifest.invalid", "dependencies", "high", "pyproject.toml 结构无效", path, advice="检查 TOML 格式和项目入口配置。")
        elif re.fullmatch(r"requirements(?:[-_.][\w.-]+)?\.txt", name) or name in {"pipfile", "setup.py", "setup.cfg"}:
            manifests.append(path)
            ecosystem.add("Python")
            if name.startswith("requirements") and re.search(r"(?m)^\s*[A-Za-z0-9_.-]+\s*$", content):
                add("dependency.unpinned", "dependencies", "low", "存在未约束版本的 Python 依赖", path, advice="为应用项目使用版本约束或锁文件；库项目可按兼容范围声明。")
        elif name in {"go.mod", "cargo.toml", "pom.xml", "build.gradle", "build.gradle.kts", "gemfile", "composer.json"} or name.endswith(".csproj"):
            manifests.append(path)
            ecosystem.add({"go.mod": "Go", "cargo.toml": "Rust", "pom.xml": "Java", "gemfile": "Ruby", "composer.json": "PHP"}.get(name, "JVM / .NET"))
        if name in {"dockerfile", "compose.yml", "compose.yaml", "docker-compose.yml", "docker-compose.yaml", "makefile", "procfile", "app.py", "main.py", "manage.py", "__main__.py"} or (path.lower().startswith("scripts/") and name.endswith((".sh", ".ps1", ".bat", ".cmd"))):
            launchers.append({"path": path, "command": "候选启动入口，未执行"})
        suffix = PurePosixPath(path).suffix.lower()
        if name == "package.json":
            try:
                scripts = json.loads(content).get("scripts", {})
                if isinstance(scripts, dict):
                    for key, command in scripts.items():
                        if isinstance(command, str) and re.search(r"\b(?:set\s+\w+=|(?:cmd|powershell)(?:\.exe)?\b|[\w./-]+\.(?:bat|cmd|ps1)\b)", command, re.I):
                            add("windows.npm_script", "portability", "medium", "npm 脚本包含 Windows 专用命令", path, evidence="scripts." + str(key), advice="使用 cross-env、跨平台脚本或提供不同平台的命令。")
            except (ValueError, AttributeError):
                pass
        for number, line in enumerate(content.splitlines(), 1):
            for rule, title, pattern in TOKEN_PATTERNS:
                matches = list(pattern.finditer(line))
                if any(not PLACEHOLDER.search(m.group(0)) for m in matches):
                    add(rule, "security", "critical" if rule == "secret.private_key" else "high", title, path, number,
                        "命中疑似凭据，原文已隐藏；未验证有效性", "若为真实凭据，先撤销或轮换，再清理当前文件与 Git 历史；误报需人工确认。")
            for match in GENERIC_SECRET.finditer(line):
                candidate = match.group(1)
                if not PLACEHOLDER.search(candidate) and re.search(r"[A-Za-z]", candidate) and re.search(r"[0-9]", candidate):
                    add("secret.assignment", "security", "medium", "疑似硬编码的敏感配置", path, number,
                        "配置值已隐藏；启发式命中，需人工复核", "改为从环境变量或密钥管理服务读取，并确认是否需要轮换。")
            for pattern in (WINDOWS_PATH, UNIX_PATH):
                if pattern.search(line):
                    add("path.absolute", "portability", "low" if suffix in DOC_EXT else "medium", "发现硬编码绝对路径", path, number,
                        "检测到绝对路径；不展示原始行以避免伴随敏感信息泄露", "改为项目相对路径或环境配置；系统约定路径、文档示例需人工区分。")
    # A standard-library Python application may explicitly have no third-party dependencies.
    no_deps = bool(re.search(r"(?:无(?:第三方)?依赖|仅(?:使用)?(?:\s*Python\s*)?标准库|no (?:external|third.party) dependenc|standard library only)", readme, re.I))
    check("dependencies.manifest", "dependencies", "依赖声明", bool(manifests or no_deps), "、".join(manifests[:8]) or ("README 声明无第三方依赖" if no_deps else "未发现支持的依赖清单"))
    if not manifests and not no_deps:
        add("dependency.missing", "dependencies", "medium", "未发现依赖清单或无依赖声明", advice="提交对应生态的依赖清单；纯静态或标准库项目可在 README 明确声明。")
    check("launch.entry", "documentation", "候选启动入口", bool(launchers), "、".join(x["path"] for x in launchers[:5]) or "未识别到常见启动入口")
    if not launchers:
        add("launch.missing", "documentation", "medium", "未识别到常见启动入口", advice="声明启动命令或入口；库项目可提供最小使用示例。此项可能不适用于纯文档仓库。")
    if overflow:
        coverage["complete"] = False
        coverage.setdefault("skipped", []).append({"path": "", "reason": "风险条目超过 500 条，结果已截断"})
    findings.sort(key=lambda f: (SEVERITY_ORDER[f["severity"]], f["path"] or "", f["line"] or 0, f["rule"]))
    # Count a rule at most three times per category, so repeated paths cannot dominate the score.
    budgets = {"documentation": 30, "dependencies": 20, "portability": 20, "security": 30}
    weights = {"critical": 30, "high": 12, "medium": 6, "low": 2}
    categories = []
    for category in CATEGORIES:
        counts = {}
        deductions = []
        for f in findings:
            if f["category"] != category:
                continue
            counts[f["rule"]] = counts.get(f["rule"], 0) + 1
            if counts[f["rule"]] <= 3:
                deductions.append({"findingId": f["id"], "rule": f["rule"], "points": weights[f["severity"]]})
        penalty = min(budgets[category], sum(d["points"] for d in deductions))
        categories.append({"id": category, "label": LABELS[category], "score": budgets[category] - penalty,
                           "max": budgets[category], "deducted": penalty, "deductions": deductions,
                           "findings": sum(f["category"] == category for f in findings)})
    score = sum(c["score"] for c in categories)
    status = "blocked" if any(f["category"] == "security" and f["severity"] in {"critical", "high"} for f in findings) else "ready" if score >= 85 else "needs_work"
    if not coverage.get("complete", True) and status == "ready":
        status = "needs_review"
    report = {"schemaVersion": 1, "ruleVersion": RULE_VERSION,
            "repository": {k: redact(v) if isinstance(v, str) else v for k, v in metadata.items()},
            "generatedAt": datetime.now(timezone.utc).isoformat(), "score": score, "status": status,
            "categories": categories, "checks": checks, "findings": findings, "coverage": coverage,
            "manifests": [redact(p) for p in manifests], "launchers": [{k: redact(v) for k, v in x.items()} for x in launchers],
            "ecosystems": sorted(ecosystem), "limits": ["仅检查指定 commit 的当前文件，不扫描 Git 历史", "静态启发式检查，不执行代码、不验证密钥有效性", "就绪分数不是安全认证；未命中不等于没有风险"]}
    def sanitize(value):
        if isinstance(value, str):
            return redact(value)
        if isinstance(value, list):
            return [sanitize(item) for item in value]
        if isinstance(value, dict):
            return {key: sanitize(item) for key, item in value.items()}
        return value
    return sanitize(report)
