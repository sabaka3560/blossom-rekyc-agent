// Standalone field executive app (open /f on a phone). Only owner-confirmed visits appear; the Soundbox code is never sent here.
const $ = s => document.querySelector(s);
const app = $('#app');
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const api = async (path, body) => {
  const r = await fetch(path, body !== undefined ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : undefined);
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.detail || r.statusText);
  return j;
};
const toast = m => { const t = $('#toast'); t.textContent = m; t.classList.add('on'); clearTimeout(toast.t); toast.t = setTimeout(() => t.classList.remove('on'), 3200); };
const NAMES = { OWNER_OTP_IN_MERCHANT_APP: 'Owner signs with OTP in their own app', LIVE_OWNER_PHOTO: 'Live photo of the owner', SHOP_PHOTOS: 'Shop photos (board and counter)', GST_PROPRIETOR_PAGE: 'GST certificate page 2', ADDRESS_PROOF: 'Current address proof' };
let ME = null, open = null, sig = '', known = null;

async function boot() {
  try { ME = await api('/api/me'); } catch { ME = null; }
  if (!ME || ME.role !== 'fse') return login();
  await refresh(true);
  setInterval(() => refresh(false).catch(() => {}), 4000);
}

async function login() {
  const us = (await api('/api/users')).filter(u => u.role === 'fse');
  app.innerHTML = `<div class="login"><span class="sim" style="margin:0">SIMULATED FIELD APP</span><h1>Field executive sign-in</h1><p>Demo PIN is 1234.</p>
    ${us.map(u => `<button class="who" data-u="${u.id}"><span><b>${esc(u.name)}</b><br><small>KYC-authorised</small></span></button>`).join('')}
    <input id="pin" type="password" inputmode="numeric" value="1234" aria-label="PIN" style="width:100%;padding:12px;border-radius:12px;border:1px solid #cfd6e4;font:15px Inter;margin-top:6px"></div>`;
  app.querySelectorAll('[data-u]').forEach(b => b.onclick = async () => { try { ME = await api('/api/login', { user: b.dataset.u, pin: $('#pin').value }); boot(); } catch (e) { toast(e.message); } });
}

async function refresh(first) {
  if (document.activeElement?.id === 'code') return;
  const vs = await api('/api/fse/visits');
  const ids = vs.filter(v => v.state !== 'complete').map(v => v.id);
  if (!first && known && ids.some(i => !known.includes(i))) { const p = $('#push'); p.innerHTML = '<span class="logo" style="background:#1d6b46">VISIT</span><div><b>New visit confirmed by the owner</b><span>Tap to open your list</span></div>'; p.classList.add('on'); navigator.vibrate?.(120); p.onclick = () => { p.classList.remove('on'); open = null; render(vs); }; setTimeout(() => p.classList.remove('on'), 6000); }
  known = ids;
  const s = JSON.stringify(vs);
  if (first || s !== sig) { sig = s; render(vs); }
}

function render(vs) {
  const v = vs.find(x => x.id === open);
  const top = `<div class="top" style="background:#1d6b46;color:#fff"><span class="av" style="background:#e3f3ea;color:#1d6b46">${esc(ME.name[0])}</span><b>Field app · ${esc(ME.name.split(' ')[0])}</b><span id="lo" role="button" style="font-size:13px">Sign out</span></div>`;
  if (!v) {
    const todo = vs.filter(x => x.state !== 'complete');
    app.innerHTML = top + `<span class="sim" style="margin-top:10px">SIMULATED FIELD APP</span>
      <div class="sec"><h4>Visits to do · ${todo.length}</h4>${todo.map(x => `<button class="who" data-v="${x.id}"><span><b>${esc(x.owner_name)}</b><br><small>${esc(x.shop_name)} · ${esc(x.city)} · ${esc(x.slot)}</small></span><small>${esc(x.state.replace('_', ' '))}</small></button>`).join('') || '<p class="note">No visits booked. A visit appears only after the shop owner confirms a time in their app.</p>'}</div>
      ${vs.some(x => x.state === 'complete') ? `<div class="sec"><h4>Done</h4>${vs.filter(x => x.state === 'complete').map(x => `<div class="note">✓ ${esc(x.owner_name)} · ${esc(x.slot)}</div>`).join('')}</div>` : ''}`;
    app.querySelectorAll('[data-v]').forEach(b => b.onclick = () => { open = b.dataset.v; render(vs); });
  } else {
    const items = Object.entries(v.items);
    app.innerHTML = top + `<div class="sheet" style="margin-top:12px"><button class="back" id="bk">← Visits</button>
      <div class="msg"><b>${esc(v.owner_name)}</b> · ${esc(v.shop_name)}<div class="note">${esc(v.city)} · owner confirmed ${esc(v.slot)} · ${esc(v.state.replace('_', ' '))}</div></div>
      <div class="msg"><b>Say:</b> ${esc(v.brief.say_to_merchant || '')}<div class="note">Concerns: ${esc(v.brief.prior_concerns || 'none recorded')}</div></div>
      ${v.state !== 'checked_in' ? `<button class="btn primary" id="ci" ${v.state === 'complete' ? 'disabled' : ''}>Check in at the shop</button>` : `
        ${v.handshake === 'app_confirm' ? `<div class="msg"><b>Owner confirmation.</b> This shop has no Soundbox. The owner's app is asking them to confirm you by name. ${v.code_verified ? '<b style="color:#0f8a4a">Confirmed ✓</b>' : '<span class="note">Waiting for the owner…</span>'}</div>`
        : `<div class="msg"><b>Soundbox handshake.</b> Ask the owner to read the code their Soundbox just announced. ${v.code_verified ? '<b style="color:#0f8a4a">Verified ✓</b>' : ''}</div>
        ${v.code_verified ? '' : '<div class="say"><input id="code" inputmode="numeric" maxlength="4" placeholder="4-digit code"><button class="btn primary" id="vc">Verify</button></div>'}`}
        ${items.map(([k, done]) => `<button class="btn" data-i="${k}" ${done || !v.code_verified || k === 'OWNER_OTP_IN_MERCHANT_APP' ? 'disabled' : ''}>${done ? '✓ ' : ''}${esc(NAMES[k] || k)}${k === 'OWNER_OTP_IN_MERCHANT_APP' && !done ? ' · waiting for the owner' : ''}</button>`).join('')}
        <button class="btn primary" id="done">Complete visit</button><button class="btn" id="absent">Owner absent</button><button class="btn" id="inc">Can't finish: list what's missing</button>`}
      <div class="note" id="fo"></div></div>`;
    $('#bk').onclick = () => { open = null; render(vs); };
    const act = async (a, body = {}) => { try { return await api(`/api/fse/${v.id}/${a}`, body); } catch (e) { $('#fo').textContent = e.message; toast(e.message); } };
    const again = async () => { sig = ''; await refresh(true); };
    if ($('#ci')) $('#ci').onclick = async () => { const r = await act('checkin'); if (r) { toast(r.message); again(); } };
    if ($('#vc')) $('#vc').onclick = async () => { const r = await act('verify_code', { code: $('#code').value }); if (r) { toast(r.message); $('#code').blur(); again(); } };
    app.querySelectorAll('[data-i]').forEach(b => b.onclick = async () => { if (await act('capture', { item: b.dataset.i })) again(); });
    if ($('#done')) $('#done').onclick = async () => { if (await act('outcome', { result: 'complete' })) { toast('Visit complete: the case went to the approver'); open = null; again(); } };
    if ($('#absent')) $('#absent').onclick = async () => { const r = await act('outcome', { result: 'owner_absent' }); if (r) { toast(r.message); open = null; again(); } };
    if ($('#inc')) $('#inc').onclick = async () => { const r = await act('outcome', { result: 'incomplete' }); if (r) $('#fo').textContent = 'Still missing: ' + r.missing.map(m => NAMES[m] || m).join(', '); };
  }
  $('#lo').onclick = async () => { await api('/api/logout', {}); ME = null; login(); };
}

boot().catch(e => app.innerHTML = `<p style="padding:20px">Could not reach the server: ${esc(e.message)}</p>`);
