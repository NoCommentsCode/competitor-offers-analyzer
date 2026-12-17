const $=s=>document.querySelector(s);
const api=(p,o)=>fetch(p,o).then(async r=>{if(!r.ok)throw new Error((await r.json().catch(()=>({}))).detail||r.status);return r.status===204?null:r.json()});
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function hl(s,q){s=String(s??'');if(!q)return esc(s);const rq=q.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
  return s.split(new RegExp('('+rq+')','ig')).map((p,i)=>i%2?'<mark>'+esc(p)+'</mark>':esc(p)).join('');}
document.querySelectorAll('nav button').forEach(b=>b.onclick=()=>{
  document.querySelectorAll('nav button,.tab').forEach(x=>x.classList.remove('active'));
  b.classList.add('active');$('#'+b.dataset.tab).classList.add('active');
  if(b.dataset.tab==='offers')loadOfferFilter();
  if(b.dataset.tab==='analytics')loadSummary();
});
// --- конкуренты ---
let runs={};
async function pollRuns(){
  const rs=await api('/api/scraping/runs?limit=100');
  runs={};rs.forEach(r=>{if(!runs[r.competitor_id]||r.id>runs[r.competitor_id].id){
      runs[r.competitor_id]={...r, error_log:r.error_log||''};
    }
  });
  renderCompStatus();
  if(rs.some(r=>r.status==='running'))setTimeout(pollRuns,3000);
}
function renderCompStatus(){
  document.querySelectorAll('#comp-table tbody tr').forEach(tr=>{
    const r=runs[+tr.dataset.id];const cell=tr.querySelector('.status');
    if(!r){cell.innerHTML='<span class="badge idle">—</span>';return;}
    const tip=r.error_log?` title="${esc(r.error_log)}"`:'';
    cell.innerHTML = r
      ? `<span class="badge ${r.status}">${r.status}</span>` +
        (r.status === 'failed' ? `<div class="err">${esc((r.error_log || '').split('\n').filter(Boolean).pop() || '')}</div>` : '')
      : '<span class="badge idle">—</span>';
  });
}
async function loadCompetitors(){
  const inc=$('#opt-deleted').checked;
  const cs=await api('/api/competitors?include_deleted='+inc);
  $('#comp-table tbody').innerHTML=cs.map(c=>`<tr data-id="${c.id}"><td>${c.id}</td><td>${esc(c.name)}${c.is_deleted?' <i>(удалён)</i>':''}</td>
    <td>${esc(c.base_url)}</td><td class="status"></td><td>${c.last_scraped_at?new Date(c.last_scraped_at).toLocaleString():'—'}</td>
    <td>${c.is_deleted
        ?`<button onclick="restoreComp(${c.id})">Восстановить</button>`
        :`<button onclick="run(${c.id})">Собрать</button> <button class="ghost" onclick="editComp(${c.id})">✎</button>
           <button class="danger" onclick="delComp(${c.id},'${esc(c.name)}')">🗑</button>`}</td></tr>`).join('');
  renderCompStatus();
}
async function restoreComp(id){await api('/api/competitors/'+id+'/restore',{method:'POST'});loadCompetitors();}
async function run(id){
  const headed=$('#opt-headed').checked;
  await api(`/api/scraping/run/${id}?popups=true&llm=true&headed=${headed}`,{method:'POST'});pollRuns();
}
async function delComp(id,name){
  if(!confirm(`Скрыть конкурента «${name}» вместе с его офферами? (мягкое удаление, можно восстановить)`))return;
  await api('/api/competitors/'+id,{method:'DELETE'});loadCompetitors();
}
let editId=null;
async function editComp(id){
  const c=await api('/api/competitors/'+id);editId=id;
  $('#modal-title').textContent='Конкурент #'+id;
  $('#modal-body').innerHTML=`<label>Название<input id="m-name" value="${esc(c.name)}"></label>
    <label>URL<input id="m-url" value="${esc(c.base_url)}"></label>
    <label>Заметки<input id="m-notes" value="${esc(c.notes||'')}"></label>
    <label class="chk"><input type="checkbox" id="m-active" ${c.is_active?'checked':''}> активен</label>`;
  $('#modal').classList.remove('hidden');
}
$('#modal-cancel').onclick=()=>$('#modal').classList.add('hidden');
$('#modal-save').onclick=async()=>{
  await api('/api/competitors/'+editId,{method:'PATCH',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({name:$('#m-name').value,base_url:$('#m-url').value,notes:$('#m-notes').value,is_active:$('#m-active').checked})});
  $('#modal').classList.add('hidden');loadCompetitors();
};
$('#add-comp').onsubmit=async e=>{e.preventDefault();const f=new FormData(e.target);
  await api('/api/competitors',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({name:f.get('name'),base_url:f.get('base_url')})});
  e.target.reset();loadCompetitors();};
// --- офферы + колонки ---
const COLS=[
 {k:'offer_name',l:'Оффер',get:o=>o.offer_name},
 {k:'partner_name',l:'Партнёр',get:o=>o.partner_name},
 {k:'category',l:'Категория',get:o=>o.category},
 {k:'reward_info',l:'Вознаграждение',get:o=>o.reward_info},
 {k:'description',l:'Описание',get:o=>o.description},
 {k:'conditions',l:'Условия',get:o=>o.conditions},
 {k:'erid',l:'erid',get:o=>o.erid},
 {k:'extraction_source',l:'Источник',get:o=>o.extraction_source},
];
let selCols=JSON.parse(localStorage.getItem('cols')||'["offer_name","partner_name","category","reward_info","erid","extraction_source"]');
function renderChooser(){
  $('#col-chooser').innerHTML=COLS.map(c=>`<label class="chk"><input type="checkbox" data-k="${c.k}" ${selCols.includes(c.k)?'checked':''}> ${c.l}</label>`).join('');
  $('#col-chooser').querySelectorAll('input').forEach(i=>i.onchange=()=>{
    selCols=[...$('#col-chooser').querySelectorAll('input:checked')].map(x=>x.dataset.k);
    localStorage.setItem('cols',JSON.stringify(selCols));loadOffers();});
}
async function loadOfferFilter(){
  const cs=await api('/api/competitors');
  $('#offer-comp').innerHTML='<option value="">Все</option>'+cs.map(c=>`<option value="${c.id}">${esc(c.name)}</option>`).join('');
  renderChooser();loadOffers();
}
async function loadOffers(){
  const cid=$('#offer-comp').value,q=$('#offer-q').value.trim();
  const os=await api(`/api/offers?limit=200${cid?'&competitor_id='+cid:''}${q?'&q='+encodeURIComponent(q):''}`);
  const cols=COLS.filter(c=>selCols.includes(c.k));
  $('#offer-table thead').innerHTML='<tr>'+cols.map(c=>`<th>${c.l}</th>`).join('')+'</tr>';
  $('#offer-table tbody').innerHTML=os.map(o=>'<tr>'+cols.map(c=>`<td>${hl(c.get(o),q)}</td>`).join('')+'</tr>').join('');
}
$('#offer-load').onclick=loadOffers;
// --- аналитика ---
async function loadSummary(){
  const s=await api('/api/analytics/summary');
  $('#sum-table tbody').innerHTML=s.map(r=>`<tr><td>${esc(r.competitor_name)}</td><td>${r.total_offers}</td>
    <td>${r.missing_offers}</td><td><button onclick="loadMissing(${r.competitor_id},'${esc(r.competitor_name)}')">Показать</button></td></tr>`).join('');
}
async function loadMissing(cid,name){
  $('#missing-title').textContent='Нет у нас — '+name;
  const os=await api('/api/analytics/missing?competitor_id='+cid);
  $('#missing-table tbody').innerHTML=os.map(o=>`<tr><td>${esc(o.offer_name)}</td><td>${esc(o.partner_name||'')}</td>
    <td>${esc(o.advertiser_name||'')}</td><td>${esc(o.reward_info||'')}</td></tr>`).join('');
}
loadCompetitors();pollRuns();
$('#opt-deleted').onchange = loadCompetitors;