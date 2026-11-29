// Agent monitor: every Blossom run as a trace (like an agent SDK trace viewer). Fleet health across runs, per-agent health,
// filters, and for one run: the waterfall, each span's details, every tool call with its full result, the gate's points and the raw event log.
// Built only from recorded events.
const TCOL = { CMD: '#e8634f', INV: '#2f6fd6', PLN: '#7a5af5', LIA: '#0f9d8a', MIS: '#d98a00', DOS: '#56607a' };
const TNAME = { CMD: 'Commander', INV: 'Investigator', PLN: 'Planner', LIA: 'Liaison', MIS: 'Mission', DOS: 'Dossier' };
const TF = { status: '', agent: '', window: '', q: '', outcome: '' };

const trPct = (a, b) => b ? Math.round(a / b * 100) : 0;
const quant = (xs, q) => { if (!xs.length) return 0; const s = [...xs].sort((a, b) => a - b); return s[Math.min(s.length - 1, Math.floor(q * s.length))]; };
const nf = n => n == null ? '–' : Number(n).toLocaleString('en-IN');
const routeTxt = r => (r || []).map(x => x.replaceAll('_', ' ').toLowerCase()).join(' → ');
function outcomeOf(r) {
  const s = r.final_status || '';
  if (r.state === 'error' || r.error) return 'error';
  if (s === 'PENDING_APPROVAL' || s === 'LIVE') return 'approver';
  if (s === 'WAITING_MERCHANT') return 'merchant';
  if (s.startsWith('VISIT')) return 'visit';
  if (s === 'ABSTAINED' || s === 'SUPERVISOR_REVIEW') return 'person';
  if (r.state !== 'done') return 'running';
  return 'other';
}
const OUT = { approver: ['To approver', 'ok'], merchant: ['Asked merchant', 'info'], visit: ['Visit', 'warn'], person: ['To a person', 'warn'], error: ['Error', 'bad'], running: ['Running', 'info'], other: ['Other', ''] };

async function traces(runId) {
  const all = await api('/api/traces');
  const now = Date.now() / 1000;
  const win = { '1h': 3600, '24h': 86400, '7d': 604800 }[TF.window];
  const list = all.filter(r => (!TF.status || (TF.status === 'running' ? r.state !== 'done' && r.state !== 'error' : r.state === TF.status))
    && (!TF.agent || r.agents.includes(TF.agent)) && (!win || now - r.started <= win) && (!TF.outcome || outcomeOf(r) === TF.outcome)
    && (!TF.q || `${r.owner_name} ${r.shop_name} ${r.case_id} ${r.id} ${r.gate?.diagnosis || ''}`.toLowerCase().includes(TF.q.toLowerCase())));
  const id = runId || list[0]?.id;
  const t = id ? await api('/api/traces/' + id).catch(() => null) : null;

  // fleet health over the filtered runs
  const done = list.filter(r => r.state === 'done'), errs = list.filter(r => r.state === 'error' || r.error);
  const durs = done.map(r => r.secs), cost = list.reduce((a, r) => a + (r.cost_inr || 0), 0);
  const gated = list.filter(r => r.gate), passed = gated.filter(r => r.gate.proceed !== false && r.gate.score >= 0.9);
  const agentRows = Object.keys(TNAME).map(a => {
    const sp = list.map(r => r.spans?.[a]).filter(Boolean);
    return { a, n: sp.length, secs: sp.length ? sp.reduce((x, s) => x + (s.secs || 0), 0) / sp.length : 0, p95: quant(sp.map(s => s.secs || 0), .95),
      cost: sp.reduce((x, s) => x + (s.cost_inr || 0), 0), tools: sp.reduce((x, s) => x + (s.tool_calls || 0), 0) };
  });
  const maxN = Math.max(1, ...agentRows.map(r => r.n));
  const opt = (v, l, cur) => `<option value="${v}" ${v === cur ? 'selected' : ''}>${l}</option>`;

  view.innerHTML = `<div class="pagehead"><div><h1>Agent monitor</h1><p class="sub">Every Blossom run, step by step: which agent worked, each tool it called, where it handed off, what code decided and what it cost. Built only from recorded events.</p></div>
    <button class="btn" id="tr-refresh">Refresh</button></div>
  <div class="mon-kpis">
    <div><small>Runs</small><b>${list.length}</b><span>${all.length !== list.length ? `of ${all.length}` : 'all time'}</span></div>
    <div><small>Succeeded</small><b>${trPct(done.length, list.length)}%</b><span>${done.length} done · ${errs.length} errors</span></div>
    <div><small>Duration p50 / p95</small><b>${Math.round(quant(durs, .5))}s / ${Math.round(quant(durs, .95))}s</b><span>finished runs</span></div>
    <div><small>Evidence gate</small><b>${trPct(passed.length, gated.length)}%</b><span>${passed.length} of ${gated.length} cleared 0.90</span></div>
    <div><small>Tool calls</small><b>${nf(list.reduce((a, r) => a + (r.tool_calls || 0), 0))}</b><span>all read-only</span></div>
    <div><small>Spend</small><b>₹${cost.toFixed(2)}</b><span>₹${list.length ? (cost / list.length).toFixed(2) : '0'} per run · cap ₹3/case</span></div>
  </div>
  <section class="panel mon-agents"><div class="panel-h"><h2>Agent health</h2><span class="muted small">over the runs shown · click an agent to filter</span></div>
    <div class="tw"><table class="mon-t"><thead><tr><th>Agent</th><th>Runs</th><th style="width:28%">Load</th><th>Avg time</th><th>p95</th><th>Tool calls</th><th>Spend</th></tr></thead><tbody>
    ${agentRows.map(r => `<tr class="${TF.agent === r.a ? 'on' : ''}" data-ag="${r.a}"><td><span class="agpill"><i style="background:${TCOL[r.a]}"></i>${TNAME[r.a]}</span></td><td>${r.n}</td>
      <td><span class="loadbar"><span style="width:${r.n / maxN * 100}%;background:${TCOL[r.a]}"></span></span></td><td>${r.n ? r.secs.toFixed(1) + 's' : '–'}</td><td>${r.n ? r.p95.toFixed(1) + 's' : '–'}</td><td>${r.tools || '–'}</td><td>${r.n ? '₹' + r.cost.toFixed(2) : '–'}</td></tr>`).join('')}
    </tbody></table></div></section>
  <div class="mon-filters" role="group" aria-label="Filter runs">
    <label>Status<select id="f-status">${opt('', 'Any', TF.status)}${opt('done', 'Done', TF.status)}${opt('running', 'Running', TF.status)}${opt('error', 'Error', TF.status)}</select></label>
    <label>Outcome<select id="f-outcome">${opt('', 'Any', TF.outcome)}${Object.entries(OUT).map(([k, [l]]) => opt(k, l, TF.outcome)).join('')}</select></label>
    <label>Agent<select id="f-agent">${opt('', 'Any', TF.agent)}${Object.entries(TNAME).map(([k, l]) => opt(k, l, TF.agent)).join('')}</select></label>
    <label>Time<select id="f-window">${opt('', 'All time', TF.window)}${opt('1h', 'Last hour', TF.window)}${opt('24h', 'Last 24 h', TF.window)}${opt('7d', 'Last 7 days', TF.window)}</select></label>
    <label class="grow">Search<input id="f-q" placeholder="Merchant, case, run id or diagnosis" value="${esc(TF.q)}"></label>
    ${Object.values(TF).some(Boolean) ? '<button class="btn" id="f-clear">Clear filters</button>' : ''}
  </div>
  <div class="tr-grid" style="grid-template-columns:minmax(270px,.8fr) minmax(0,2fr)">
    <section class="panel" style="padding:12px"><div class="panel-h" style="padding:6px 8px 0"><h2>Runs</h2><span class="muted small">${list.length}</span></div>
      <div class="runlist">${list.map(r => { const o = OUT[outcomeOf(r)]; return `<a class="runrow ${r.id === id ? 'on' : ''}" href="#traces/${r.id}"><div><b>${esc(r.owner_name || r.case_id)}</b><span class="tag ${o[1]}">${o[0]}</span></div>
        <div class="small muted">${new Date(r.started * 1000).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })} · ${r.secs}s · ${r.tool_calls || 0} checks · ₹${r.cost_inr}</div>
        ${r.gate ? `<div class="small" style="margin-top:3px">${esc((r.gate.diagnosis || '').replaceAll('_', ' ').toLowerCase())} · <b>${Math.round((r.gate.score || 0) * 100)}%</b></div>` : ''}
        ${r.error ? `<div class="small" style="color:var(--bad);margin-top:3px">${esc(r.error.slice(0, 90))}</div>` : ''}
        <div class="agdots">${r.agents.map(a => `<i style="background:${TCOL[a] || '#8a93a5'}" title="${TNAME[a] || a}"></i>`).join('')}</div></a>`; }).join('') || '<p class="muted small" style="padding:8px">No runs match these filters.</p>'}</div></section>
    <section class="panel">${!t ? '<div class="empty">Pick a run.</div>' : runDetail(t)}</section></div>`;

  // wiring
  const set = (k, v) => { TF[k] = v; traces(); };
  [['f-status', 'status'], ['f-outcome', 'outcome'], ['f-agent', 'agent'], ['f-window', 'window']].forEach(([el, k]) => { $('#' + el).onchange = e => set(k, e.target.value); });
  let qt; $('#f-q').oninput = e => { clearTimeout(qt); qt = setTimeout(() => { TF.q = e.target.value; traces(runId).then(() => { const i = $('#f-q'); i.focus(); i.setSelectionRange(i.value.length, i.value.length); }); }, 300); };
  if ($('#f-clear')) $('#f-clear').onclick = () => { Object.keys(TF).forEach(k => TF[k] = ''); traces(); };
  $('#tr-refresh').onclick = () => traces(runId);
  document.querySelectorAll('.mon-t tr[data-ag]').forEach(tr => tr.onclick = () => set('agent', TF.agent === tr.dataset.ag ? '' : tr.dataset.ag));
  if ($('#ev-kind')) $('#ev-kind').onchange = e => document.querySelectorAll('.evrow').forEach(r => { r.hidden = !!e.target.value && r.dataset.k !== e.target.value; });
  if ($('#tr-json')) $('#tr-json').onclick = () => { const b = new Blob([JSON.stringify(t, null, 2)], { type: 'application/json' }); const a = document.createElement('a'); a.href = URL.createObjectURL(b); a.download = `${t.run.id}.json`; a.click(); };
  if ($('#tr-copy')) $('#tr-copy').onclick = () => navigator.clipboard?.writeText(t.run.id).then(() => toast('Run id copied'), () => {});
}

function runDetail(t) {
  const total = Math.max(1, t.run.secs, ...t.spans.map(s => s.end), ...t.marks.map(m => m.at), ...t.tools.map(x => x.at));
  const X = s => (Math.min(s, total) / total * 100).toFixed(2) + '%';
  const gate = t.marks.find(m => m.kind === 'gate');
  const kinds = [...new Set(t.events.map(e => e.kind))];
  return `<div class="panel-h"><h2>${esc(t.run.owner_name || t.run.case_id)} · <span class="mono">${t.run.id}</span></h2>
      <div style="display:flex;gap:6px;flex-wrap:wrap"><button class="btn" id="tr-copy">Copy id</button><button class="btn" id="tr-json">Download JSON</button><a class="btn" href="#case/${t.run.case_id}">Open case</a></div></div>
    <div class="tsum"><div><small>Duration</small><b>${t.run.secs}s</b></div><div><small>Agents</small><b>${t.spans.length}</b></div><div><small>Tool calls</small><b>${t.tools.length}</b></div><div><small>Handoffs</small><b>${t.handoffs.length}</b></div><div><small>Tokens in / out</small><b>${nf(t.run.tokens_in)} / ${nf(t.run.tokens_out)}</b></div><div><small>Model</small><b class="mono" style="font-size:12px">in.moonshotai.kimi-k3</b></div></div>
    <div class="wf">
      <div class="wf-axis">${[0, .25, .5, .75, 1].map(f => `<span style="left:${f * 100}%">${Math.round(total * f)}s</span>`).join('')}</div>
      ${t.spans.map(s => {
        const c = TCOL[s.agent] || '#8a93a5', mine = t.tools.filter(x => (x.actor || 'INV') === s.agent && x.at >= s.start - .5 && x.at <= s.end + .5);
        const ho = t.handoffs.find(h => h.to === s.agent && Math.abs(h.at - s.start) < .01);
        return `${ho ? `<div class="wf-ho"><span>handoff · ${TNAME[ho.from] || ho.from} → ${TNAME[ho.to] || ho.to}</span></div>` : ''}
        <details class="wf-span"><summary class="wf-row"><div class="wf-lab"><i style="background:${c}"></i><b>${esc(s.name || TNAME[s.agent])}</b><small>${(s.end - s.start).toFixed(1)}s${s.cost_inr != null ? ' · ₹' + s.cost_inr : ''}${mine.length ? ' · ' + mine.length + ' tools' : ''}</small></div>
          <div class="wf-track"><span class="wf-bar" style="left:${X(s.start)};width:max(4px,${X(s.end - s.start)});background:${c}"></span>${mine.map(x => `<span class="wf-tick" style="left:${X(x.at)};background:${x.error ? 'var(--bad)' : '#fff'};border:1.5px solid ${c}"></span>`).join('')}</div></summary>
          <div class="spd">
            <dl><dt>Started</dt><dd>${s.start}s</dd><dt>Finished</dt><dd>${s.end}s</dd><dt>Tokens</dt><dd>${nf(s.tokens_in)} in · ${nf(s.tokens_out)} out</dd><dt>Cost</dt><dd>${s.cost_inr != null ? '₹' + s.cost_inr : '–'}</dd>
            ${s.route ? `<dt>Route chosen</dt><dd>${esc(routeTxt(s.route))}</dd>` : ''}${s.template ? `<dt>Template</dt><dd>${esc(s.template.replaceAll('_', ' ').toLowerCase())}</dd>` : ''}</dl>
            ${mine.map(x => `<details class="tool ${x.error ? 'bad' : ''}"><summary><span class="mono">${esc(x.tool)}</span><span class="muted">at ${x.at}s${x.source ? ' · ' + esc(x.source) : ''}</span>${x.error ? '<span class="tag bad">error</span>' : ''}</summary><pre>${esc(x.result)}</pre></details>`).join('')}
          </div></details>`;
      }).join('')}
      ${t.marks.filter(m => ['gate', 'blocked', 'escalated', 'error', 'message', 'dossier'].includes(m.kind)).map(m => `<div class="wf-row mark"><div class="wf-lab"><span class="wf-mk ${m.kind}">${m.kind === 'gate' ? `gate ${Math.round((m.payload.evidence_score || 0) * 100)}% ${m.payload.proceed === false ? '→ person' : '✓'}` : m.kind}</span></div><div class="wf-track"><span class="wf-dia ${m.kind}" style="left:${X(m.at)}"></span></div></div>`).join('')}
    </div>
    <p class="small muted" style="margin:10px 0 0">Click any agent row to see its tool calls with full results. Ticks are tool calls; diamonds are code decisions.</p>
    ${gate ? `<details class="block" open><summary>Evidence gate · ${esc((gate.payload.diagnosis || '').replaceAll('_', ' ').toLowerCase())} · <b>${Math.round((gate.payload.evidence_score || 0) * 100)}%</b> ${gate.payload.proceed === false ? '<span class="tag warn">to a person</span>' : '<span class="tag ok">cleared 0.90</span>'}</summary>
      <table class="mon-t"><thead><tr><th>Why (computed by code)</th><th style="text-align:right">Points</th></tr></thead><tbody>${(gate.payload.points || []).map(p => `<tr><td>${esc(p.why)}</td><td style="text-align:right" class="mono">${p.points > 0 ? '+' : ''}${p.points}</td></tr>`).join('')}</tbody></table></details>` : ''}
    ${t.handoffs.length ? `<details class="block"><summary>Handoffs · ${t.handoffs.length}</summary><ol class="hol">${t.handoffs.map(h => `<li><span class="agpill"><i style="background:${TCOL[h.from]}"></i>${TNAME[h.from] || h.from}</span> → <span class="agpill"><i style="background:${TCOL[h.to]}"></i>${TNAME[h.to] || h.to}</span><span class="muted"> at ${h.at}s</span></li>`).join('')}</ol></details>` : ''}
    <details class="block"><summary>Event log · ${t.events.length} events</summary>
      <label class="small" style="display:inline-flex;gap:8px;align-items:center;margin:8px 0">Show <select id="ev-kind"><option value="">all kinds</option>${kinds.map(k => `<option>${esc(k)}</option>`).join('')}</select></label>
      <div class="evlog">${t.events.map(e => `<div class="evrow" data-k="${esc(e.kind)}"><span class="mono muted">${e.at}s</span><span class="agpill"><i style="background:${TCOL[e.actor] || '#b6bdcc'}"></i>${esc(TNAME[e.actor] || e.actor)}</span><span class="tag">${esc(e.kind)}</span><code>${esc(e.text)}</code></div>`).join('')}</div></details>`;
}
