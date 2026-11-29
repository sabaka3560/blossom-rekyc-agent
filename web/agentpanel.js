// Blossom's presence in the console: a one-line status, each agent's runs today, and the latest work grouped by case.
const SUBS = [['CMD', 'Commander', 'ranks tonight’s files', '#e8634f'], ['INV', 'Investigator', 'checks the sources', '#2f6fd6'], ['PLN', 'Planner', 'picks an allowed route', '#7a5af5'],
  ['LIA', 'Liaison', 'talks to merchants', '#0f9d8a'], ['MIS', 'Mission', 'plans one visit', '#d98a00'], ['DOS', 'Dossier', 'writes for the approver', '#56607a']];

// one short verb per event; consecutive events for the same case are joined with arrows
function actStep(r) {
  const p = r.payload || {};
  switch (r.kind) {
    case 'span': return { Investigator: `checked ${p.tool_calls || 0} sources`, Planner: 'chose a route', Liaison: 'messaged in-app', Mission: 'planned a visit', Dossier: 'wrote the dossier' }[p.name] || (p.name || 'step').toLowerCase();
    case 'gate': return `gate ${Math.round((p.evidence_score || 0) * 100)}%${p.proceed === false ? ' → person' : ''}`;
    case 'message': return 'request sent';
    case 'dossier': return 'to approver';
    case 'mission': return 'visit booked';
    case 'document_check': return `${(p.document || 'document').toLowerCase()} ${p.passed ? 'passed' : 'failed'}`;
    case 'night_plan': return 'ranked tonight’s files';
    case 'saathi': return 'answered as Phulwanti';
    case 'call': return 'talked to Phulwanti';
    default: return String(r.kind).replaceAll('_', ' ');
  }
}
const sub = k => SUBS.find(s => s[0] === k) || ({ GATE: ['GATE', 'Evidence gate', '', '#c27a00'], CODE: ['CODE', 'Code check', '', '#c27a00'] })[k] || [k, k, '', '#8a93a5'];
const agoTs = ts => { const s = Math.max(1, Math.round(Date.now() / 1000 - ts)); return s < 60 ? s + 's ago' : s < 3600 ? Math.round(s / 60) + ' min ago' : s < 86400 ? Math.round(s / 3600) + ' h ago' : Math.round(s / 86400) + ' d ago'; };
const flower = (c, size = 26) => `<svg width="${size}" height="${size}" viewBox="-20 -20 40 40" aria-hidden="true">${[0, 72, 144, 216, 288].map(a => `<ellipse cx="0" cy="-10" rx="7" ry="9" fill="${c}" transform="rotate(${a})"/>`).join('')}<circle r="7.5" fill="#ffe9dc"/><circle cx="-2.6" cy="-.6" r="1.1" fill="#3a2430"/><circle cx="2.6" cy="-.6" r="1.1" fill="#3a2430"/><path d="M-2.3 2.4 Q0 4.3 2.3 2.4" stroke="#3a2430" stroke-width="1" fill="none" stroke-linecap="round"/></svg>`;

function groupFeed(recent) {
  const out = [];
  for (const r of recent) {               // newest first
    const last = out[out.length - 1];
    const step = actStep(r);
    if (last && last.case_id === r.case_id && r.case_id) {
      if (last.steps[0] !== step) last.steps.unshift(step);
      if (!last.actors.includes(r.actor)) last.actors.unshift(r.actor);
    } else out.push({ case_id: r.case_id, name: r.owner_name, ts: r.ts, steps: [step], actors: [r.actor] });
  }
  return out;
}

async function agentPanel(el) {
  if (!el) return;
  let a; try { a = await api('/api/activity'); } catch { return; }
  const busy = a.working.length > 0 || ['planning', 'running'].includes(a.night);
  const status = a.working.length ? `Working on ${a.working.map(w => esc(w.name || w.case)).join(', ')}` : a.night === 'planning' ? 'Ranking tonight’s files' : busy ? 'Running tonight’s batch' : 'Resting';
  const nowAgents = new Set(a.working.map(w => w.last));
  const feed = groupFeed(a.recent).slice(0, 5);
  el.innerHTML = `<div class="ap ${busy ? 'busy' : ''}">
    <div class="ap-head"><div class="ap-av">${blossom(64, { spin: busy })}</div>
      <div><div class="ap-k">Blossom · agent suite ${busy ? '<span class="ap-live">live</span>' : ''}</div><h2 class="ap-h">${status}</h2>
      <p class="ap-p">Agents read and propose. Code decides what is allowed. A person signs every KYC decision.</p></div></div>
    <div class="ap-agents">${SUBS.map(([k, n, d, c]) => `<div class="ap-ag ${nowAgents.has(k) ? 'on' : ''}" title="${d}">${flower(c)}<div><b>${n}</b><small>${d}</small></div><span class="ap-n"><b class="num">${a.counts[k] || 0}</b><small>${k === 'INV' && a.tools ? `${a.tools.INV || 0} checks` : 'runs today'}</small></span></div>`).join('')}</div>
    <div class="ap-feed"><div class="ap-k">Latest work</div>${feed.map(f => `<a class="ap-row" href="${f.case_id ? '#case/' + f.case_id : '#traces'}"><span class="ap-fl">${f.actors.slice(-3).map(x => flower(sub(x)[3], 18)).join('')}</span><span class="ap-t"><b>${esc(f.name || 'Tonight’s batch')}</b><span>${f.steps.map(esc).join(' → ')}</span></span><time>${agoTs(f.ts)}</time></a>`).join('') || '<p class="muted small">No agent activity yet. Start one from Cases &amp; night run.</p>'}</div>
  </div>`;
}
