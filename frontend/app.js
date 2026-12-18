const $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const api = (p, o) => fetch(p, o).then(async r => {
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.status);
  return r.status === 204 ? null : r.json();
});
const hl = (s, q) => { s = String(s ?? ''); if (!q) return esc(s);
  const rq = q.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  return s.split(new RegExp('(' + rq + ')', 'ig')).map((p, i) => i % 2 ? '<mark>' + esc(p) + '</mark>' : esc(p)).join(''); };
const fmt = d => d ? new Date(d).toLocaleString('ru-RU', {day:'2-digit',month:'2-digit',year:'2-digit',hour:'2-digit',minute:'2-digit'}) : '—';
const lastLine = s => (s || '').split('\n').filter(Boolean).pop() || '';

const FIELDS = [
  {k:'offer_name',l:'Оффер'},{k:'partner_name',l:'Партнёр'},{k:'category',l:'Категория'},
  {k:'reward_info',l:'Вознаграждение'},{k:'description',l:'Описание'},{k:'conditions',l:'Условия'},
  {k:'reward_amount',l:'Сумма'},{k:'reward_currency',l:'Валюта'},{k:'partner_url',l:'URL партнёра'},
  {k:'advertiser_name',l:'Рекламодатель'},{k:'advertiser_inn',l:'ИНН'},{k:'erid',l:'erid'},
  {k:'badge',l:'Бейдж'},{k:'promo_code',l:'Промокод'},{k:'image_url',l:'Картинка'},{k:'cta_text',l:'CTA'},
];
const COLS = [...FIELDS, {k:'extraction_source',l:'Источник'}];
const PRESETS = {
  default:['offer_name','partner_name','category','reward_info','erid','extraction_source'],
  full:COLS.map(c=>c.k),
  legal:['offer_name','advertiser_name','advertiser_inn','erid','promo_code','partner_url'],
};
const S = {
  comp:[], offers:[], runs:{}, runsAll:[], progress:{}, lastStatus:{}, counts:{}, alerts:[],
  summary:[], missing:[], missingComp:null, missingName:'',
  sel:new Set(), cols:JSON.parse(localStorage.getItem('cols')||'null')||PRESETS.default,
  view:localStorage.getItem('view')||'default', sort:{k:'id',dir:-1},
  q:'', compFilter:'', drawer:null, drawerTab:'card', editOriginal:null,
  editCompId:null, undo:null,
};
const isOwn = c => /dealsy/i.test(c.name||'') || /dealsy/i.test(c.base_url||'');
const compName = id => (S.comp.find(c=>c.id===id)||{}).name || ('#'+id);

function toast(msg, type='', undo=null){
  const t = document.createElement('div');
  t.className = 'toast ' + type;
  t.innerHTML = `<span>${esc(msg)}</span>` + (undo ? '<button class="btn ghost" data-action="undo">Отменить</button>' : '');
  if (undo) S.undo = undo;
  $('#toasts').appendChild(t);
  setTimeout(() => { t.remove(); if (undo && S.undo === undo) S.undo = null; }, 7000);
}
function closeCols(){ document.querySelectorAll('details.cols').forEach(d => d.open = false); }

/* ---------- tabs ---------- */
function setTab(name){
  closeCols();
  document.querySelectorAll('.tab-btn').forEach(b => b.classList.toggle('active', b.dataset.tab === name));
  document.querySelectorAll('.tab').forEach(s => s.classList.toggle('open', s.id === 'tab-' + name));
  if (name === 'competitors'){ loadCompetitors(); renderHistory(); }
  if (name === 'offers') loadOffers();
  if (name === 'analytics'){ loadSummary(); loadAlerts(); }
}

async function loadCounts(){
  const d = await api('/api/offers/counts');
  S.counts = Object.fromEntries(Object.entries(d).map(([k,v]) => [+k, v]));
}

function statusHtml(r){
  if (!r) return '<span class="badge idle">—</span>';
  let h = `<span class="badge ${r.status}">${r.status}</span>`;
  if (r.status === 'failed') h += `<div class="err">${esc(lastLine(r.error_log))}</div>`;
  if (r.status === 'running'){
    const p = S.progress[r.id];
    const pct = p && p.total > 0 ? Math.min(100, Math.round(p.done / p.total * 100)) : null;
    h += `<div class="prog"><div class="prog-track"><div class="prog-fill ${pct===null?'indet':''}" style="width:${pct===null?35:pct}%"></div></div>
      <div class="prog-label"><span>${esc(p ? (p.detail || p.stage) : 'запуск…')}</span>${pct!==null?`<span>${pct}%</span>`:''}
      <button class="btn stop" data-action="stop-run" data-id="${r.id}" style="padding:2px 8px;font-size:11px">⏹ стоп</button></div></div>`;
  }
  return h;
}
function renderCompStatus(){
  document.querySelectorAll('#comp-body tr[data-id]').forEach(tr => {
    const cell = tr.querySelector('td.status');
    if (cell) cell.innerHTML = statusHtml(S.runs[+tr.dataset.id]);
  });
}
async function loadCompetitors(){
  S.comp = await api('/api/competitors?include_deleted=' + $('#opt-deleted').checked);
  $('#comp-count').textContent = S.comp.length + ' витрин';
  $('#comp-body').innerHTML = S.comp.map((c, i) => {
    const act = c.is_deleted
      ? `<button class="btn ok" data-action="restore-comp" data-id="${c.id}">↩ Восстановить</button>`
      : `<button class="btn primary" data-action="run" data-id="${c.id}">Собрать</button>
         <button class="icon-btn" data-action="edit-comp" data-id="${c.id}" title="Правка">✎</button>
         <button class="icon-btn" data-action="del-comp" data-id="${c.id}" title="Скрыть">🗑</button>`;
    return `<tr data-id="${c.id}" class="reveal" style="animation-delay:${i*40}ms">
      <td>${c.id}</td><td>${esc(c.name)}${c.is_deleted?' <i class="lock">(удалён)</i>':''}${isOwn(c)?' <span class="badge success">наш</span>':''}</td>
      <td>${esc(c.base_url)}</td><td>${S.counts[c.id]??0}</td><td class="status">${statusHtml(S.runs[c.id])}</td><td>${fmt(c.last_scraped_at)}</td>
      <td class="ta-r">${act}</td></tr>`;
  }).join('') || '<tr><td colspan="7" class="hint">Пока пусто — добавь витрину выше.</td></tr>';
}
function renderHistory(){
  const rs = S.runsAll.slice(0, 15);
  $('#hist-body').innerHTML = rs.map(r => `<tr>
    <td>${r.id}</td><td>${esc(compName(r.competitor_id))}</td><td><span class="badge ${r.status}">${r.status}</span></td>
    <td>${r.offers_extracted}</td><td>${r.offers_new}</td><td>${r.offers_updated}</td>
    <td>${r.cards_found}</td><td>${r.popups_opened}</td><td>${fmt(r.finished_at)}</td></tr>`).join('')
    || '<tr><td colspan="9" class="hint">Запусков ещё не было.</td></tr>';
}

async function pollRuns(){
  let rs = [];
  try { rs = await api('/api/scraping/runs?limit=100'); }
  catch (e) { setTimeout(pollRuns, 4000); return; }
  S.runsAll = rs;
  S.runs = {}; rs.forEach(r => { if (!S.runs[r.competitor_id] || r.id > S.runs[r.competitor_id].id) S.runs[r.competitor_id] = r; });
  const running = rs.filter(r => r.status === 'running');
  const prog = await Promise.all(running.map(r => api(`/api/scraping/runs/${r.id}/progress`).catch(() => null)));
  S.progress = {}; running.forEach((r, i) => { if (prog[i]) S.progress[r.id] = prog[i]; });
  const finished = rs.filter(r => S.lastStatus[r.id] === 'running' && r.status !== 'running');
  rs.forEach(r => S.lastStatus[r.id] = r.status);
  renderCompStatus(); renderHistory();
  if (finished.length){
    await loadCounts(); await loadCompetitors();
    if ($('#tab-offers').classList.contains('open')) loadOffers();
    loadAlerts();
    for (const r of finished){
      if (r.status === 'success')
        toast(`${compName(r.competitor_id)}: обработано ${r.offers_extracted}, новых ${r.offers_new}, обновлено ${r.offers_updated}. В БД: ${S.counts[r.competitor_id]??0}`, 'ok');
      else if (r.status === 'stopped')
        toast(`${compName(r.competitor_id)}: остановлен, сохранено ${r.offers_extracted} (новых ${r.offers_new}, обновлено ${r.offers_updated})`, 'warn');
      else
        toast(`${compName(r.competitor_id)}: сбор упал — ${lastLine(r.error_log)||'ошибка'}`, 'danger');
    }
  }
  if (running.length) setTimeout(pollRuns, 2000);
}

/* ---------- offers ---------- */
function renderChooser(){
  $('#col-chooser').innerHTML = COLS.map(c =>
    `<label class="chk"><input type="checkbox" data-col="${c.k}" ${S.cols.includes(c.k)?'checked':''}><span>${c.l}</span></label>`).join('');
}
async function loadOfferFilter(){
  const cs = await api('/api/competitors?include_deleted=true');
  $('#offer-comp').innerHTML = '<option value="">Все конкуренты</option>' +
    cs.map(c => `<option value="${c.id}" ${S.compFilter==c.id?'selected':''}>${esc(c.name)}${isOwn(c)?' (наш)':''}</option>`).join('');
}
async function loadOffers(){
  const st = $('#offer-status').value;
  const scope = st==='deleted' ? 'only_deleted=true' : st==='all' ? 'include_deleted=true' : '';
  let os = await api(`/api/offers?limit=200${scope?'&'+scope:''}${S.compFilter?'&competitor_id='+S.compFilter:''}${S.q?'&q='+encodeURIComponent(S.q):''}`);
  const {k, dir} = S.sort;
  os.sort((a,b) => { const x=a[k]??'', y=b[k]??''; return (typeof x==='number'&&typeof y==='number') ? (x-y)*dir : String(x).localeCompare(String(y),'ru')*dir; });
  S.offers = os;
  $('#offer-count').textContent = os.length + ' записей';
  const cols = COLS.filter(c => S.cols.includes(c.k));
  $('#offer-head').innerHTML = '<tr><th></th>' + cols.map(c =>
    `<th class="sortable" data-action="sort" data-k="${c.k}">${c.l}${S.sort.k===c.k?(S.sort.dir>0?' ↑':' ↓'):''}</th>`).join('') + '<th class="ta-r"></th></tr>';
  $('#offer-body').innerHTML = os.map((o,i) => {
    const cells = cols.map(c => `<td>${hl(o[c.k], S.q)}${(o.manual_fields||[]).includes(c.k)?' <span class="lock">🔒</span>':''}</td>`).join('');
    const act = o.is_deleted
      ? `<button class="btn ok" data-action="restore-offer" data-id="${o.id}">↩</button>`
      : `<button class="icon-btn" data-action="open-offer" data-id="${o.id}" title="Просмотр">👁</button>
         <button class="icon-btn" data-action="edit-offer" data-id="${o.id}" title="Правка">✎</button>
         <button class="icon-btn" data-action="del-offer" data-id="${o.id}" title="Скрыть">🗑</button>`;
    return `<tr class="reveal" style="animation-delay:${Math.min(i,20)*25}ms">
      <td><input type="checkbox" data-select="${o.id}" ${S.sel.has(o.id)?'checked':''}></td>${cells}<td class="ta-r">${act}</td></tr>`;
  }).join('') || '<tr><td colspan="20" class="hint">Ничего не найдено.</td></tr>';
  updateBulk();
}
function updateBulk(){
  const n = S.sel.size;
  $('#bulkbar').hidden = n === 0;
  $('#bulk-count').textContent = 'Выбрано: ' + n;
  $('#compare-count').textContent = n;
}

/* ---------- drawer ---------- */
function offerCard(o){ return `<div class="ow-card">${o.image_url?`<img src="${esc(o.image_url)}" alt="">`:''}<div>
  ${o.badge?`<span class="badge hit">${esc(o.badge)}</span>`:''}<div class="ow-title">${esc(o.offer_name)}</div>
  <div class="ow-partner">${esc(o.partner_name||'')}</div>${o.reward_info?`<div class="ow-reward">${esc(o.reward_info)}</div>`:''}
  <button class="btn ow-cta">${esc(o.cta_text||'Получить')}</button></div></div>`; }
function offerPopup(o){ return `<div class="ow-popup">${o.image_url?`<img class="ow-cover" src="${esc(o.image_url)}" alt="">`:''}
  ${o.badge?`<span class="badge hit">${esc(o.badge)}</span>`:''}<h2>${esc(o.offer_name)}</h2>
  <div class="ow-partner">${esc(o.partner_name||'')}</div>${o.reward_info?`<div class="ow-reward">${esc(o.reward_info)}</div>`:''}
  ${o.description?`<p>${esc(o.description)}</p>`:''}${o.conditions?`<div class="ow-cond"><b>Условия</b>\n${esc(o.conditions)}</div>`:''}
  <button class="btn ow-cta">${esc(o.cta_text||'Получить')}</button>
  <div class="ow-legal">${esc(o.advertiser_name||'')}${o.advertiser_inn?', ИНН '+esc(o.advertiser_inn):''}${o.erid?', erid '+esc(o.erid):''}</div></div>`; }
function editForm(o){
  return FIELDS.map(f => {
    const locked = (o.manual_fields||[]).includes(f.k); const v = o[f.k] ?? '';
    const inp = (f.k==='description'||f.k==='conditions')
      ? `<textarea name="${f.k}" rows="3">${esc(v)}</textarea>` : `<input name="${f.k}" value="${esc(v)}">`;
    return `<label class="edit-row ${locked?'locked':''}"><span>${f.l} ${locked?'🔒':''}
      ${locked?`<button class="btn ghost" data-action="unlock" data-id="${o.id}" data-f="${f.k}">🔓 снять</button>`:''}</span>${inp}</label>`;
  }).join('') + `<div class="toolbar"><button class="btn primary" data-action="save-offer" data-id="${o.id}">Сохранить</button></div>
  <p class="hint">Изменённые поля блокируются (🔒) и не перезаписываются сборщиком.</p>`;
}
async function openDrawer(id, tab){
  S.drawer = await api('/api/offers/' + id); S.editOriginal = {...S.drawer}; S.drawerTab = tab;
  $('#drawer').classList.add('open'); $('#drawer-scrim').classList.add('open');
  renderDrawer();
}
function renderDrawer(){
  const o = S.drawer; if (!o) return;
  const t = S.drawerTab;
  $('#drawer-body').innerHTML =
    t==='edit' ? editForm(o) :
    t==='raw' ? '<pre class="raw">загрузка…</pre>' :
    t==='popup' ? offerPopup(o) : offerCard(o);
  if (t==='raw') api('/api/offers/'+o.id+'/html').then(r => { const p=$('#drawer-body pre'); if(p) p.textContent = r.raw_html || '(нет)'; });
}
function closeDrawer(){ $('#drawer').classList.remove('open'); $('#drawer-scrim').classList.remove('open'); S.drawer=null; }

/* ---------- modals ---------- */
function openModal(id){ $(id).classList.add('open'); }
function closeModals(){ document.querySelectorAll('.modal.open').forEach(m => m.classList.remove('open')); }
async function openCompModal(id){
  const c = await api('/api/competitors/' + id); S.editCompId = id;
  $('#comp-modal-title').textContent = 'Конкурент #' + id;
  $('#comp-modal-body').innerHTML = `
    <label class="edit-row"><span>Название</span><input id="m-name" value="${esc(c.name)}"></label>
    <label class="edit-row"><span>URL</span><input id="m-url" value="${esc(c.base_url)}"></label>
    <label class="edit-row"><span>Заметки</span><input id="m-notes" value="${esc(c.notes||'')}"></label>
    <label class="chk"><input type="checkbox" id="m-active" ${c.is_active?'checked':''}><span>активен</span></label>`;
  openModal('#comp-modal');
}
async function openCompare(ids, note){
  ids = ids || [...S.sel];
  if (ids.length < 2) { toast('Выбери 2–3 оффера чекбоксами', 'warn'); return; }
  const [os, cs] = await Promise.all([
    Promise.all(ids.map(id => api('/api/offers/' + id))),
    api('/api/competitors?include_deleted=true'),
  ]);
  const own = id => { const c = cs.find(x=>x.id===id); return c ? isOwn(c) : false; };
  const cname = id => { const c = cs.find(x=>x.id===id); return c ? c.name : '#'+id; };
  const rows = [...FIELDS, {k:'extraction_source',l:'Источник'}];
  $('#compare-modal .modal-head h3').textContent = note ? 'Ближайший наш vs конкурент' : 'Сравнение офферов';
  let h = '<p class="hint">' + (note ? 'Похожесть: ' + esc(note) + '. ' : '') +
    'Зелёная колонка — наш оффер (dealsy), синяя — конкурент. Строки чередуются; жёлтым подсвечены различающиеся значения.</p>';
  h += '<div class="table-wrap cmp-wrap"><table class="grid cmp"><thead><tr><th>Поле</th>' +
    os.map(o => `<th class="${own(o.competitor_id)?'our':'theirs'}">${own(o.competitor_id)?'НАШ':'КОНКУРЕНТ'} · ${esc(cname(o.competitor_id))}<br><span class="sub">${esc(o.offer_name)}</span></th>`).join('') + '</tr></thead><tbody>';
  for (const f of rows){
    const vals = os.map(o => String(o[f.k] ?? '')); const diff = new Set(vals).size > 1;
    h += `<tr><td>${f.l}</td>` + os.map((o,i) => `<td class="${own(o.competitor_id)?'our':''} ${diff?'diff':''}">${esc(vals[i])}</td>`).join('') + '</tr>';
  }
  $('#compare-body').innerHTML = h + '</tbody></table></div>';
  openModal('#compare-modal');
}

/* ---------- analytics ---------- */
async function loadSummary(){
  S.summary = await api('/api/analytics/summary');
  const tot = S.summary.reduce((a,r)=>a+r.total_offers,0);
  const miss = S.summary.reduce((a,r)=>a+r.missing_offers,0);
  $('#stat-row').innerHTML = `
    <div class="stat reveal"><div class="n">${S.summary.length}</div><div class="l">конкурентов</div></div>
    <div class="stat reveal" style="animation-delay:60ms"><div class="n">${tot}</div><div class="l">офферов у конкурентов</div></div>
    <div class="stat reveal" style="animation-delay:120ms"><div class="n">${miss}</div><div class="l">нет у нас (оценка)</div></div>
    <div class="stat reveal" style="animation-delay:180ms"><div class="n">${tot?Math.round(miss/tot*100):0}%</div><div class="l">покрытие рынка</div></div>`;
  $('#sum-body').innerHTML = S.summary.map(r => `<tr>
    <td>${esc(r.competitor_name)}</td><td>${r.total_offers}</td><td><span class="badge hit">${r.missing_offers}</span></td>
    <td class="ta-r"><button class="btn ghost" data-action="load-missing" data-id="${r.competitor_id}" data-name="${esc(r.competitor_name)}">Показать</button></td></tr>`).join('');
}
async function loadAlerts(){
  S.alerts = await api('/api/analytics/alerts');
  const n = S.alerts.length;
  const pill = $('#alerts-count');
  pill.hidden = n === 0; pill.textContent = n;
  $('#alerts-panel').hidden = n === 0;
  $('#alerts-body').innerHTML = S.alerts.map(a => `<div class="alert ${a.severity}">
    <span class="badge ${a.severity==='danger'?'failed':'hit'}">${a.type}</span>
    <span class="a-name">${esc(a.name)}</span><span class="a-msg">${esc(a.message)}</span>
    <button class="btn ghost" data-action="run" data-id="${a.competitor_id}" style="margin-left:auto">Пересобрать</button></div>`).join('');
}
async function loadMissing(cid, name){
  S.missingComp = cid; S.missingName = name;
  $('#missing-title').textContent = 'Нет у нас — ' + name;
  $('#csv-comp-btn').hidden = false;
  S.missing = await api('/api/analytics/missing?competitor_id=' + cid);
  $('#missing-body').innerHTML = S.missing.map(o => `<tr>
    <td><input type="checkbox" data-select="${o.id}" ${S.sel.has(o.id)?'checked':''}></td>
    <td>${esc(o.offer_name)}</td><td>${esc(o.partner_name||'')}</td><td>${esc(o.advertiser_name||'')}</td>
    <td>${esc(o.reward_info||'')}</td>
    <td class="ta-r"><button class="btn ghost" data-action="closest" data-id="${o.id}">≈ наш</button></td></tr>`).join('')
    || '<tr><td colspan="6" class="hint">Всё покрыто.</td></tr>';
}

/* ---------- events ---------- */
document.addEventListener('click', async e => {
  if (!e.target.closest('.cols')) closeCols();
  const b = e.target.closest('[data-action]'); if (!b) return;
  const a = b.dataset.action, id = +b.dataset.id;
  try {
    if (a==='tab') setTab(b.dataset.tab);
    else if (a==='refresh'){ await loadCounts(); loadCompetitors(); renderHistory(); loadOffers(); loadSummary(); loadAlerts(); }
    else if (a==='run'){
      const lim = +($('#run-limit').value||0);
      const run = await api(`/api/scraping/run/${id}?popups=true&llm=true&headed=${$('#opt-headed').checked}&limit=${lim}`,{method:'POST'});
      S.runs[id] = run; S.lastStatus[run.id] = 'running'; renderCompStatus();
      toast('Сбор запущен','ok'); pollRuns();
    }
    else if (a==='stop-run'){ await api(`/api/scraping/runs/${id}/stop`,{method:'POST'}); toast('Останавливаю, сохраню что успел…','warn'); pollRuns(); }
    else if (a==='edit-comp') openCompModal(id);
    else if (a==='del-comp'){ const c=S.comp.find(x=>x.id===id); await api('/api/competitors/'+id,{method:'DELETE'}); toast('Скрыт: '+(c?.name||id),'warn',{type:'comp',ids:[id]}); loadCompetitors(); loadCounts(); }
    else if (a==='restore-comp'){ await api('/api/competitors/'+id+'/restore',{method:'POST'}); toast('Восстановлен','ok'); loadCompetitors(); loadCounts(); }
    else if (a==='save-comp'){ await api('/api/competitors/'+S.editCompId,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:$('#m-name').value,base_url:$('#m-url').value,notes:$('#m-notes').value,is_active:$('#m-active').checked})}); closeModals(); loadCompetitors(); toast('Сохранено','ok'); }
    else if (a==='sort'){ const k=b.dataset.k; S.sort = S.sort.k===k ? {k,dir:-S.sort.dir} : {k,dir:1}; loadOffers(); }
    else if (a==='open-offer') openDrawer(id,'card');
    else if (a==='edit-offer') openDrawer(id,'edit');
    else if (a==='del-offer'){ await api('/api/offers/'+id,{method:'DELETE'}); toast('Оффер скрыт','warn',{type:'offer',ids:[id]}); loadOffers(); loadCounts(); }
    else if (a==='restore-offer'){ await api('/api/offers/'+id+'/restore',{method:'POST'}); toast('Восстановлен','ok'); loadOffers(); loadCounts(); }
    else if (a==='bulk-hide'){ const ids=[...S.sel]; await Promise.all(ids.map(i=>api('/api/offers/'+i,{method:'DELETE'}))); S.sel.clear(); toast('Скрыто: '+ids.length,'warn',{type:'offer',ids}); loadOffers(); loadCounts(); }
    else if (a==='bulk-clear'){ S.sel.clear(); loadOffers(); }
    else if (a==='compare') openCompare();
    else if (a==='closest'){ const r=await api('/api/analytics/closest?offer_id='+id); toast('Ближайший наш (score '+r.score+'): '+r.offer.offer_name,'ok'); openCompare([id, r.offer.id], String(r.score)); }
    else if (a==='load-missing') loadMissing(id, b.dataset.name);
    else if (a==='export-csv'){ location.href = '/api/analytics/missing.csv'; }
    else if (a==='export-csv-comp'){ location.href = '/api/analytics/missing.csv?competitor_id=' + S.missingComp; }
    else if (a==='drawer-tab'){ S.drawerTab=b.dataset.t; renderDrawer(); }
    else if (a==='close-drawer') closeDrawer();
    else if (a==='close-modal') closeModals();
    else if (a==='unlock'){ S.drawer=await api('/api/offers/'+id+'/locks',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({fields:[b.dataset.f],locked:false})}); S.editOriginal={...S.drawer}; renderDrawer(); loadOffers(); }
    else if (a==='save-offer'){
      const ch={}; $('#drawer-body').querySelectorAll('[name]').forEach(el=>{ const ov=String(S.editOriginal[el.name]??''); if(el.value!==ov) ch[el.name]=el.value; });
      if(Object.keys(ch).length){ S.drawer=await api('/api/offers/'+id,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify(ch)}); S.editOriginal={...S.drawer}; toast('Сохранено и заблокировано 🔒','ok'); }
      S.drawerTab='card'; renderDrawer(); loadOffers();
    }
    else if (a==='undo'){ const u=S.undo; if(!u) return; S.undo=null;
      await Promise.all(u.ids.map(i=>api(`/api/${u.type==='comp'?'competitors':'offers'}/${i}/restore`,{method:'POST'})));
      toast('Отменено','ok'); loadCompetitors(); loadOffers(); loadCounts(); }
  } catch (err){ toast('Ошибка: ' + err.message, 'danger'); }
});
document.addEventListener('change', e => {
  const t = e.target;
  if (t.dataset.select){ const id=+t.dataset.select; t.checked?S.sel.add(id):S.sel.delete(id); updateBulk(); }
  else if (t.dataset.col){ S.cols=[...$('#col-chooser').querySelectorAll('input:checked')].map(x=>x.dataset.col); localStorage.setItem('cols',JSON.stringify(S.cols)); loadOffers(); }
  else if (t.id==='opt-deleted') loadCompetitors();
  else if (t.id==='offer-status') loadOffers();
  else if (t.id==='offer-comp'){ S.compFilter=t.value; loadOffers(); }
  else if (t.id==='offer-view'){ S.view=t.value; S.cols=PRESETS[t.value]; localStorage.setItem('view',t.value); localStorage.setItem('cols',JSON.stringify(S.cols)); renderChooser(); loadOffers(); }
});
let qT;
document.addEventListener('input', e => {
  if (e.target.id==='offer-q'){ clearTimeout(qT); qT=setTimeout(()=>{ S.q=e.target.value.trim(); loadOffers(); },250); }
});
$('#add-comp').addEventListener('submit', async e => {
  e.preventDefault(); const f=new FormData(e.target);
  try { await api('/api/competitors',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:f.get('name'),base_url:f.get('base_url')})}); e.target.reset(); loadCompetitors(); toast('Добавлено','ok'); }
  catch(err){ toast('Ошибка: '+err.message,'danger'); }
});
document.addEventListener('keydown', e => { if(e.key==='Escape'){ closeModals(); closeDrawer(); closeCols(); } });
document.querySelectorAll('.modal').forEach(m => m.addEventListener('click', e => { if(e.target===m) closeModals(); }));

/* ---------- init ---------- */
$('#offer-view').value = S.view;
renderChooser();
loadOfferFilter();
loadCounts().then(loadCompetitors);
loadOffers();
loadSummary();
loadAlerts();
pollRuns();