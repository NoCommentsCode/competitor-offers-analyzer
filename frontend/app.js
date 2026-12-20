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
const csvCell = s => '"' + String(s ?? '').replace(/"/g, '""') + '"';
const INFLIGHT = new Set();
const BUSY_ACTIONS = new Set(['closest','closest-force','refresh','load-missing','compare','run','stop-run',
  'del-offer','restore-offer','bulk-hide','del-comp','restore-comp','save-comp','save-offer','unlock']);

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
const PRESET_LABELS = {default:'базовый', full:'полный', legal:'юридический'};
const MISS_DEFAULT = ['offer_name','partner_name','advertiser_name','reward_info','category','erid'];
const HUES = ['#5865f2','#4cc9f0','#3ddc84','#ffb454','#ff5ca8','#ff5c5c','#a78bfa','#22d3ee'];
const SEARCH_KEYS = ['offer_name','partner_name','description','conditions','reward_info','category','advertiser_name','erid','promo_code'];

const S = {
  comp:[], offers:[], runs:{}, runsAll:[], progress:{}, lastStatus:{}, counts:{}, alerts:[],
  summary:[], sumSort:{k:'missing_offers',dir:-1},
  missingAll:[], missingComp:null, missingName:'', mq:'', mcat:'', msort:{k:'offer_name',dir:1},
  mcols:JSON.parse(localStorage.getItem('mcols')||'null')||MISS_DEFAULT,
  mview:localStorage.getItem('mview')||'default',
  sel:new Set(), cols:JSON.parse(localStorage.getItem('cols')||'null')||PRESETS.default,
  view:localStorage.getItem('view')||'default', sort:{k:'id',dir:-1},
  q:'', compFilter:'', drawer:null, drawerTab:'card', editOriginal:null,
  editCompId:null, undo:null, cmpOffers:[], cmpNote:'', cmpDiff:false,
  density:localStorage.getItem('density')||'normal',
};
const isOwn = c => /dealsy/i.test(c.name||'') || /dealsy/i.test(c.base_url||'');
const compName = id => (S.comp.find(c=>c.id===id)||{}).name || ('#'+id);
const cmp = (a,b,k,dir) => { const x=a[k]??'', y=b[k]??'';
  return (typeof x==='number'&&typeof y==='number') ? (x-y)*dir : String(x).localeCompare(String(y),'ru')*dir; };

function toast(msg, type='', undo=null){
  const t = document.createElement('div');
  t.className = 'toast ' + type;
  t.innerHTML = `<span>${esc(msg)}</span>` + (undo ? '<button class="btn ghost" data-action="undo">Отменить</button>' : '');
  if (undo) S.undo = undo;
  $('#toasts').appendChild(t);
  setTimeout(() => { t.remove(); if (undo && S.undo === undo) S.undo = null; }, 7000);
}
function closeCols(){ document.querySelectorAll('details.cols').forEach(d => d.open = false); }
function applyDensity(){ document.body.classList.toggle('compact', S.density === 'compact'); }

function setTab(name){
  closeCols();
  document.querySelectorAll('.tab-btn').forEach(b => b.classList.toggle('active', b.dataset.tab === name));
  document.querySelectorAll('.tab').forEach(s => s.classList.toggle('open', s.id === 'tab-' + name));
  if (name === 'competitors'){ loadCompetitors(); renderHistory(); }
  if (name === 'offers') loadOffers();
  if (name === 'analytics'){ loadSummary(); loadAlerts(); }
}

/* ---------- competitors / runs ---------- */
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
  $('#hist-body').innerHTML = S.runsAll.slice(0,15).map(r => `<tr>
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
        toast(`${compName(r.competitor_id)}: остановлен, сохранено ${r.offers_extracted}`, 'warn');
      else
        toast(`${compName(r.competitor_id)}: сбор упал — ${lastLine(r.error_log)||'ошибка'}`, 'danger');
    }
  }
  if (running.length) setTimeout(pollRuns, 2000);
}

/* ---------- columns order (единый источник истины) ---------- */
const colsOf = sc => sc === 'offers' ? S.cols : S.mcols;
const orderedCols = sc => colsOf(sc).map(k => COLS.find(c => c.k === k)).filter(Boolean);
function setCols(sc, next){
  const clean = next.filter(k => COLS.some(c => c.k === k));
  const final = clean.length ? clean : ['offer_name'];
  if (sc === 'offers'){ S.cols = final; localStorage.setItem('cols', JSON.stringify(final)); renderChooser('offers'); renderOffers(); }
  else { S.mcols = final; localStorage.setItem('mcols', JSON.stringify(final)); renderChooser('missing'); renderMissing(); }
}
function chooserOrder(sc){
  const sel = colsOf(sc);
  return [...sel.filter(k => COLS.some(c => c.k === k)), ...COLS.map(c => c.k).filter(k => !sel.includes(k))];
}
function reorderCols(sc, key, toIndex){
  const order = chooserOrder(sc);
  const from = order.indexOf(key);
  if (from < 0 || toIndex < 0 || toIndex >= order.length || from === toIndex) return;
  order.splice(toIndex, 0, order.splice(from, 1)[0]);
  const sel = new Set(colsOf(sc));
  setCols(sc, order.filter(k => sel.has(k)));
}
function renderChooser(sc){
  const box = sc === 'offers' ? $('#col-chooser') : $('#miss-col-chooser');
  const sel = colsOf(sc);
  box.innerHTML = chooserOrder(sc).map(k => {
    const c = COLS.find(x => x.k === k);
    return `<label class="chk col-item" draggable="true" data-col="${k}"><span class="grip">⠿</span>
      <input type="checkbox" data-colchk="${sc}" data-col="${k}" ${sel.includes(k)?'checked':''}>
      <span class="col-l">${c.l}</span>
      <span class="col-moves">
        <button class="col-move" data-action="col-move" data-scope="${sc}" data-col="${k}" data-dir="-1" title="Выше">▲</button>
        <button class="col-move" data-action="col-move" data-scope="${sc}" data-col="${k}" data-dir="1" title="Ниже">▼</button>
      </span></label>`;
  }).join('');
}
function commitChooser(sc){
  const box = sc === 'offers' ? $('#col-chooser') : $('#miss-col-chooser');
  const order = [...box.querySelectorAll('.col-item')].map(x => x.dataset.col);
  const checked = new Set([...box.querySelectorAll('input:checked')].map(x => x.dataset.col));
  setCols(sc, order.filter(k => checked.has(k)));
}
function bindChooser(sc){
  const box = sc === 'offers' ? $('#col-chooser') : $('#miss-col-chooser');
  let drag = null;
  box.addEventListener('dragstart', e => {
    const it = e.target.closest('.col-item'); if (!it) return;
    drag = it.dataset.col; it.classList.add('dragging');
    e.dataTransfer.effectAllowed = 'move';
    e.dataTransfer.setData('text/plain', drag);
  });
  box.addEventListener('dragend', () => { box.querySelectorAll('.col-item').forEach(x => x.classList.remove('dragging','over')); drag = null; });
  box.addEventListener('dragover', e => {
    e.preventDefault(); e.dataTransfer.dropEffect = 'move';
    const it = e.target.closest('.col-item');
    box.querySelectorAll('.col-item').forEach(x => x.classList.toggle('over', x === it && x.dataset.col !== drag));
  });
  box.addEventListener('drop', e => {
    e.preventDefault();
    const it = e.target.closest('.col-item'); const key = drag || e.dataTransfer.getData('text/plain');
    if (!it || !key) return;
    const order = [...box.querySelectorAll('.col-item')].map(x => x.dataset.col);
    reorderCols(sc, key, order.indexOf(it.dataset.col));
    drag = null;
  });
}

/* ---------- saved views ---------- */
const viewsKey = sc => 'views_' + sc;
const getViews = sc => { try { return JSON.parse(localStorage.getItem(viewsKey(sc)) || '{}'); } catch { return {}; } };
const setViews = (sc, v) => localStorage.setItem(viewsKey(sc), JSON.stringify(v));
const viewLabel = val => val.startsWith('u:') ? val.slice(2) : (PRESET_LABELS[val] || val);
function renderViewSelect(sc){
  const sel = sc === 'offers' ? $('#offer-view') : $('#miss-view');
  const v = getViews(sc);
  sel.innerHTML = '<option value="default">Вид: базовый</option><option value="full">Вид: полный</option><option value="legal">Вид: юридический</option>'
    + Object.keys(v).map(n => `<option value="u:${esc(n)}">★ ${esc(n)}</option>`).join('');
  sel.value = sc === 'offers' ? S.view : S.mview;
}
function applyView(sc, val){
  const cols = val.startsWith('u:') ? (getViews(sc)[val.slice(2)] || PRESETS.default) : (PRESETS[val] || PRESETS.default);
  if (sc === 'offers'){ S.view = val; localStorage.setItem('view', val); }
  else { S.mview = val; localStorage.setItem('mview', val); }
  setCols(sc, [...cols]);
  renderViewSelect(sc);
  if ($('#views-modal').classList.contains('open')) renderViews();
}
function saveView(sc){
  const name = (prompt('Название вида (сохранит набор и порядок колонок):') || '').trim();
  if (!name) return;
  const v = getViews(sc);
  if (v[name] && !confirm(`Вид «${name}» уже есть. Перезаписать?`)) return;
  v[name] = [...colsOf(sc)];
  setViews(sc, v);
  if (sc === 'offers'){ S.view = 'u:' + name; localStorage.setItem('view', S.view); }
  else { S.mview = 'u:' + name; localStorage.setItem('mview', S.mview); }
  renderViewSelect(sc);
  if ($('#views-modal').classList.contains('open')) renderViews();
  toast('Вид сохранён', 'ok');
}
function overwriteView(sc, name){
  if (!confirm(`Перезаписать вид «${name}» текущим набором и порядком колонок?`)) return;
  const v = getViews(sc); v[name] = [...colsOf(sc)]; setViews(sc, v);
  if (sc === 'offers'){ S.view = 'u:' + name; localStorage.setItem('view', S.view); }
  else { S.mview = 'u:' + name; localStorage.setItem('mview', S.mview); }
  renderViewSelect(sc); renderViews(); toast('Вид обновлён', 'ok');
}
function renameView(sc, old){
  const nn = (prompt('Новое название:', old) || '').trim();
  if (!nn || nn === old) return;
  const v = getViews(sc);
  if (v[nn]) { toast('Вид с таким названием уже есть', 'warn'); return; }
  const out = {};
  Object.keys(v).forEach(k => { out[k === old ? nn : k] = v[k]; });
  setViews(sc, out);
  const cur = sc === 'offers' ? S.view : S.mview;
  if (cur === 'u:' + old){
    const nv = 'u:' + nn;
    if (sc === 'offers'){ S.view = nv; localStorage.setItem('view', nv); }
    else { S.mview = nv; localStorage.setItem('mview', nv); }
  }
  renderViewSelect(sc); renderViews(); toast('Переименовано', 'ok');
}
function deleteView(sc, name){
  if (!confirm(`Удалить вид «${name}»?`)) return;
  const v = getViews(sc); delete v[name]; setViews(sc, v);
  const cur = sc === 'offers' ? S.view : S.mview;
  if (cur === 'u:' + name) applyView(sc, 'default');
  renderViewSelect(sc); renderViews(); toast('Вид удалён', 'ok');
}
function renderViews(){
  const scopes = [['offers','Офферы'], ['missing','Аналитика']];
  $('#views-body').innerHTML = scopes.map(([sc, label]) => {
    const v = getViews(sc); const names = Object.keys(v);
    const cur = sc === 'offers' ? S.view : S.mview;
    return `<div class="view-scope">
      <div class="view-scope-h">${label}<span class="sub">текущий: ${esc(viewLabel(cur))}</span>
        <button class="btn ghost" data-action="save-view" data-scope="${sc}" style="margin-left:auto">＋ Сохранить текущий</button></div>`
      + (names.length ? names.map(n => `<div class="view-row">
          <span class="view-name">${esc(n)}</span><span class="sub">${v[n].length} кол.</span>
          <button class="btn ghost" data-action="apply-view" data-scope="${sc}" data-name="${esc(n)}">Применить</button>
          <button class="icon-btn" data-action="overwrite-view" data-scope="${sc}" data-name="${esc(n)}" title="Перезаписать текущими колонками">⟳</button>
          <button class="icon-btn" data-action="rename-view" data-scope="${sc}" data-name="${esc(n)}" title="Переименовать">✎</button>
          <button class="icon-btn" data-action="delete-view" data-scope="${sc}" data-name="${esc(n)}" title="Удалить">🗑</button>
        </div>`).join('') : '<p class="hint">Сохранённых видов пока нет.</p>')
      + '</div>';
  }).join('');
}
function openViews(){ renderViews(); openModal('#views-modal'); }

/* ---------- offers ---------- */
async function loadOfferFilter(){
  const cs = await api('/api/competitors?include_deleted=true');
  $('#offer-comp').innerHTML = '<option value="">Все конкуренты</option>' +
    cs.map(c => `<option value="${c.id}" ${S.compFilter==c.id?'selected':''}>${esc(c.name)}${isOwn(c)?' (наш)':''}</option>`).join('');
}
async function loadOffers(){
  const st = $('#offer-status').value;
  const scope = st==='deleted' ? 'only_deleted=true' : st==='all' ? 'include_deleted=true' : '';
  S.offers = await api(`/api/offers?limit=200${scope?'&'+scope:''}${S.compFilter?'&competitor_id='+S.compFilter:''}${S.q?'&q='+encodeURIComponent(S.q):''}`);
  renderOffers();
}
const visibleOffers = () => [...S.offers].sort((a,b) => cmp(a,b,S.sort.k,S.sort.dir));
function renderOffers(){
  const os = visibleOffers();
  $('#offer-count').textContent = os.length + ' записей';
  const cols = orderedCols('offers');
  const allSel = os.length > 0 && os.every(o => S.sel.has(o.id));
  $('#offer-head').innerHTML = `<tr><th><input type="checkbox" data-selectall="offers" ${allSel?'checked':''}></th>` +
    cols.map(c => `<th class="sortable" data-action="sort" data-k="${c.k}">${c.l}${S.sort.k===c.k?(S.sort.dir>0?' ↑':' ↓'):''}</th>`).join('') + '<th class="ta-r"></th></tr>';
  $('#offer-body').innerHTML = os.map((o,i) => {
    const cells = cols.map(c => `<td>${hl(o[c.k], S.q)}${(o.manual_fields||[]).includes(c.k)?' <span class="lock">🔒</span>':''}</td>`).join('');
    const act = o.is_deleted
      ? `<button class="btn ok" data-action="restore-offer" data-id="${o.id}">↩</button>`
      : `<button class="icon-btn" data-action="open-offer" data-id="${o.id}" title="Просмотр">👁</button>
         <button class="icon-btn" data-action="edit-offer" data-id="${o.id}" title="Правка">✎</button>
         <button class="icon-btn" data-action="del-offer" data-id="${o.id}" title="Скрыть">🗑</button>`;
    return `<tr class="reveal" style="animation-delay:${Math.min(i,20)*20}ms">
      <td><input type="checkbox" data-select="${o.id}" ${S.sel.has(o.id)?'checked':''}></td>${cells}<td class="ta-r">${act}</td></tr>`;
  }).join('') || '<tr><td colspan="20" class="hint">Ничего не найдено — измени запрос или фильтры.</td></tr>';
  updateBulk();
}
function updateBulk(){
  const n = S.sel.size;
  $('#bulkbar').hidden = n === 0;
  $('#bulk-count').textContent = 'Выбрано: ' + n;
  $('#miss-bulkbar').hidden = n === 0;
  $('#miss-bulk-count').textContent = 'Выбрано: ' + n;
  $('#compare-count').textContent = n;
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
    <div class="stat reveal" style="animation-delay:180ms"><div class="n">${tot?Math.round((tot-miss)/tot*100):0}%</div><div class="l">покрытие рынка</div></div>`;
  renderSummary();
}
function renderSummary(){
  const rows = [...S.summary].map(r => ({...r, coverage: r.total_offers ? (r.total_offers - r.missing_offers)/r.total_offers : 0}));
  rows.sort((a,b) => cmp(a,b,S.sumSort.k,S.sumSort.dir));
  document.querySelectorAll('[data-action="sort-sum"]').forEach(th => {
    const base = th.textContent.replace(/[ ↑↓]+$/,'');
    th.textContent = base + (S.sumSort.k === th.dataset.k ? (S.sumSort.dir>0?' ↑':' ↓') : '');
  });
  $('#sum-body').innerHTML = rows.map(r => {
    const pct = Math.round(r.coverage*100);
    return `<tr>
      <td>${esc(r.competitor_name)}</td><td>${r.total_offers}</td><td><span class="badge hit">${r.missing_offers}</span></td>
      <td><div class="cov"><div class="cov-t"><span style="width:${pct}%"></span></div><span class="cov-n">${pct}%</span></div></td>
      <td class="ta-r"><button class="btn ${S.missingComp===r.competitor_id?'primary':'ghost'}" data-action="load-missing" data-id="${r.competitor_id}" data-name="${esc(r.competitor_name)}">Показать</button></td></tr>`;
  }).join('') || '<tr><td colspan="5" class="hint">Нет данных — собери хотя бы одного конкурента.</td></tr>';
}
async function loadAlerts(){
  S.alerts = await api('/api/analytics/alerts');
  const n = S.alerts.length;
  const pill = $('#alerts-count'); pill.hidden = n === 0; pill.textContent = n;
  $('#alerts-panel').hidden = n === 0;
  $('#alerts-body').innerHTML = S.alerts.map(a => `<div class="alert ${a.severity}">
    <span class="badge ${a.severity==='danger'?'failed':'hit'}">${a.type}</span>
    <span class="a-name">${esc(a.name)}</span><span class="a-msg">${esc(a.message)}</span>
    <button class="btn ghost" data-action="run" data-id="${a.competitor_id}" style="margin-left:auto">Пересобрать</button></div>`).join('');
}
async function loadMissing(cid, name){
  S.missingComp = cid; S.missingName = name; S.mq = ''; S.mcat = '';
  $('#miss-q').value = '';
  $('#missing-title').textContent = 'Нет у нас — ' + name;
  $('#missing-panel').hidden = false;
  S.missingAll = await api('/api/analytics/missing?competitor_id=' + cid);
  const cats = [...new Set(S.missingAll.map(o => o.category || 'без категории'))].sort((a,b)=>a.localeCompare(b,'ru'));
  $('#miss-cat').innerHTML = '<option value="">Все категории</option>' + cats.map(c => `<option value="${esc(c)}">${esc(c)}</option>`).join('');
  $('#miss-cat').value = '';
  renderChooser('missing'); renderViewSelect('missing'); renderMissing(); renderSummary();
  $('#missing-panel').scrollIntoView({behavior:'smooth', block:'start'});
}
function visibleMissing(){
  const q = S.mq.toLowerCase();
  let rows = S.missingAll.filter(o => {
    if (S.mcat && (o.category || 'без категории') !== S.mcat) return false;
    if (!q) return true;
    return SEARCH_KEYS.some(k => String(o[k] ?? '').toLowerCase().includes(q));
  });
  return rows.sort((a,b) => cmp(a,b,S.msort.k,S.msort.dir));
}
function renderMissing(){
  const rows = visibleMissing();
  $('#miss-count').textContent = `${rows.length} из ${S.missingAll.length}`;
  const cols = orderedCols('missing');
  const allSel = rows.length > 0 && rows.every(o => S.sel.has(o.id));
  $('#miss-head').innerHTML = `<tr><th><input type="checkbox" data-selectall="missing" ${allSel?'checked':''}></th>` +
    cols.map(c => `<th class="sortable" data-action="sort-miss" data-k="${c.k}">${c.l}${S.msort.k===c.k?(S.msort.dir>0?' ↑':' ↓'):''}</th>`).join('') + '<th class="ta-r"></th></tr>';
  $('#miss-body').innerHTML = rows.map((o,i) => {
    const cells = cols.map(c => `<td>${hl(o[c.k], S.mq)}${(o.manual_fields||[]).includes(c.k)?' <span class="lock">🔒</span>':''}</td>`).join('');
    return `<tr class="reveal" style="animation-delay:${Math.min(i,20)*20}ms">
      <td><input type="checkbox" data-select="${o.id}" ${S.sel.has(o.id)?'checked':''}></td>${cells}
      <td class="ta-r"><button class="icon-btn" data-action="open-offer" data-id="${o.id}" title="Просмотр">👁</button>
        <button class="btn ghost" data-action="closest" data-id="${o.id}" title="Найти наш похожий (LLM)">≈ наш</button>
        <button class="icon-btn" data-action="closest-force" data-id="${o.id}" title="Перепроверить заново">⟳</button></td></tr>`;
  }).join('') || '<tr><td colspan="20" class="hint">Ничего не найдено — сбрось фильтры или измени запрос.</td></tr>';
  renderChart(rows);
  updateBulk();
}
function renderChart(rows){
  const counts = {};
  rows.forEach(o => { const k = o.category || 'без категории'; counts[k] = (counts[k]||0)+1; });
  const top = Object.entries(counts).sort((a,b)=>b[1]-a[1]).slice(0,8);
  const max = top.length ? top[0][1] : 1;
  $('#miss-chart').innerHTML = top.length ? top.map(([k,n],i) =>
    `<button class="bar ${S.mcat===k?'active':''}" data-action="filter-cat" data-cat="${esc(k)}" style="--h:${HUES[i%HUES.length]}">
      <span class="bar-l">${esc(k)}</span><span class="bar-t"><span class="bar-f" style="width:${Math.round(n/max*100)}%"></span></span><span class="bar-n">${n}</span></button>`).join('')
    : '<span class="hint">Нет данных для диаграммы категорий.</span>';
}
function exportVisible(){
  const rows = visibleMissing();
  if (!rows.length) { toast('Нечего экспортировать', 'warn'); return; }
  const cols = orderedCols('missing');
  const head = ['Конкурент', ...cols.map(c => c.l)];
  const lines = [head.map(csvCell).join(';')];
  rows.forEach(o => lines.push([S.missingName, ...cols.map(c => o[c.k] ?? '')].map(csvCell).join(';')));
  const blob = new Blob(['\ufeff' + lines.join('\r\n')], {type:'text/csv;charset=utf-8'});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob); a.download = `missing_${S.missingComp||'all'}.csv`; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  toast(`Экспортировано: ${rows.length} строк, ${cols.length} колонок`, 'ok');
}

/* ---------- drawer / modals ---------- */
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
  const c = S.comp.find(x => x.id === o.competitor_id);
  const meta = `<div class="drawer-meta"><span class="badge ${c&&isOwn(c)?'success':'idle'}">${esc(c?c.name:'#'+o.competitor_id)}</span>
    <span class="badge idle">${esc(o.extraction_source)}</span>
    ${o.source_url?`<a class="btn ghost" href="${esc(o.source_url)}" target="_blank" rel="noopener">↗ витрина</a>`:''}
    ${o.partner_url?`<a class="btn ghost" href="${esc(o.partner_url)}" target="_blank" rel="noopener">↗ партнёр</a>`:''}</div>`;
  const t = S.drawerTab;
  $('#drawer-body').innerHTML = meta + (
    t==='edit' ? editForm(o) :
    t==='raw' ? '<pre class="raw">загрузка…</pre>' :
    t==='popup' ? offerPopup(o) : offerCard(o));
  if (t==='raw') api('/api/offers/'+o.id+'/html').then(r => { const p=$('#drawer-body pre'); if(p) p.textContent = r.raw_html || '(нет)'; });
}
function closeDrawer(){ $('#drawer').classList.remove('open'); $('#drawer-scrim').classList.remove('open'); S.drawer=null; }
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
  S.cmpOffers = os.map(o => { const c = cs.find(x => x.id === o.competitor_id);
    return {...o, _own: c ? isOwn(c) : false, _cname: c ? c.name : '#'+o.competitor_id}; });
  S.cmpNote = note || '';
  $('#compare-modal .modal-head h3').textContent = note ? 'Ближайший наш vs конкурент' : 'Сравнение офферов';
  renderCompare(); openModal('#compare-modal');
}
function renderCompare(){
  const os = S.cmpOffers; if (!os.length) return;
  let rows = [...FIELDS, {k:'extraction_source',l:'Источник'}];
  const diffSet = new Set(rows.filter(f => new Set(os.map(o => String(o[f.k] ?? ''))).size > 1).map(f => f.k));
  if (S.cmpDiff) rows = rows.filter(f => diffSet.has(f.k));
  let h = '<p class="hint">' + (S.cmpNote ? 'Похожесть: ' + esc(S.cmpNote) + '. ' : '') +
    'Зелёная колонка — наш оффер (dealsy), синяя — конкурент. Жёлтым подсвечены различающиеся значения.</p>';
  if (!rows.length){ $('#compare-body').innerHTML = h + '<p class="hint">Различий нет — офферы совпадают по всем полям.</p>'; return; }
  h += '<div class="table-wrap cmp-wrap"><table class="grid cmp"><thead><tr><th>Поле</th>' +
    os.map(o => `<th class="${o._own?'our':'theirs'}">${o._own?'НАШ':'КОНКУРЕНТ'} · ${esc(o._cname)}<br><span class="sub">${esc(o.offer_name)}</span></th>`).join('') + '</tr></thead><tbody>';
  for (const f of rows){
    const vals = os.map(o => String(o[f.k] ?? '')); const diff = diffSet.has(f.k);
    h += `<tr><td>${f.l}</td>` + os.map((o,i) => `<td class="${o._own?'our':''} ${diff?'diff':''}">${esc(vals[i])}</td>`).join('') + '</tr>';
  }
  $('#compare-body').innerHTML = h + '</tbody></table></div>';
}

/* ---------- optimistic mutations ---------- */
async function delOfferOptimistic(id){
  const idx = S.offers.findIndex(o => o.id === id);
  const backup = idx >= 0 ? S.offers[idx] : null;
  if (idx >= 0){ S.offers.splice(idx,1); renderOffers(); }
  S.sel.delete(id); updateBulk();
  try {
    await api('/api/offers/'+id, {method:'DELETE'});
    toast('Оффер скрыт', 'warn', {type:'offer', ids:[id]});
    loadCounts();
  } catch(e){
    if (backup){ S.offers.splice(idx,0,backup); renderOffers(); }
    toast('Не удалось скрыть: ' + e.message, 'danger');
  }
}
async function bulkHideOptimistic(){
  const ids = [...S.sel]; if (!ids.length) return;
  const backup = [...S.offers];
  S.offers = S.offers.filter(o => !S.sel.has(o.id));
  S.sel.clear(); renderOffers();
  try {
    await Promise.all(ids.map(i => api('/api/offers/'+i, {method:'DELETE'})));
    toast('Скрыто: ' + ids.length, 'warn', {type:'offer', ids});
    loadCounts();
  } catch(e){
    S.offers = backup; renderOffers();
    toast('Ошибка массового скрытия: ' + e.message, 'danger');
  }
}

/* ---------- events ---------- */
document.addEventListener('click', async e => {
  if (!e.target.closest('.cols')) closeCols();
  const b = e.target.closest('[data-action]'); if (!b) return;
  const a = b.dataset.action, id = +b.dataset.id;
  const busy = BUSY_ACTIONS.has(a);
  const key = (a === 'closest-force' ? 'closest' : a) + ':' + (id || b.dataset.scope || b.dataset.name || '');
  let row = null;
  if (busy){
    if (INFLIGHT.has(key)) return;            // запрос уже идёт — игнорируем спам-клики
    INFLIGHT.add(key);
    b.classList.add('loading'); b.disabled = true;
    row = b.closest('tr'); if (row) row.classList.add('row-busy');
  }
  try {
    if (a==='tab') setTab(b.dataset.tab);
    else if (a==='density'){ S.density = S.density==='compact'?'normal':'compact'; localStorage.setItem('density',S.density); applyDensity(); toast('Плотность: ' + (S.density==='compact'?'компактная':'обычная')); }
    else if (a==='refresh'){
      await loadCounts();
      await Promise.all([loadCompetitors(), loadOffers(), loadSummary(), loadAlerts()]);
      renderHistory();
    }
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
    else if (a==='sort'){ const k=b.dataset.k; S.sort = S.sort.k===k ? {k,dir:-S.sort.dir} : {k,dir:1}; renderOffers(); }
    else if (a==='sort-miss'){ const k=b.dataset.k; S.msort = S.msort.k===k ? {k,dir:-S.msort.dir} : {k,dir:1}; renderMissing(); }
    else if (a==='sort-sum'){ const k=b.dataset.k; S.sumSort = S.sumSort.k===k ? {k,dir:-S.sumSort.dir} : {k,dir:1}; renderSummary(); }
    else if (a==='filter-cat'){ S.mcat = S.mcat===b.dataset.cat ? '' : b.dataset.cat; $('#miss-cat').value = S.mcat; renderMissing(); }
    else if (a==='miss-reset'){ S.mq=''; S.mcat=''; $('#miss-q').value=''; $('#miss-cat').value=''; S.msort={k:'offer_name',dir:1}; renderMissing(); }
    else if (a==='col-move'){
      e.preventDefault();
      const sc = b.dataset.scope, key = b.dataset.col, dir = +b.dataset.dir;
      const order = chooserOrder(sc);
      reorderCols(sc, key, Math.max(0, Math.min(order.length-1, order.indexOf(key)+dir)));
    }
    else if (a==='views') openViews();
    else if (a==='save-view') saveView(b.dataset.scope);
    else if (a==='apply-view'){ applyView(b.dataset.scope, 'u:' + b.dataset.name); closeModals(); toast('Вид применён','ok'); }
    else if (a==='overwrite-view') overwriteView(b.dataset.scope, b.dataset.name);
    else if (a==='rename-view') renameView(b.dataset.scope, b.dataset.name);
    else if (a==='delete-view') deleteView(b.dataset.scope, b.dataset.name);
    else if (a==='open-offer') openDrawer(id,'card');
    else if (a==='edit-offer') openDrawer(id,'edit');
    else if (a==='del-offer') delOfferOptimistic(id);
    else if (a==='restore-offer'){ await api('/api/offers/'+id+'/restore',{method:'POST'}); toast('Восстановлен','ok'); loadOffers(); loadCounts(); }
    else if (a==='bulk-hide') bulkHideOptimistic();
    else if (a==='bulk-clear'){ S.sel.clear(); renderOffers(); if (!$('#missing-panel').hidden) renderMissing(); updateBulk(); }
    else if (a==='compare') openCompare();
    else if (a==='closest' || a==='closest-force'){
      const force = a==='closest-force';
      toast(force ? 'Перепроверяю через LLM…' : 'Ищу похожий наш оффер…', '');
      const r = await api('/api/analytics/closest?offer_id=' + id + (force ? '&force=true' : ''));
      const labels = {same_offer:'Тот же оффер', same_product_different_terms:'Тот же продукт, другие условия',
                      different:'Разные офферы', unverified:'Без проверки LLM'};
      const label = labels[r.verdict] || r.verdict;
      if (!r.offer){
        toast(`Похожего нашего нет: ${r.reason || 'разные бренды/продукты'}`, 'warn');
        return;
      }
      toast(`${label} (${r.score}) — ${r.offer.offer_name}${r.reason ? ' · ' + r.reason : ''}`,
            r.verdict === 'different' ? 'warn' : 'ok');
      openCompare([id, r.offer.id], `${label} · похожесть ${r.score}${r.reason ? ' · ' + r.reason : ''}`);
    }
    else if (a==='load-missing') loadMissing(id, b.dataset.name);
    else if (a==='export-csv'){ location.href = '/api/analytics/missing.csv'; }
    else if (a==='export-csv-visible') exportVisible();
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
  finally {
    if (busy){
      INFLIGHT.delete(key);
      b.classList.remove('loading'); b.disabled = false;
      if (row) row.classList.remove('row-busy');
    }
  }
});
document.addEventListener('change', e => {
  const t = e.target;
  if (t.dataset.select){ const id=+t.dataset.select; t.checked?S.sel.add(id):S.sel.delete(id); updateBulk();
    if (t.closest('#offer-body')) renderOffers(); else if (t.closest('#miss-body')) renderMissing(); }
  else if (t.dataset.selectall){
    const sc = t.dataset.selectall;
    const rows = sc==='offers' ? visibleOffers() : visibleMissing();
    rows.forEach(o => t.checked ? S.sel.add(o.id) : S.sel.delete(o.id));
    sc==='offers' ? renderOffers() : renderMissing();
  }
  else if (t.dataset.colchk){ commitChooser(t.dataset.colchk); }
  else if (t.id==='opt-deleted') loadCompetitors();
  else if (t.id==='offer-status') loadOffers();
  else if (t.id==='offer-comp'){ S.compFilter=t.value; loadOffers(); }
  else if (t.id==='offer-view') applyView('offers', t.value);
  else if (t.id==='miss-view') applyView('missing', t.value);
  else if (t.id==='miss-cat'){ S.mcat=t.value; renderMissing(); }
  else if (t.id==='cmp-diff'){ S.cmpDiff=t.checked; renderCompare(); }
});
let qT, mT;
document.addEventListener('input', e => {
  if (e.target.id==='offer-q'){ clearTimeout(qT); qT=setTimeout(()=>{ S.q=e.target.value.trim(); loadOffers(); },250); }
  if (e.target.id==='miss-q'){ clearTimeout(mT); mT=setTimeout(()=>{ S.mq=e.target.value.trim(); renderMissing(); },120); }
});
$('#add-comp').addEventListener('submit', async e => {
  e.preventDefault(); const f=new FormData(e.target);
  try { await api('/api/competitors',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:f.get('name'),base_url:f.get('base_url')})}); e.target.reset(); loadCompetitors(); toast('Добавлено','ok'); }
  catch(err){ toast('Ошибка: '+err.message,'danger'); }
});
document.addEventListener('keydown', e => {
  if (e.key==='Escape'){ closeModals(); closeDrawer(); closeCols(); }
  if (e.key==='/' && !/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName)){
    e.preventDefault();
    if ($('#tab-offers').classList.contains('open')) $('#offer-q').focus();
    else if ($('#tab-analytics').classList.contains('open') && !$('#missing-panel').hidden) $('#miss-q').focus();
    else { setTab('offers'); setTimeout(()=>$('#offer-q').focus(), 50); }
  }
});
document.querySelectorAll('.modal').forEach(m => m.addEventListener('click', e => { if(e.target===m) closeModals(); }));

/* ---------- init ---------- */
applyDensity();
renderChooser('offers'); renderChooser('missing');
bindChooser('offers'); bindChooser('missing');
renderViewSelect('offers'); renderViewSelect('missing');
loadOfferFilter();
loadCounts().then(loadCompetitors);
loadOffers();
loadSummary();
loadAlerts();
pollRuns();