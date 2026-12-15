"""管理员数据看板（独立单页，挂在 /admin-dashboard）。

不依赖前端构建，输入 ADMIN_TOKEN 后调用 /api/v1/admin/overview 展示数据；
页面里不硬编码任何密钥。
"""
from __future__ import annotations

DASHBOARD_HTML = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="icon" type="image/png" href="/static/brand/speakpath-icon.png">
<title>言练 · 运营数据看板</title>
<style>
  :root { --ink:#243447; --ink2:#6E8293; --line:#DCE9F0; --bg:#FFFFFF; --soft:#F7FBFD; --accent:#F28B62; --blue:#4A7FB5; }
  * { box-sizing: border-box; }
  body { margin:0; background:var(--bg); color:var(--ink); font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif; }
  .wrap { max-width: 920px; margin: 0 auto; padding: 24px 16px 64px; }
  h1 { font-size: 26px; margin: 0 0 4px; letter-spacing: 1px; }
  .sub { color: var(--ink2); font-size: 13px; margin-bottom: 20px; }
  .bar { display:flex; gap:8px; flex-wrap:wrap; margin-bottom:20px; }
  input { flex:1; min-width:220px; padding:10px 12px; border:1px solid var(--line); border-radius:8px; font-size:14px; }
  button { padding:10px 16px; border:0; border-radius:8px; background:var(--accent); color:#fff; font-size:14px; font-weight:600; cursor:pointer; }
  button.ghost { background:var(--soft); color:var(--ink); border:1px solid var(--line); }
  .err { color:#C0392B; font-size:13px; margin-bottom:12px; min-height:18px; }
  .cards { display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:12px; margin-bottom:20px; }
  .card { background:var(--soft); border:1px solid var(--line); border-radius:12px; padding:14px; }
  .card .k { color:var(--ink2); font-size:12px; letter-spacing:.5px; }
  .card .v { font-size:26px; font-weight:700; margin-top:6px; }
  .card .h { color:var(--ink2); font-size:12px; margin-top:4px; }
  h2 { font-size:16px; margin:24px 0 10px; }
  table { width:100%; border-collapse:collapse; font-size:14px; }
  th, td { text-align:left; padding:9px 8px; border-bottom:1px solid var(--line); }
  th { color:var(--ink2); font-weight:500; font-size:12px; }
  .barbg { background:var(--soft); border-radius:4px; height:10px; width:100%; overflow:hidden; }
  .barfill { background:var(--blue); height:10px; border-radius:4px; }
  .note { color:var(--ink2); font-size:12px; margin-top:16px; line-height:1.6; }
  .hidden { display:none; }
</style>
</head>
<body>
<div class="wrap">
  <h1>言练 · 运营数据看板</h1>
  <div class="sub">看三件事：有人打开吗、练完了吗、还会回来吗。数据实时读取线上数据库。</div>
  <div class="bar">
    <input id="token" type="password" placeholder="输入管理员口令（ADMIN_TOKEN）" autocomplete="off">
    <button id="load">查看</button>
    <button id="clear" class="ghost">清除口令</button>
  </div>
  <div id="err" class="err"></div>
  <div id="content" class="hidden">
    <div class="cards" id="cards"></div>
    <h2>最近 7 天</h2>
    <table>
      <thead><tr><th>日期</th><th>打开设备</th><th>完成练习</th><th>趋势</th></tr></thead>
      <tbody id="daily"></tbody>
    </table>
    <div class="note" id="note"></div>
  </div>
</div>
<script>
const KEY = 'yanlianAdminToken';
const $ = (id) => document.getElementById(id);
const pct = (v) => (Math.round((v || 0) * 1000) / 10) + '%';
function el(tag, cls, text) { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; }
function card(k, v, h) { const c = el('div','card'); c.appendChild(el('div','k',k)); c.appendChild(el('div','v',v)); if(h) c.appendChild(el('div','h',h)); return c; }
async function load() {
  const token = $('token').value.trim();
  $('err').textContent = '';
  if (!token) { $('err').textContent = '请先输入管理员口令'; return; }
  try {
    const res = await fetch('/api/v1/admin/overview', { headers: { 'X-Admin-Token': token } });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || ('请求失败（' + res.status + '）'));
    localStorage.setItem(KEY, token);
    render(data);
  } catch (e) {
    $('err').textContent = e.message || '加载失败';
  }
}
function render(d) {
  const c = $('cards'); c.innerHTML = '';
  c.appendChild(card('打开设备', d.visitors.total));
  c.appendChild(card('完成练习设备', d.visitors.completed, '完成率 ' + pct(d.visitors.completion_rate)));
  c.appendChild(card('7 天复用', d.visitors.returning, '复用率 ' + pct(d.visitors.return_rate_7d)));
  c.appendChild(card('激活码', (d.codes.used || 0) + ' / ' + (d.codes.total || 0), '已用 / 总量；未用 ' + (d.codes.unused || 0)));
  c.appendChild(card('激活用户', d.users.activated, '注册用户 ' + d.users.total));
  c.appendChild(card('练习次数', d.records.total, '今日 ' + d.records.today + ' · 7 天 ' + d.records.last_7d));
  c.appendChild(card('平均 band', d.records.avg_band == null ? '—' : Number(d.records.avg_band).toFixed(2), '练习用户 ' + d.records.practicing_users));
  const tb = $('daily'); tb.innerHTML = '';
  const max = Math.max(1, ...d.daily.map(x => Math.max(x.visitors, x.records)));
  for (const row of d.daily) {
    const tr = el('tr');
    tr.appendChild(el('td', '', row.day));
    tr.appendChild(el('td', '', String(row.visitors)));
    tr.appendChild(el('td', '', String(row.records)));
    const td = el('td'); const bg = el('div','barbg'); const fl = el('div','barfill');
    fl.style.width = Math.min(100, Math.round((row.visitors / max) * 100)) + '%';
    bg.appendChild(fl); td.appendChild(bg); tr.appendChild(td); tb.appendChild(tr);
  }
  $('note').textContent = (d.note || '') + ' 生成时间：' + (d.generated_at || '');
  $('content').classList.remove('hidden');
}
$('load').addEventListener('click', load);
$('clear').addEventListener('click', () => { localStorage.removeItem(KEY); $('token').value = ''; $('content').classList.add('hidden'); $('err').textContent = ''; });
$('token').addEventListener('keydown', (e) => { if (e.key === 'Enter') load(); });
const saved = localStorage.getItem(KEY);
if (saved) { $('token').value = saved; load(); }
</script>
</body>
</html>
"""
