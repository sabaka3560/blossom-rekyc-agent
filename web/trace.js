// Case trace: a visual reading of one stuck file. Header -> journey -> evidence score -> evidence board -> timeline -> outcome.
// Replaces the old caseView in app.js (this file loads after it and redefines the function).

const AGENT = { INV: ['Investigator', '#2f6fd6'], PLN: ['Planner', '#7a5af5'], LIA: ['Liaison', '#0f9d8a'], MIS: ['Mission', '#d98a00'], DOS: ['Dossier', '#56607a'],
  GATE: ['Evidence gate', '#c27a00'], CODE: ['Code check', '#c27a00'], POLICY: ['Policy', '#d03b3b'], HUMAN: ['Person', '#141a26'], MERCHANT: ['Merchant', '#0b7a55'],
  SYSTEM: ['System', '#8a93a5'], FSE: ['Field executive', '#d98a00'], workflow: ['Workflow', '#8a93a5'], merchant: ['Merchant', '#0b7a55'] };
const SRC = { pan_verify: ['Government registries', 'PAN'], ckycr_lookup: ['Government registries', 'CKYCR'], gstn_search: ['Government registries', 'GST'],
  bank_account_name: ['Government registries', 'Bank (penny drop)'], txn_rhythm: ["Paytm's own data", 'Payments'], merchant_contact_history: ["Paytm's own data", 'Contact history'],
  similar_resolved_cases: ["Paytm's own data", 'Past cases'], case_timeline: ['The case', 'Reviewer notes'], quarantined_read: ['Documents', 'Uploaded documents'], explain_name_match: ['Name check', 'Name match'] };
const SEGC = ['#2f6fd6', '#0f9d8a', '#7a5af5', '#d98a00', '#d0457a', '#56607a'];
const ICON_P = { reg: 'M3 10l9-6 9 6M5 10v8M9 10v8M15 10v8M19 10v8M3 20h18', pay: 'M3 7h18v10H3zM7 12h.01M12 9a3 3 0 1 0 .1 0', doc: 'M6 3h9l3 3v15H6zM9 12h6M9 16h4',
  case: 'M4 4h12l4 4v12H4zM8 12h8', name: 'M4 7h16M4 12h10M4 17h7' };
const icon = k => `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${ICON_P[k]}"/></svg>`;
const rel = (ts, t0) => { const s = Math.max(0, Math.round(ts - t0)); return s < 60 ? `+${s}s` : `+${Math.floor(s / 60)}m ${s % 60}s`; };
const initialsOf = n => (n || '').split(' ').map(w => w[0]).slice(0, 2).join('').toUpperCase();

function nameDiff(a, b) {
  const A = (a || '').toUpperCase().split(/\s+/), B = (b || '').toUpperCase().split(/\s+/);
  const mark = (x, other) => x.map(w => other.includes(w) ? `<span>${esc(w)}</span>` : `<mark>${esc(w)}</mark>`).join(' ');
  return `<div class="ndiff"><div><small>PAN</small>${mark(A, B)}</div><div><small>Bank / GST</small>${mark(B, A)}</div></div>`;
}

function finding(tool, r) {
  if (!r || r.error) return { ok: null, text: r && r.error ? r.error : 'no data' };
  switch (tool) {
    case 'pan_verify': return { ok: r.status === 'operative', text: `${r.name} · born ${r.dob} · ${r.status}` };
    case 'ckycr_lookup': return r.name ? { ok: true, text: `${r.name} · born ${r.dob} · updated ${r.updated_on}` } : { ok: null, text: 'no CKYCR record' };
    case 'gstn_search': return r.legal_name ? { ok: !r.legal_name_changed_on, text: `legal ${r.legal_name} · trade ${r.trade_name}${r.legal_name_changed_on ? ' · legal name changed ' + r.legal_name_changed_on : ''}` } : { ok: null, text: 'no GST record' };
    case 'bank_account_name': return { ok: true, text: `holder ${r.holder_name}` };
    case 'txn_rhythm': return { ok: r.repeat_payer_overlap >= .4 && r.pattern_shift_vs_prev_90d <= .3, text: `last payment ${r.last_payment_days_ago} days ago · ${Math.round(r.repeat_payer_overlap * 100)}% repeat payers · shift ${r.pattern_shift_vs_prev_90d}${r.device_changed_on ? ' · new device ' + r.device_changed_on : ''}` };
    case 'merchant_contact_history': return { ok: true, text: `mobile since ${r.mobile_registered_since} · ${r.messages.length} messages, ${r.messages.filter(m => m.direction === 'in').length} replies` };
    case 'similar_resolved_cases': return { ok: true, text: `${r.total} closed cases looked like ${String(r.signature).replaceAll('_', ' ').toLowerCase()}` };
    case 'case_timeline': return { ok: null, text: `${(r.reviewer_return_reasons || []).join('; ')} · stuck ${r.days_stuck} days` };
    case 'quarantined_read': return { ok: !r.documents.some(d => d.injection_flag), text: `${r.documents.length} document(s)${r.documents.some(d => d.injection_flag) ? ' · hidden instructions removed' : ''}` };
    case 'explain_name_match': return { ok: ['same_tokens', 'initials'].includes(r.pattern) ? true : r.pattern === 'given_name_differs' ? false : null, text: `pattern: ${String(r.pattern).replaceAll('_', ' ')}${r.pattern === 'surname_differs' ? ' (expected after a marriage; the certificate decides)' : ''}` };
    default: return { ok: null, text: tool };
  }
}

function timelineLine(e) {
  const p = e.payload;
  switch (e.kind) {
    case 'status': return [`Status: ${esc(WORDS[p.from] || p.from)} → <b>${esc(WORDS[p.to] || p.to)}</b>`];
    case 'span': return [`<b>${esc(p.name)}</b> finished in ${p.secs}s${p.tool_calls ? ` · ${p.tool_calls} checks` : ''}${p.route ? ` · route ${p.route.map(x => x.replaceAll('_', ' ').toLowerCase()).join(' → ')}` : ''}${p.template ? ` · ${p.template.replaceAll('_', ' ').toLowerCase()} (${p.language})` : ''}`, p.cost_inr != null ? `₹${p.cost_inr}` : ''];
    case 'gate': return [`Evidence scored <b>${Math.round(p.evidence_score * 100)}%</b> for ${esc(p.diagnosis.replaceAll('_', ' ').toLowerCase())} · ${p.proceed ? 'cleared the 90% gate' : 'sent to a person'}`];
    case 'message': return [`Message sent to the merchant's app · ${esc(p.request_id)}`];
    case 'blocked': return [`<b class="bad">Blocked</b> · ${esc(p.what)}: ${esc(p.reason || (p.forbidden_steps || []).join(', '))}`];
    case 'deferred': return [`Held for contact hours until ${esc(p.planned_for)}`];
    case 'escalated': return [`<b class="bad">Escalated</b> to ${esc(p.to)} · ${esc(p.reason)}`];
    case 'dossier': return ['Dossier written for the approver'];
    case 'mission': return [`Visit brief for ${esc(p.window)} · ${p.items.length} items`];
    case 'document': return [`Merchant shared ${esc(String(p.kind).replaceAll('_', ' '))}${p.demo_variant ? ' (demo flaw)' : ''}`];
    case 'document_check': return [`${esc(p.document)}: ${p.passed ? `<b class="ok">all ${p.checks.length} checks pass</b>` : `<b class="bad">${p.checks.filter(c => !c.ok).length} check(s) failed</b>`}`];
    case 'decision': case 'analyst': case 'supervisor': return [`<b>${esc(p.decision || p.action)}</b> by ${esc(p.actor)}${p.reason || p.note ? ' · ' + esc(p.reason || p.note) : ''}`];
    case 'saathi': return [`Phulwanti (${esc(p.channel)}) heard “${esc(p.heard)}” → ${esc(String(p.action).replaceAll('_', ' '))}`];
    case 'reminder': return [`Reminder #${p.attempt}: ${esc(p.result)} · ${esc(p.reason)}`];
    case 'retry': return [`Retrying ${esc(p.step)} (attempt ${p.attempt})`];
    case 'recovered': return [`Recovered → ${esc(WORDS[p.to] || p.to)} · ${esc(p.why)}`];
    case 'pan_reverify': return [`PAN re-checked (${esc(p.trigger)}): ${esc(p.status)}`];
    case 'error': return [`<b class="bad">Run stopped</b> · ${esc(String(p.error).slice(0, 120))}`];
    case 'done': return ['Run finished'];
    case 'call': return [p.phase === 'start' ? 'Phulwanti call started' : `Phulwanti call ended · ${p.lines} lines`];
    case 'checkin': case 'handshake': case 'capture': case 'visit': case 'otp': case 'visit_confirmed': case 'impostor_report':
      return [`${e.kind.replace('_', ' ')}: ${esc(p.result || p.outcome || p.item || p.slot || p.handshake || p.city || '')}`];
    default: return [esc(e.kind)];
  }
}

async function caseView(cid) {
  cid = cid || 'c_DEMO_01';
  const [c, evr] = await Promise.all([api('/api/cases/' + cid), api(`/api/cases/${cid}/events?after=0`)]);
  const ev = evr.events, canRun = ['ops_admin', 'analyst', 'supervisor'].includes(ME.role);
  const disabled = new Set(c.run?.disabled_tools || []);
  const tools = ev.filter(e => e.kind === 'tool'), gate = ev.filter(e => e.kind === 'gate').pop()?.payload;
  const t0 = ev[0]?.ts || 0;
  const facts = {}; tools.forEach(e => facts[e.payload.tool] = e.payload.result);
  const has = k => ev.some(e => e.kind === k || (e.kind === 'span' && e.payload.name === k));
  const st = c.status;
  const steps = [
    ['Investigate', tools.length ? 'done' : (c.running ? 'now' : '')],
    ['Evidence gate', gate ? (gate.proceed ? 'done' : 'stop') : ''],
    ['Route', ev.some(e => e.kind === 'span' && e.payload.route) ? 'done' : ''],
    ['Merchant or visit', ['WAITING_MERCHANT', 'VISIT_REQUESTED'].includes(st) ? 'now' : (has('message') || has('mission') ? 'done' : '')],
    ['Dossier', has('dossier') ? 'done' : (st === 'EVIDENCE_READY' ? 'now' : '')],
    ['Decision', ['LIVE', 'REJECTED', 'CLOSED_OWNER_CHANGED', 'CLOSED_NOT_ACTIONABLE'].includes(st) ? 'done' : st === 'PENDING_APPROVAL' ? 'now' : ''],
  ];
  if (['ABSTAINED', 'SUPERVISOR_REVIEW'].includes(st)) steps[1][1] = 'stop';
  const groups = {};
  Object.entries(facts).forEach(([tool, r]) => { const [g, name] = SRC[tool] || ['Other', tool]; (groups[g] = groups[g] || []).push({ tool, name, ...finding(tool, r) }); });
  const order = ['The case', 'Government registries', "Paytm's own data", 'Documents', 'Name check', 'Other'];
  const gIcon = { 'The case': 'case', 'Government registries': 'reg', "Paytm's own data": 'pay', Documents: 'doc', 'Name check': 'name', Other: 'case' };
  const pct = gate ? Math.round(gate.evidence_score * 100) : 0;
  const msg = ev.filter(e => e.kind === 'message').pop()?.payload, dossier = ev.filter(e => e.kind === 'dossier').pop()?.payload, docCheck = ev.filter(e => e.kind === 'document_check').pop()?.payload;
  const tl = ev.filter(e => !['tool'].includes(e.kind));
  const pan = facts.pan_verify?.name, other = facts.bank_account_name?.holder_name || facts.gstn_search?.legal_name;

  view.innerHTML = `
  <section class="tr-head">
    <div class="tr-id"><span class="tr-av">${esc(initialsOf(c.owner_name))}</span>
      <div><h1>${esc(c.owner_name)}</h1><div class="tr-sub">${esc(c.shop_name)} · ${esc(c.city)} · app in ${esc({ mr: 'Marathi', hi: 'Hindi', en: 'English', ta: 'Tamil', te: 'Telugu', gu: 'Gujarati', bn: 'Bengali', kn: 'Kannada' }[c.language] || c.language)} · <span class="mono">${c.id}</span></div>
      <div class="tr-why">Returned because: ${esc(c.return_reasons.join('; '))}</div></div></div>
    <div class="tr-meta">
      <div>${status(c.status)}</div>
      <div class="tr-owner"><small>Next step</small><b>${esc(c.next.owner)}</b>${c.next.role && c.next.hours != null ? `<span class="${c.next.overdue ? 'bad' : ''}">${ago(c.next.hours)} of ${ago(c.next.sla_h)}</span>` : ''}</div>
      <div class="tr-owner"><small>Agent spend</small><b class="num">₹${c.spend_inr.toFixed(2)}</b><span>of ₹${c.budget_inr} cap</span></div>
      ${canRun ? `<button id="go" class="primary">${c.run ? 'Run again' : 'Investigate'}</button>` : ''}
    </div>
  </section>

  <ol class="journey">${steps.map(([n, s], i) => `<li class="${s}"><span class="dot">${s === 'done' ? '✓' : s === 'stop' ? '!' : i + 1}</span><span class="lab">${n}</span></li>`).join('')}</ol>

  <div class="tr-grid">
    <div class="tr-main">
      <section class="panel">
        <div class="panel-h"><h2>Evidence score</h2><span class="muted small">${gate ? `the model itself said ${Math.round(gate.model_confidence * 100)}% · code ignores that` : c.running ? 'investigating…' : 'not scored yet'}</span></div>
        ${gate ? `<div class="score-top"><span class="score-big num ${gate.proceed ? 'ok' : 'warn'}">${pct}%</span><span class="score-dx">${esc(gate.diagnosis.replaceAll('_', ' ').toLowerCase())}<small>${gate.proceed ? 'cleared the 90% gate' : 'below the gate: a person takes it'}</small></span></div>
        <div class="score-bar" role="img" aria-label="Evidence score ${pct} percent against a 90 percent gate">${gate.points.map((x, i) => `<span class="seg" style="width:${x.points * 100}%;background:${SEGC[i % SEGC.length]}" data-tip="+${Math.round(x.points * 100)} · ${esc(x.why)}"></span>`).join('')}<i class="gate90"><b>90</b></i></div>
        <ul class="score-legend">${gate.points.map((x, i) => `<li><i style="background:${SEGC[i % SEGC.length]}"></i><b class="num">+${Math.round(x.points * 100)}</b> ${esc(x.why)}</li>`).join('') || '<li class="muted">No evidence earned points for this cause.</li>'}</ul>
        ${gate.rivals?.length ? `<p class="small muted" style="margin-top:10px">Other explanations considered: ${gate.rivals.map(r => `${esc(r.code.replaceAll('_', ' ').toLowerCase())} ${Math.round(r.confidence * 100)}%`).join(' · ')}</p>` : ''}`
        : `<div class="empty">${c.running ? '<span class="pulse"></span> The Investigator is checking sources now.' : 'Run the Investigator to score the evidence.'}</div>`}
      </section>

      <section class="panel">
        <div class="panel-h"><h2>What the sources say</h2><span class="muted small">${tools.length} checks · every claim below comes from a tool result</span></div>
        ${pan && other && pan.toUpperCase() !== other.toUpperCase() ? nameDiff(pan, other) : ''}
        ${order.filter(g => groups[g]).map(g => `<div class="src-g"><div class="src-h">${icon(gIcon[g])}${esc(g)}</div>${groups[g].map(f => `<div class="src-r"><span class="mk ${f.ok === true ? 'ok' : f.ok === false ? 'bad' : ''}">${f.ok === true ? '✓' : f.ok === false ? '✗' : '·'}</span><span class="src-n">${esc(f.name)}</span><span class="src-t">${esc(f.text)}</span></div>`).join('')}</div>`).join('') || '<div class="empty">No sources checked yet.</div>'}
        ${canRun ? `<details class="src-switch"><summary>Switch a source off for the next run (to test what happens when it's down)</summary><div class="chips">${TOOLS.map(t => `<span class="chip ${disabled.has(t) ? 'off' : ''}" data-t="${t}" role="button" tabindex="0">${t.replaceAll('_', ' ')}</span>`).join('')}</div></details>` : ''}
      </section>

      <section class="panel">
        <div class="panel-h"><h2>Timeline</h2><span class="muted small" id="prog">${tl.length} events</span></div>
        <ol class="tline" id="feed">${tl.map(e => { const [who, col] = AGENT[e.actor] || [e.actor, '#8a93a5']; const [line, extra] = timelineLine(e);
          const body = e.kind === 'message' ? e.payload.text : e.kind === 'dossier' ? e.payload.rationale : e.kind === 'error' ? e.payload.error : e.kind === 'document_check' ? e.payload.checks.map(x => (x.ok ? '✓ ' : '✗ ') + x.check + ' — ' + x.detail).join('\n') : '';
          return `<li><span class="tav" style="background:${col}" title="${esc(who)}">${esc(who[0])}</span><div class="tbody"><div class="trow"><span>${line}</span><time>${rel(e.ts, t0)}${extra ? ' · ' + extra : ''}</time></div><div class="twho">${esc(who)}</div>${body ? `<details><summary>details</summary><pre>${esc(body).slice(0, 1600)}</pre></details>` : ''}</div></li>`; }).join('') || '<li class="empty">Nothing yet.</li>'}</ol>
      </section>
    </div>

    <aside class="tr-side">
      ${msg ? `<section class="panel"><div class="panel-h"><h2>Sent to the merchant</h2></div><div class="bubble"><div class="dv">${esc(msg.text)}</div><div class="bmeta">${esc(msg.language)} · ${esc(msg.request_id)} · in-app only</div></div><a class="btn" href="#merchant/${cid}" style="margin-top:10px">Merchant view</a></section>` : ''}
      ${docCheck ? `<section class="panel"><div class="panel-h"><h2>${esc(docCheck.document)}</h2>${docCheck.passed ? '<span class="tag ok">all checks pass</span>' : '<span class="tag bad">checks failed</span>'}</div><ul class="checks">${docCheck.checks.map(x => `<li class="${x.ok ? 'ok' : 'bad'}"><b>${x.ok ? '✓' : '✗'}</b><span>${esc(x.check)}<small>${esc(x.detail)}</small></span></li>`).join('')}</ul></section>` : ''}
      ${dossier ? `<section class="panel"><div class="panel-h"><h2>Dossier for the approver</h2></div><blockquote class="quote">${esc(dossier.rationale)}</blockquote>${st === 'PENDING_APPROVAL' ? '<a class="btn" href="#approver">Open in approver queue</a>' : ''}</section>` : ''}
      <section class="panel"><div class="panel-h"><h2>Decisions</h2></div>${c.decisions.length ? `<ul class="decs">${c.decisions.map(d => `<li><b class="${d.decision === 'APPROVED' ? 'ok' : 'bad'}">${esc(d.decision.toLowerCase())}</b> by ${esc(d.actor)}${d.reason ? `<small>${esc(d.reason)}</small>` : ''}</li>`).join('')}</ul>` : `<p class="muted small">No person has decided yet. Agents never change a case status.</p>`}</section>
    </aside>
  </div>`;

  view.querySelectorAll('.chip').forEach(ch => { ch.onclick = () => ch.classList.toggle('off'); ch.onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); ch.click(); } }; });
  if ($('#go')) $('#go').onclick = async () => {
    const off = [...view.querySelectorAll('.chip.off')].map(x => x.dataset.t);
    try { await api(`/api/cases/${cid}/run`, { disabled_tools: off }); toast('Investigator running live on Bedrock Mumbai'); caseView(cid); } catch (e) { toast(e.message); }
  };
  if (c.running || evr.running) poll = setInterval(async () => { const r = await api(`/api/cases/${cid}/events?after=0`); if (r.events.length !== ev.length || !r.running) { stopPoll(); caseView(cid); } }, 2000);
}
