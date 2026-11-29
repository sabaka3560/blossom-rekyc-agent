// Standalone merchant app (open /m on a phone). Everything shown comes from the live API; KYC sources behind it are simulated.
const $ = s => document.querySelector(s);
const app = $('#app');
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const api = async (path, body) => {
  const r = await fetch(path, body !== undefined ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : undefined);
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(j.detail || r.statusText), { status: r.status });
  return j;
};
const toast = m => { const t = $('#toast'); t.textContent = m; t.classList.add('on'); clearTimeout(toast.t); toast.t = setTimeout(() => t.classList.remove('on'), 7000); };
const P = { qr: 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h3v3h-3zM18 18h3v3h-3zM14 20h1M20 14h1',
  pay: 'M12 3v11M7 9l5 5 5-5M4 20h16', bank: 'M3 21h18M5 18v-7M9.5 18v-7M14.5 18v-7M19 18v-7M12 3l9 5H3z',
  hist: 'M6 2h12v20l-2-1.5-2 1.5-2-1.5-2 1.5-2-1.5L6 22zM9 7h6M9 11h6M9 15h4', box: 'M6 3h12v18H6zM12 17a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM12 7h.01',
  kyc: 'M3 5h18v14H3zM9 13a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM6 17c.7-1.8 5.3-1.8 6 0M14 10h4M14 14h3', loan: 'M7 4h10M7 8.5h10M7 13l8 7M7 13h3a4.5 4.5 0 0 0 0-9',
  bell: 'M18 8a6 6 0 1 0-12 0c0 7-3 8-3 8h18s-3-1-3-8M13.7 21a2 2 0 0 1-3.4 0', search: 'M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM21 21l-5-5',
  mic: 'M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM5 11a7 7 0 0 0 14 0M12 18v3', chat: 'M4 5h16v11H8l-4 4z',
  phone: 'M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2', mute: 'M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM5 11a7 7 0 0 0 14 0M12 18v3M3 3l18 18' };
const ic = k => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${P[k]}"/></svg>`;

let ME = null, screen = 'home', seen = null, data = null, busy = false;

async function boot() {
  try { ME = await api('/api/me'); } catch { ME = null; }
  if (!ME || ME.role !== 'merchant') return login();
  await refresh(true);
  const toPhul = () => { if (location.hash === '#phulwanti') { history.replaceState(null, '', location.pathname); screen = 'choose'; render(); } };
  toPhul(); addEventListener('hashchange', toPhul);
  setInterval(() => refresh(false).catch(() => {}), 4000);
}

async function login() {
  const us = await api('/api/users?role=merchant');
  app.innerHTML = `<div class="login"><span class="sim" style="margin:0">SIMULATED MERCHANT APP</span><h1>Sign in to your business app</h1><p>Pick your shop. Demo PIN is 1234.</p>${location.hash === '#phulwanti' ? '<div class="phnote">Pick any shop. Phulwanti opens right after you sign in.</div>' : ''}
    ${us.map(u => `<button class="who" data-u="${u.id}"><span><b>${esc(u.name)}</b><br><small>${esc(u.shop || 'Kulkarni Medicals')}</small></span>${ic('kyc')}</button>`).join('')}
    <input id="pin" type="password" inputmode="numeric" value="1234" aria-label="PIN" style="width:100%;padding:12px;border-radius:12px;border:1px solid #cfd6e4;font:15px Inter;margin-top:6px"></div>`;
  app.querySelectorAll('[data-u]').forEach(b => b.onclick = async () => { try { ME = await api('/api/login', { user: b.dataset.u, pin: $('#pin').value }); seen = null; boot(); } catch (e) { toast(e.message); } });
}

async function refresh(first) {
  if (busy || screen === 'call') return;
  const cid = ME.case;
  const [c, vinfo, s, w] = await Promise.all([api('/api/cases/' + cid), api(`/api/merchant/${cid}/visit`), api(`/api/merchant/${cid}/saathi`), api(`/api/merchant/${cid}/wallet`)]);
  const last = c.inbox.slice(-1)[0];
  if (!first && last && last.ts !== seen) push(last);
  if (vinfo.visit && vinfo.visit.confirm_visitor && screen === 'home') screen = 'kyc';
  seen = last ? last.ts : seen;
  const sig = JSON.stringify([c.status, c.inbox.length, vinfo.visit, s.log.length, w.requested, (w.shared || []).length]);
  if (first || sig !== refresh.sig) { refresh.sig = sig; data = { c, vinfo, s, w }; if (!(screen === 'saathi' && document.activeElement?.id === 'say')) render(); }
}

function push(m) {
  const p = $('#push');
  p.innerHTML = `<span class="logo">KYC</span><div><b>${m.text.startsWith('Reminder') || /^(आठवण|याद)/.test(m.text) ? 'Reminder about your KYC' : 'New request about your KYC'}</b><span>Tap to open. We never ask for OTP or PIN on calls.</span></div>`;
  p.classList.add('on'); navigator.vibrate?.([80, 60, 80]);
  p.onclick = () => { p.classList.remove('on'); screen = 'kyc'; render(); };
  setTimeout(() => p.classList.remove('on'), 6000);
}

function render() {
  const { c, vinfo, s, w } = data, v = vinfo.visit, msg = c.inbox.slice(-1)[0];
  const waiting = c.status === 'WAITING_MERCHANT';
  const otpDue = v && v.state === 'checked_in' && !v.otp_done;
  const visitAsk = msg && /(कर्मचारी|employee)/.test(msg.text) && waiting;
  const docAsk = waiting && !visitAsk && msg && !/PAN.*(निष्क्रिय|inoperative)/i.test(msg.text);
  const open = waiting || otpDue;
  const sh = (w.shared || [])[0];
  const line = c.status === 'LIVE' ? ['KYC complete', 'ok'] : c.status === 'PENDING_APPROVAL' ? [sh ? `${sh.title} passed ${sh.checks.filter(x => x.ok).length}/${sh.checks.length} checks · waiting for a Paytm employee` : 'Verified from official records · waiting for a Paytm employee', 'ok'] : c.status === 'ABSTAINED' ? ['A Paytm person is checking your file (within 24 h)', 'ok'] : c.status === 'VISIT_REQUESTED' ? [`Visit booked · ${v ? v.slot : ''}`, 'ok'] : open ? ['Action needed: settlements on hold', ''] : ['We are checking your KYC', 'ok'];
  const initials = c.owner_name.split(' ').map(w => w[0]).slice(0, 2).join('');
  const top = `<div class="top"><span class="av">${esc(initials)}</span><b>${esc(c.shop_name)}</b>${ic('search')}${ic('bell')}<span id="lo" role="button" tabindex="0" style="font-size:13px;color:var(--sky);font-weight:600;cursor:pointer">Sign out</span></div>`;
  let body;
  if (screen === 'kyc') body = `<div class="sheet"><button class="back" id="bk">← Home</button>
      ${v && v.confirm_visitor ? `<div class="msg" style="border-color:#f0b429;background:#fff8e6"><b>Is this person at your counter right now?</b><div style="margin-top:6px">${esc(v.visitor)}</div><div class="note">Confirm only if you booked this visit and can see them. Never hand over your phone.</div>
        <button class="btn primary" id="cvY">Yes, they are here</button><button class="btn" id="cvN">No, I don't see them</button></div>` : ''}
      ${otpDue && v.soundbox_code ? `<div class="sb">Your Soundbox announced the visit code<br><b>${esc(v.soundbox_code)}</b><div class="note" style="color:#bbb">Read it to the visitor only if you booked this visit. Simulated Soundbox.</div></div>` : ''}
      ${msg ? `<div class="msg"><div class="dv">${esc(msg.text)}</div><div class="note">Request ${esc(msg.request_id)}</div></div>` : '<div class="msg">No requests right now.</div>'}
      ${visitAsk ? vinfo.slots.map(x => `<button class="btn primary" data-slot="${esc(x)}">${esc(x)}</button>`).join('') : ''}
      ${waiting && w.requested.length ? `<div style="margin-top:12px"><b>Share from your DigiLocker (simulated)</b><div class="note">Tapping Share lets Paytm fetch only that document straight from its issuer, so you don't need to upload a photo. You'll get a receipt below.</div>
        ${w.documents.filter(d => d.fits_request).map(d => `<div class="msg" style="margin-top:8px"><b>${esc(d.title)}</b><div class="note">${esc(d.proves)}</div>
          <button class="btn primary" data-share="${d.type}">Fetch from DigiLocker &amp; share</button>
          ${w.demo && Object.keys(d.demo_variants).length ? `<div class="note" style="margin-top:8px">Demo only: try a flawed copy <select id="v_${d.type}" style="font:13px Inter;padding:4px;border-radius:8px;max-width:100%"><option value="">choose…</option>${Object.entries(d.demo_variants).map(([k, l]) => `<option value="${k}">${esc(l)}</option>`).join('')}</select> <button class="pill" data-demo="${d.type}" style="margin-top:6px">Share flawed copy</button></div>` : ''}</div>`).join('')}
        <details style="margin-top:8px"><summary class="note">Other documents in your DigiLocker (${w.documents.filter(d => !d.fits_request).length})</summary>${w.documents.filter(d => !d.fits_request).map(d => `<div class="note" style="display:flex;justify-content:space-between;gap:8px;align-items:center;margin-top:6px"><span>${esc(d.title)}</span><button class="pill" data-share="${d.type}">Share</button></div>`).join('')}</details></div>` : ''}
      ${otpDue ? '<button class="btn primary" id="otp">Sign with OTP in this app</button>' : ''}
      ${waiting && msg && /PAN.*(निष्क्रिय|inoperative)/i.test(msg.text) ? '<button class="btn primary" id="panl">I have linked my PAN with Aadhaar</button><div class="note">Demo: this simulates finishing the linking on the Income Tax website.</div>' : ''}
      <button class="btn" id="vr">Is this request really from us?</button><button class="btn" id="visitor">Someone at my shop says they are from Paytm</button><button class="btn" id="hp">Talk to a person</button><button class="btn" id="sp">Stop these messages</button>
      ${(w.shared || []).map(d => `<div class="msg" style="margin-top:10px;border-color:${d.passed ? '#9fd8b4' : '#f3b3a8'}"><b>${d.passed ? '✓ Received' : '✗ Not accepted'}: ${esc(d.title || d.kind)}</b><div class="note">${esc(d.source)} · ${new Date(d.ts * 1000).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}${d.reference ? ' · ref ' + esc(d.reference) : ''}</div>${(d.checks || []).map(x => `<div class="note">${x.ok ? '✓' : '✗'} ${esc(x.check)}</div>`).join('')}<div class="note"><b>${d.passed ? 'Next: a Paytm employee gives final approval.' : 'Next: a Paytm person will contact you.'}</b></div></div>`).join('')}
      <div class="note" id="out" role="status">${c.status === 'PENDING_APPROVAL' ? ((w.shared || []).length ? 'Your document passed the checks. A Paytm employee gives the final approval.' : 'Blossom verified your details from official records. Nothing more is needed from you; a Paytm employee gives the final approval.') : c.status === 'LIVE' ? 'Your KYC is complete. Settlements are running.' : ''}</div></div>`;
  else if (screen === 'choose') body = `<div class="sheet"><button class="back" id="bk">← Home</button>
      <div style="text-align:center;padding:10px 0 4px"><div class="avbig">${blossom(104, {spin: true, orbit: true})}</div><b style="font-size:19px;display:block;margin-top:12px">Phulwanti · KYC helper</b>
      <div class="note">Ask about your KYC in Hindi, Marathi or English. Phulwanti sees only your request's status, never your documents.</div></div>
      <button class="choice" id="goCall" ${s.voice ? '' : 'disabled'}><span class="ci call">${ic('phone')}</span><span><b>Call Phulwanti</b><small>${s.voice ? 'Talk like a phone call. Free, inside the app.' : 'Calls are not switched on yet'}</small></span></button>
      <button class="choice" id="goChat"><span class="ci">${ic('chat')}</span><span><b>Chat with Phulwanti</b><small>Type your question${s.log.length ? ' · see past calls and chats' : ''}</small></span></button></div>`;
  else if (screen === 'saathi') {
    let prev = null;
    const lines = (s.log.length ? s.log : [{ who: 'saathi', channel: 'chat', text: 'Namaste! Main aapke KYC mein madad karta hoon. Kya poochna hai?' }]).map(l => {
      const div = l.channel === 'call' && prev !== 'call' ? `<div class="divider">Call with Phulwanti · ${new Date(l.ts * 1000).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })}</div>`
        : l.channel !== 'call' && prev === 'call' ? '<div class="divider">Call ended</div>' : '';
      prev = l.channel; return div + `<div class="line ${l.who === 'merchant' ? 'me' : ''} ${l.channel === 'call' ? 'oncall' : ''}"><span>${esc(l.text)}</span></div>`;
    }).join('');
    body = `<div class="sheet"><div class="row" style="display:flex;justify-content:space-between;align-items:center"><button class="back" id="bk" style="margin:0">← Home</button>
      ${s.voice ? `<button class="pill" id="goCall">${ic('phone')} Call</button>` : ''}</div><b style="font-size:17px;display:block;margin-top:8px">Phulwanti · KYC helper</b>
      <div class="chat" id="chat">${lines}</div>
      <div class="say"><input id="say" placeholder="Maine kal hi upload kiya tha" enterkeyhint="send"><button class="btn primary" id="send">Send</button></div></div>`;
  }
  else body = `<span class="sim">SIMULATED MERCHANT APP</span>
    <div class="banner"><div class="seal">KYC<br>${open ? '1 step' : '✓'}</div><div><h3>${open ? 'One step to restart your settlements' : 'Your account is in good shape'}</h3><p>${open ? 'Takes about 2 minutes. No shop visit needed.' : 'We will tell you here if anything is needed.'}</p></div></div>
    <div class="sec"><h4>Payments</h4><div class="icons">
      <div class="tile"><div class="ic">${ic('qr')}</div><span>Scan any QR</span></div><div class="tile"><div class="ic">${ic('pay')}</div><span>Collect payment</span></div><div class="tile"><div class="ic">${ic('bank')}</div><span>Settlements</span></div><div class="tile"><div class="ic">${ic('hist')}</div><span>Balance &amp; history</span></div></div></div>
    <div class="kyc"><span class="logo">KYC</span><div class="t"><b>Business KYC</b><span class="${line[1]}">${esc(line[0])}</span></div><button class="pill" id="openk">${open ? 'Complete' : 'View'}</button></div>
    <div class="sec"><h4>Business tools <span>View all →</span></h4><div class="icons">
      <div class="tile"><div class="ic lite">${ic('box')}</div><span>Soundbox</span></div><div class="tile"><div class="ic lite">${ic('kyc')}</div><span>KYC &amp; profile</span></div><div class="tile"><div class="ic lite">${ic('loan')}</div><span>Business loan</span></div>
      <button class="tile hl" id="openS"><span class="coach">Talk to Phulwanti here</span><div class="ic av">${blossom(54, {spin: true})}</div><span>Talk to Phulwanti</span></button></div></div>`;
  app.innerHTML = top + body + `<div class="scan">${ic('qr')} Scan QR</div>`;
  wire();
}

function wire() {
  const cid = ME.case;
  const act = async (a, extra = {}) => { try { return await api(`/api/merchant/${cid}/action`, { action: a, ...extra }); } catch (e) { toast(e.message); } };
  const out = t => { if ($('#out')) $('#out').textContent = t; else toast(t); };
  const go = s => { screen = s; render(); window.scrollTo(0, 0); };
  $('#lo').onclick = async () => { await api('/api/logout', {}); ME = null; login(); };
  if ($('#openk')) $('#openk').onclick = () => go('kyc');
  if ($('#openS')) $('#openS').onclick = () => go('choose');
  if ($('#goChat')) $('#goChat').onclick = () => go('saathi');
  if ($('#goCall')) $('#goCall').onclick = () => startCall(cid);
  if ($('#bk')) $('#bk').onclick = () => go('home');
  const shareDoc = async (type, variant) => { out('Fetching from DigiLocker and checking it…'); const r = await act('share_document', { doc_type: type, variant: variant || null });
    if (r) { const cc = r.certificate_check; toast(cc && !cc.passed ? `We could not accept this ${r.document.toLowerCase()}: ${cc.checks.filter(x => !x.ok).map(x => x.check.toLowerCase()).join('; ')}. A Paytm person will contact you.` : `${r.document} checked: all ${cc ? cc.checks.length : ''} checks passed. An employee will review it.`); await refresh(true); } };
  document.querySelectorAll('[data-share]').forEach(b => b.onclick = () => { b.disabled = true; shareDoc(b.dataset.share).finally(() => { b.disabled = false; }); });
  document.querySelectorAll('[data-demo]').forEach(b => b.onclick = () => { const v = $('#v_' + b.dataset.demo).value; if (!v) return toast('Pick which flaw to try first'); shareDoc(b.dataset.demo, v); });
  if ($('#dl')) $('#dl').onclick = async () => { $('#dl').disabled = true; out('Fetching from DigiLocker and checking it…'); const r = await act('share_digilocker');
    if (r) { toast(r.certificate_check && !r.certificate_check.passed ? 'We could not match this certificate to your PAN. A Paytm person will contact you.' : r.certificate_check ? 'Marriage certificate checked: it links your old and new names. An employee will review it.' : 'Shared. An employee will review it.'); await refresh(true); } };
  document.querySelectorAll('[data-slot]').forEach(b => b.onclick = async () => { b.disabled = true; out('Booking…'); const r = await act('confirm_visit', { slot: b.dataset.slot }); if (r) { toast('Visit booked for ' + b.dataset.slot); screen = 'home'; await refresh(true); } else b.disabled = false; });
  if ($('#cvY')) $('#cvY').onclick = async () => { const r = await act('confirm_visitor', { yes: true }); if (r) { toast(r.message); await refresh(true); } };
  if ($('#cvN')) $('#cvN').onclick = async () => { const r = await act('confirm_visitor', { yes: false }); if (r) { toast(r.message); await refresh(true); } };
  if ($('#otp')) $('#otp').onclick = async () => { const r = await act('enter_otp'); if (r) { toast('Signed with OTP in your own app'); await refresh(true); } };
  if ($('#vr')) $('#vr').onclick = async () => out((await api('/api/verify/' + encodeURIComponent(data.c.inbox.slice(-1)[0]?.request_id || 'NONE'))).message);
  if ($('#panl')) $('#panl').onclick = async () => { $('#panl').disabled = true; const r = await act('pan_linked'); if (r) { toast(r.message); await refresh(true); } };
  if ($('#visitor')) $('#visitor').onclick = async () => { const r = await act('check_visitor'); if (r) out(r.message); };
  if ($('#hp')) $('#hp').onclick = async () => { const r = await act('talk_to_person'); if (r) out(r.message); };
  if ($('#sp')) $('#sp').onclick = async () => { const r = await act('stop'); if (r) out(r.message); };
  if (screen === 'saathi') saathi(cid);
}

function saathi(cid) {
  const chat = $('#chat'); chat.scrollTop = chat.scrollHeight;
  const typing = t => { if (t) chat.insertAdjacentHTML('beforeend', `<div class="line me"><span>${esc(t)}</span></div>`); chat.insertAdjacentHTML('beforeend', '<div class="line" id="typing"><span>Phulwanti is checking…</span></div>'); chat.scrollTop = chat.scrollHeight; };
  const done = async r => { busy = false; await refresh(true); if (r && r.audio) new Audio('data:audio/mpeg;base64,' + r.audio).play().catch(() => {}); };
  const send = async () => {
    const t = $('#say').value.trim(); if (!t) return;
    $('#say').value = ''; $('#say').blur(); typing(t); busy = true;
    try { await done(await api(`/api/merchant/${cid}/saathi`, { text: t })); } catch (e) { busy = false; toast(e.message); $('#typing')?.remove(); }
  };
  $('#send').onclick = send; $('#say').onkeydown = e => { if (e.key === 'Enter') send(); };
}

/* ---------- live call with Phulwanti (ElevenLabs voice agent; code performs every action) ---------- */
let CALL = null;
async function startCall(cid) {
  screen = 'call';
  const ov = document.createElement('div'); ov.className = 'callscreen'; ov.id = 'callscreen';
  ov.innerHTML = `<div class="ctop"><span class="sim" style="margin:0;background:rgba(255,255,255,.12);color:#ffd88a">SIMULATED · voice by ElevenLabs</span></div>
    <div class="cmid"><div class="callav" id="orb">${blossom(160, {spin: true, orbit: true})}</div><h2>Phulwanti</h2><div class="cstate" id="cstate">Connecting…</div><div class="ctime" id="ctime">00:00</div>
    <div class="caption" id="caption"></div></div>
    <div class="cbtns"><button class="cb" id="cmute" aria-label="mute">${ic('mute')}<small>Mute</small></button>
    <button class="cb end" id="cend" aria-label="end call">${ic('phone')}<small>End</small></button>
    <button class="cb" id="cchat" aria-label="chat">${ic('chat')}<small>Chat</small></button></div>`;
  document.body.appendChild(ov);
  const orb = ov.querySelector('#orb');
  const transcript = [], t0 = Date.now();
  let conv = null, ended = false, muted = false, raf = 0, tick = 0;
  let expression = 'happy';
  const updateMouth = () => {
    if (ended || expression !== 'speaking' || !conv) return;
    blossomExpression(orb, expression, conv.getOutputVolume?.() || 0);
    raf = requestAnimationFrame(updateMouth);
  };
  const setExpression = next => {
    cancelAnimationFrame(raf);
    expression = next;
    blossomExpression(orb, next);
    updateMouth();
  };
  const st = t => { const e = $('#cstate'); if (e) e.textContent = t; };
  const finish = async (why) => {
    if (ended) return; ended = true; cancelAnimationFrame(raf); clearInterval(tick);
    st(why || 'Call ended');
    setExpression('happy');
    try { await conv?.endSession(); } catch {}
    const secs = (Date.now() - t0) / 1000;
    try { if (transcript.length) await api(`/api/merchant/${cid}/call/end`, { transcript, conversation_id: conv?.getId?.() || null, seconds: secs }); } catch (e) { toast(e.message); }
    setTimeout(async () => { ov.remove(); CALL = null; screen = 'saathi'; await refresh(true); window.scrollTo(0, 0); }, 700);
  };
  $('#cend').onclick = () => finish('Call ended');
  $('#cchat').onclick = () => finish('Switching to chat');
  $('#cmute').onclick = () => { muted = !muted; conv?.setMicMuted(muted); $('#cmute').classList.toggle('on', muted); $('#cmute small').textContent = muted ? 'Unmute' : 'Mute'; };
  try {
    if (!navigator.mediaDevices?.getUserMedia) throw new Error('This browser blocks the microphone on this address (it needs https or localhost).');
    await navigator.mediaDevices.getUserMedia({ audio: true }).then(s => s.getTracks().forEach(t => t.stop()));
    const [{ Conversation }, cfg] = await Promise.all([import('https://cdn.jsdelivr.net/npm/@elevenlabs/client@1.36.1/+esm'), api(`/api/merchant/${cid}/call/start`, {})]);
    if (ended) return;
    conv = await Conversation.startSession({
      signedUrl: cfg.signed_url, dynamicVariables: cfg.dynamic_variables,
      clientTools: {
        set_followup: async p => (await api(`/api/merchant/${cid}/call/tool`, { name: 'set_followup', params: p })).result,
        request_person: async p => (await api(`/api/merchant/${cid}/call/tool`, { name: 'request_person', params: p })).result,
        get_submission_status: async () => (await api(`/api/merchant/${cid}/call/tool`, { name: 'get_submission_status', params: {} })).result,
      },
      onConnect: () => {
        if (ended) return;
        st('Listening…');
        setExpression('listening');
        tick = setInterval(() => {
          const seconds = Math.floor((Date.now() - t0) / 1000);
          const timer = ov.querySelector('#ctime');
          if (timer) timer.textContent = [Math.floor(seconds / 60), seconds % 60].map(n => String(n).padStart(2, '0')).join(':');
        }, 500);
      },
      onModeChange: ({ mode }) => {
        if (ended) return;
        const speaking = mode === 'speaking';
        st(speaking ? 'Phulwanti is speaking' : 'Listening…');
        setExpression(speaking ? 'speaking' : 'listening');
      },
      onMessage: ({ message, source }) => { transcript.push({ role: source === 'user' ? 'user' : 'ai', text: message, ts: Date.now() / 1000 }); const c = $('#caption'); if (c) c.innerHTML = `<b>${source === 'user' ? 'You' : 'Phulwanti'}:</b> ${esc(message)}`; },
      onDisconnect: () => finish('Call ended'),
      onError: m => { toast(String(m)); },
    });
    if (ended) {
      await conv.endSession();
      return;
    }
    CALL = conv;
    updateMouth();
  } catch (e) { if (!ended) { toast(e.message); finish('Could not connect'); } }
}

boot().catch(e => app.innerHTML = `<p style="padding:20px">Could not reach the server: ${esc(e.message)}</p>`);
