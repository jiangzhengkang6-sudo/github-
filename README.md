# RepoReady · Git 仓库接入体检

面向公开 GitHub 仓库的只读接入检查工具。输入一个仓库主页链接，检查 README、依赖与启动入口、Windows 专用脚本、绝对路径及疑似敏感信息，输出可解释的接入就绪度与主要风险清单。

> 这是接入前的静态预检，不是漏洞扫描器，也不是“项目能否运行”的认证。工具不执行仓库代码、不安装目标依赖、不验证密钥有效性、不扫描 Git 历史。

## 1. 快速运行

要求 **Python 3.11+**，仅使用 Python 标准库，无第三方依赖。Windows、macOS、Linux 使用同一入口；无需 Node.js、Git 命令行、数据库或模型密钥。前端及图标均本地提供，无 CDN 依赖。

```bash
python app.py
```

浏览器打开 **http://127.0.0.1:8765**。如果本机命令是 `python3`，将命令中的 `python` 替换为 `python3`。Windows 也可使用 `py -3 app.py`。

端口占用时：

```bash
python app.py --port 8766
```

先点击“查看样例”可离线体验合成报告；检查真实仓库需要后端能访问 `api.github.com` 和 `codeload.github.com`。支持 `https://github.com/owner/repo` 及其 `.git` 形式；暂不支持私有仓库、GitLab、Gitee、分支链接、子目录链接。

命令行输出同一套 JSON 报告：

```bash
python app.py --inspect https://github.com/pallets/click
```

Windows PowerShell 保存 UTF-8 报告可用：

```powershell
$env:PYTHONIOENCODING = "utf-8"
python app.py --inspect https://github.com/pallets/click | Out-File -Encoding utf8 click-report.json
```

也可直接在 Web 页面导出 JSON 或 Markdown。导出包含全部风险，不受页面筛选条件影响。

## 2. 对照题目验收

| 题目要求 | 实现与验收位置 |
| --- | --- |
| Web 输入公开仓库链接，至少支持 GitHub | 单输入框，后端验证 URL、读取默认分支并锁定 commit |
| README、依赖清单、启动脚本完整度 | 接入检查清单；支持 Node.js/Python 深度检查及常见生态清单识别 |
| Windows 脚本 | `.bat`、`.cmd`、`.ps1`、`.vbs`；额外识别 npm 中的 Windows 命令 |
| 硬编码绝对路径 | Windows 盘符、UNC、`/Users/`、`/home/` 等常见 Unix 绝对路径，附文件及行号 |
| 密钥与敏感信息 | `sk-`、`AKID`、AWS/GitHub token、Bearer、私钥头、敏感赋值、`.env` 与密钥文件名 |
| 可视化、就绪评分、主要风险 | 四维进度条、总分、风险等级、类别/严重程度/关键词筛选 |
| AI 加分项 | 可选 Chat Completions 兼容服务，基于脱敏规则汇总给建议；无配置时明确展示规则建议 |
| GitHub 仓库地址 | 将本项目完整目录发布到自己的 GitHub 仓库，提交该地址；本地文件路径不能替代这一项 |
| AI 使用记录 | [AI_USAGE.md](AI_USAGE.md)，包含真实测试发现并纠正的初版漏报 |
| 更新跟踪说明 | 本文第 7 节，明确已实现与后续设计 |

## 3. 使用流程

1. 输入公开 GitHub 仓库主页并点击“开始体检”。
2. 先检查来源、分支、完整 commit、生成时间、覆盖范围与就绪状态。
3. 查看四类分数、风险列表和接入检查清单；点击真实仓库的文件位置可跳转到固定 commit 的源码行。
4. 优先处理疑似凭据，再处理启动、路径与依赖问题；任何启发式命中都应人工确认。
5. 导出 JSON/Markdown 留档；可选点击“生成 AI 建议”。

样例使用合成数据，显示“合成样例”且不生成虚假的 GitHub 源码链接。真实仓库分析失败时显示错误，上一份报告保留并明确标记，不以样例替代真实结果。

## 4. 评分与规则

总分 100，类别预算：文档与启动 30、依赖完整性 20、跨平台兼容 20、敏感信息 30。每个严重/高/中/低命中分别扣 30/12/6/2 分；同一规则每类最多计三次，各类扣分不超过该类预算。报告保留 `findingId` 与 `deductions`，页面展开“评分依据与扫描边界”可核对。

就绪状态独立于分数：

- 命中高/严重级敏感信息：`blocked`，应先处理风险，哪怕分数仍很高。
- 无上述敏感命中且 ≥85 分：`ready`，仅表示可进入人工安装/启动验证。
- <85 分：`needs_work`。
- 原本达标但文本覆盖不完整：`needs_review`。

规则设计：

- README：检查根目录有效文本、安装/启动关键词。关键词存在不代表步骤正确。
- 依赖：解析 `package.json`、`pyproject.toml`；识别 requirements、Go、Rust、JVM、Ruby、PHP、.NET 常见清单。无依赖应用可在 README 明确注明。Node 缺锁、Python 无约束依赖为低风险。monorepo 子包可使用祖先目录锁文件。
- 启动：识别 npm start/dev/serve/preview、Python 项目入口、常见 Python 文件、容器文件、Makefile、scripts 脚本等候选，**不会执行验证**。
- Windows：文件后缀本身需要复核，不意味着一定无法在其他平台使用；PowerShell 7 脚本也可能跨平台。
- 绝对路径：区分文档示例与代码风险权重；系统标准路径仍可能被标记，需要复核。不是完整语言语法解析器，不覆盖所有可能的 Unix 路径形式。
- 敏感信息：仅展示规则、文件、行号与脱敏说明，**不展示原始代码行或 token 片段**；覆盖范围、检查详情及元数据也统一脱敏。`.env.example/sample/template` 不因文件名本身扣分，但其中若出现符合规则的疑似凭据，仍做内容检查。
- 二进制密钥文件即使不能解码，仍按文件名提示风险。

已知误报/漏报边界：真实-looking 的测试 token 也可能命中；占位值过滤可能造成漏报；拼接/编码/分行/动态生成的凭据可能无法识别；库项目和纯文档仓库可能没有应用启动入口。分数用于排序接入工作量，不是行业标准。当前版本不提供忽略文件，避免提交时悄悄隐藏命中；需要在报告中人工说明例外。

## 5. 可选配置

不配置任何密钥即可运行全部基础功能。`.env.example` 仅作配置名参考，应用**不会自动加载 `.env`**，请在启动前设置服务进程环境变量。不要把真实密钥填进前端、源码、截图或仓库。

| 环境变量 | 含义 |
| --- | --- |
| `GITHUB_TOKEN` | 可选，只用于服务端 GitHub API；不会发送到压缩包域名或浏览器 |
| `PORT` | 默认 8765；也可使用 `--port` |
| `AI_API_KEY` | 可选，模型服务凭据 |
| `AI_BASE_URL` | 可选，HTTPS 的 Chat Completions 兼容基础地址，例如服务商提供的 `/v1` 地址；不要带 `/chat/completions` 后缀 |
| `AI_MODEL` | 可选，服务商提供的真实模型标识 |

AI 三个变量均设置后按钮才可用。AI 仅收到固定规则产生的类别分数、风险规则/等级/标题/建议，不发送仓库源码、文件路径、仓库描述或疑似密钥。模型回复仅作纯文本建议，不参与评分、不执行动作；失败时保留基础报告。选择服务商及其数据政策由部署者负责，API 调用可能收费，只有用户点击按钮才调用。

本次交付未使用你的真实模型密钥，AI 成功/失败链路由模拟响应测试覆盖，不宣称已经完成真实模型服务的端到端验证。

## 6. 安全、资源限制与部署范围

这是**本机使用的 MVP**，只监听 localhost/127.0.0.1；不应将 Python 标准库 HTTP 服务直接暴露到公网。Dockerfile 仅提供 CLI 检查环境，不是 Web 公网部署方案。

| 限制 | 行为 |
| --- | --- |
| HTTPS GitHub 仓库主页白名单 | 拒绝其他域名、用户信息、端口、查询串、额外路径；后端固定拼接上游 API，拒绝重定向 |
| commit 快照 | 先读取默认分支 SHA，再下载该 SHA 的快照；不会下载过程中漂移到新分支头 |
| 压缩包 20 MiB / 展开声明体积 40 MiB | 超限明确失败，不静默给出“完整报告” |
| 压缩包条目最多 12000 | 超限拒绝 |
| 最多 2000 个 UTF-8 文本文件 / 单文件 1 MiB | 跳过项列出原因，覆盖不完整时禁止 ready 状态 |
| 风险最多 500 条 | 明确标记截断，不能据此认定就绪 |
| 生成目录排除 | `.git`、`node_modules`、`vendor`、虚拟环境、`dist/build/.next/coverage` 等不扫描；页面明确展示排除范围 |
| 二进制、符号链接 | 不解码二进制、不跟随链接；链接和未知编码会降低覆盖完整性 |
| 并行与超时 | 同时最多 2 个扫描；每次上游操作超时 15 秒，获取阶段约 90 秒总预算，超限/繁忙显式报错 |
| 本地缓存 | 最多 12 份、10 分钟、进程内存；重启即清空；不落盘目标源码 |

压缩包只在内存中读取，不解压到磁盘；拒绝目录穿越和重复路径。不存在 clone/checkout、目标 shell、依赖安装或不可信配置执行。Git LFS 指针不会被进一步下载。

HTTP 限制 JSON 请求体 4 KiB，拒绝跨站 Origin/非法 Host，静态目录限制与 CSP 防护，页面使用 `textContent` 输出不可信内容。服务端日志不记录请求体、凭据或上游响应原文。以上不等于可直接商用：公网服务还需正式 Web 框架/反向代理、TLS、登录/配额、限流、队列、监控、隔离与更严格的出站控制。

## 7. 原仓库更新后的跟踪方案

### 已实现：用户主动重新检查 + commit 缓存

每次点击体检都重新查询默认分支及 SHA；缓存 key 为 `owner/repo + commit SHA + ruleVersion`。同 commit 命中 10 分钟内缓存时复用分析，仍更新 `checkedAt`；`generatedAt` 保留原报告生成时间。commit 变化时下载新快照并重新分析。规则版本变化也会使旧 key 失效。

每份报告都包含完整 `repository.commit`、`branch`、`ruleVersion`、`generatedAt`、`checkedAt`，源码链接固定到 commit 而不是可变分支。GitHub 出错时不覆盖上一份浏览器报告，而是明确显示本次失败；不把旧报告伪装成新报告。

### 后续设计：自动发现与跨 commit 增量检查（尚未实现）

1. **发现更新**：GitHub App/Webhook 订阅 push 与默认分支变更，验证 webhook 签名并按 delivery ID 去重；作为无 webhook 权限的兜底，定期用 ETag/`If-None-Match` 查询仓库和分支，304 时不重算。周期与预算由部署者配置。
2. **避免全量重算**：保存已完成报告的 commit 与 `(path, blob SHA, ruleVersion)` 规则结果；通过 compare API 获取增删改/重命名文件，只对内容 SHA 变化文件运行文件级规则。重命名复用内容结果但更新路径；删除移除旧命中。
3. **重算聚合规则**：README、依赖/锁文件、启动脚本变化时，重算相关目录/工作区的完整度与总分；不能仅拼接旧分数。全局统计始终基于新快照的完整文件清单。
4. **强推与差异截断**：如果 compare 不可用、历史不连续、diff 达上限或规则版本变化，回退到受限的全量快照检查；无法完成则标记 partial/failed，不发布 ready。
5. **报告版本化**：`repository + commit + ruleVersion` 唯一标识报告；发布新版本采用原子切换，保留旧成功版本并标记 stale。展示 previousCommit、增删风险摘要及本次覆盖状态。
6. **失败/限流兜底**：按 `Retry-After` / `X-RateLimit-Reset` 进入延迟队列；指数退避加随机抖动，设最大重试与总时限。额度不足时暂停新作业并展示预计可重试时间；保留旧报告及其 commit，禁止直接当作最新。鉴权失败不做无意义重试，要求检查服务端凭据。
7. **并发一致性**：以 repo+commit 作幂等任务 key，防止 webhook 与轮询重复作业；新旧 commit 报告可并存，只有仍为最新目标 SHA 的成功任务能更新“最新报告”指针。

当前版本仍会在 commit 变化时下载整个受限快照；没有宣称已经实现 blob 级增量网络下载或持久缓存。

## 8. 测试

后端测试不访问网络、不依赖模型账户：

```bash
python -m unittest discover -s tests -v
```

覆盖评分、脱敏、四类规则、恶意 URL、目录穿越、压缩包体积、二进制/符号链接、缓存、新 commit、并发、HTTP 边界和模型降级。CI 配置了 Windows/Ubuntu 与 Python 3.11/3.12/3.13；**本地有配置不代表 GitHub CI 已实际运行**。

可选真实仓库联通验证（需要网络）：

```bash
python tools/verify_live.py
```

可选浏览器测试（生产运行无需 Node.js）：

```bash
npm install --prefix .qa --no-save playwright
npx --prefix .qa playwright install chromium
node tests/ui.cjs
```

测试服务需已启动；可用 `REPOREADY_URL` 指向其他本地端口。它检查样例、筛选、搜索、双格式导出、错误保留、375/768/1024/1440 视口、图标与浏览器错误，并将实际截图保存到 `docs/screenshots/`。如环境禁止启动浏览器，应更换允许浏览器进程的环境后执行，不应据此伪造通过记录。

见 [docs/VERIFICATION.md](docs/VERIFICATION.md) 的本次实际执行结果。

## 9. 结构

```text
app.py                    本地 HTTP 服务 / CLI
repo_ready/analysis.py    静态检查、脱敏、评分
repo_ready/github.py      URL 验证、commit 与快照读取
repo_ready/service.py     有界并发、commit 缓存
repo_ready/ai.py           可选模型建议，只有脱敏汇总
repo_ready/demo.py         合成样例
web/                      本地静态页面与 Lucide 图标
tests/                    后端回归测试、可选浏览器测试
tools/verify_live.py       真实仓库验证与脱敏报告生成
docs/                     验证证据、架构说明与演示材料
AI_USAGE.md               AI 使用及纠错记录
```

架构与 48 小时取舍见 [docs/DESIGN.md](docs/DESIGN.md)，演示顺序见 [docs/DEMO.md](docs/DEMO.md)。

## 10. 第三方与参考

图标使用 Lucide Static 1.81.0，保留其 [ISC 许可证](web/icons/LICENSE)。应用源码采用 MIT License。

- [GitHub REST: Repository](https://docs.github.com/en/rest/repos/repos#get-a-repository)
- [GitHub REST: Commits](https://docs.github.com/en/rest/commits/commits#get-a-commit)
- [GitHub REST: Rate limits](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api)
- [Python zipfile](https://docs.python.org/3/library/zipfile.html)
- [Python http.server 安全注意事项](https://docs.python.org/3/library/http.server.html#security-considerations)

默认未认证的 GitHub API 额度较低，共享出口 IP 会共同消耗额度；具体以 GitHub 响应头及当前平台政策为准。
