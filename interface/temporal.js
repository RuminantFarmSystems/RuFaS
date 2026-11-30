'use strict';
(()=>{
const tf=document.getElementById('temporal-form'),get=id=>document.getElementById(id);
let job=null,result=null,stale=false;
const status=(text,error=false)=>{get('temporal-status').textContent=text;get('temporal-status').className=error?'error':'';};
function download(content,type,name){const url=URL.createObjectURL(new Blob([content],{type}));const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
function chart(series,key,title,unit){
 const card=document.createElement('article');card.className='temporal-chart';const h=document.createElement('h3');h.textContent=title;card.append(h);
 const values=series.map(r=>r[key]).filter(v=>v!==null&&Number.isFinite(v));
 if(!values.length){card.append('Sem dados disponíveis.');return card;}
 const W=600,H=240,L=74,R=20,T=18,B=45,lo=Math.min(...values),hi=Math.max(...values),pad=(hi-lo||Math.abs(hi)*.05||1)*.12;
 const min=lo-pad,max=hi+pad;
 const x=i=>L+(W-L-R)*(series.length===1?.5:i/(series.length-1)),y=v=>T+(H-T-B)*(max-v)/(max-min);
 const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox',`0 0 ${W} ${H}`);svg.setAttribute('role','img');svg.setAttribute('aria-label',title+' por data da simulação, '+unit);
 function node(tag,attrs,text){const n=document.createElementNS(ns,tag);Object.entries(attrs).forEach(([k,v])=>n.setAttribute(k,v));if(text!==undefined)n.textContent=text;svg.append(n);return n;}
 for(let i=0;i<4;i++){const v=min+(max-min)*i/3;node('line',{x1:L,y1:y(v),x2:W-R,y2:y(v),stroke:'var(--chart-grid)'});node('text',{x:L-8,y:y(v)+4,'text-anchor':'end'},fmt(v,1));}
 for(const i of [...new Set([0,Math.floor((series.length-1)/2),series.length-1])])node('text',{x:x(i),y:H-15,'text-anchor':series.length===1?'middle':i===0?'start':i===series.length-1?'end':'middle'},series[i].data);
 let d='',connected=false;series.forEach((r,i)=>{if(r[key]===null||!Number.isFinite(r[key])){connected=false;return;}d+=(connected?' L':' M')+x(i)+' '+y(r[key]);connected=true;});
 node('path',{d,fill:'none',stroke:'var(--chart-line)','stroke-width':2.5});
 const readout=document.createElement('p');readout.className='notes chart-value';readout.textContent='Passe sobre um ponto para ver o valor. '+unit;
 series.forEach((r,i)=>{if(r[key]===null||!Number.isFinite(r[key]))return;const c=node('circle',{cx:x(i),cy:y(r[key]),r:series.length===1?4:7,fill:'var(--chart-line)','fill-opacity':series.length===1?1:0,tabindex:0});const label=r.data+' · '+fmt(r[key],3)+' '+unit;c.setAttribute('aria-label',label);const t=document.createElementNS(ns,'title');t.textContent=label;c.append(t);c.addEventListener('mouseenter',()=>readout.textContent=label);c.addEventListener('focus',()=>readout.textContent=label);});
 card.append(svg,readout);return card;
}
function render(data){get('temporal-diagnostics')?.remove();result=data;stale=false;get('temporal-results').hidden=false;get('temporal-results').classList.remove('stale');get('temporal-json').disabled=false;get('temporal-csv').disabled=false;
 get('temporal-summary').textContent=data.resumo.dias+' dias · '+fmt(data.resumo.leite_total_kg)+' kg de leite calculados pelo RuFaS · '+data.serie[0].vacas+' vacas no primeiro registro.';
 get('temporal-charts').replaceChildren();for(const [key,title,unit] of [['leite_kg','Leite total das vacas','kg/dia'],['leite_por_lactante','Leite por vaca em lactação','kg/lactante/dia'],['consumo_ms_vacas','MS fornecida às vacas','kg MS/dia'],['custo_dieta_vacas_um','Custo formulado das vacas','UM/dia'],['peso_medio_vacas','Peso médio das vacas','kg'],['lactantes','Vacas em lactação','animais']])get('temporal-charts').append(chart(data.serie,key,title,unit));
 get('temporal-table').replaceChildren();data.serie.forEach(r=>row(get('temporal-table'),[r.data,r.vacas,r.lactantes,fmt(r.leite_kg,3),fmt(r.consumo_ms_vacas,3),fmt(r.custo_dieta_vacas_um,3)]));
 get('temporal-notes').replaceChildren();const diagnostics=data.diagnosticos_nativos||{erros:[],avisos:[]};for(const [kind,items] of Object.entries(diagnostics)){if(items.length){const li=document.createElement('li');li.textContent=(kind==='erros'?'Erros':'Avisos')+' registrados pelo RuFaS: '+items.join('; ');get('temporal-notes').append(li);}}if(diagnostics.erros.length||diagnostics.avisos.length){get('temporal-diagnostics')?.remove();const note=document.createElement('p');note.id='temporal-diagnostics';note.className='notes';note.textContent='O RuFaS registrou '+diagnostics.avisos.length+' categorias de aviso e '+diagnostics.erros.length+' de erro. Consulte Dados diários e hipóteses; os avisos podem incluir correção automática dos dados e grupos ausentes na população.';get('temporal-charts').before(note);}data.notas.forEach(n=>{const li=document.createElement('li');li.textContent=n;get('temporal-notes').append(li);});}
tf.addEventListener('input',()=>{stale=true;get('temporal-results').classList.add('stale');get('temporal-json').disabled=true;get('temporal-csv').disabled=true;status('Parâmetros alterados. Execute novamente.');});
tf.addEventListener('submit',async e=>{e.preventDefault();if(job)return;get('temporal-results').hidden=true;const args=Object.fromEntries(new FormData(tf));for(const k of ['dias','vacas','intervalo','semente'])args[k]=Number(args[k]);tf.querySelectorAll('input,button').forEach(el=>el.disabled=true);get('temporal-cancel').hidden=false;
 try{status('Preparando simulação temporal…');job=(await request('/api/temporal/jobs',args)).job_id;get('temporal-cancel').disabled=false;
 for(;;){await new Promise(r=>setTimeout(r,1000));const response=await fetch('/api/temporal/jobs/'+job);if(!response.ok)throw Error('Simulação não encontrada.');const state=await response.json();status(state.progresso+' · '+fmt(state.segundos_decorridos,0)+' s');if(['concluido','falhou','cancelado'].includes(state.estado)){if(!state.resultado?.sucesso)throw Error(state.resultado?.mensagem||'Simulação interrompida.');render(state.resultado);status('Simulação temporal concluída.');break;}}
 }catch(error){status(error.message,true);}finally{job=null;tf.querySelectorAll('input,button').forEach(el=>el.disabled=false);get('temporal-cancel').hidden=true;}});
get('temporal-cancel').addEventListener('click',async()=>{if(!job)return;try{await request('/api/temporal/jobs/'+job+'/cancel',{});}catch(error){status(error.message,true);}});
get('temporal-json').addEventListener('click',()=>{if(result&&!stale)download(JSON.stringify(result,null,2),'application/json','rufas-evolucao.json');});
get('temporal-csv').addEventListener('click',()=>{if(!result||stale)return;const keys=['dia','data','vacas','lactantes','leite_kg','leite_por_lactante','consumo_ms_vacas','peso_medio_vacas','custo_dieta_vacas_um'];download('\uFEFF'+[keys.join(';'),...result.serie.map(r=>keys.map(k=>typeof r[k]==='number'?String(r[k]).replace('.',','):r[k]??'').join(';'))].join('\r\n'),'text/csv;charset=utf-8','rufas-evolucao.csv');});
})();
