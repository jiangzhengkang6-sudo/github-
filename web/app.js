const $ = (selector) => document.querySelector(selector);
const labels = { critical: '严重', high: '高风险', medium: '中风险', low: '低风险' };
const statuses = { blocked: '需先处理风险', ready: '可进入接入验证', needs_work: '待完善', needs_review: '覆盖不足，待复核' };
let report = null;
let category = 'all';
let aiEnabled = false;
let scanning = false;

function el(tag, className = '', text = '') {
  const element = document.createElement(tag);
  element.className = className;
  element.textContent = text;
  return element;
}

function icon(name) {
  const image = el('img');
  image.src = `/icons/${name}.svg`;
  image.alt = '';
  return image;
}

function badge(text, style) { return el('span', `badge ${style}`, text); }
function stamp(date) { return new Date(date).toLocaleString('zh-CN', { hour12: false }); }

async function request(path, payload) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 105000);
  try {
    const response = await fetch(path, { method: payload ? 'POST' : 'GET', signal: controller.signal,
      headers: payload ? { 'Content-Type': 'application/json' } : {}, body: payload ? JSON.stringify(payload) : undefined });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || '请求失败，请重试。');
    return data;
  } catch (error) {
    if (error.name === 'AbortError') throw new Error('请求超时，请检查网络后重试。');
    if (error instanceof TypeError) throw new Error('无法连接本地服务，请确认服务仍在运行。');
    throw error;
  } finally { clearTimeout(timer); }
}

function showError(message) {
  $('#error').textContent = message;
  $('#error').hidden = false;
}

async function scan(demo = false) {
  if (scanning) return;
  scanning = true;
  $('#error').hidden = true;
  $('#scan').disabled = true;
  $('#demo').disabled = true;
  $('#ai').disabled = true;
  document.body.classList.add('loading');
  $('#scan span').textContent = '分析中';
  $('#scan-state').textContent = demo ? '正在载入合成样例…' : '正在获取当前 commit 并检查文件，最多约 90 秒…';
  try {
    const result = await request(demo ? '/api/demo' : '/api/scan', demo ? undefined : { url: $('#repository').value.trim() });
    report = result;
    category = 'all';
    $('#search').value = '';
    $('#severity').value = 'all';
    render();
    $('#scan-state').textContent = demo ? '样例已载入 · 合成数据，非真实仓库分析' : `体检完成 · ${result.fromCache ? 'commit 未变化，复用缓存' : '已分析固定 commit 快照'}`;
  } catch (error) {
    showError(error.message);
    $('#scan-state').textContent = report ? '本次分析未完成，下方保留上一份报告。' : '本次分析未完成，请调整后重试。';
  } finally {
    scanning = false;
    document.body.classList.remove('loading');
    $('#scan span').textContent = '开始体检';
    $('#scan').disabled = false;
    $('#demo').disabled = false;
    $('#ai').disabled = !aiEnabled || !report;
  }
}

function sourceLink(finding) {
  if (report.repository.source !== 'github' || !finding.path || !finding.linkable) return null;
  const path = finding.path.split('/').map(encodeURIComponent).join('/');
  return `${report.repository.url}/blob/${report.repository.commit}/${path}${finding.line ? '#L' + finding.line : ''}`;
}

function render() {
  $('#empty').hidden = true;
  $('#report').hidden = false;
  const repo = report.repository;
  $('#repo-name').textContent = repo.fullName;
  $('#source-badge').textContent = repo.source === 'demo' ? '合成样例' : '公开仓库';
  const meta = $('#repo-meta');
  meta.replaceChildren();
  const branch = el('span', '', repo.branch);
  branch.prepend(icon('git-branch'));
  meta.append(branch);
  const commit = el(repo.source === 'github' ? 'a' : 'span', '', repo.source === 'github' ? repo.commit.slice(0, 8) : '演示快照');
  commit.prepend(icon('git-commit-horizontal'));
  if (repo.source === 'github') {
    commit.href = `${repo.url}/commit/${repo.commit}`;
    commit.target = '_blank';
    commit.rel = 'noopener noreferrer';
    commit.title = repo.commit;
  }
  meta.append(commit, el('span', '', `${report.fromCache ? '缓存命中 · ' : ''}规则 ${report.ruleVersion}`));
  const warning = $('#coverage-warning');
  warning.hidden = report.coverage.complete;
  warning.textContent = '扫描覆盖不完整：有文件因体积、编码、链接或数量限制未检查。分数仅供参考，不能据此认定接入就绪。详见扫描边界。';
  $('#score').textContent = report.score;
  $('#readiness').className = `badge ${report.status}`;
  $('#readiness').textContent = statuses[report.status] || report.status;
  $('#score-summary').textContent = report.status === 'blocked' ? '存在高风险敏感信息，建议先人工核实。' : report.status === 'ready' ? '可继续进行安装与启动的人工验证。' : '按下方风险清单完善后，再进行接入验证。';
  $('#score-fill').style.width = `${report.score}%`;
  $('#dimensions').replaceChildren(...report.categories.map(c => {
    const dimension = el('div', 'dimension');
    const top = el('div', 'dimension-top');
    const number = el('strong', '', String(c.score));
    number.append(el('small', '', ` / ${c.max}`));
    top.append(el('span', '', c.label), number);
    const track = el('div', 'dimension-track');
    const fill = el('span');
    fill.style.width = `${c.score / c.max * 100}%`;
    track.append(fill);
    dimension.append(top, track, el('div', 'dimension-foot', c.findings ? `${c.findings} 项待复核 · 扣 ${c.deducted} 分` : '未发现规则命中'));
    return dimension;
  }));
  $('#finding-count').textContent = `${report.findings.length} 项`;
  $('#scan-count').textContent = `已检查 ${report.coverage.scannedFiles} 个文本文件`;
  $('#checks').replaceChildren(...report.checks.map(c => {
    const row = el('div', `check ${c.passed ? 'pass' : 'fail'}`);
    const content = el('div');
    content.append(el('strong', '', c.title), el('small', '', c.detail));
    row.append(icon(c.passed ? 'circle-check' : 'circle-alert'), content);
    return row;
  }));
  const advice = [...new Set(report.findings.map(f => f.advice))].slice(0, 3);
  if (!advice.length) advice.push('补做依赖安装、启动和最小使用场景的人工验证。', '确认运行所需环境变量与权限，建立持续检查流程。');
  $('#advice').replaceChildren(...advice.map((text, i) => {
    const row = el('div', 'advice-item');
    row.append(el('span', 'advice-index', `0${i + 1}`), el('span', '', text));
    return row;
  }));
  $('#ai-result').hidden = true;
  $('#ai-result').textContent = '';
  $('#ai-notice').textContent = aiEnabled ? '仅发送脱敏规则汇总；点击后由服务端调用已配置的模型。' : 'AI 未配置，当前展示规则建议。基础检查无需模型密钥。';
  $('#ai').disabled = !aiEnabled;
  $('#ai').title = aiEnabled ? '生成 AI 接入建议' : '需在服务端设置 AI_API_KEY、AI_BASE_URL 和 AI_MODEL';
  $('#report-time').textContent = `生成 ${stamp(report.generatedAt)} · 确认 ${stamp(report.checkedAt)}`;
  const method = $('#methodology');
  method.replaceChildren(el('p', '', '满分 100：文档与启动 30、依赖 20、跨平台 20、敏感信息 30。严重/高/中/低风险分别扣 30/12/6/2 分；同一规则最多计 3 次，每类扣分不超过该类满分。高风险敏感信息命中时直接标为需先处理风险，不受总分影响。'));
  for (const c of report.categories) {
    method.append(el('p', '', `${c.label}：${c.max} − ${c.deducted} = ${c.score}；计入扣分的规则：${c.deductions.map(d => `${d.rule} (${d.points})`).join('、') || '无'}。`));
  }
  for (const limit of report.limits) method.append(el('p', '', limit));
  method.append(el('p', '', `目录排除 ${report.coverage.excludedFiles || 0} 个文件（.git、node_modules、vendor、虚拟环境和构建产物等）；跳过 ${report.coverage.skipped.length} 个文件。排除目录、非文本资源和 Git 历史不在评分覆盖范围。`));
  if (report.coverage.skipped.length) {
    const list = el('ul', 'coverage-list');
    for (const item of report.coverage.skipped) list.append(el('li', '', `${item.path || '结果集'}：${item.reason}`));
    method.append(list);
  }
  setCategory('all');
}

function renderFindings() {
  if (!report) return;
  const query = $('#search').value.trim().toLowerCase();
  const level = $('#severity').value;
  const visible = report.findings.filter(f => (category === 'all' || f.category === category) && (level === 'all' || f.severity === level) && `${f.title} ${f.path || ''} ${f.rule} ${f.advice}`.toLowerCase().includes(query));
  const nodes = visible.map(f => {
    const row = el('article', 'finding');
    const heading = el('div', 'finding-top');
    heading.append(badge(labels[f.severity], f.severity), el('h3', '', f.title));
    const location = el('div', 'finding-location');
    const url = sourceLink(f);
    const label = f.path ? `${f.path}${f.line ? ':' + f.line : ''}` : '仓库级检查';
    const path = el(url ? 'a' : 'span', '', label);
    if (url) { path.href = url; path.target = '_blank'; path.rel = 'noopener noreferrer'; }
    location.append(icon('file-code-2'), path);
    row.append(heading, location);
    if (f.evidence) row.append(el('p', '', f.evidence));
    row.append(el('p', 'fix', f.advice), el('div', 'rule', f.rule));
    return row;
  });
  if (!nodes.length) {
    const empty = el('div', 'no-findings', report.findings.length ? '当前筛选条件下没有匹配风险。' : '本次未发现规则命中，仍需完成安装与启动验证。');
    empty.prepend(icon('circle-check'));
    nodes.push(empty);
  }
  $('#findings').replaceChildren(...nodes);
  $('#finding-count').textContent = `${visible.length} / ${report.findings.length} 项`;
}

function setCategory(value) {
  category = value;
  document.querySelectorAll('[data-category]').forEach(button => {
    const active = button.dataset.category === category;
    button.classList.toggle(button.classList.contains('nav-item') ? 'active' : 'selected', active);
    button.setAttribute('aria-pressed', String(active));
  });
  renderFindings();
}

function markdown() {
  const inline = value => String(value ?? '').replace(/[`\r\n]/g, ' ').replace(/[<>]/g, '');
  const lines = [`# RepoReady 接入体检：${inline(report.repository.fullName)}`, '',
    `- 来源：${report.repository.source === 'demo' ? '合成样例' : report.repository.url}`,
    `- 分支：${inline(report.repository.branch)}`, `- Commit：${report.repository.commit}`,
    `- 规则版本：${report.ruleVersion}`, `- 生成时间：${report.generatedAt}`, `- 最近确认：${report.checkedAt}`,
    `- 就绪度：${report.score}/100；${statuses[report.status]}`, `- 文本扫描覆盖完整：${report.coverage.complete ? '是（不含排除目录和二进制资源）' : '否'}`, '', '## 分项评分', '',
    ...report.categories.map(c => `- ${c.label}：${c.score}/${c.max}；扣 ${c.deducted} 分；${c.findings} 项命中`), '',
    '评分：严重/高/中/低扣30/12/6/2分；同规则最多计3次，各类封顶。高风险敏感信息命中会阻断就绪状态。', '', '## 风险清单', ''];
  if (!report.findings.length) lines.push('未发现规则命中，不等于没有风险。');
  report.findings.forEach((f, i) => lines.push(`### ${i + 1}. [${labels[f.severity]}] ${f.title}`, '',
    `- 位置：\`${inline(f.path || '仓库级')}${f.line ? ':' + f.line : ''}\``, `- 规则：\`${f.rule}\``,
    `- 证据：${inline(f.evidence || '缺失项检查')}`, `- 建议：${f.advice}`, ''));
  lines.push('## 接入检查', '', ...report.checks.map(c => `- [${c.passed ? 'x' : ' '}] ${c.title}：${inline(c.detail)}`), '', '## 扫描边界', '', ...report.limits.map(x => '- ' + x),
    `- 扫描 ${report.coverage.scannedFiles} 个文本文件；排除目录内 ${report.coverage.excludedFiles || 0} 个文件；跳过 ${report.coverage.skipped.length} 个文件。`,
    ...report.coverage.skipped.map(x => `- 跳过 \`${inline(x.path)}\`：${x.reason}`), '', '## 扣分明细', '',
    ...report.categories.map(c => `- ${c.label}：${c.deductions.map(d => `${d.rule} (-${d.points}, ${d.findingId})`).join('；') || '无'}`));
  if (report.aiAdvice) lines.push('', '## AI 建议（需人工复核）', '', report.aiAdvice.text, '', report.aiAdvice.notice);
  return lines.join('\n');
}

function download(type) {
  if (!report) return;
  const blob = new Blob([type === 'json' ? JSON.stringify(report, null, 2) : markdown()], { type: type === 'json' ? 'application/json' : 'text/markdown;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const anchor = el('a');
  anchor.href = url;
  anchor.download = `repoready-${report.repository.fullName.replace(/[^A-Za-z0-9_.-]/g, '-')}-${report.repository.commit.slice(0, 8)}.${type}`;
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

$('#scan-form').addEventListener('submit', event => { event.preventDefault(); scan(); });
$('#demo').addEventListener('click', () => scan(true));
document.querySelectorAll('[data-category]').forEach(button => button.addEventListener('click', () => setCategory(button.dataset.category)));
$('#search').addEventListener('input', renderFindings);
$('#severity').addEventListener('change', renderFindings);
$('#export-json').addEventListener('click', () => download('json'));
$('#export-md').addEventListener('click', () => download('md'));
$('#ai').addEventListener('click', async () => {
  const target = report;
  if (!target || scanning) return;
  $('#ai').disabled = true;
  $('#ai-notice').textContent = '正在生成建议…';
  try {
    const advice = await request('/api/advice', { reportId: target.reportId });
    if (report !== target) return;
    target.aiAdvice = advice;
    $('#ai-result').textContent = advice.text;
    $('#ai-result').hidden = false;
    $('#ai-notice').textContent = advice.notice;
  } catch (error) {
    if (report === target) $('#ai-notice').textContent = error.message;
  } finally {
    if (report === target) $('#ai').disabled = !aiEnabled || scanning;
  }
});

request('/api/health').then(health => { aiEnabled = health.aiEnabled; }).catch(error => showError(error.message));
