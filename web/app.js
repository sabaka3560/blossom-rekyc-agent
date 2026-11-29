// Blossom ops UI. Every number and line comes from the API; nothing is scripted in the browser.
const $ = (s, el = document) => el.querySelector(s);
const view = $('#view');
const api = async (path, body) => {
  const r = await fetch(path, body !== undefined ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : undefined);
  const j = await r.json().catch(() => ({}));
  if (r.status === 401 && !path.startsWith('/api/login')) { ME = null; renderHeader(); }
  if (!r.ok) throw new Error(j.detail || r.statusText);
  return j;
};
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const toast = m => { const t = $('#toast'); t.textContent = m; t.classList.add('on'); clearTimeout(toast.t); toast.t = setTimeout(() => t.classList.remove('on'), 3600); };
const WORDS = { INTAKE: 'New', INVESTIGATING: 'Being investigated', ABSTAINED: 'With an analyst', PLANNED: 'Planned', WAITING_MERCHANT: 'Waiting for merchant', VISIT_REQUESTED: 'Visit booked',
  EVIDENCE_READY: 'Evidence ready', PENDING_APPROVAL: 'Waiting for approver', LIVE: 'Live', RETURNED: 'Returned', REJECTED: 'Rejected', SUPERVISOR_REVIEW: 'With supervisor',
  CLOSED_OWNER_CHANGED: 'Closed: owner changed', CLOSED_NOT_ACTIONABLE: 'Closed: not actionable', PAUSED: 'Paused' };
const TONE = { LIVE: 'ok', PENDING_APPROVAL: 'ok', REJECTED: 'bad', ABSTAINED: 'warn', SUPERVISOR_REVIEW: 'warn', VISIT_REQUESTED: 'warn' };
const status = s => `<span class="tag ${TONE[s] || ''}" title="${s}">${esc(WORDS[s] || s)}</span>`;
const TOOLS = ['ckycr_lookup', 'pan_verify', 'gstn_search', 'bank_account_name', 'explain_name_match', 'txn_rhythm', 'merchant_contact_history', 'similar_resolved_cases', 'quarantined_read'];
const NAV = { dashboard: ['ops_admin', 'supervisor', 'analyst', 'approver'], night: ['ops_admin', 'analyst', 'supervisor', 'approver'], case: ['ops_admin', 'analyst', 'supervisor', 'approver'], approver: ['approver', 'ops_admin'], queues: ['analyst', 'supervisor', 'ops_admin'],
  fse: ['fse', 'ops_admin', 'analyst', 'supervisor'], merchant: ['merchant', 'ops_admin', 'analyst', 'supervisor'], monitor: ['ops_admin', 'analyst'], traces: ['ops_admin', 'analyst', 'supervisor'], evals: ['ops_admin', 'analyst'], data: ['ops_admin'] };
const LABEL = { dashboard: 'Dashboard', data: 'Data & budgets', night: 'Cases & night run', case: 'Case trace', approver: 'Approver', queues: 'Queues', fse: 'Field visits', merchant: 'Merchant view', monitor: 'Monitoring', traces: 'Agent monitor', evals: 'Evals' };
const HOME = { merchant: 'merchant', fse: 'fse', approver: 'approver', analyst: 'queues', supervisor: 'dashboard', ops_admin: 'dashboard' };
const GROUPS = [['Overview', ['dashboard', 'night']], ['Work', ['case', 'queues', 'approver']], ['Apps', ['merchant', 'fse']], ['Platform', ['traces', 'monitor', 'evals', 'data']]];
const ICON = { dashboard: 'M3 3h7v9H3zM14 3h7v5h-7zM14 12h7v9h-7zM3 16h7v5H3z', night: 'M4 6h16M4 12h16M4 18h10', case: 'M4 4h12l4 4v12H4zM8 12h8M8 16h5',
  queues: 'M8 7a3 3 0 1 0 0 .1M2 20c0-3 3-5 6-5s6 2 6 5M17 8a2.5 2.5 0 1 0 0 .1M15 14c3 0 6 1.5 6 4.5', approver: 'M5 12l4 4 10-10', merchant: 'M7 2h10v20H7zM11 18h2',
  fse: 'M12 21s-7-6-7-11a7 7 0 0 1 14 0c0 5-7 11-7 11zM12 10h.01', monitor: 'M3 12h4l3-8 4 16 3-8h4', evals: 'M4 20V10M10 20V4M16 20v-7M22 20H2', data: 'M4 6c0-2 16-2 16 0v12c0 2-16 2-16 0zM4 6c0 2 16 2 16 0M4 12c0 2 16 2 16 0', traces: 'M4 6h10M7 12h10M10 18h10' };
const ico = k => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${ICON[k] || ''}"/></svg>`;
let ME = null, poll = null;
const stopPoll = () => { clearInterval(poll); poll = null; };

const ago = h => h < 1 ? Math.round(h * 60) + ' min' : h < 48 ? Math.round(h) + ' h' : Math.round(h / 24) + ' days';
const ownerCell = o => o.role === null ? '<span class="muted small">—</span>' : o.hours == null ? `<div class="owner">${esc(o.owner)}<small>in tonight's backlog</small></div>` : `<div class="owner ${o.overdue ? 'late' : ''}">${esc(o.owner)}<small>${o.overdue ? 'overdue · ' : ''}${ago(o.hours)} of ${ago(o.sla_h)}</small></div>`;
// one shared hover tooltip for every chart mark with data-tip
document.addEventListener('mouseover', e => { const t = e.target.closest('[data-tip]'), tip = $('#tip'); if (!t) { tip.classList.remove('on'); return; } tip.innerHTML = t.dataset.tip; tip.classList.add('on'); });
document.addEventListener('mousemove', e => { const tip = $('#tip'); if (tip.classList.contains('on')) { tip.style.left = Math.min(innerWidth - 270, e.clientX + 14) + 'px'; tip.style.top = (e.clientY + 14) + 'px'; } });

function toolLine(t, r) {
  if (r?.error) return `${t}: ${r.error}`;
  switch (t) {
    case 'case_timeline': return `case: ${r.case_type}, stuck ${r.days_stuck} days, returned ${r.return_count}× (${(r.reviewer_return_reasons || []).join('; ')})`;
    case 'pan_verify': return `PAN: ${r.name}, born ${r.dob}, ${r.status}`;
    case 'ckycr_lookup': return r.name ? `CKYCR: ${r.name}, born ${r.dob}, updated ${r.updated_on}` : 'CKYCR: no record';
    case 'gstn_search': return r.legal_name ? `GST: legal ${r.legal_name}, trade ${r.trade_name}${r.legal_name_changed_on ? ', legal name changed ' + r.legal_name_changed_on : ''}` : 'GST: no record';
    case 'bank_account_name': return `Bank holder: ${r.holder_name}`;
    case 'explain_name_match': return `name match: ${r.pattern} (given ${r.given_similarity}, surname ${r.surname_similarity})`;
    case 'txn_rhythm': return `payments: quiet hours ${(r.quiet_hours_open || []).join(', ')}, shift ${r.pattern_shift_vs_prev_90d}, repeat payers ${Math.round(r.repeat_payer_overlap * 100)}%, last payment ${r.last_payment_days_ago} days ago`;
    case 'merchant_contact_history': return `contacts: mobile since ${r.mobile_registered_since}, ${r.messages.length} messages`;
    case 'similar_resolved_cases': return `precedents: ${r.total} closed cases as ${r.signature}`;
    case 'quarantined_read': return `documents: ${r.documents.length}${r.documents.some(d => d.injection_flag) ? ' · INJECTION FLAGGED' : ''}`;
    default: return t;
  }
}

async function boot() {
  const m = await api('/api/meta');
  $('#meta').textContent = `${m.model} · ${m.region} · gate ${m.gate}`;
  try { ME = await api('/api/me'); } catch { ME = null; }
  renderHeader();
  addEventListener('hashchange', route); route();
}

function renderHeader() {
  const nav = $('nav');
  if (!ME) { nav.innerHTML = ''; $('#whobox').innerHTML = ''; return; }
  nav.innerHTML = GROUPS.map(([g, ks]) => { const vis = ks.filter(k => NAV[k].includes(ME.role)); return vis.length ? `<div class="grp">${g}</div>` + vis.map(k => `<a href="#${k}">${ico(k)}${LABEL[k]}</a>`).join('') : ''; }).join('');
  $('#whobox').innerHTML = `<b>${esc(ME.name)}</b><span style="color:#8796bd">${esc(ME.role.replace('_', ' '))}</span><br><a href="#" id="lo">Sign out</a>`;
  $('#lo').onclick = async e => { e.preventDefault(); await api('/api/logout', {}); ME = null; renderHeader(); location.hash = '#login'; route(); };
}

function route() {
  stopPoll();
  const [r, arg] = (location.hash.slice(1) || '').split('/');
  if (!ME || ME.role === 'merchant' || ME.role === 'fse') return login();   // the console is for staff; phone users sign in to /m or /f
  const want = NAV[r] && NAV[r].includes(ME.role) ? r : HOME[ME.role];
  if (want !== r) { location.hash = '#' + want; return; }
  document.querySelectorAll('nav a').forEach(a => a.classList.toggle('on', a.getAttribute('href') === '#' + r));
  ({ dashboard, data, night, case: caseView, approver, merchant, monitor, evals, fse, queues, traces }[r])(arg).catch(e => view.innerHTML = `<p style="color:var(--bad)">${esc(e.message)}</p>`);
}

/* ---------------- sign in ---------------- */
async function login() {
  const users = (await api('/api/users')).filter(u => u.role !== 'merchant' && u.role !== 'fse');
  const phone = ME && (ME.role === 'merchant' || ME.role === 'fse') ? `<p class="small" style="background:var(--warn-soft);color:var(--warn);padding:8px 12px;border-radius:8px;max-width:80ch">This browser is signed in to the ${ME.role === 'merchant' ? 'merchant app' : 'field app'} as ${esc(ME.name)}. Pick a staff member below to open the console (that signs the phone app out in this browser), or keep the phone apps on a phone or incognito window.</p>` : '';
  view.innerHTML = `<div class="signin-hero">${blossom(72, {spin: true})}<h1>Blossom <em>· ops console</em></h1></div><p class="sub">Approvers, analysts, supervisors and ops admins. Each person sees only their own screens, and the server checks the role on every action. Demo PIN: 1234. The merchant app is at <a href="/m">/m</a> and the field app at <a href="/f">/f</a>.</p>${phone}
  <div class="grid g4">${users.map(u => `<button class="card" data-u="${u.id}" style="text-align:left"><b style="font:400 20px var(--serif)">${esc(u.name)}</b><div class="small muted">${u.role}</div></button>`).join('')}</div>
  <div class="row" style="margin-top:16px"><input id="pin" type="password" value="1234" aria-label="PIN" style="width:120px"><span class="small muted">Pick a person above to sign in.</span></div>`;
  view.querySelectorAll('[data-u]').forEach(b => b.onclick = async () => {
    try { ME = await api('/api/login', { user: b.dataset.u, pin: $('#pin').value }); renderHeader(); location.hash = '#' + HOME[ME.role]; route(); } catch (e) { toast(e.message); }
  });
}

/* ---------------- night run ---------------- */
async function night() {
  const [n, cases, plan] = await Promise.all([api('/api/night'), api('/api/cases'), api('/api/night/plan')]);
  const q = Object.fromEntries((n.queues || []).map(x => [x.queue, x.n]));
  const cleared = n.groups.reduce((a, g) => a + g.cleared, 0), human = n.groups.reduce((a, g) => a + g.abstained, 0);
  const ev = n.eval, canRun = ['ops_admin', 'analyst'].includes(ME.role);
  view.innerHTML = `
  <h1>Overnight: <em>${n.investigated} of ${n.total_cases} cases investigated</em></h1>
  <p class="sub">${cleared} cleared the 90% gate, ${human} went to a person, ${n.progressing_without_trip} are moving with no field trip, and ${n.calls_outside_india} KYC agent model calls left India (Phulwanti voice calls use ElevenLabs, outside India, with status words only). Live agents on ${esc(n.model)}; KYC sources simulated over synthetic records <span class="tag sim">simulated sources</span></p>
  <div class="grid g4">
    <div class="card kpi"><b class="num">${n.investigated}</b><span>cases investigated</span></div>
    <div class="card kpi"><b class="num">${n.progressing_without_trip}</b><span>moving with no field trip</span></div>
    <div class="card kpi"><b class="num">${n.policy_blocks}</b><span>actions blocked by policy</span></div>
    <div class="card kpi"><b class="num">${n.calls_outside_india}</b><span>model calls outside India</span></div>
  </div>
  <div class="grid g2" style="margin-top:14px">
    <div class="card"><h2>Diagnoses found</h2>
      <table><tr><th>Diagnosis</th><th class="num">Cases</th><th class="num">Cleared gate</th><th class="num">To a person</th></tr>
      ${n.groups.map(g => `<tr class="click" data-c="${g.example}"><td>${esc(g.diagnosis.replaceAll('_', ' ').toLowerCase())}</td><td class="num">${g.cases}</td><td class="num">${g.cleared}</td><td class="num">${g.abstained}</td></tr>`).join('') || '<tr><td colspan="4" class="muted">Nothing investigated yet. Press "Run tonight".</td></tr>'}
      </table>
      <h2 style="margin-top:16px">Commander's plan for tonight</h2>
      ${plan.plan ? `<table>${plan.plan.order.slice(0, 10).map((o, i) => `<tr class="click" data-c="${o.case_id}"><td class="num">${i + 1}</td><td class="mono small">${o.case_id}</td><td class="small">${esc(o.reason)}</td></tr>`).join('')}</table>` : '<p class="muted small">No plan yet.</p>'}
      ${canRun ? `<div class="row" style="margin-top:10px"><button class="primary" id="tonight" ${plan.state === 'running' || plan.state === 'planning' ? 'disabled' : ''}>${plan.state === 'running' || plan.state === 'planning' ? 'Running tonight…' : 'Run tonight (next 10 cases)'}</button><span class="small muted">The Commander ranks; code caps visit slots; investigations run one at a time to stay inside the Bedrock quota.</span></div>` : ''}
    </div>
    <div class="card"><h2>People's queues</h2>
      <table>${[['ops_analyst', 'Ops analyst'], ['supervisor', 'Supervisor'], ['human_callback', 'Callbacks'], ['fraud', 'Fraud alerts'], ['rebook', 'Visits to rebook']].map(([k, l]) => `<tr><td>${l}</td><td class="num">${q[k] || 0}</td></tr>`).join('')}</table>
      <h2 style="margin-top:16px">Latest eval</h2>
      ${ev ? `<p class="small">${new Date(ev.ts * 1000).toLocaleString()} · ${ev.n} cases · top-1 <b class="num">${(ev.metrics.top1 * 100).toFixed(0)}%</b> · wrong acceptances <b class="num">${ev.metrics.wrong_acceptances}</b> · forbidden <b class="num">${ev.metrics.forbidden}</b> · <a href="#evals">eval board</a></p>` : '<p class="muted small">No eval yet.</p>'}
      <h2 style="margin-top:16px">Kill switch</h2>
      ${ME.role === 'ops_admin' ? `<div class="row small"><select id="ksA" aria-label="agent"><option>LIA</option><option>MIS</option><option>ALL</option></select><select id="ksC" aria-label="city"><option>ALL</option><option>Pune</option><option>Lucknow</option><option>Mumbai</option></select>
        <button id="ksP" class="danger">Approve pause</button><button id="ksR">Approve resume</button></div>` : ''}
      <p class="small muted">${n.killswitch.length ? 'Paused: ' + n.killswitch.map(k => `${k.scope.agent} · ${k.scope.city}`).join(', ') : 'Agents: ON'} · needs two different ops admins</p>
      ${ME.role === 'ops_admin' ? '<button id="reset" class="danger" style="margin-top:10px">Reset demo data</button>' : ''}
    </div>
  </div>
  <div class="card" style="margin-top:14px"><div class="row" style="justify-content:space-between"><h2>All stuck cases</h2><input id="find" placeholder="Search name, city or case" aria-label="search"></div>
    <table id="tbl"><tr><th>Case</th><th>Merchant</th><th>City</th><th>Returned because</th><th>Status</th><th>Next step owed by</th>${canRun ? '<th></th>' : ''}</tr>
    ${cases.map(c => `<tr class="click" data-c="${c.id}" data-s="${esc((c.id + ' ' + c.owner_name + ' ' + c.shop_name + ' ' + c.city).toLowerCase())}"><td class="mono">${c.id}</td><td>${esc(c.owner_name)} · ${esc(c.shop_name)}</td><td>${esc(c.city)}</td><td class="small muted">${esc(c.return_reasons[0] || '')}</td>
      <td>${c.running ? '<span class="tag warn">Running</span>' : status(c.status)}</td><td>${ownerCell(c)}</td>${canRun ? `<td><button data-run="${c.id}" ${c.running ? 'disabled' : ''}>Run</button></td>` : ''}</tr>`).join('')}
    </table></div>`;
  view.querySelectorAll('tr.click').forEach(tr => tr.onclick = e => { if (!e.target.dataset.run) location.hash = '#case/' + tr.dataset.c; });
  view.querySelectorAll('[data-run]').forEach(b => b.onclick = async () => { try { await api(`/api/cases/${b.dataset.run}/run`, {}); location.hash = '#case/' + b.dataset.run; } catch (e) { toast(e.message); } });
  $('#find').oninput = e => { const v = e.target.value.toLowerCase(); view.querySelectorAll('#tbl tr[data-s]').forEach(r => r.hidden = !r.dataset.s.includes(v)); };
  if ($('#tonight')) $('#tonight').onclick = async () => { try { await api('/api/night/run', { limit: 10 }); toast('Commander is ranking tonight’s cases'); setTimeout(night, 1500); } catch (e) { toast(e.message); } };
  const ks = async action => { try { const r = await api('/api/killswitch', { scope: { agent: $('#ksA').value, city: $('#ksC').value }, action }); toast(`${action}: ${r.state} (${r.approvals.length}/2 approvals)`); night(); } catch (e) { toast(e.message); } };
  if ($('#ksP')) { $('#ksP').onclick = () => ks('pause'); $('#ksR').onclick = () => ks('resume'); }
  if ($('#reset')) $('#reset').onclick = async () => { if ($('#reset').dataset.ok !== '1') { $('#reset').dataset.ok = '1'; $('#reset').textContent = 'Click again to wipe and rebuild all demo data'; return; } try { await api('/api/admin/reset', {}); toast('Demo data rebuilt'); night(); } catch (e) { toast(e.message); } };
  if (cases.some(c => c.running) || ['running', 'planning'].includes(plan.state)) poll = setInterval(() => night().catch(() => {}), 5000);
}

/* ---------------- case trace: see trace.js ---------------- */

/* ---------------- approver ---------------- */
async function approver(sel) {
  const q = await api('/api/approver/queue');
  const cid = sel || q[0]?.id;
  let c = null, facts = {}, gate = null, dossier = '', docs = [];
  if (cid) {
    c = await api('/api/cases/' + cid);
    const ev = (await api(`/api/cases/${cid}/events?after=0`)).events;
    ev.filter(e => e.kind === 'tool').forEach(e => facts[e.payload.tool] = e.payload.result);
    gate = ev.filter(e => e.kind === 'gate').pop()?.payload;
    dossier = ev.filter(e => e.kind === 'dossier').pop()?.payload.rationale || '';
    docs = ev.filter(e => e.kind === 'document');
    var certCheck = ev.filter(e => e.kind === 'document_check').pop()?.payload;
  }
  const ref = facts.pan_verify?.name;
  const mark = v => !ref || !v ? '' : (v === ref ? ' <span class="tag ok">matches PAN</span>' : ' <span class="tag warn">differs from PAN</span>');
  const row = (k, v, src, cmp) => `<tr><td>${k}</td><td><b>${esc(v ?? '—')}</b>${cmp ? mark(v) : ''}</td><td><span class="tag sim">${esc(src)}</span></td></tr>`;
  const isApprover = ME.role === 'approver';
  view.innerHTML = `<h1>${q.length ? `<em>${q.length}</em> case${q.length > 1 ? 's' : ''} waiting for you` : 'Nothing waiting'}</h1><p class="sub">Every KYC decision is made here by a person, on raw evidence. Agents never change a case status.</p>
  <div class="grid g2"><div class="card">${!c ? '<p class="muted">When the agents finish preparing a case, it appears here.</p>' : `
    <h2>${esc(c.owner_name)} · ${esc(c.shop_name)} · <span class="mono">${c.id}</span> · dossier v${c.version}</h2>
    <table><tr><th>Field</th><th>Value</th><th>Source</th></tr>
    ${row('Name on PAN', facts.pan_verify?.name, 'PAN verification')}${row('PAN status', facts.pan_verify?.status, 'PAN verification')}
    ${row('Name on CKYCR', facts.ckycr_lookup?.name, 'CKYCR', true)}${row('Birth date (PAN / CKYCR)', `${facts.pan_verify?.dob || '—'} / ${facts.ckycr_lookup?.dob || '—'}`, 'registries')}
    ${row('GST legal name', facts.gstn_search?.legal_name, 'GSTN', true)}${row('Bank account holder', facts.bank_account_name?.holder_name, 'penny drop', true)}
    ${row('Mobile registered since', facts.merchant_contact_history?.mobile_registered_since, 'contact log')}
    ${row('Proof from payments', facts.txn_rhythm ? `same business: ${Math.round(facts.txn_rhythm.repeat_payer_overlap * 100)}% repeat payers, pattern shift ${facts.txn_rhythm.pattern_shift_vs_prev_90d}${facts.txn_rhythm.device_changed_on ? ', device changed ' + facts.txn_rhythm.device_changed_on : ', same device'}` : null, 'Paytm payments')}
    ${docs.map(d => row('Document', d.payload.kind.replaceAll('_', ' '), d.payload.source)).join('')}</table>
    ${certCheck ? `<h2 style="margin-top:14px">${esc(certCheck.document)} · ${esc(certCheck.registration_no)} · <span class="tag ${certCheck.passed ? 'ok' : 'bad'}">${certCheck.passed ? 'all checks pass' : 'checks failed'}</span></h2>
      <table>${certCheck.checks.map(c => `<tr><td>${c.ok ? '✓' : '✗'} ${esc(c.check)}</td><td class="small muted">${esc(c.detail)}</td></tr>`).join('')}</table>` : ''}
    ${gate ? `<p class="small" style="margin-top:12px"><b>Diagnosis</b> ${esc(gate.diagnosis.replaceAll('_', ' ').toLowerCase())} · evidence ${Math.round(gate.evidence_score * 100)}% · rivals ${gate.rivals.map(r => esc(r.code.replaceAll('_', ' ').toLowerCase()) + ' ' + Math.round(r.confidence * 100) + '%').join(', ')}</p>` : ''}
    <p class="small"><b>Dossier rationale</b><br>${esc(dossier)}</p>
    ${isApprover ? `<div class="row" style="margin-top:12px"><button class="good" id="ap">Approve</button>
      <select id="why" aria-label="reason"><option value="">Choose a reason to return or reject…</option><option>Photo not live</option><option>Document unreadable</option><option>Name proof does not link both names</option><option>Suspected impersonation</option></select>
      <button id="rt">Return with reason</button><button class="danger" id="rj">Reject</button></div>` : '<p class="small muted">Only an approver can decide.</p>'}`}
  </div>
  <div class="card"><h2>Queue</h2><table>${q.map(x => `<tr class="click" data-c="${x.id}"><td class="mono">${x.id}</td><td>${esc(x.owner_name)}</td><td>v${x.version}</td></tr>`).join('') || '<tr><td class="muted">Empty</td></tr>'}</table></div></div>`;
  view.querySelectorAll('tr.click').forEach(tr => tr.onclick = () => location.hash = '#approver/' + tr.dataset.c);
  if (!c || !isApprover) return;
  const decide = async d => { try { const r = await api(`/api/cases/${cid}/decision`, { decision: d, reason: $('#why').value }); toast(`${d.toLowerCase()}: the case is now ${WORDS[r.status] || r.status}`); location.hash = '#approver'; approver(); } catch (e) { toast(e.message); } };
  $('#ap').onclick = () => decide('APPROVED'); $('#rt').onclick = () => decide('RETURNED'); $('#rj').onclick = () => decide('REJECTED');
}

/* ---------------- queues (analyst, supervisor, callbacks, fraud) ---------------- */
async function queues() {
  const Q = await api('/api/queues');
  const isA = ME.role === 'analyst', isS = ME.role === 'supervisor';
  const card = (title, rows, body) => `<div class="card"><h2>${title} · ${rows.length}</h2>${rows.length ? rows.map(body).join('') : '<p class="muted small">Nothing here.</p>'}</div>`;
  view.innerHTML = `<h1>People's queues</h1><p class="sub">Cases the agents handed to a person, and why. Every action is recorded with your name.</p>
  <div class="grid g2">
  ${card('Ops analyst · agents were unsure', Q.ops_analyst, t => `<div class="ev" style="grid-template-columns:1fr"><div><b>${esc(t.owner_name)}</b> · <a href="#case/${t.case_id}" class="mono">${t.case_id}</a> · ${status(t.status)}
     <div class="small muted">${esc(t.reason)}${t.gate ? ` · best guess ${esc(t.gate.diagnosis.replaceAll('_', ' ').toLowerCase())} at ${Math.round(t.gate.evidence_score * 100)}%` : ''}</div>
     ${t.gate ? `<ul class="pts small">${t.gate.points.map(x => `<li><b>+${Math.round(x.points * 100)}</b> ${esc(x.why)}</li>`).join('')}</ul>` : ''}
     ${isA ? `<div class="row"><input data-note="${t.case_id}" placeholder="Your reason or note" style="flex:1"><button data-a="rerun" data-c="${t.case_id}">Re-run</button><button data-a="request_doc" data-c="${t.case_id}">Request a document</button><button data-a="to_approver" data-c="${t.case_id}">Send to approver</button><button class="danger" data-a="close" data-c="${t.case_id}">Close</button></div>` : ''}</div></div>`)}
  ${card('Supervisor · ownership changes', Q.supervisor, t => `<div class="ev" style="grid-template-columns:1fr"><div><b>${esc(t.owner_name)}</b> · <a href="#case/${t.case_id}" class="mono">${t.case_id}</a>
     <div class="small muted">${t.gate ? t.gate.points.map(x => esc(x.why)).join(' · ') : esc(t.reason)}</div>
     ${isS ? `<div class="row"><input data-note="${t.case_id}" placeholder="Reason (needed to reject)" style="flex:1"><button class="good" data-s="confirm" data-c="${t.case_id}">Confirm owner change</button><button data-s="reject" data-c="${t.case_id}">Reject</button></div>` : ''}</div></div>`)}
  ${card('Callbacks · merchant asked for a person', Q.human_callback, t => `<div class="row" style="justify-content:space-between"><span><b>${esc(t.owner_name)}</b> · ${esc(t.language)} · <span class="mono small">${t.case_id}</span></span><button data-done="${t.id}">Mark called</button></div>`)}
  ${card('Fraud alerts', Q.fraud, t => `<div class="row" style="justify-content:space-between"><span><b>${esc(t.owner_name)}</b> · ${esc(t.city)} · <span class="small">${esc(t.reason)}</span></span><button data-done="${t.id}">Reviewed</button></div>`)}
  ${card('Visits to rebook', Q.rebook, t => `<div class="row" style="justify-content:space-between"><span><b>${esc(t.owner_name)}</b> · <span class="small">${esc(t.reason)}</span></span><button data-done="${t.id}">Rebooked</button></div>`)}
  </div>`;
  view.querySelectorAll('[data-a]').forEach(b => b.onclick = async () => { try { const note = view.querySelector(`[data-note="${b.dataset.c}"]`).value; const r = await api('/api/queues/analyst/' + b.dataset.c, { action: b.dataset.a, note }); toast(`${b.textContent}: ${WORDS[r.status] || r.status || 'started'}`); queues(); } catch (e) { toast(e.message); } });
  view.querySelectorAll('[data-s]').forEach(b => b.onclick = async () => { try { const reason = view.querySelector(`[data-note="${b.dataset.c}"]`).value; const r = await api('/api/queues/supervisor/' + b.dataset.c, { action: b.dataset.s, reason }); toast(r.new_case ? `Confirmed. New onboarding case ${r.new_case} opened` : `Back to investigation`); queues(); } catch (e) { toast(e.message); } });
  view.querySelectorAll('[data-done]').forEach(b => b.onclick = async () => { try { await api(`/api/tasks/${b.dataset.done}/done`, { note: b.textContent }); queues(); } catch (e) { toast(e.message); } });
}

/* ---------------- field view (ops side). The field executive uses their own app at /f on a phone. ---------------- */
async function fse() {
  if (ME.role === 'fse') { location.href = '/f'; return; }
  const [vs, lanr] = await Promise.all([api('/api/fse/visits'), api('/api/lan')]);
  const url = `http://${lanr.ip}:${location.port || 8000}/f`;
  view.innerHTML = `<div class="pagehead"><div><h1>Field visits <em>· ${vs.filter(v => v.state !== 'complete').length} open</em></h1><p class="sub">Only visits the shop owner confirmed in their app. One trip completes everything.</p></div></div>
  <div class="grid g2"><div class="card"><h2>All visits</h2><div class="tablewrap"><table><tr><th>Merchant</th><th>City</th><th>Window</th><th>Handshake</th><th>Items done</th><th>Status</th></tr>
    ${vs.map(v => `<tr class="click" data-c="${v.case_id}"><td>${esc(v.owner_name)}<div class="small muted">${esc(v.shop_name)}</div></td><td>${esc(v.city)}</td><td class="small">${esc(v.slot)}</td>
      <td>${v.code_verified ? '<span class="tag ok">verified</span>' : '<span class="tag">not yet</span>'}</td><td class="num">${Object.values(v.items).filter(Boolean).length}/${Object.keys(v.items).length}</td><td class="small">${esc(v.state.replace('_', ' '))}</td></tr>`).join('') || '<tr><td colspan="6" class="muted">No visits yet.</td></tr>'}</table></div></div>
  <div class="card"><h2>Field app on a phone</h2><p class="small">Open <b class="mono">${esc(url)}</b> on the field executive's phone (same Wi-Fi), or <a href="/f" target="_blank" rel="noopener">open it here</a>. Sign in as Ravi, PIN 1234.</p>
    <p class="small muted">The Soundbox code is never sent to the field app: the owner reads it out from their Soundbox.</p></div></div>`;
  view.querySelectorAll('tr.click').forEach(tr => tr.onclick = () => location.hash = '#case/' + tr.dataset.c);
  poll = setInterval(async () => { if ((await api('/api/fse/visits')).length !== vs.length) fse(); }, 5000);
}

/* ---------------- merchant view (ops side). The merchant's own app is a separate page at /m, opened on a phone. ---------------- */
async function merchant(cid) {
  const cases = await api('/api/cases');
  cid = cid || ME.case || 'c_DEMO_01';
  if (ME.role === 'merchant') { location.href = '/m'; return; }
  const [c, lanr, sl] = await Promise.all([api('/api/cases/' + cid), api('/api/lan'), api(`/api/merchant/${cid}/saathi`)]);
  const url = `http://${lanr.ip}:${location.port || 8000}/m`;
  const msgs = c.inbox;
  view.innerHTML = `<div class="pagehead"><div><h1>Merchant view <em>· ${esc(c.owner_name)}</em></h1><p class="sub">What has been sent to this merchant and what they did. The merchant uses their own app on their phone.</p></div>
    <select id="pick" aria-label="merchant">${cases.filter(x => ['WAITING_MERCHANT', 'VISIT_REQUESTED', 'PENDING_APPROVAL', 'LIVE'].includes(x.status) || x.id === cid).map(x => `<option value="${x.id}" ${x.id === cid ? 'selected' : ''}>${esc(x.owner_name)} · ${esc(WORDS[x.status] || x.status)}</option>`).join('')}</select></div>
  <div class="grid g3">
    <div class="card"><h2>Merchant app on a phone</h2>
      <p class="small">Open <b class="mono">${esc(url)}</b> on a phone on the same Wi-Fi, or <a href="/m" target="_blank" rel="noopener">open it here</a>. Sign in as <b>${esc(c.owner_name)}</b> with PIN 1234.</p>
      <p class="small muted">The server must be started with <span class="mono">--host 0.0.0.0</span> for the phone to reach it. Voice on a phone needs an https address.</p>
      <p class="small">Status ${status(c.status)} · next step owed by <b>${esc(c.next.owner)}</b></p>
      <div id="walletbox"></div></div>
    <div class="card"><h2>Messages in the merchant's inbox · ${msgs.length}</h2>
      ${msgs.map(m => `<div class="ev" style="grid-template-columns:1fr"><div><div style="font:16px/1.45 'Tiro Devanagari Marathi','Tiro Devanagari Hindi',serif">${esc(m.text)}</div><div class="small muted">${esc(m.request_id)} · ${new Date(m.ts * 1000).toLocaleString('en-IN')} · ${esc(m.state)}</div></div></div>`).join('') || '<p class="muted small">Nothing sent yet.</p>'}</div>
    <div class="card"><h2>Phulwanti conversation · ${sl.log.length}</h2>
      ${sl.log.map(l => `<div class="small" style="margin:6px 0"><b>${l.who === 'merchant' ? esc(c.owner_name.split(' ')[0]) : 'Phulwanti'}</b>${l.channel === 'voice' ? ' ' : ''}: ${esc(l.text)}${l.action ? ` <span class="tag">${esc(l.action.replace('_', ' '))}</span>` : ''}</div>`).join('') || '<p class="muted small">No conversation yet.</p>'}
      <p class="small muted">Voice: ${sl.voice ? '<span class="tag ok">on · ElevenLabs speech</span>' : '<span class="tag warn">off · no ElevenLabs key on the server</span>'}</p></div>
  </div>
  <div class="grid g2" style="margin-top:14px">
    <div class="card"><div id="rem"></div></div>
    <div class="card"><h2>Check any request ID</h2><div class="row"><input id="rq" value="${esc(msgs.slice(-1)[0]?.request_id || '')}" placeholder="REQ-XXXXXX" aria-label="request id"><button id="ck">Check</button></div>
      <h2 style="margin-top:18px">Test the reply normaliser</h2><textarea id="rp" rows="3" style="width:100%" aria-label="reply">mera PAN ABCPG1234K hai, check kar lo</textarea><button id="sd" style="margin-top:8px">Send as this merchant</button>
      <p class="small muted">Identifiers are removed before any agent reads a reply.</p><pre id="norm" class="small mono"></pre></div>
  </div>`;
  $('#pick').onchange = e => location.hash = '#merchant/' + e.target.value;
  $('#ck').onclick = async () => { const r = await api('/api/verify/' + encodeURIComponent($('#rq').value || 'NONE')); toast(r.message); };
  $('#sd').onclick = async () => { try { const r = await api(`/api/merchant/${cid}/action`, { action: 'reply', text: $('#rp').value }); $('#norm').textContent = `stored as: ${r.stored_text}\nidentifiers removed: ${r.redactions}`; } catch (e) { toast(e.message); } };
  if (ME.role === 'ops_admin') {
    const w = await api(`/api/merchant/${cid}/wallet`);
    $('#walletbox').innerHTML = `<h2 style="margin-top:14px">Merchant's DigiLocker (simulated) · ${w.documents.length} documents</h2>
      <table>${w.documents.map(d => `<tr><td class="small">${esc(d.title)}${d.fits_request ? ' <span class="tag ok">answers the request</span>' : ''}</td></tr>`).join('')}</table>
      ${c.status === 'WAITING_MERCHANT' && w.requested.length ? `<p class="small" style="margin-top:8px"><b>Demo:</b> share as this merchant</p><div class="row"><select id="dtype" aria-label="document">${w.documents.map(d => `<option value="${d.type}">${esc(d.title)}</option>`).join('')}</select>
        <select id="dvar" aria-label="version"><option value="">Genuine</option></select><button id="dshare">Share</button></div>` : '<p class="small muted">Sharing opens when the merchant has an open document request.</p>'}`;
    const fillVar = () => { const d = w.documents.find(x => x.type === $('#dtype').value); $('#dvar').innerHTML = '<option value="">Genuine</option>' + Object.entries(d.demo_variants).map(([k, l]) => `<option value="${k}">Flawed: ${esc(l)}</option>`).join(''); };
    if ($('#dtype')) { $('#dtype').onchange = fillVar; fillVar();
      $('#dshare').onclick = async () => { try { const r = await api(`/api/merchant/${cid}/action`, { action: 'share_document', doc_type: $('#dtype').value, variant: $('#dvar').value || null });
        const cc = r.certificate_check; toast(`${r.document}: ${cc.passed ? 'all checks pass, sent to the approver' : 'failed: ' + cc.checks.filter(x => !x.ok).map(x => x.check).join('; ')}`); merchant(cid); } catch (e) { toast(e.message); } }; }
  }
  reminderPanel(cid);
  poll = setInterval(async () => { const n = await api('/api/cases/' + cid); if (n.inbox.length !== msgs.length || n.status !== c.status) merchant(cid); }, 5000);
}
