const $=s=>document.querySelector(s);
const api=(p,o)=>fetch(p,o).then(r=>{if(!r.ok)throw new Error(r.status);return r.json()});
document.querySelectorAll('nav button').forEach(b=>b.onclick=()=>{
  document.querySelectorAll('nav button,.tab').forEach(x=>x.classList.remove('active'));
  b.classList.add('active');$('#'+b.dataset.tab).classList.add('active');
  if(b.dataset.tab==='offers')loadOfferFilter();
  if(b.dataset.tab==='analytics')loadSummary();
});
async function loadCompetitors(){
  const cs=await api('/api/competitors');
  $('#comp-table tbody').innerHTML=cs.map(c=>`<tr><td>${c.id}</td><td>${c.name}</td><td>${c.base_url}</td>
    <td>${c.last_scraped_at||'—'}</td><td><button onclick="run(${c.id})">Собрать</button></td></tr>`).join('');
}
async function run(id){
  const r=await api(`/api/scraping/run/${id}?popups=true&llm=true`,{method:'POST'});
  alert('Запуск #'+r.id+' (running). Обнови страницу через минуту.');
}
$('#add-comp').onsubmit=async e=>{e.preventDefault();
  const f=new FormData(e.target);
  await api('/api/competitors',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({name:f.get('name'),base_url:f.get('base_url')})});
  e.target.reset();loadCompetitors();
};
async function loadOfferFilter(){
  const cs=await api('/api/competitors');
  $('#offer-comp').innerHTML='<option value="">Все</option>'+cs.map(c=>`<option value="${c.id}">${c.name}</option>`).join('');
  loadOffers();
}
async function loadOffers(){
  const cid=$('#offer-comp').value,q=$('#offer-q').value;
  const os=await api(`/api/offers?limit=200${cid?'&competitor_id='+cid:''}${q?'&q='+encodeURIComponent(q):''}`);
  $('#offer-table tbody').innerHTML=os.map(o=>`<tr><td>${o.offer_name}</td><td>${o.partner_name||''}</td>
    <td>${o.category||''}</td><td>${o.reward_info||''}</td><td>${o.erid||''}</td><td>${o.extraction_source}</td></tr>`).join('');
}
$('#offer-load').onclick=loadOffers;
async function loadSummary(){
  const s=await api('/api/analytics/summary');
  $('#sum-table tbody').innerHTML=s.map(r=>`<tr><td>${r.competitor_name}</td><td>${r.total_offers}</td>
    <td>${r.missing_offers}</td><td><button onclick="loadMissing(${r.competitor_id},'${r.competitor_name}')">Показать</button></td></tr>`).join('');
}
async function loadMissing(cid,name){
  $('#missing-title').textContent='Нет у нас — '+name;
  const os=await api('/api/analytics/missing?competitor_id='+cid);
  $('#missing-table tbody').innerHTML=os.map(o=>`<tr><td>${o.offer_name}</td><td>${o.partner_name||''}</td>
    <td>${o.advertiser_name||''}</td><td>${o.reward_info||''}</td></tr>`).join('');
}
loadCompetitors();