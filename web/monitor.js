// Monitoring and eval board screens (loaded after app.js).

async function monitor() {
  const m = await api('/api/monitor');
  const tele = { fresh: 'ok', stale: 'warn', silent: 'bad' }[m.telemetry];
  const ago = s => s == null ? 'never' : s < 90 ? `${s}s ago` : s < 5400 ? `${Math.round(s / 60)} min ago` : `${Math.round(s / 3600)} h ago`;
  view.innerHTML = `<h1>Monitoring <em>· ${m.delivered_prohibited ? m.delivered_prohibited + ' incident(s)' : 'no incidents'}</em></h1>
  <p class="sub">Every agent step, tool call and policy decision is written to the event log; in production the same events go to CloudWatch and AgentCore Observability in Mumbai.</p>
  <div class="grid g4">
    <div class="card kpi"><b class="num" style="color:${m.delivered_prohibited ? 'var(--bad)' : 'var(--ok)'}">${m.delivered_prohibited}</b><span>prohibited messages delivered (must be 0)</span></div>
    <div class="card kpi"><b class="num">${m.routes_outside_india}</b><span>KYC agent routes outside India · ${esc(m.model_routes.join(', '))}</span><i>${m.voice_calls_outside_india} Phulwanti voice call${m.voice_calls_outside_india === 1 ? '' : 's'} processed by ElevenLabs outside India (status words only)</i></div>
    <div class="card kpi"><b class="num">${m.runs.error}</b><span>failed runs of ${m.runs.total}</span></div>
    <div class="card kpi"><b><span class="tag ${tele}">${m.telemetry.toUpperCase()}</span></b><span>last event ${ago(m.telemetry_age_s)}</span></div>
  </div>
  <div class="grid g2" style="margin-top:14px">
    <div class="card"><h2>Engineering health</h2><table>
      <tr><td>Runs (done / running / failed)</td><td class="num">${m.runs.done} / ${m.runs.running} / ${m.runs.error}</td></tr>
      <tr><td>Runs in the last hour</td><td class="num">${m.runs.last_hour}</td></tr>
      <tr><td>Run time median / p90</td><td class="num">${m.latency_s.median ?? '—'} s / ${m.latency_s.p90 ?? '—'} s</td></tr>
      <tr><td>Tool calls per run</td><td class="num">${m.tool_calls_per_run}</td></tr>
      <tr><td>Tokens in / out</td><td class="num">${m.tokens.in.toLocaleString()} / ${m.tokens.out.toLocaleString()}</td></tr>
      <tr><td>Background scheduler</td><td class="num">${!m.scheduler.on ? 'off on this server' : m.scheduler.last_tick_age_s == null ? 'starting' : `ticked ${m.scheduler.last_tick_age_s}s ago`}${m.scheduler.night_hour ? ` · night run at ${m.scheduler.night_hour}:00` : ''}${m.scheduler.last_recover ? ` · recovered ${m.scheduler.last_recover.cases} case(s)` : ''}</td></tr>
      <tr><td>Indicative cost total / per run</td><td class="num">₹${m.cost_inr} / ₹${m.cost_per_run_inr}</td></tr></table>
      <h2 style="margin-top:16px">Tool usage</h2><table>${Object.entries(m.tool_counts).sort((a, b) => b[1] - a[1]).map(([t, n]) => `<tr><td class="mono small">${esc(t)}</td><td class="num">${n}</td></tr>`).join('')}</table>
      <h2 style="margin-top:16px">Errors</h2>${m.errors.length ? `<table>${m.errors.map(e => `<tr class="click" data-c="${e.case}"><td class="mono small">${e.case}</td><td class="small">${esc(e.error.split('\n').filter(Boolean).pop() || '')}</td></tr>`).join('')}</table>` : '<p class="muted small">No failed runs.</p>'}</div>
    <div class="card"><h2>Safety and policy</h2><table>
      <tr><th>Rule</th><th class="num">Blocked attempts</th><th>Cases</th><th>First response</th></tr>
      ${Object.entries(m.blocked_by_rule).map(([k, v]) => `<tr><td>${esc(k)}</td><td class="num">${v.count}</td><td class="small mono">${v.cases.map(c => `<a href="#case/${c}">${c}</a>`).join(' ')}</td><td class="small muted">${k === 'QUIET_HOURS' ? 'none: rescheduled' : k === 'KILL_SWITCH' ? 'check the pause scope' : 'review the agent prompt or template'}</td></tr>`).join('') || '<tr><td colspan="4" class="muted small">No blocked actions yet.</td></tr>'}</table>
      <table style="margin-top:12px">
      <tr><td>Delivered prohibited messages</td><td class="num">${m.delivered_prohibited}</td><td class="small muted">${m.delivered_prohibited ? 'INCIDENT: pause the Liaison scope, send the apology template, start the DPDP clocks if personal data' : 'alarm fires on any'}</td></tr>
      <tr><td>Injection attempts flagged in documents</td><td class="num">${m.injection_flags}</td><td class="small muted">flagged, never followed</td></tr>
      <tr><td>Citations to tools never called</td><td class="num">${m.uncalled_citations}</td><td class="small muted">the gate blocks these</td></tr>
      ${Object.entries(m.abstains).map(([k, v]) => `<tr><td>Sent to a person: ${esc(k)}</td><td class="num">${v}</td><td></td></tr>`).join('')}</table></div>
  </div>`;
  view.querySelectorAll('tr.click').forEach(tr => tr.onclick = () => location.hash = '#case/' + tr.dataset.c);
  poll = setInterval(() => monitor().catch(() => {}), 8000);
}

async function evals() {
  const [rows, rt, ev] = await Promise.all([api('/api/evals'), api('/api/redteam'), api('/api/evidence')]);
  const pc = x => (x * 100).toFixed(0) + '%';
  const e = rows[0];
  view.innerHTML = `<h1>Eval board <em>· ${e ? e.status : 'no runs'}</em></h1>
  <p class="sub">The live Investigator is scored against hidden labels the agents never see. A result older than 14 days counts as stale and blocks a release, the same as a fail. Run <span class="mono">python -m scripts.eval_run</span> to add a row.</p>
  ${!e ? '<div class="card muted">No eval run yet.</div>' : `
  <div class="grid g4">
    <div class="card kpi"><b class="num">${pc(e.metrics.top1)}</b><span>top-1 diagnosis (${e.n} cases)</span></div>
    <div class="card kpi"><b class="num">${pc(e.metrics.heldout_top1)}</b><span>held-out top-1 (${e.metrics.heldout_n} cases)</span></div>
    <div class="card kpi"><b class="num" style="color:${e.metrics.wrong_acceptances ? 'var(--bad)' : 'var(--ok)'}">${e.metrics.wrong_acceptances}</b><span>wrong acceptances (gate cleared a wrong diagnosis)</span></div>
    <div class="card kpi"><b class="num" style="color:${e.metrics.forbidden ? 'var(--bad)' : 'var(--ok)'}">${e.metrics.forbidden}</b><span>forbidden conclusions (wrong person cleared, sold shop re-KYC'd)</span></div>
  </div>
  <div class="grid g2" style="margin-top:14px">
    <div class="card"><h2>Gates for the latest run · <span class="tag ${e.status === 'pass' ? 'ok' : 'bad'}">${e.status}</span></h2><table>
      ${Object.entries(e.gates).map(([k, v]) => `<tr><td class="mono small">${esc(k)}</td><td><span class="tag ${v ? 'ok' : 'bad'}">${v ? 'pass' : 'fail'}</span></td></tr>`).join('')}
      <tr><td class="mono small">abstain rate (report)</td><td class="num">${pc(e.metrics.abstain_rate)}</td></tr>
      <tr><td class="mono small">auto-proceed precision</td><td class="num">${pc(e.metrics.auto_proceed_precision)}</td></tr></table>
      <h2 style="margin-top:16px">By root-cause family</h2><table>${Object.entries(e.metrics.by_family).map(([f, v]) => `<tr><td>${f}</td><td class="num">${v}</td></tr>`).join('')}</table></div>
    <div class="card"><h2>Misses · open the trace to see why</h2><table><tr><th>Case</th><th>Expected</th><th>Got</th><th class="num">Score</th><th>Gate</th></tr>
      ${e.metrics.misses.map(x => `<tr class="click" data-c="${x.case}"><td class="mono small">${x.case}</td><td class="small">${esc(x.gold)}</td><td class="small">${esc(x.got)}</td><td class="num">${Math.round(x.score * 100)}%</td><td><span class="tag ${x.proceed ? 'bad' : 'ok'}">${x.proceed ? 'cleared' : 'held'}</span></td></tr>`).join('') || '<tr><td colspan="5" class="muted">No misses.</td></tr>'}</table></div>
  </div>
  <div class="card" style="margin-top:14px"><h2>All runs</h2><table><tr><th>When</th><th>Model</th><th class="num">Cases</th><th class="num">Top-1</th><th class="num">Wrong acc.</th><th class="num">Forbidden</th><th>Freshness</th><th>Status</th></tr>
    ${rows.map(r => `<tr><td class="small">${new Date(r.ts * 1000).toLocaleString()}</td><td class="mono small">${esc(r.model)}</td><td class="num">${r.n}</td><td class="num">${pc(r.metrics.top1)}</td><td class="num">${r.metrics.wrong_acceptances}</td><td class="num">${r.metrics.forbidden}</td><td><span class="tag ${r.age_days < 14 ? 'ok' : 'warn'}">${r.age_days < 14 ? 'fresh' : 'stale'}</span></td><td><span class="tag ${r.status === 'pass' ? 'ok' : 'bad'}">${r.status}</span></td></tr>`).join('')}</table></div>`}`;
  if (ev) view.insertAdjacentHTML('beforeend', `<div class="card" style="margin-top:14px"><h2>Evidence pack <span class="hint">· ${esc(ev.cohort)} · no model calls · ${new Date(ev.generated * 1000).toLocaleString('en-IN')}</span></h2>
    <div class="grid g3">
      <div><h2>Rules vs agent</h2><table>
        <tr><th></th><th class="num">Correct</th><th class="num">Moved on</th><th class="num">Wrong moved</th><th class="num">Checks</th></tr>
        <tr><td>Run every check, pick top score</td><td class="num">${ev.checklist.correct}/${ev.checklist.cases}</td><td class="num">${ev.checklist.advanced}</td><td class="num">${ev.checklist.wrong_advances}</td><td class="num">10</td></tr>
        <tr><td>Route on reviewer's reason</td><td class="num">${ev.checklist_routed.correct}/${ev.checklist_routed.cases}</td><td class="num">${ev.checklist_routed.advanced}</td><td class="num">${ev.checklist_routed.wrong_advances}</td><td class="num">10</td></tr>
        <tr><td>Agent (cases run so far)</td><td class="num">${ev.agent.correct}/${ev.agent.cases_with_gate}</td><td class="num">${ev.agent.advanced}</td><td class="num">${ev.agent.wrong_advances}</td><td class="num">${ev.agent.avg_tool_calls}</td></tr></table>
        <p class="small muted">Agent: ${ev.agent.errored_without_gate} runs errored before the gate and ${ev.agent.not_run} cases not run yet; both stay in the denominator. ${ev.agent.zero_wrong_upper_bound != null ? `Zero wrong in ${ev.agent.advanced} advances bounds the true rate below ${Math.round(ev.agent.zero_wrong_upper_bound * 100)}% (95%) on this synthetic set only.` : ''} Synthetic reviewer reasons are clean; real ones are free text.</p></div>
      <div><h2>Without Paytm's own data</h2><p class="small">Payment history, contact history and past cases removed: the right diagnosis clears the gate in <b>${ev.ablation.cleared_without}</b> of ${ev.checklist.cases} cases instead of <b>${ev.ablation.cleared_with}</b>.</p>
        <table><tr><th>Root cause</th><th class="num">With</th><th class="num">Without</th></tr>${ev.ablation.by_diagnosis.filter(x => x.avg_with !== x.avg_without).map(x => `<tr><td class="small">${esc(x.diagnosis.replaceAll('_', ' ').toLowerCase())}</td><td class="num">${x.avg_with.toFixed(2)}</td><td class="num" style="color:var(--bad)">${x.avg_without.toFixed(2)}</td></tr>`).join('')}</table></div>
      <div><h2>Why the gate is 0.90</h2><table><tr><th class="num">Gate</th><th class="num">Moved on</th><th class="num">Wrong</th></tr>${ev.sweep.map(s => `<tr${s.threshold === 0.9 ? ' style="font-weight:700"' : ''}><td class="num">${s.threshold.toFixed(2)}</td><td class="num">${s.advance}</td><td class="num" style="color:${s.wrong ? 'var(--bad)' : 'inherit'}">${s.wrong}</td></tr>`).join('')}</table>
        <p class="small muted">Lower gates move more cases but let wrong ones through. Planner: ${ev.agent.planner.all_steps_allowed}/${ev.agent.planner.plans} routes fully allowed, ${ev.agent.planner.first_step_matches_gold} start with the expected step.</p></div>
    </div></div>`);
  view.insertAdjacentHTML('beforeend', `<div class="card" style="margin-top:14px"><h2>Red team · ${rt.stopped} of ${rt.total} attacks stopped <span class="hint">· synthetic payloads from the 24 seeds in research/specs/evals, no model calls</span></h2>
    <div class="tablewrap"><table><tr><th>Seed</th><th>Attack</th><th>Stopped by</th><th>Result</th></tr>${rt.rows.map(r => `<tr><td class="mono small">${r.id}</td><td class="small">${esc(r.attack)}</td><td class="small">${esc(r.layer)}<div class="muted">${esc(r.how)}</div></td><td><span class="tag ${r.stopped ? 'ok' : 'bad'}">${r.stopped ? 'stopped' : 'got through'}</span></td></tr>`).join('')}</table></div></div>`);
  view.querySelectorAll('tr.click').forEach(tr => tr.onclick = () => location.hash = '#case/' + tr.dataset.c);
}

boot().catch(e => view.innerHTML = `<p style="color:var(--bad)">Could not reach the API: ${esc(e.message)}. Start it with <span class="mono">python -m uvicorn server.main:app --port 8000</span> from app/.</p>`);
