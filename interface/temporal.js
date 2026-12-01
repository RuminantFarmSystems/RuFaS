'use strict';
(()=>{
const tf=document.getElementById('temporal-form'),get=id=>document.getElementById(id);
let job=null,result=null,stale=false;
const status=(text,error=false)=>{get('temporal-status').textContent=text;get('temporal-status').className=error?'error':'';};
function download(content,type,name){const url=URL.createObjectURL(new Blob([content],{type}));const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
function chart(series,key,title,unit,other=null){
 const card=document.createElement('article');card.className='temporal-chart';const h=document.createElement('h3');h.textContent=title;card.append(h);
 const values=[...series,...(other||[])].map(r=>r[key]).filter(v=>v!==null&&Number.isFinite(v));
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
 series.forEach((r,i)=>{if(r[key]===null||!Number.isFinite(r[key]))return;const c=node('circle',{cx:x(i),cy:y(r[key]),r:series.length===1?4:7,fill:'var(--chart-line)','fill-opacity':series.length===1?1:0,tabindex:0});const label='RuFaS nativo · '+r.data+' · '+fmt(r[key],3)+' '+unit;c.setAttribute('aria-label',label);const t=document.createElementNS(ns,'title');t.textContent=label;c.append(t);c.addEventListener('mouseenter',()=>readout.textContent=label);c.addEventListener('focus',()=>readout.textContent=label);});
 if(other){
 let d2='',con=false;other.forEach((r,i)=>{if(r[key]===null||!Number.isFinite(r[key])){con=false;return;}d2+=(con?' L':' M')+x(i)+' '+y(r[key]);con=true;});node('path',{d:d2,fill:'none',stroke:'#46576a','stroke-width':2.5,'stroke-dasharray':'6 4'});
 other.forEach((r,i)=>{if(r[key]===null||!Number.isFinite(r[key]))return;const c=node('circle',{cx:x(i),cy:y(r[key]),r:7,fill:'transparent',tabindex:0});const label='PuLP/CBC · '+r.data+' · '+fmt(r[key],3)+' '+unit;c.setAttribute('aria-label',label);c.addEventListener('mouseenter',()=>readout.textContent=label);c.addEventListener('focus',()=>readout.textContent=label);});
 const legend=document.createElement('p');legend.className='notes';legend.innerHTML='<span style="color:var(--chart-line)">━━ RuFaS nativo</span> &nbsp; <span style="color:#46576a">┄┄ PuLP/CBC</span>';card.append(svg,legend,readout);
 }else card.append(svg,readout);return card;
}
function render(data){
 result=data;stale=false;get('temporal-results').hidden=false;get('temporal-results').classList.remove('stale');get('temporal-json').disabled=false;get('temporal-csv').disabled=false;
 const n=data.trajetorias.nativo,l=data.trajetorias.linear;
 const price=data.parametros.preco_leite_kg??2.75;
 for(const run of [n,l]){run.indicadores.ms_total_kg??=run.serie.reduce((sum,r)=>sum+r.ms_lactantes,0);run.indicadores.receita_total??=run.indicadores.leite_total_kg*price;run.indicadores.margem_alimentar_total??=run.indicadores.receita_total-run.indicadores.custo_total;}
 for(const key of ['receita_total','margem_alimentar_total']){const a=n.indicadores[key],b=l.indicadores[key];data.diferencas[key]??={absoluta:b-a,percentual:a?100*(b-a)/a:null};}

 get('temporal-summary').textContent=n.serie.length+' dias · duas trajetórias reais · mesmo cenário inicial multíparo · valores em R$.';
 get('temporal-totals').replaceChildren();
 for(const [key,title,unit] of [['custo_total','Gasto alimentar total','R$'],['leite_total_kg','Leite produzido','kg'],['ms_total_kg','Matéria seca fornecida','kg MS'],['receita_total','Receita do leite','R$'],['margem_alimentar_total','Margem alimentar','R$']]){
 const card=document.createElement('article'),heading=document.createElement('h3');heading.textContent=title;card.append(heading);
 for(const [label,run] of [['RuFaS nativo',n],['PuLP/CBC',l]]){const value=run.indicadores[key]??run.serie.reduce((sum,r)=>sum+(r.ms_lactantes??0),0);const caption=document.createElement('small');caption.textContent=label;const number=document.createElement('strong');number.textContent=(unit==='R$'?'R$ ':'')+fmt(value,2)+(unit==='R$'?'':' '+unit);card.append(caption,number);}
 const foot=document.createElement('small');foot.textContent='Acumulado do período · lactantes';card.append(foot);get('temporal-totals').append(card);
 }
 get('temporal-indicators').replaceChildren();
 for(const [key,name,unit] of [['receita_total','Receita do leite','R$'],['margem_alimentar_total','Margem alimentar','R$'],['leite_total_kg','Leite acumulado','kg'],['custo_total','Custo alimentar acumulado das lactantes','R$'],['custo_por_kg','Custo por kg de leite','R$/kg'],['eficiencia_ms','Eficiência alimentar','kg leite/kg MS'],['leite_por_lactante','Leite por lactante/dia','kg'],['custo_por_lactante','Custo por lactante/dia','R$']]){
 const val=v=>v===null?'Indisponível':fmt(v,4);const diff=data.diferencas[key];row(get('temporal-indicators'),[name+' ('+unit+')',val(n.indicadores[key]),val(l.indicadores[key]),val(diff.absoluta),val(diff.percentual)+' %']);
 }
 get('temporal-charts').replaceChildren();for(const [key,title,unit] of [['margem_alimentar','Margem alimentar','R$/dia'],['leite_kg','Leite total das vacas','kg/dia'],['custo_lactantes','Custo da dieta das lactantes','R$/dia'],['custo_por_kg','Custo por kg de leite','R$/kg'],['ms_por_lactante','MS fornecida por lactante','kg MS/vaca/dia'],['eficiencia_ms','Eficiência alimentar','kg leite/kg MS'],['leite_por_lactante','Leite por lactante','kg/vaca/dia'],['lactantes','Vacas em lactação','animais']])get('temporal-charts').append(chart(n.serie,key,title,unit,l.serie));
 get('temporal-table').replaceChildren();for(const [name,run] of Object.entries(data.trajetorias))run.serie.forEach(r=>row(get('temporal-table'),[name+' · '+r.data,r.vacas,r.lactantes,fmt(r.leite_kg,3),fmt(r.ms_lactantes,3),fmt(r.custo_lactantes,3)]));
 get('temporal-notes').replaceChildren();[...data.notas,...Object.entries(data.trajetorias).map(([k,r])=>k+': '+r.populacao_inicial.length+' vacas iniciais; '+r.diagnosticos_nativos.erros.length+' categorias de erro, '+r.diagnosticos_nativos.avisos.length+' de aviso nativo. Diagnósticos e auditoria no JSON.')].forEach(n=>{const li=document.createElement('li');li.textContent=n;get('temporal-notes').append(li);});
}
tf.addEventListener('input',()=>{stale=true;get('temporal-results').classList.add('stale');get('temporal-json').disabled=true;get('temporal-csv').disabled=true;status('Parâmetros alterados. Execute novamente.');});
tf.addEventListener('submit',async e=>{e.preventDefault();if(job)return;get('temporal-results').hidden=true;const args=Object.fromEntries(new FormData(tf));for(const k of ['dias','vacas','intervalo','semente','preco_leite_kg'])args[k]=Number(args[k]);tf.querySelectorAll('input,button').forEach(el=>el.disabled=true);get('temporal-cancel').hidden=false;
 try{status('Preparando simulação temporal…');job=(await request('/api/temporal/jobs',args)).job_id;get('temporal-cancel').disabled=false;
 for(;;){await new Promise(r=>setTimeout(r,1000));const response=await fetch('/api/temporal/jobs/'+job);if(!response.ok)throw Error('Simulação não encontrada.');const state=await response.json();status(state.progresso+' · '+fmt(state.segundos_decorridos,0)+' s');if(['concluido','falhou','cancelado'].includes(state.estado)){if(!state.resultado?.sucesso)throw Error(state.resultado?.mensagem||'Simulação interrompida.');render(state.resultado);status('Simulação temporal concluída.');break;}}
 }catch(error){status(error.message,true);}finally{job=null;tf.querySelectorAll('input,button').forEach(el=>el.disabled=false);get('temporal-cancel').hidden=true;}});
get('temporal-cancel').addEventListener('click',async()=>{if(!job)return;try{await request('/api/temporal/jobs/'+job+'/cancel',{});}catch(error){status(error.message,true);}});
get('temporal-json').addEventListener('click',()=>{if(result&&!stale)download(JSON.stringify(result,null,2),'application/json','rufas-evolucao.json');});
get('temporal-csv').addEventListener('click',()=>{if(!result||stale)return;const keys=['dia','data','vacas','lactantes','leite_kg','leite_por_lactante','ms_lactantes','custo_lactantes','custo_por_kg','eficiencia_ms','receita_leite','margem_alimentar'];const rows=[];for(const [solver,run] of Object.entries(result.trajetorias))for(const r of run.serie)rows.push([solver,...keys.map(k=>typeof r[k]==='number'?String(r[k]).replace('.',','):r[k]??'')].join(';'));download('\uFEFF'+[['solver',...keys].join(';'),...rows].join('\r\n'),'text/csv;charset=utf-8','rufas-comparacao-temporal.csv');});
})();
