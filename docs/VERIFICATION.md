# 验证记录

本页记录 2026-11-27 本次交付中实际执行过的验证。未执行或受环境限制的项目单独列出，不以配置文件、模拟响应或计划替代真实结果。

## 执行环境

- Windows，Python 3.12.10，Node.js 24.16.0。
- 应用仅监听 `127.0.0.1`，基础功能不依赖 npm、数据库或模型服务。
- 真实仓库验证使用公开 GitHub API 与固定 commit 快照；保存的报告经过同一套递归脱敏。

## 自动化回归

执行：

```bash
python -m unittest discover -s tests -v
```

结果：

```text
Ran 68 tests in 0.931s
OK
```

覆盖重点包括：评分与阻断规则、README/依赖/入口检查、Windows 脚本、绝对路径、敏感信息、二进制密钥文件名、全报告脱敏、恶意 GitHub URL、压缩包目录穿越和体积限制、符号链接/未知编码、commit 缓存、并发槽释放、HTTP Host/Origin/CSP、AI 输入最小化与失败降级。

首轮真实失败及修复经过见 [AI_USAGE.md](../AI_USAGE.md)：初版漏掉了无法按文本解码的 `.pfx` 文件名规则；新增失败测试后修正，最终测试数从 67 增加到 68。

## 真实公开仓库

执行：

```bash
python tools/verify_live.py
```

结果：

| 仓库 | 固定 commit | 分数 / 状态 | 文本文件 | 风险 | 覆盖 | 同 commit 缓存 |
| --- | --- | --- | ---: | ---: | --- | --- |
| `pallets/click` | `08b803cf32ceb2ae6a772c62d5da42757a897d44` | 76 / `needs_work` | 177 | 29 | 完整 | 已验证 |
| `expressjs/express` | `43fca52d28a422c8be48fd489cbd4f2d6152bab6` | 74 / `needs_work` | 216 | 6 | 完整 | 已验证 |

这里的“完整”仅表示工具声明的 UTF-8 文本扫描范围完整，不包括 Git 历史、排除目录和二进制内容。分数差异也说明规则输出需要结合仓库类型人工复核：成熟库项目不一定具有面向终端用户的应用启动入口。

脱敏报告证据：

- [live-summary.json](evidence/live-summary.json)
- [pallets-click.json](evidence/pallets-click.json)
- [expressjs-express.json](evidence/expressjs-express.json)

## 语法与服务检查

- Python 模块已通过 `python -m compileall -q .`。
- 前端脚本已通过 `node --check web/app.js`。
- 本地 `GET /api/health` 返回 `status: ok`、版本 `1.0.0`，且未配置 AI 时明确返回 `aiEnabled: false`。
- 最终 `RepoReady-submission.zip` 已解压到独立目录并重新执行 68 项测试，结果 `OK`；压缩包确认包含 `.github/`、`.gitignore` 与 `.env.example`，且不包含 `.git/`、缓存或真实 `.env`。

## 未完成的环境验证

- 浏览器自动化脚本 [tests/ui.cjs](../tests/ui.cjs) 已实现，但当前受控 Windows 环境拒绝启动 Chromium 子进程，因此没有声称浏览器用例通过，也没有生成截图。脚本可在允许浏览器进程的普通开发机或发布后的 CI 环境执行。
- GitHub Actions 工作流已提供，但项目尚未发布到 GitHub，因此不能声称 Windows/Linux CI 已通过。
- AI 成功与失败路径使用可控模拟响应验证；未配置或调用真实付费模型，不能把模拟结果描述为真实模型效果。
- 未执行目标仓库代码、安装目标仓库依赖或验证其业务功能；这是产品安全边界，不是遗漏的静态检查步骤。

## 发布后应补做

1. 在 GitHub Actions 页面确认 Python 3.11/3.12/3.13 的 Windows 与 Ubuntu 任务实际通过。
2. 在允许启动 Chromium 的环境运行 `node tests/ui.cjs`，保留四个视口的截图及控制台结果。
3. 使用公开仓库地址从干净目录下载并按 README 启动，确认零隐含本机依赖。
4. 如展示 AI 加分项，使用本人可承担费用的模型账户做一次端到端调用，并人工检查输出中没有路径、源码或疑似凭据。
