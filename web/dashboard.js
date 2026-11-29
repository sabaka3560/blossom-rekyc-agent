// Business dashboard and the data & budgets screen. Every figure comes from /api/dashboard and /api/data (live SQLite).

const fmt = n => n == null ? '—' : Number(n).toLocaleString('en-IN');
const pct = x => x == null ? '—' : Math.round(x * 100) + '%';
const rupee = x => '₹' + Number(x || 0).toLocaleString('en-IN', { maximumFractionDigits: 2 });
const pretty = s => String(s || '').replaceAll('_', ' ').toLowerCase().replace(/^./, c => c.toUpperCase());

function barList(rows, { label, value, max, tip, cls } = {}) {
  const m = max || Math.max(1, ...rows.map(value));
  return `<div class="bars">${rows.map(r => `<div class="bar" data-tip="${esc(tip ? tip(r) : label(r) + ': ' + value(r))}">
    <span class="lab">${esc(label(r))}</span><span class="track"><span class="fill ${cls ? cls(r) : ''}" style="width:${value(r) / m * 100}%"></span></span><span class="v">${fmt(value(r))}</span></div>`).join('') || '<p class="muted small">No data yet.</p>'}</div>`;
}

// multi-series line chart, one y-axis, hover crosshair via per-hour hit columns
function lineChart(hours, series) {
  const W = 640, H = 190, L = 30, B = 22, T = 8, R = 8;
  const max = Math.max(1, ...series.flatMap(s => s.values));
  const nice = max <= 4 ? 4 : Math.ceil(max / 4) * 4;
  const x = i => L + i * (W - L - R) / (hours.length - 1), y = v => T + (H - T - B) * (1 - v / nice);
  const ticks = [0, nice / 2, nice];
  const hh = t => new Date(t * 1000).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', hour12: false });
  return `<div class="legend">${series.map(s => `<span><i style="background:${s.color}"></i>${s.name}</span>`).join('')}</div>
  <svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Activity per hour over the last 24 hours">
    <g class="grid">${ticks.map(t => `<line x1="${L}" x2="${W - R}" y1="${y(t)}" y2="${y(t)}"/><text x="${L - 6}" y="${y(t) + 4}" text-anchor="end">${t}</text>`).join('')}</g>
    ${hours.map((t, i) => i % 4 === 0 || i === hours.length - 1 ? `<text x="${x(i)}" y="${H - 5}" text-anchor="middle">${i === hours.length - 1 ? 'now' : hh(t)}</text>` : '').join('')}
    ${series.map(s => `<polyline fill="none" stroke="${s.color}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" points="${s.values.map((v, i) => `${x(i)},${y(v)}`).join(' ')}"/>`).join('')}
    ${hours.map((t, i) => `<rect x="${x(i) - (W - L - R) / hours.length / 2}" y="${T}" width="${(W - L - R) / hours.length}" height="${H - T - B}" fill="transparent"
      data-tip="<b>${hh(t)}</b><br>${series.map(s => `${s.name}: ${s.values[i]}`).join('<br>')}"/>`).join('')}
  </svg>`;
}

const NOWB = [['Not started', ['INTAKE'], '#c9d1df'], ['Agents working', ['INVESTIGATING', 'EVIDENCE_READY', 'PLANNED', 'RETURNED'], '#2f6fd6'],
  ['Waiting on merchant', ['WAITING_MERCHANT', 'VISIT_REQUESTED', 'VISIT_CONFIRMED', 'PAUSED'], '#0f9d8a'], ['With a person', ['ABSTAINED', 'SUPERVISOR_REVIEW', 'PENDING_APPROVAL', 'INVESTIGATING_FRAUD'], '#d98a00'],
  ['Done', ['LIVE', 'CLOSED_OWNER_CHANGED', 'REJECTED', 'CLOSED'], '#0f8a4a']];

async function dashboard() {
  const [d, cases] = await Promise.all([api('/api/dashboard'), api('/api/cases').catch(() => [])]);
  const k = d.kpi, b = d.budget;
  const nightPct = b.night_spent_inr / b.night_inr;
  const KI = { stack: 'M4 7l8-4 8 4-8 4zM4 12l8 4 8-4M4 17l8 4 8-4', search: 'M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM21 21l-5-5', check: 'M5 12l5 5 9-10', coin: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM9 9h6M9 12h6M11 9c3 0 3 6 0 6l4 3' };
  const tile = (href, v, l, sub, ico, col) => `<a class="card kpi kpi2" href="${href}" style="--kc:${col}"><span class="kico"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="${KI[ico]}"/></svg></span><span>${l}</span><b class="num">${v}</b><i>${sub}</i></a>`;
  const buckets = NOWB.map(([n, st, c]) => ({ n, c, v: cases.filter(x => st.includes(x.status)).length }));
  const other = cases.length - buckets.reduce((a, x) => a + x.v, 0);
  if (other > 0) buckets.push({ n: 'Other', c: '#8a93a5', v: other });
  const total = Math.max(1, cases.length);
  const acts = d.activity.runs.concat(d.activity.messages, d.activity.decisions, d.activity.visits).reduce((a, x) => a + x, 0);
  const gated = k.investigated ? `${Math.round((k.gate_pass_rate || 0) * k.investigated)} of ${k.investigated} cleared the 0.90 gate` : 'none yet';
  const LANG = { mr: 'Marathi', hi: 'Hindi', en: 'English', ta: 'Tamil', te: 'Telugu', bn: 'Bengali', gu: 'Gujarati', kn: 'Kannada' };
  const tabs = [
    ['Root causes', barList(d.diagnoses, { label: r => pretty(r.diagnosis), value: r => r.cases, tip: r => `${pretty(r.diagnosis)}: ${r.cases} cases, ${r.cleared} cleared the gate` })],
    ['Time stuck', barList(d.aging, { label: r => r.bucket, value: r => r.cases })],
    ['Value band', barList(d.by_value, { label: r => pretty(r.key) + ' value', value: r => r.cases, tip: r => `${pretty(r.key)}: ${r.cases} cases, ${r.ready} ready` })],
    ['Language', barList(d.by_language, { label: r => LANG[r.key] || r.key, value: r => r.cases })],
    ['City', `<div class="tablewrap"><table><tr><th>City</th><th class="num">Cases</th><th class="num">Investigated</th><th class="num">Cleared gate</th><th class="num">With a person</th><th class="num">Ready</th></tr>${d.by_city.map(c => `<tr><td>${esc(c.key)}</td><td class="num">${c.cases}</td><td class="num">${c.investigated}</td><td class="num">${c.cleared}</td><td class="num">${c.with_people}</td><td class="num">${c.ready}</td></tr>`).join('')}</table></div>`]];
  const capY = 52 - b.per_case_inr / Math.max(b.per_case_inr, ...d.run_costs, .01) * 48;
  view.innerHTML = `
  <div class="pagehead"><div><h1>KYC backlog</h1>
    <p class="sub">Live from the case database · ${new Date(d.as_of * 1000).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })} · merchants and sources <span class="tag sim">simulated</span></p></div>
    <div class="row dh-actions">${ME.role === 'ops_admin' ? '<button id="demoprep" class="primary">Prepare demo</button><button id="sendrep" class="ghost">Email report</button>' : ''}<a class="ghost" href="#night">All cases</a><a class="ghost" href="#queues">Queues</a></div></div>
  ${k.overdue ? `<a class="alert-strip" href="#queues"><b>${k.overdue} overdue</b> · ${k.with_people} cases are with a person. Open the queues →</a>` : ''}
  <div id="agentbox"></div>
  <div class="grid g4">
    ${tile('#night', fmt(k.cases), 'Stuck KYC cases', `median ${fmt(k.median_days_stuck)} days stuck`, 'stack', '#e8634f')}
    ${tile('#traces', fmt(k.investigated), 'Investigated by Blossom', gated, 'search', '#2f6fd6')}
    ${tile(ME.role === 'approver' ? '#approver' : '#queues', fmt(k.with_approver_or_live), 'With approver or live', `${fmt(k.live)} live · ${fmt(k.returns)} returned`, 'check', '#0f8a4a')}
    ${tile('#data', rupee(b.night_spent_inr), 'Agent spend, last 24 h', `of ${rupee(b.night_inr)} cap · ${rupee(k.cost_per_ready_case_inr)} per ready case`, 'coin', '#7a5af5')}
  </div>
  <div class="grid g2" style="margin-top:14px">
    <div class="card"><h2>Where the ${cases.length} cases are now</h2>
      <div class="stack" role="img" aria-label="${buckets.map(x => `${x.n} ${x.v}`).join(', ')}">${buckets.filter(x => x.v).map(x => `<span style="width:${x.v / total * 100}%;background:${x.c}" data-tip="${x.n}: ${x.v} of ${cases.length}"></span>`).join('')}</div>
      <div class="stack-legend">${buckets.map(x => `<a href="#night" class="${x.v ? '' : 'zero'}"><i style="background:${x.c}"></i><span>${x.n}</span><b class="num">${x.v}</b></a>`).join('')}</div>
      <p class="small muted" style="margin:12px 0 0">Every case is in exactly one place. Click a group to open the case list.</p></div>
    <div class="card"><h2>Who owes the next step</h2>
      <div class="tablewrap"><table><tr><th>Owner</th><th class="num">Cases</th><th class="num">Overdue</th><th>Longest wait</th></tr>
      ${d.by_owner.map(o => `<tr><td>${esc(o.owner)}</td><td class="num">${o.cases}</td><td class="num">${o.overdue ? `<span class="tag bad">${o.overdue}</span>` : '0'}</td><td class="small">${o.oldest_h ? ago(o.oldest_h) : 'not started'}</td></tr>`).join('') || '<tr><td colspan="4" class="muted">Nobody owes anything.</td></tr>'}</table></div></div>
  </div>
  <div class="grid g2" style="margin-top:14px">
    <div class="card"><h2>Closest to deadline</h2><div class="tablewrap"><table><tr><th>Merchant</th><th>City</th><th class="num">Due in</th><th>Status</th></tr>
      ${d.due_soon.slice(0, 6).map(c => `<tr class="click" data-c="${c.case}"><td>${esc(c.name)}<div class="small muted mono">${c.case}</div></td><td>${esc(c.city)}</td><td class="num">${c.due_in_days} d</td><td>${status(c.status)}</td></tr>`).join('')}</table></div></div>
    <div class="card"><h2>Agent budget <span class="hint">· enforced in code</span></h2>
      <div class="row" style="justify-content:space-between;align-items:baseline"><span class="num" style="font:700 30px var(--display)">${rupee(b.night_spent_inr)}</span><span class="muted small">of ${rupee(b.night_inr)} in the last 24 h</span></div>
      <div class="gauge budget ${nightPct > .8 ? 'hot' : ''}" style="margin:10px 0 12px"><i style="width:${Math.min(100, nightPct * 100)}%"></i></div>
      ${d.run_costs.length ? `<svg class="chart" viewBox="0 0 300 54" role="img" aria-label="cost per run against the per-case cap">${d.run_costs.map((c, i) => { const m = Math.max(b.per_case_inr, ...d.run_costs), w = 300 / Math.max(1, d.run_costs.length); return `<rect x="${i * w + 2}" y="${52 - c / m * 48}" width="${Math.max(3, w - 4)}" height="${Math.max(1, c / m * 48)}" rx="3" fill="var(--s1)" data-tip="run ${i + 1}: ${rupee(c)}"/>`; }).join('')}
        <line x1="0" x2="300" y1="${capY}" y2="${capY}" stroke="var(--bad)" stroke-dasharray="4 3"/></svg>
        <p class="small muted" style="margin:6px 0 0">Cost of the last ${d.run_costs.length} runs. Dashed line: ${rupee(b.per_case_inr)} per-case cap; past it a case goes to an analyst.</p>` : '<p class="small muted">No runs yet.</p>'}</div>
  </div>
  ${acts >= 5 ? `<div class="card" style="margin-top:14px"><h2>Activity in the last 24 hours</h2>
      ${lineChart(d.activity.hours, [{ name: 'Investigations finished', values: d.activity.runs, color: 'var(--s1)' }, { name: 'Merchant messages', values: d.activity.messages, color: 'var(--s2)' },
        { name: 'Approver decisions', values: d.activity.decisions, color: 'var(--s3)' }, { name: 'Visits', values: d.activity.visits, color: 'var(--s4)' }])}</div>` : ''}
  <details class="card breakdown" style="margin-top:14px"><summary><h2 style="margin:0">Backlog breakdown</h2><span class="hint">root causes · time stuck · value · language · city</span></summary>
    <div class="tabs" role="tablist">${tabs.map(([n], i) => `<button role="tab" class="tab ${i ? '' : 'on'}" data-tab="${i}" aria-selected="${!i}">${n}</button>`).join('')}</div>
    ${tabs.map(([, h], i) => `<div class="tabp" data-p="${i}" ${i ? 'hidden' : ''}>${h}</div>`).join('')}</details>`;
  view.querySelectorAll('tr.click').forEach(tr => tr.onclick = () => location.hash = '#case/' + tr.dataset.c);
  view.querySelectorAll('.tab').forEach(t => t.onclick = () => { view.querySelectorAll('.tab').forEach(x => { x.classList.toggle('on', x === t); x.setAttribute('aria-selected', x === t); }); view.querySelectorAll('.tabp').forEach(p => p.hidden = p.dataset.p !== t.dataset.tab); });
  agentPanel($('#agentbox'));
  if ($('#demoprep')) $('#demoprep').onclick = async () => { try { await api('/api/admin/demo-prep', {}); toast('Blossom is preparing one live case per root cause. The report email follows when it finishes.'); } catch (e) { toast(e.message); } };
  if ($('#sendrep')) $('#sendrep').onclick = async () => { const bt = $('#sendrep'); bt.disabled = true; bt.textContent = 'Building Excel and audio…'; try { const r = await api('/api/report/send', {}); toast(r.emailed ? `Report emailed to ${r.to}${r.audio ? ' with the audio summary' : ''}` : 'Report saved, email failed: ' + (r.email_error || '')); } catch (e) { toast(e.message); } bt.disabled = false; bt.textContent = 'Email report'; };
  poll = setInterval(() => { if (location.hash.startsWith('#dashboard')) agentPanel($('#agentbox')); }, 5000);
}

async function data(sel) {
  const [info, d] = await Promise.all([api('/api/data'), api('/api/dashboard')]);
  const t = sel || 'cases';
  const rows = await api('/api/data/' + t + '?limit=40');
  const cols = rows[0] ? Object.keys(rows[0]) : [];
  const cell = v => { const s = v == null ? '' : String(v); return esc(s.length > 90 ? s.slice(0, 90) + '…' : s); };
  view.innerHTML = `<div class="pagehead"><div><h1>Data, budgets and sandbox</h1><p class="sub">${esc(info.engine)}. Gold labels used to grade the agents are never shown here or to any agent.</p></div></div>
  <div class="grid g3">
    <div class="card"><h2>Budgets <span class="hint">· set in config, enforced in code</span></h2><table>
      <tr><td>Per case, across all runs</td><td class="num">${rupee(d.budget.per_case_inr)}</td></tr>
      <tr><td>Rolling 24 hours</td><td class="num">${rupee(d.budget.night_inr)}</td></tr>
      <tr><td>Spent in the last 24 hours</td><td class="num">${rupee(d.budget.night_spent_inr)}</td></tr>
      <tr><td>Tool calls per run</td><td class="num">12</td></tr><tr><td>Output tokens per model call</td><td class="num">6,000</td></tr></table>
      <p class="small muted">A case over budget goes to an ops analyst; the night run stops when the 24-hour budget is gone.</p></div>
    <div class="card"><h2>Sandbox boundary</h2><table>
      <tr><td>KYC sources (PAN, CKYCR, GSTN, penny drop)</td><td><span class="tag sim">simulated</span></td></tr>
      <tr><td>Merchant messages</td><td><span class="tag sim">in-app inbox only</span></td></tr>
      <tr><td>Soundbox announcements</td><td><span class="tag sim">simulated</span></td></tr>
      <tr><td>Model calls</td><td><span class="tag ok">live · Bedrock Mumbai</span></td></tr>
      <tr><td>Agent tools</td><td><span class="tag ok">read-only</span></td></tr>
      <tr><td>Status changes</td><td><span class="tag ok">code + people only</span></td></tr></table></div>
    <div class="card"><h2>Ownership rules</h2><table><tr><th>Status</th><th>Owed by</th><th>Overdue after</th></tr>
      ${[['WAITING_MERCHANT', 'Merchant', '72 h'], ['VISIT_REQUESTED', 'Field executive', '48 h'], ['ABSTAINED', 'Ops analyst', '24 h'], ['PENDING_APPROVAL', 'KYC approver', '24 h'], ['SUPERVISOR_REVIEW', 'Supervisor', '24 h']]
        .map(([s, o, h]) => `<tr><td>${status(s)}</td><td>${o}</td><td class="num">${h}</td></tr>`).join('')}</table></div>
  </div>
  <div class="card" style="margin-top:14px"><div class="row" style="justify-content:space-between"><h2>Tables</h2><span class="small muted">click a table to browse its latest 40 rows</span></div>
    <div class="chips" style="margin-bottom:12px">${info.tables.map(x => `<span class="chip ${x.table === t ? '' : ''}" ${info.browsable.includes(x.table) ? `data-t="${x.table}" role="button" tabindex="0"` : 'style="opacity:.5;cursor:default" title="hidden: evaluation labels"'}
      ${x.table === t ? 'style="background:var(--acc-soft);border-color:var(--acc)"' : ''}>${x.table} · ${fmt(x.rows)}</span>`).join('')}</div>
    <div class="tablewrap"><table class="dt"><tr>${cols.map(c => `<th>${esc(c)}</th>`).join('')}</tr>${rows.map(r => `<tr>${cols.map(c => `<td class="small">${cell(r[c])}</td>`).join('')}</tr>`).join('') || '<tr><td class="muted">Empty</td></tr>'}</table></div></div>`;
  view.querySelectorAll('[data-t]').forEach(c => { c.onclick = () => location.hash = '#data/' + c.dataset.t; c.onkeydown = e => { if (e.key === 'Enter') c.click(); }; });
}
