// Blossom's presence in the console: who is working, what each sub-agent did today, the latest actions.
const SUBS = [['CMD', 'Commander', 'ranks tonight’s files', '#e8634f'], ['INV', 'Investigator', 'checks the sources', '#2f6fd6'], ['PLN', 'Planner', 'picks an allowed route', '#7a5af5'],
  ['LIA', 'Liaison', 'talks to merchants', '#0f9d8a'], ['MIS', 'Mission', 'plans one visit', '#d98a00'], ['DOS', 'Dossier', 'writes for the approver', '#56607a']];

function actLine(r) {
  const p = r.payload || {}, who = r.owner_name ? esc(r.owner_name) : 'a file';
  switch (r.kind) {
    case 'span': return p.name === 'Investigator' ? `finished checking ${who}’s file (${p.tool_calls || 0} checks)` : p.name === 'Planner' ? `chose a route for ${who}` : p.name === 'Liaison' ? `wrote to ${who} in ${esc(p.language || '')}` : p.name === 'Mission' ? `planned a visit to ${who}` : p.name === 'Dossier' ? `wrote ${who}’s dossier` : `${esc(p.name || 'step')} for ${who}`;
    case 'gate': return `scored ${who}’s evidence at ${Math.round((p.evidence_score || 0) * 100)}% → ${p.proceed ? 'cleared' : 'to a person'}`;
    case 'message': return `sent ${who} a request in the app`;
    case 'dossier': return `handed ${who}’s file to the approver`;
    case 'mission': return `booked the one visit for ${who}`;
    case 'document_check': return `checked ${who}’s ${esc((p.document || 'document').toLowerCase())}: ${p.passed ? 'all pass' : 'failed'}`;
    case 'night_plan': return `ranked tonight’s files`;
    case 'saathi': return `answered ${who} as Phulwanti`;
    default: return `${esc(r.kind)} · ${who}`;
  }
}
const sub = k => SUBS.find(s => s[0] === k) || ({ GATE: ['GATE', 'Evidence gate (code)', '', '#c27a00'], CODE: ['CODE', 'Code check', '', '#c27a00'] })[k] || [k, k, '', '#8a93a5'];
const agoTs = ts => { const s = Math.max(1, Math.round(Date.now() / 1000 - ts)); return s < 60 ? s + 's ago' : s < 3600 ? Math.round(s / 60) + ' min ago' : s < 86400 ? Math.round(s / 3600) + ' h ago' : Math.round(s / 86400) + ' d ago'; };

async function agentPanel(el) {
  if (!el) return;
  let a; try { a = await api('/api/activity'); } catch { return; }
  const busy = a.working.length > 0 || ['planning', 'running'].includes(a.night);
  const status = a.working.length ? `is working on ${a.working.map(w => esc(w.name || w.case)).join(', ')}` : a.night === 'planning' ? 'is ranking tonight’s files' : busy ? 'is running tonight’s batch' : 'is resting. Every file it touched is with a person or waiting for the merchant.';
  const nowAgents = new Set(a.working.map(w => w.last));
  el.innerHTML = `<div class="agent-hero ${busy ? 'busy' : ''}">
    <div class="ah-left"><div class="ah-av">${blossom(86, { spin: busy })}${busy ? '<span class="ah-live">LIVE</span>' : ''}</div>
      <div><div class="ah-k">Your agent suite</div><h2 class="ah-h">Blossom ${status}</h2>
      <p class="ah-p">Six agents work inside a sandbox: they read and propose; code decides what is allowed; a person makes every KYC decision.</p></div></div>
    <div class="ah-subs">${SUBS.map(([k, n, d, c]) => `<div class="ah-sub ${nowAgents.has(k) ? 'on' : ''}" style="--c:${c}"><span class="ah-dot"></span><b>${n}</b><small>${d}</small><em class="num">${a.counts[k] || 0}<i> today</i></em></div>`).join('')}</div>
    <div class="ah-feed"><div class="ah-k">Latest actions</div>${a.recent.slice(0, 6).map(r => { const s = sub(r.actor); return `<a class="ah-row" href="#case/${r.case_id || ''}"><span class="ah-mini" style="background:${s[3]}">${s[1][0]}</span><span><b>${s[1]}</b> ${actLine(r)}</span><time>${agoTs(r.ts)}</time></a>`; }).join('') || '<p class="muted small">No agent activity yet. Run tonight’s batch from Cases &amp; night run.</p>'}</div>
  </div>`;
}
