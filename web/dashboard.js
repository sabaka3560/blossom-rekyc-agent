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

async function dashboard() {
  const d = await api('/api/dashboard');
  const k = d.kpi, b = d.budget;
  const nightPct = b.night_spent_inr / b.night_inr;
  const KI = { stack: 'M4 7l8-4 8 4-8 4zM4 12l8 4 8-4M4 17l8 4 8-4', search: 'M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM21 21l-5-5', check: 'M5 12l5 5 9-10', road: 'M8 3L5 21M16 3l3 18M12 4v3M12 11v3M12 18v2', clock: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7v5l3 2', coin: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM9 9h6M9 12h6M11 9c3 0 3 6 0 6l4 3' };
  const tile = (v, l, sub, tone, ico, col) => `<div class="card kpi" style="--kc:${tone ? `var(--${tone})` : col}"><span class="kico"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="${KI[ico]}"/></svg></span><span>${l}</span><b class="num">${v}</b><i>${sub}</i></div>`;
  view.innerHTML = `
  <div class="pagehead"><div><h1>KYC backlog dashboard</h1>
    <p class="sub">Live from the case database · updated ${new Date(d.as_of * 1000).toLocaleTimeString('en-IN')} · merchants and KYC sources are <span class="tag sim">simulated</span></p></div>
    <div class="row">${ME.role === 'ops_admin' ? '<button id="demoprep">Prepare demo</button><button id="sendrep" class="primary">Email report now</button>' : ''}<a class="btn" href="#night">Open cases</a><a class="btn" href="#queues">People's queues</a></div></div>
  <div id="agentbox"></div>
  <div class="grid g6">
    ${tile(fmt(k.cases), 'Stuck KYC cases', `median ${fmt(k.median_days_stuck)} days stuck`, null, 'stack', '#e8634f')}
    ${tile(fmt(k.investigated), 'Investigated by Blossom', `${pct(k.gate_pass_rate)} cleared the 90% gate`, null, 'search', '#2f6fd6')}
    ${tile(fmt(k.with_approver_or_live), 'Ready for approver or live', `${fmt(k.live)} live · ${fmt(k.approvals)} approved, ${fmt(k.returns)} returned`, 'ok', 'check')}
    ${tile(fmt(k.no_field_trip), 'Moving with no field trip', `${fmt(k.field_visits)} visit${k.field_visits === 1 ? '' : 's'} booked by owners`, null, 'road', '#0f9d8a')}
    ${tile(fmt(k.overdue), 'Overdue with an owner', `${fmt(k.with_people)} cases with a person now`, k.overdue ? 'bad' : null, 'clock', '#d98a00')}
    ${tile(rupee(k.spend_inr), 'Agent spend so far', `${rupee(k.cost_per_ready_case_inr)} per ready case · ${k.median_run_min ?? '—'} min per run`, null, 'coin', '#7a5af5')}
  </div>
  <div class="grid g2" style="margin-top:14px">
    <div class="card"><h2>Where every case is <span class="hint">· cases that reached each stage</span></h2>
      <div class="funnel">${d.funnel.map(f => `<div class="st" data-tip="${f.stage}: ${f.cases} of ${k.cases} cases"><span>${f.stage}</span><span><span class="f" style="display:block;width:${f.cases / Math.max(1, k.cases) * 100}%"></span></span><span class="num">${f.cases} · ${pct(f.cases / Math.max(1, k.cases))}</span></div>`).join('')}</div></div>
    <div class="card"><h2>Agent budget <span class="hint">· enforced in code</span></h2>
      <div class="row" style="justify-content:space-between;align-items:baseline"><span class="big num" style="font-size:38px">${rupee(b.night_spent_inr)}</span><span class="muted small">of ${rupee(b.night_inr)} in the last 24 h</span></div>
      <div class="gauge budget ${nightPct > .8 ? 'hot' : ''}" style="margin:10px 0 6px"><i style="width:${Math.min(100, nightPct * 100)}%"></i></div>
      <p class="small muted">Each case may use at most ${rupee(b.per_case_inr)} across all its runs; past that it goes to an analyst. When the 24-hour budget is used up, the night run stops.</p>
      <h2 style="margin-top:12px">Cost of the last ${d.run_costs.length} runs</h2>
      <svg class="chart" viewBox="0 0 300 60" role="img" aria-label="cost per run">${d.run_costs.map((c, i) => { const m = Math.max(b.per_case_inr, ...d.run_costs), w = 300 / Math.max(1, d.run_costs.length); return `<rect x="${i * w + 1}" y="${58 - c / m * 56}" width="${Math.max(2, w - 2)}" height="${Math.max(1, c / m * 56)}" rx="2" fill="var(--s1)" data-tip="run ${i + 1}: ${rupee(c)}"/>`; }).join('')}
        <line x1="0" x2="300" y1="${58 - b.per_case_inr / Math.max(b.per_case_inr, ...d.run_costs, 0.01) * 56}" y2="${58 - b.per_case_inr / Math.max(b.per_case_inr, ...d.run_costs, 0.01) * 56}" stroke="var(--bad)" stroke-dasharray="4 3"/></svg>
      <p class="small muted">Dashed line: per-case cap.</p></div>
  </div>
  <div class="grid g2" style="margin-top:14px">
    <div class="card"><h2>Activity in the last 24 hours <span class="hint">· from the event log</span></h2>
      ${lineChart(d.activity.hours, [{ name: 'Investigations finished', values: d.activity.runs, color: 'var(--s1)' }, { name: 'Merchant messages', values: d.activity.messages, color: 'var(--s2)' },
        { name: 'Approver decisions', values: d.activity.decisions, color: 'var(--s3)' }, { name: 'Visits', values: d.activity.visits, color: 'var(--s4)' }])}</div>
    <div class="card"><h2>Who owes the next step</h2>
      <div class="tablewrap"><table><tr><th>Owner</th><th class="num">Cases</th><th class="num">Overdue</th><th>Longest wait</th></tr>
      ${d.by_owner.map(o => `<tr><td>${esc(o.owner)}</td><td class="num">${o.cases}</td><td class="num">${o.overdue ? `<span class="tag bad">${o.overdue}</span>` : '0'}</td><td class="small">${o.oldest_h ? ago(o.oldest_h) : 'not started'}</td></tr>`).join('') || '<tr><td colspan="4" class="muted">Nobody owes anything.</td></tr>'}</table></div></div>
  </div>
  <div class="grid g3" style="margin-top:14px">
    <div class="card"><h2>Root causes found</h2>${barList(d.diagnoses, { label: r => pretty(r.diagnosis), value: r => r.cases, tip: r => `${pretty(r.diagnosis)}: ${r.cases} cases, ${r.cleared} cleared the gate` })}</div>
    <div class="card"><h2>How long open cases have been stuck</h2>${barList(d.aging, { label: r => r.bucket, value: r => r.cases })}</div>
    <div class="card"><h2>Merchant value band</h2>${barList(d.by_value, { label: r => pretty(r.key) + ' value', value: r => r.cases, tip: r => `${pretty(r.key)}: ${r.cases} cases, ${r.ready} ready` })}
      <h2 style="margin-top:14px">App language</h2>${barList(d.by_language, { label: r => ({ mr: 'Marathi', hi: 'Hindi', en: 'English', ta: 'Tamil', te: 'Telugu', bn: 'Bengali', gu: 'Gujarati', kn: 'Kannada' }[r.key] || r.key), value: r => r.cases })}</div>
  </div>
  <div class="grid g2" style="margin-top:14px">
    <div class="card"><h2>By city</h2><div class="tablewrap"><table><tr><th>City</th><th>Cases</th><th class="num">Investigated</th><th class="num">Cleared gate</th><th class="num">With a person</th><th class="num">Ready</th></tr>
      ${d.by_city.map(c => `<tr><td>${esc(c.key)}</td><td style="min-width:120px"><div class="bar" style="grid-template-columns:1fr 30px"><span class="track"><span class="fill" style="width:${c.cases / d.by_city[0].cases * 100}%"></span></span><span class="v">${c.cases}</span></div></td>
        <td class="num">${c.investigated}</td><td class="num">${c.cleared}</td><td class="num">${c.with_people}</td><td class="num">${c.ready}</td></tr>`).join('')}</table></div></div>
    <div class="card"><h2>Closest to deadline</h2><div class="tablewrap"><table><tr><th>Merchant</th><th>City</th><th class="num">Due in</th><th>Status</th><th>Owed by</th></tr>
      ${d.due_soon.map(c => `<tr class="click" data-c="${c.case}"><td>${esc(c.name)}<div class="small muted mono">${c.case}</div></td><td>${esc(c.city)}</td><td class="num">${c.due_in_days} d</td><td>${status(c.status)}</td><td>${ownerCell(c)}</td></tr>`).join('')}</table></div></div>
  </div>`;
  view.querySelectorAll('tr.click').forEach(tr => tr.onclick = () => location.hash = '#case/' + tr.dataset.c);
  agentPanel($('#agentbox'));
  if ($('#demoprep')) $('#demoprep').onclick = async () => { try { await api('/api/admin/demo-prep', {}); toast('Blossom is preparing one live case per root cause. The report email follows when it finishes.'); } catch (e) { toast(e.message); } };
  if ($('#sendrep')) $('#sendrep').onclick = async () => { const b = $('#sendrep'); b.disabled = true; b.textContent = 'Building Excel and audio…'; try { const r = await api('/api/report/send', {}); toast(r.emailed ? `Report emailed to ${r.to}${r.audio ? ' with the audio summary' : ''}` : 'Report saved, email failed: ' + (r.email_error || '')); } catch (e) { toast(e.message); } b.disabled = false; b.textContent = 'Email report now'; };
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
