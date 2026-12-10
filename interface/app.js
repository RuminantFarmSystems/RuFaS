'use strict';
const $=id=>document.getElementById(id),form=$('form');
let comparison=null,dirty=true,revision=0,activeJob=null,loading=false,profile=null;
const fmt=(v,n=2)=>Number(v).toLocaleString('pt-BR',{minimumFractionDigits:n,maximumFractionDigits:n});
const money=v=>'R$ '+fmt(v);
function message(text,error=false){$('message').textContent=text;$('message').className=error?'error':'';}
function row(parent,values){const tr=document.createElement('tr');values.forEach(v=>{const td=document.createElement('td');if(v instanceof Node)td.append(v);else td.textContent=v;tr.append(td);});parent.append(tr);return tr;}
function changed(){updateStockHints();revision++;dirty=true;$('download-comparison').disabled=true;$('comparison').classList.add('stale');message('Dados alterados. Execute a comparação novamente.');}
function scenario(){
 const data=Object.fromEntries(new FormData(form));
 Object.keys(data).forEach(k=>data[k]=data[k]===''?null:Number(data[k]));
 data.padrao='NASEM';data.raca='HO';data.objetivo='custo';data.tamanho_rebanho=data.vacas_lactacao;
 data.precos_custom={};data.estoques={};data.alimentos_bloqueados=[];
 document.querySelectorAll('#foods tr').forEach(tr=>{
  const id=Number(tr.dataset.id);data.precos_custom[id]=parseDecimal(tr.querySelector('.price').value,'Preço de '+tr.dataset.name);
  const stock=parseDecimal(tr.querySelector('.stock').value,'Estoque de '+tr.dataset.name,true);
  if(stock!==null)data.estoques[id]=stock;
  if(!tr.querySelector('[type=checkbox]').checked)data.alimentos_bloqueados.push(id);
 });
 data.premix_composicao=JSON.parse($('premix-json').value);return data;
}
async function request(url,body){const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const data=await r.json();if(!r.ok)throw Error(data.mensagem||'Falha na solicitação.');return data;}
function renderChecks(id,checks){$(id).replaceChildren();(checks||[]).forEach(c=>row($(id),[c.nome,fmt(c.folga,6)+' '+c.unidade,c.atendida?'Atendida':'Violada']));}
function renderComparison(data){
 comparison=data;$('comparison').hidden=false;$('comparison').classList.remove('stale');
 const n=data.nativo,l=data.linear;
 $('comparison-summary').textContent='NASEM · '+fmt(data.cenario.leite_kg)+' kg leite/vaca/dia · DEL '+data.cenario.del_dias+' · mesmas entradas e 11 condições nativas; SLSQP × linearização local.';
 $('comparison-metrics').replaceChildren();
 const valid=r=>r.sucesso?'Convergido e conferido':'Resultado não aprovado';
 row($('comparison-metrics'),['Situação',valid(n),valid(l)]);
 row($('comparison-metrics'),['Custo R$/vaca/dia',n.sucesso?money(n.custo_total_dia):'—',l.sucesso?money(l.custo_total_dia):'—']);
 row($('comparison-metrics'),['Receita do leite R$/vaca/dia',n.sucesso?money(data.cenario.leite_kg*(data.cenario.preco_leite_kg??2.75)):'—',l.sucesso?money(data.cenario.leite_kg*(data.cenario.preco_leite_kg??2.75)):'—']);
 row($('comparison-metrics'),['Margem alimentar R$/vaca/dia',n.sucesso?money(data.cenario.leite_kg*(data.cenario.preco_leite_kg??2.75)-n.custo_total_dia):'—',l.sucesso?money(data.cenario.leite_kg*(data.cenario.preco_leite_kg??2.75)-l.custo_total_dia):'—']);
 row($('comparison-metrics'),['Consumo kg MS/vaca/dia',n.metricas?fmt(n.metricas.consumo_ms,4):'—',l.metricas?fmt(l.metricas.consumo_ms,4):'—']);
 row($('comparison-metrics'),['Tempo de resolução',fmt(n.tempo_segundos,3)+' s',fmt(l.tempo_segundos,3)+' s']);
 row($('comparison-metrics'),['Iterações / rodadas',(n.iteracoes??'—')+' iterações SLSQP',(l.rodadas??'—')+' LPs']);
 row($('comparison-metrics'),['Energia fornecida Mcal/dia',n.metricas?fmt(n.metricas.energia_mcal,4):'—',l.metricas?fmt(l.metricas.energia_mcal,4):'—']);
 row($('comparison-metrics'),['Exigência de energia Mcal/dia',n.metricas?fmt(n.metricas.exigencia_energia_mcal,4):'—',l.metricas?fmt(l.metricas.exigencia_energia_mcal,4):'—']);
 row($('comparison-metrics'),['Proteína metabolizável fornecida / exigida g/dia',n.metricas?fmt(n.metricas.pm_g,2)+' / '+fmt(n.metricas.exigencia_pm_g,2):'—',l.metricas?fmt(l.metricas.pm_g,2)+' / '+fmt(l.metricas.exigencia_pm_g,2):'—']);
 row($('comparison-metrics'),['Diagnóstico',n.status,l.mensagem||l.status]);
 $('comparison-diet').replaceChildren();
 const nm=new Map((n.ingredientes||[]).map(i=>[i.id,i])),lm=new Map((l.ingredientes||[]).map(i=>[i.id,i]));
 new Set([...nm.keys(),...lm.keys()]).forEach(id=>{
  const ni=nm.get(id),li=lm.get(id);if((ni?.kg_ms||0)<1e-7&&(li?.kg_ms||0)<1e-7)return;
  row($('comparison-diet'),[ni?.nome||li.nome,n.sucesso?fmt(ni?.kg_ms||0,4):'Não aprovado',l.sucesso?fmt(li?.kg_ms||0,4):'Não aprovado',n.sucesso&&l.sucesso?fmt((li?.kg_ms||0)-(ni?.kg_ms||0),4):'—']);
 });
 $('cross-checks').replaceChildren();$('cross-details').replaceChildren();
 Object.entries(data.verificacao_cruzada).forEach(([key,val])=>{
  const name=key==='dieta_nativa'?'RuFaS nativo':'PuLP/CBC';
  const verdict=c=>!c||c.erro?'Indisponível':c.atendida?'Atende':'Não atende';
  row($('cross-checks'),[name,verdict(val.no_modelo_nativo),verdict(val.no_modelo_linear)]);
  const h=document.createElement('h3');h.textContent=name;$('cross-details').append(h);
  const ul=document.createElement('ul');
  for(const [target,check] of Object.entries(val)){
   if(check.erro){const li=document.createElement('li');li.textContent=target+': '+check.erro;ul.append(li);}
   if(!check.restricoes)continue;
   check.restricoes.filter(c=>!c.atendida).forEach(c=>{const li=document.createElement('li');li.textContent=(target==='no_modelo_nativo'?'RuFaS: ':'LP: ')+c.nome+' · folga '+fmt(c.folga,5)+' '+c.unidade;ul.append(li);});
  }
  if(val.erro){const li=document.createElement('li');li.textContent=val.erro;ul.append(li);}
  $('cross-details').append(ul);
 });
 renderChecks('native-checks',n.restricoes);renderChecks('linear-checks',l.restricoes);
 $('linear-history').replaceChildren();(l.historico||[]).forEach(h=>row($('linear-history'),[h.rodada,money(h.custo),fmt(h.consumo_ms,4),fmt(h.amido_pct,4),Number(h.erro_estado).toExponential(3)]));
 $('model-differences').replaceChildren();data.diferencas.forEach(text=>{const li=document.createElement('li');li.textContent=text;$('model-differences').append(li);});
 $('reference-data').textContent=JSON.stringify({exigencias_nativas:data.dados_comuns.exigencias_nativas,constantes_lp:data.dados_comuns.constantes_lp,metano_g_dia:data.dados_comuns.metano_referencia_g_dia,nitrogenio_urina_kg_dia:data.dados_comuns.nitrogenio_urina_referencia_kg_dia},null,2);
 $('download-comparison').disabled=false;
}
function setBusy(busy){document.querySelectorAll('#form input,#foods input,#premix-json,#reset').forEach(el=>el.disabled=busy);$('solve').disabled=busy;$('cancel').hidden=!busy;$('cancel').disabled=busy&&!activeJob;}
function updateStockHints(){
 const n=Number(form.elements.vacas_lactacao.value),days=Number(form.elements.dias_simulacao.value);
 document.querySelectorAll('#foods tr').forEach(tr=>{const help=tr.querySelector('.stock-help');if(!help)return;try{const value=parseDecimal(tr.querySelector('.stock').value,'Estoque',true);help.textContent=value===null?'Sem limite':n>0&&days>0?'Até '+fmt(value/(n*days),4)+' kg MS/vaca/dia':'';}catch(e){help.textContent='Confira o número.';}});
}
async function poll(id,token){for(;;){
 await new Promise(r=>setTimeout(r,1000));const response=await fetch('/api/comparacao/jobs/'+id);if(!response.ok)throw Error('Tarefa não encontrada. Verifique o servidor.');const job=await response.json();message(job.progresso+' · '+fmt(job.segundos_decorridos||0,0)+' s');
 if(['concluido','falhou','cancelado'].includes(job.estado)){
  if(token!==revision)throw Error('Entradas alteradas durante a execução.');if(!job.resultado.sucesso)throw Error(job.resultado.mensagem);return job.resultado;
 }
}}
form.addEventListener('input',changed);$('foods').addEventListener('input',changed);$('premix-json').addEventListener('input',changed);
form.addEventListener('submit',async e=>{
 e.preventDefault();if(loading||activeJob)return;const token=revision;$('comparison').hidden=true;$('diagnostic').hidden=true;$('download-comparison').disabled=true;
 try{const args=scenario();setBusy(true);message('Preparando as duas formulações NASEM…');const job=await request('/api/comparacao/jobs',args);activeJob=job.job_id;$('cancel').disabled=false;const result=await poll(activeJob,token);renderComparison(result);dirty=false;message(result.duas_dietas_validas?'Duas resoluções concluídas. Consulte a conferência das 11 condições originais e os diagnósticos.':'Comparação concluída; há resultado não aprovado. Consulte os diagnósticos.',!result.duas_dietas_validas);}
 catch(e){message(e.message,true);$('diagnostic').textContent=e.message;$('diagnostic').hidden=true;}
 finally{activeJob=null;setBusy(false);}
});
$('cancel').addEventListener('click',async()=>{if(!activeJob)return;$('cancel').disabled=true;try{await request('/api/comparacao/jobs/'+activeJob+'/cancel',{});message('Cancelando as resoluções…');}catch(e){message(e.message,true);}finally{$('cancel').disabled=false;}});
$('download-comparison').addEventListener('click',()=>{if(dirty||!comparison)return;const url=URL.createObjectURL(new Blob([JSON.stringify(comparison,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='comparacao-nasem-rufas-pulp.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);});
function applyProfile(){if(!profile)return;Object.entries({...profile.parametros,...profile.hipoteses}).forEach(([k,v])=>{if(form.elements[k])form.elements[k].value=v;});$('animal-profile').textContent=profile.nome+' · HO · referência '+profile.animal_id;}
async function loadFoods(){
 loading=true;setBusy(true);
 try{const response=await fetch('/api/rufas/alimentos?padrao=NASEM');if(!response.ok)throw Error('Biblioteca indisponível.');const data=await response.json();$('foods').replaceChildren();
 data.alimentos.forEach(f=>{
  const use=document.createElement('input');use.type='checkbox';use.checked=true;use.setAttribute('aria-label','Usar '+f.nome);
  const price=document.createElement('input');Object.assign(price,{type:'text',inputMode:'decimal',value:String(f.preco_natural),required:true,className:'price'});price.setAttribute('aria-label','Preço de '+f.nome);
  const stock=document.createElement('input');Object.assign(stock,{type:'text',inputMode:'decimal',placeholder:'Sem limite',className:'stock'});stock.setAttribute('aria-label','Estoque de '+f.nome);
  const tr=row($('foods'),[use,f.nome,fmt(f.MS,1),price,stock]);tr.dataset.id=f.id;tr.dataset.name=f.nome;const small=document.createElement('small');small.className='stock-help';tr.lastElementChild.append(small);
 });updateStockHints();$('premix').textContent='Premix fixo comum aos modelos: '+fmt(data.premix.kg_ms)+' kg MS/vaca/dia a '+money(data.premix.preco)+'/kg. Sem substituição de Tifton por outro feno.';$('connection').textContent='NASEM · RuFaS nativo × PuLP/CBC · local';message('');
 }catch(e){message(e.message,true);}finally{loading=false;setBusy(false);}
}
$('reset').addEventListener('click',()=>{form.reset();applyProfile();changed();loadFoods();});
(async()=>{try{const response=await fetch('/api/rufas/perfil');if(!response.ok)throw Error('Perfil indisponível.');profile=await response.json();applyProfile();await loadFoods();}catch(e){message(e.message,true);$('solve').disabled=true;}})();
