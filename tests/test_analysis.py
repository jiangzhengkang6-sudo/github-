import json
import unittest

from repo_ready.analysis import MAX_FINDINGS, analyze
from repo_ready.demo import demo_files


def clean_files():
    return {"README.md": "# Service\nInstall: npm install\nStart: npm run dev\n", "package.json": '{"scripts":{"dev":"node main.js"}}', "package-lock.json": '{}'}


class AnalysisTests(unittest.TestCase):
    def rules(self, files):
        return {f["rule"] for f in analyze(files)["findings"]}

    def test_clean_node_application(self):
        report = analyze(clean_files())
        self.assertEqual(report["score"], 100)
        self.assertEqual(report["status"], "ready")

    def test_missing_readme(self):
        self.assertIn("readme.missing", self.rules({"main.py": ""}))

    def test_empty_readme(self):
        self.assertIn("readme.missing", self.rules({"README.md": "  "}))

    def test_readme_name_case(self):
        files = clean_files()
        files["readme.MD"] = files.pop("README.md")
        self.assertNotIn("readme.missing", self.rules(files))

    def test_readme_without_instructions(self):
        rules = self.rules({"README.md": "# Demo"})
        self.assertTrue({"readme.install", "readme.start"} <= rules)

    def test_nested_readme_does_not_replace_root_readme(self):
        self.assertIn("readme.missing", self.rules({"docs/README.md": "# Document"}))

    def test_standard_library_no_dependencies(self):
        files = {"README.md": "# Tool\n仅使用 Python 标准库，无第三方依赖。\n安装 Python，启动 python app.py", "app.py": ""}
        self.assertEqual(analyze(files)["score"], 100)

    def test_manifest_invalid_json(self):
        self.assertIn("manifest.invalid", self.rules({"package.json": "{"}))

    def test_manifest_wrong_shape(self):
        for value in ('[]', 'null', '{"scripts":[]}'):
            with self.subTest(value=value):
                self.assertIn("manifest.invalid", self.rules({"package.json": value}))

    def test_toml_entrypoint(self):
        files = {"pyproject.toml": '[project]\nname="tool"\n[project.scripts]\ntool="tool:main"'}
        self.assertTrue(analyze(files)["launchers"])

    def test_invalid_toml(self):
        self.assertIn("manifest.invalid", self.rules({"pyproject.toml": "[invalid"}))

    def test_python_unpinned_dependencies(self):
        self.assertIn("dependency.unpinned", self.rules({"requirements.txt": "requests\n"}))

    def test_monorepo_ancestor_lock(self):
        files = {"packages/web/package.json": '{"scripts":{"dev":"vite"}}', "pnpm-lock.yaml": "lockfileVersion: 9"}
        self.assertNotIn("dependency.lock", self.rules(files))

    def test_windows_extensions(self):
        for ext in ("bat", "cmd", "ps1", "vbs"):
            with self.subTest(ext=ext):
                self.assertIn("windows.script", self.rules({"scripts/run." + ext: ""}))

    def test_windows_npm_script(self):
        self.assertIn("windows.npm_script", self.rules({"package.json": '{"scripts":{"dev":"set PORT=3000&& node app.js"}}'}))

    def test_absolute_paths(self):
        for path in (r'C:\Users\person\app', '/Users/person/app', '/home/person/app', r'\\server\share\app'):
            with self.subTest(path=path):
                report = analyze({"config.py": 'location = "' + path + '"'})
                self.assertTrue(any(f["rule"] == "path.absolute" and f["line"] == 1 for f in report["findings"]))

    def test_urls_not_unix_paths(self):
        self.assertNotIn("path.absolute", self.rules({"config.py": 'url="https://example.com/home/docs"'}))

    def test_env_templates_are_not_sensitive_files(self):
        for path in (".env.example", ".env.sample", ".env.template", "config/.env.example.local"):
            with self.subTest(path=path):
                self.assertNotIn("secret.env_file", self.rules({path: "KEY=your_key"}))

    def test_production_env_is_sensitive_file(self):
        self.assertIn("secret.env_file", self.rules({"config/.env.production": "PORT=80"}))

    def test_credentials_masked_in_every_output_field(self):
        secret = "sk-" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4"
        report = analyze({secret + ".py": 'api_key="' + secret + '"'}, {"description": secret})
        self.assertNotIn(secret, json.dumps(report))
        self.assertTrue(any(f["rule"] == "secret.openai" for f in report["findings"]))
        self.assertTrue(all(not f["linkable"] for f in report["findings"] if f["path"]))

    def test_akid_bearer_private_key(self):
        files = {"keys.txt": "AKID" + "A1B2C3D4E5F6G7H8I9J0" + "\nBearer " + "AbCdEf0123456789XYZ" + "\n-----BEGIN " + "PRIVATE KEY-----"}
        self.assertTrue({"secret.tencent", "secret.bearer", "secret.private_key"} <= self.rules(files))

    def test_generic_secret_assignment(self):
        self.assertIn("secret.assignment", self.rules({"config.py": 'password="Complex000012345678"'}))

    def test_placeholders_not_treated_as_keys(self):
        self.assertNotIn("secret.assignment", self.rules({"config.py": 'password="your_password_123456"'}))

    def test_security_blocks_even_with_high_score(self):
        files = clean_files()
        files[".env"] = "PORT=3000"
        report = analyze(files)
        self.assertGreaterEqual(report["score"], 85)
        self.assertEqual(report["status"], "blocked")

    def test_score_explainable_and_bounded(self):
        report = analyze(demo_files())
        self.assertEqual(report["score"], sum(c["score"] for c in report["categories"]))
        for c in report["categories"]:
            self.assertEqual(c["deducted"], min(c["max"], sum(d["points"] for d in c["deductions"])))
            self.assertGreaterEqual(c["score"], 0)

    def test_repeated_rule_deduction_cap(self):
        files = clean_files() | {f"scripts/file{i}.bat": "" for i in range(10)}
        portability = next(c for c in analyze(files)["categories"] if c["id"] == "portability")
        self.assertEqual(len(portability["deductions"]), 3)

    def test_partial_coverage_not_ready(self):
        report = analyze(clean_files(), coverage={"complete": False, "skipped": [], "scannedFiles": 3})
        self.assertEqual(report["status"], "needs_review")

    def test_finding_truncation_visible(self):
        report = analyze({"large.py": '\n'.join('file="/home/person/data"' for _ in range(MAX_FINDINGS + 5))})
        self.assertEqual(len(report["findings"]), MAX_FINDINGS)
        self.assertFalse(report["coverage"]["complete"])

    def test_binary_key_filename_still_flagged(self):
        coverage = {"complete": False, "scannedFiles": 0, "skipped": [{"path": "certs/server.pfx", "reason": "非 UTF-8 文本或二进制文件"}]}
        report = analyze({}, coverage=coverage)
        self.assertTrue(any(f["rule"] == "secret.key_file" for f in report["findings"]))

    def test_sensitive_filename_redacted_in_check_details_and_coverage(self):
        secret = "sk-" + "Q1w2E3r4T5y6U7i8O9p0A1s2D3f4"
        report = analyze({secret + "/package.json": '{}'}, coverage={"complete": False, "skipped": [{"path": secret + ".key", "reason": "binary"}]})
        self.assertNotIn(secret, json.dumps(report))


if __name__ == "__main__":
    unittest.main()
