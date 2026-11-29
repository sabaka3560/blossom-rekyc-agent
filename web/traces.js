// Agent traces: every run as a waterfall (like an agent SDK trace viewer). Spans per agent, tool calls under them,
// the evidence gate, handoffs between agents, tokens and cost. Built only from the run's recorded events.
const TCOL = { CMD: '#e8634f', INV: '#2f6fd6', PLN: '#7a5af5', LIA: '#0f9d8a', MIS: '#d98a00', DOS: '#56607a' };
const TNAME = { CMD: 'Commander', INV: 'Investigator', PLN: 'Planner', LIA: 'Liaison', MIS: 'Mission', DOS: 'Dossier' };

async function traces(runId) {
  const list = await api('/api/traces');
  const id = runId || list[0]?.id;
  const t = id ? await api('/api/traces/' + id) : null;
  const total = t ? Math.max(1, t.run.secs) : 1;
  const X = s => (s / total * 100).toFixed(2) + '%';
  const tl = (n, f) => (n == null ? '' : n.toLocaleString('en-IN')) + (f || '');
  view.innerHTML = `<div class="pagehead"><div><h1>Agent traces</h1><p class="sub">Every Blossom run, step by step: which agent worked, each tool it called, where it handed off, and what it cost. Built only from recorded events.</p></div></div>
  <div class="tr-grid" style="grid-template-columns:minmax(260px,.8fr) minmax(0,2fr)">
    <section class="panel" style="padding:12px"><div class="panel-h" style="padding:6px 8px 0"><h2>Runs</h2><span class="muted small">${list.length}</span></div>
      <div class="runlist">${list.map(r => `<a class="runrow ${r.id === id ? 'on' : ''}" href="#traces/${r.id}"><div><b>${esc(r.owner_name || r.case_id)}</b><span class="tag ${r.state === 'done' ? 'ok' : r.state === 'error' ? 'bad' : 'warn'}">${esc(r.state)}</span></div>
        <div class="small muted">${new Date(r.started * 1000).toLocaleTimeString('en-IN')} · ${r.secs}s · ${r.tool_calls || 0} checks · ₹${r.cost_inr}</div>
        <div class="agdots">${r.agents.map(a => `<i style="background:${TCOL[a] || '#8a93a5'}" title="${TNAME[a] || a}"></i>`).join('')}</div></a>`).join('') || '<p class="muted small" style="padding:8px">No runs yet.</p>'}</div></section>
    <section class="panel">${!t ? '<div class="empty">Pick a run.</div>' : `
      <div class="panel-h"><h2>${esc(t.run.owner_name || t.run.case_id)} · <span class="mono">${t.run.id}</span></h2><a class="btn" href="#case/${t.run.case_id}">Open case</a></div>
      <div class="tsum"><div><small>Duration</small><b>${t.run.secs}s</b></div><div><small>Agents</small><b>${t.spans.length}</b></div><div><small>Tool calls</small><b>${t.tools.length}</b></div><div><small>Handoffs</small><b>${t.handoffs.length}</b></div><div><small>Tokens in / out</small><b>${tl(t.run.tokens_in)} / ${tl(t.run.tokens_out)}</b></div><div><small>Model</small><b class="mono" style="font-size:12px">in.moonshotai.kimi-k3</b></div></div>
      <div class="wf">
        <div class="wf-axis">${[0, .25, .5, .75, 1].map(f => `<span style="left:${f * 100}%">${Math.round(total * f)}s</span>`).join('')}</div>
        ${t.spans.map((s, i) => {
          const c = TCOL[s.agent] || '#8a93a5', mine = s.agent === 'INV' ? t.tools.filter(x => x.at >= s.start - .5 && x.at <= s.end + .5) : [];
          const ho = t.handoffs.find(h => h.to === s.agent && Math.abs(h.at - s.start) < .01);
          return `${ho ? `<div class="wf-ho"><span>handoff · ${TNAME[ho.from] || ho.from} → ${TNAME[ho.to] || ho.to}</span></div>` : ''}
          <div class="wf-row"><div class="wf-lab"><i style="background:${c}"></i><b>${esc(s.name || TNAME[s.agent])}</b><small>${(s.end - s.start).toFixed(1)}s${s.cost_inr != null ? ' · ₹' + s.cost_inr : ''}${s.route ? ' · ' + s.route.map(r => r.replaceAll('_', ' ').toLowerCase()).join(' → ') : ''}${s.template ? ' · ' + s.template.replaceAll('_', ' ').toLowerCase() : ''}</small></div>
            <div class="wf-track"><span class="wf-bar" style="left:${X(s.start)};width:max(4px,${X(s.end - s.start)});background:${c}" data-tip="${esc(s.name)}: ${(s.end - s.start).toFixed(1)}s · ${tl(s.tokens_in)} in / ${tl(s.tokens_out)} out tokens"></span></div></div>
          ${mine.map(x => `<div class="wf-row sub"><div class="wf-lab"><span class="wf-tool ${x.error ? 'bad' : ''}">${esc(x.tool)}</span></div><div class="wf-track"><span class="wf-tick" style="left:${X(x.at)};background:${x.error ? 'var(--bad)' : c}" data-tip="${esc(x.tool)} at ${x.at}s: ${esc(x.summary)}"></span></div></div>`).join('')}`;
        }).join('')}
        ${t.marks.filter(m => ['gate', 'blocked', 'escalated', 'error', 'message', 'dossier'].includes(m.kind)).map(m => `<div class="wf-row mark"><div class="wf-lab"><span class="wf-mk ${m.kind}">${m.kind === 'gate' ? `gate ${Math.round((m.payload.evidence_score || 0) * 100)}% ${m.payload.proceed ? '✓' : '→ person'}` : m.kind}</span></div><div class="wf-track"><span class="wf-dia ${m.kind}" style="left:${X(m.at)}" data-tip="${esc(m.kind)} at ${m.at}s"></span></div></div>`).join('')}
      </div>
      <p class="small muted" style="margin-top:12px">Spans come from each agent's recorded finish time and duration; ticks are individual tool calls; diamonds are code decisions (the evidence gate, policy blocks). In production the same spans go to CloudWatch through AgentCore Observability (OpenTelemetry).</p>`}
    </section></div>`;
}
