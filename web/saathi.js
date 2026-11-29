// Follow-up reminder panel (ops side). Phulwanti chat and voice live in the merchant app at /m (web/m.js).

async function reminderPanel(cid) {
  const el = $('#rem'); if (!el) return;
  const r = await api(`/api/cases/${cid}/reminders`);
  const when = t => new Date(t * 1000).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
  const tone = { sent: 'ok', pending: '', cancelled: 'warn', suppressed: 'bad' };
  el.innerHTML = `<h2 style="margin-top:14px">Follow-up reminders <span class="hint">· code rereads the case before each one</span></h2>
    ${r.items.length ? `<div class="tablewrap"><table><tr><th>#</th><th>Due</th><th>Result</th><th>Why</th></tr>${r.items.map(i => `<tr><td class="num">${i.attempt}</td><td class="small">${when(i.due_ts)}</td><td><span class="tag ${tone[i.state] || ''}">${i.state}</span></td><td class="small">${esc(i.reason)}</td></tr>`).join('')}</table></div>` : '<p class="small muted">No request sent yet, so nothing to follow up.</p>'}
    <p class="small muted">Simulated clock: ${r.offset_h ? `+${r.offset_h} h ahead (${when(r.now)})` : 'real time'}.</p>
    ${ME.role === 'ops_admin' ? '<div class="row"><button id="adv24">Jump 24 hours</button><button id="adv72">Jump 3 days</button></div>' : ''}`;
  const jump = async h => { try { const x = await api('/api/admin/clock', { hours: h }); toast(x.fired.length ? x.fired.map(f => `${f.case}: ${f.result}`).join(' · ') : 'No reminder was due'); merchant(cid); } catch (e) { toast(e.message); } };
  if ($('#adv24')) { $('#adv24').onclick = () => jump(24); $('#adv72').onclick = () => jump(72); }
}
