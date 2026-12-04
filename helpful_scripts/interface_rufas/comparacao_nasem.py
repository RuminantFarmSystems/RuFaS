"""NASEM comparison: unmodified native RuFaS optimizer vs iterative PuLP/CBC.

LP equations adapted from helpful_scripts/nasem2021_dieta_lp/dieta_pulp.py.
Common animal/feed/price/bound inputs; different formulations are disclosed.
No source in RUFAS/, input/ or the original LP study is modified.
"""
import hashlib
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
from rufas_solver import (Formulator, Supply, FeedInRation, RationOptimizer,
                          NASEMRequirementsCalculator, AnimalType, AnimalCombination,
                          NutrientStandard, FeedComponentType, ROOT)
try:
    import pulp
except ImportError:
    sys.path.insert(0, str(ROOT / '.deps-comparacao'))
    try:
        import pulp
    except ImportError as exc:
        raise ImportError('Instale a dependência da comparação: python -m pip install -r helpful_scripts/interface_rufas/requirements-comparacao.txt') from exc

MODEL = 'comparacao-nasem-nativo-vs-pulp-v1'
STATE_TOL = 1e-8
CHECK_TOL = 1e-5
MAX_ROUNDS = 100
MINERALS = {'magnesium':.18,'potassium':1.,'sodium':.22,'chlorine':.32,'sulfur':.20}


def native_requirements(s, ndf):
    """Call the original calculator, not the local pregnancy adapter."""
    return NASEMRequirementsCalculator.calculate_requirements(
        body_weight=s['peso_vivo'],mature_body_weight=s['peso_adulto'],
        day_of_pregnancy=s['dias_gestacao'] or None,body_condition_score_5=s['escore_corporal'],
        days_in_milk=s['del_dias'],average_daily_gain_heifer=None,tissue_weight_change=s['variacao_tecido'],
        animal_type=AnimalType.LAC_COW,parity=s['paridade'],calving_interval=s['intervalo_partos'],
        milk_fat=s['gordura_pct'],milk_true_protein=s['proteina_pct'],milk_lactose=s['lactose_pct'],
        milk_production=s['leite_kg'],housing=s['alojamento'],distance=s['distancia'],
        lactating=True,ndf_percentage=ndf,process_based_phosphorus_requirement=0.)


def reference_ration(f, dmi):
    """Deterministic common starting/reference diet, independent of both solutions."""
    target=max(0,dmi-f.q)
    weights=[]
    for feed in f.feeds[:-1]:
        if feed.feed_type is FeedComponentType.MINERAL:weight=.003
        elif feed.feed_type is FeedComponentType.FORAGE:weight=.55
        elif feed.CP>=25:weight=.20
        else:weight=.25
        weights.append(weight)
    weights=np.array(weights);upper=np.array([hi for _,hi in f.bounds])
    x=np.zeros(len(upper))
    for _ in range(len(x)+1):
        missing=target-sum(x);free=upper-x>1e-9
        if missing<1e-9 or not any(free):break
        delta=weights*free;delta=delta/sum(delta)*missing
        x=np.minimum(upper,x+delta)
    if sum(x)+f.q<=f.q+1e-9:raise ValueError('Os estoques não permitem uma dieta de referência positiva.')
    return np.append(x,f.q)


def lp_constants(f, intake_reference):
    s=f.s;pv=s['peso_vivo'];adult=s['peso_adulto'];gest=s['dias_gestacao']
    # Use the same frame-gain input implied by the native animal profile.
    _,gain,_=NASEMRequirementsCalculator._calculate_growth_energy_requirements(
        pv,adult,None,AnimalType.LAC_COW,s['paridade'],s['intervalo_partos'])
    if s['paridade']>2:gain=0. # native fallback 0.00001 is a numerical guard, not a biological gain
    reserve=s['variacao_tecido'];ratio=pv/adult
    k=.0243-.0000245*gest
    uterus=.06275*adult*1.825*math.exp(-k*(280-gest)) if gest else 0.
    uterus_gain=k*uterus
    milk_energy=.0929*s['gordura_pct']+.0547/.93*s['proteina_pct']+.0395*s['lactose_pct']
    energy=.10*(pv-uterus)**.75+(9.4*(.067+.375*ratio)+5.55*(.201-.081*ratio))*.85*gain/.61+uterus_gain*.882/.14*.66+milk_energy*s['leite_kg']+5.6*reserve
    protein=((.20*pv**.60*.85+s['proteina_pct']*10*s['leite_kg']+.86*.85*gain*(.201-.081*ratio)*1000)/.69+53*6.25*pv/1000+uterus_gain*125/.33)
    scale=(adult/pv)**.22
    pregnancy_ca=.02456*(math.exp((.05581-.00007*gest)*gest)-math.exp((.05581-.00007*(gest-1))*(gest-1)))*pv/715 if gest else 0.
    calcium=9.83*scale*gain+pregnancy_ca+(.295+.239*s['proteina_pct'])*s['leite_kg']
    phosphorus=.0006*pv+(1.2+4.635*scale)*gain+(.49+.13*s['proteina_pct'])*s['leite_kg']
    dmi=((3.7+5.7)+.305*milk_energy*s['leite_kg']+.022*pv+(-.689-1.87)*s['escore_corporal'])*(1-(.212+.136)*math.exp(-.053*s['del_dias']))
    # The original study is multiparous. Do not silently apply it to first parity.
    ref=dmi if intake_reference is None else intake_reference
    return dict(energia=energy,pm_fixa=protein,ca_fixo=calcium,p_fixo=phosphorus,
                dmi_equacao=dmi,dmi_referencia=ref,dmi_min=min(dmi,ref),dmi_max=max(dmi,ref),
                ganho_kg_dia=gain,reservas_kg_dia=reserve,pb_leite=s['leite_kg']*s['proteina_pct']/100/.93)


class LinearFormulation:
    def __init__(self,f,intake_reference):
        self.f=f;self.s=f.s;self.c=lp_constants(f,intake_reference)
        feeds=f.feeds[:-1]
        self.a={name:np.array([getattr(feed,name) for feed in feeds],dtype=float) for name in
                ('NDF','ADF','starch','CP','FA','EE','DM','RUP','dRUP','calcium','phosphorus','Abs_calcium','Abs_phosphorus','DE_Base','lignin',*MINERALS)}
        a=self.a;a['forragem']=np.array([feed.feed_type is FeedComponentType.FORAGE for feed in feeds],float)
        a['umida']=a['forragem']*(a['DM']<50);a['fdnf']=a['NDF']*a['forragem']
        a['gordura_sup']=a['EE']*np.array([feed.rufas_id in (58,169,67) for feed in feeds])
        a['pdr']=a['CP']/100*(1-a['RUP']/100);a['pndr']=a['CP']/100*a['RUP']/100*a['dRUP']/100
        valid=(a['NDF']>0)&(a['lignin']>0);a['dfdn']=np.zeros(len(feeds))
        a['dfdn'][valid]=.75*(a['NDF'][valid]-a['lignin'][valid])*(1-(a['lignin'][valid]/a['NDF'][valid])**.667)/a['NDF'][valid]
        a['ed']=np.where(a['DE_Base']>0,a['DE_Base']+.318,0.)
        self.ca_premix=Supply.calculate_calcium_supply([FeedInRation(f.q,f.feeds[-1])])
        self.p_premix=Supply.calculate_phosphorus_supply([FeedInRation(f.q,f.feeds[-1])])

    def state(self,x):
        a=self.a;total=float(sum(x)+self.f.q)
        pct={k:float(a[k]@x/total) for k in ('NDF','ADF','starch','CP','fdnf','umida')};pct['umida']*=100
        if pct['NDF']<=0:raise ValueError('FDN zero fora do domínio do modelo linear iterativo.')
        dfn=-31.9+.721*pct['NDF']-.247*pct['starch']+6.63*pct['CP']-.211*pct['CP']**2-38.7*pct['ADF']/pct['NDF']-.121*pct['umida']+1.51*total
        dst=71.2-1.45*total+.424*pct['fdnf']+1.39*pct['starch']-.0219*pct['starch']**2-.154*pct['umida']
        fr=dfn*pct['NDF']/100*total/100;sr=dst*pct['starch']/100*total/100
        if not (0<dfn<=100 and 0<dst<=100) or fr<=0 or sr<=0:raise ValueError('Fermentação estimada fora do domínio do LP iterativo.')
        g=1/((1+.094/fr)*(1+.027/sr));pdr=min(float(a['pdr']@x),.12*total)
        pb=6.25*g*(101+82.6*pdr)
        return np.array([total,pct['starch'],g,pb]),pdr

    def build(self,state):
        f=self.f;a=self.a;c=self.c;cons,starch,g,pb=state
        adj_ndf=-.0059*(starch-26)-1.1*(cons/self.s['peso_vivo']-.035)
        adj_starch=-(cons/self.s['peso_vivo']-.035)
        pbmf=(11.62+13.4*a['NDF']/100)/1000
        ed=a['ed']+.042*a['NDF']*adj_ndf+.0423*a['starch']*adj_starch
        methane=.294-.347*a['FA']/cons+.0409*a['NDF']*(a['dfdn']+adj_ndf)/cons
        urine=.0146*160*(a['pdr']+a['pndr']-pbmf)
        ell=.66*(ed-(5.65*pbmf+.0040*34.3)-methane-urine)
        fixed=.66*(-f.q*(5.65*.01162+.0040*34.3+.294-.0146*160*.01162)-.00565*.2*pb+.0146*160*(.2*pb/1000+c['pb_leite']))
        model=pulp.LpProblem('Comparacao_NASEM_LP',pulp.LpMinimize)
        x=[pulp.LpVariable(f'x_{feed.rufas_id}',lowBound=0,upBound=feed.limit) for feed in f.feeds[:-1]]
        useful=pulp.LpVariable('pdr_util',lowBound=0);T=pulp.lpSum(x)+f.q
        dot=lambda coeff:pulp.lpSum(float(v)*xi for v,xi in zip(coeff,x))
        model.setObjective(dot(f.prices)+f.q*f.qprice)
        info={}
        def add(name,expr,unit,scale):model.addConstraint(expr,name=name);info[name]=(unit,scale)
        add('consumo_min',T>=c['dmi_min'],'kg MS/dia',10.)
        add('consumo_max',T<=c['dmi_max'],'kg MS/dia',10.)
        add('energia',dot(ell)+fixed>=c['energia'],'Mcal/dia',10.)
        add('pm',.824*.80*6.25*101*g+.824*.80*6.25*82.6*g*useful+dot(1000*a['pndr'])>=c['pm_fixa']+.73/.69*(11.62*T+dot(.134*a['NDF'])),'g/dia',1000.)
        add('pdr_util_ate_pdr',useful<=dot(a['pdr']),'kg/dia',1.)
        add('pdr_util_ate_12',useful<=.12*T,'kg/dia',1.)
        def pct(name,coeff,sense,limit):
            add(name,dot(coeff)>=limit*T if sense=='ge' else dot(coeff)<=limit*T,'kg MS × pontos percentuais/dia',100.)
        pct('pdr_min',100*a['pdr'],'ge',10)
        pct('pb_max',a['CP'],'le',19)
        pct('fdnf_min',a['fdnf'],'ge',15);pct('fdn_min',a['NDF'],'ge',25)
        pct('amido_max',a['starch'],'le',30)
        pct('fdn_mais_2fdnf',a['NDF']+2*a['fdnf'],'ge',63)
        pct('amido_menos_2fdnf',a['starch']-2*a['fdnf'],'le',-8)
        pct('ee_max',a['EE'],'le',7);pct('gordura_sup_max',a['gordura_sup'],'le',4)
        add('ca_absorvivel',dot(a['calcium']*10*a['Abs_calcium'])+self.ca_premix>=c['ca_fixo']+.90*T,'g/dia',100.)
        add('p_absorvivel',dot(a['phosphorus']*10*a['Abs_phosphorus'])+self.p_premix>=c['p_fixo']+T,'g/dia',100.)
        premix=f.feeds[-1]
        # Explicit premix contributions shared with the native feed objects.
        add('ca_max',dot(a['calcium'])+premix.calcium*f.q<=T,'kg MS × pontos percentuais/dia',100.)
        add('p_max',dot(a['phosphorus'])+premix.phosphorus*f.q<=.42*T,'kg MS × pontos percentuais/dia',100.)
        add('ca_maior_p',dot(a['calcium']-a['phosphorus'])+(premix.calcium-premix.phosphorus)*f.q>=0,'kg MS × pontos percentuais/dia',100.)
        add('ca_ate_7p',dot(7*a['phosphorus']-a['calcium'])+(7*premix.phosphorus-premix.calcium)*f.q>=0,'kg MS × pontos percentuais/dia',100.)
        for mineral,minimum in MINERALS.items():pct(mineral+'_min',a[mineral],'ge',minimum)
        if self.s['orcamento_dia'] is not None:add('teto_custo',dot(f.prices)+f.q*f.qprice<=self.s['orcamento_dia'],'R$/dia',10.)
        return model,x,useful,info,ell,fixed

    def evaluate(self,values):
        state,useful_value=self.state(values)
        model,x,useful,info,ell,fixed=self.build(state)
        for variable,value in zip(x,values):variable.varValue=float(value)
        useful.varValue=useful_value
        checks=[]
        for name,c in model.constraints.items():
            slack=float(c.value())*(1 if c.sense==1 else -1)
            unit,scale=info[name]
            checks.append(dict(nome=name,folga=slack,escala=scale,unidade=unit,atendida=slack>=-CHECK_TOL*scale))
        checks+=bound_checks(self.f,values)
        return checks,dict(energia_mcal=float(ell@values+fixed),exigencia_energia_mcal=self.c['energia'],
                          consumo_ms=float(state[0]),amido_pct=float(state[1]),pm_g=float(.824*.80*state[3]+1000*self.a['pndr']@values),
                          exigencia_pm_g=float(self.c['pm_fixa']+.73/.69*(11.62*state[0]+.134*self.a['NDF']@values)))

    def solve(self,progress=None):
        start=time.perf_counter();state=np.array([self.c['dmi_referencia'],26.,.97,2100.]);history=[]
        for iteration in range(1,MAX_ROUNDS+1):
            model,x,useful,info,_,_=self.build(state)
            model.solve(pulp.PULP_CBC_CMD(msg=False,timeLimit=15))
            status=pulp.LpStatus[model.status]
            if status!='Optimal' or model.sol_status!=pulp.LpSolutionOptimal:return dict(sucesso=False,status=status,mensagem='CBC não encontrou solução ótima do LP.',tempo_segundos=time.perf_counter()-start,rodadas=iteration,historico=history),None
            values=np.array([v.value() for v in x],float)
            new_state,_=self.state(values)
            delta=float(max(abs(new_state-state)/np.maximum(abs(state),1.)))
            history.append(dict(rodada=iteration,custo=float(pulp.value(model.objective)),erro_estado=delta,consumo_ms=float(new_state[0]),amido_pct=float(new_state[1])))
            if progress:progress(f'PuLP/CBC: rodada {iteration}, custo R$ {pulp.value(model.objective):.2f}, erro {delta:.3g}.')
            state=new_state
            if delta<STATE_TOL:break
        checks,metrics=self.evaluate(values)
        success=delta<STATE_TOL and all(c['atendida'] for c in checks)
        return dict(sucesso=success,status='convergido' if success else 'sem_convergencia',
                    mensagem='LPs ótimos, ponto fixo e restrições recalculadas.' if success else 'LPs resolvidos, mas ponto fixo ou conferência final não aprovados.',
                    tempo_segundos=time.perf_counter()-start,rodadas=iteration,erro_estado=delta,
                    historico=history,restricoes=checks,metricas=metrics,
                    custo_total_dia=float(self.f.prices@values+self.f.q*self.f.qprice),ingredientes=ingredients(self.f,values)),values


def bound_checks(f,values):
    out=[]
    for record,feed,value in zip(f.records,f.feeds,values):
        for name,slack in [('mínimo',float(value)),('máximo',float(feed.limit-value))]:
            out.append(dict(nome=record['nome']+' '+name,folga=slack,escala=10.,unidade='kg MS/dia',atendida=slack>=-CHECK_TOL*10))
    return out


def ingredients(f,values):
    return [dict(id=r['id'],nome=r['nome'],kg_ms=float(v),kg_natural=float(v/(feed.DM/100)),custo_dia=float(v*feed.purchase_cost)) for r,feed,v in zip(f.records,f.feeds,values)]+[dict(id=999,nome='Premix fixo',kg_ms=f.q,kg_natural=f.q,custo_dia=f.q*f.qprice)]


def native_evaluate(f,optimizer,config,values):
    z=np.append(values,f.q);checks=[]
    for c in optimizer._select_constraints(AnimalCombination.LAC_COW):
        name=c['fun'].__name__;slack=float(c['fun'](z,config))
        if 'protein' in name:scale=1000.;unit='g/dia'
        elif 'calcium' in name or 'phosphorus' in name:scale=100.;unit='g/dia'
        elif 'energy' in name:scale=10.;unit='Mcal/dia'
        elif 'DMI' in name:scale=10.;unit='kg MS/dia'
        else:scale=25.;unit='% MS'
        checks.append(dict(nome=name,folga=slack,escala=scale,unidade=unit,atendida=math.isfinite(slack) and slack>=-CHECK_TOL*scale))
    checks+=bound_checks(f,values)
    if f.s['orcamento_dia'] is not None:
        slack=f.s['orcamento_dia']-float(f.prices@values+f.q*f.qprice)
        checks.append(dict(nome='Teto de custo (conferência posterior)',folga=slack,escala=10.,unidade='R$/dia',atendida=slack>=-CHECK_TOL*10))
    ration=RationOptimizer.convert_decision_vec_to_feeds(config,z)
    starch=Supply._calculate_nutritive_content(ration,'starch')
    # Faithful raw native convention: total_starch is passed in kg/day here.
    me=Supply.calculate_NASEM_metabolizable_energy(ration,float(sum(z)),f.s['peso_vivo'],starch,config.pen_average_enteric_methane,config.pen_average_urine_nitrogen)
    pm,_=RationOptimizer._calculate_protein_constraint_parameters(z,config,False)
    return checks,dict(energia_mcal=float(Supply.calculate_NASEM_net_energy(me)),
                       exigencia_energia_mcal=float(config.animal_requirements.total_energy_requirement),
                       pm_g=float(pm),exigencia_pm_g=float(config.animal_requirements.metabolizable_protein),consumo_ms=float(sum(z)),amido_pct=float(100*starch/sum(z)))


def compare(scenario,progress=None):
    if not isinstance(scenario,dict):raise ValueError('Cenário inválido.')
    s=dict(scenario);intake=s.pop('consumo_referencia',None)
    if intake is not None:
        intake=float(intake)
        if not math.isfinite(intake) or not 1<=intake<=60:raise ValueError('Consumo de referência deve estar entre 1 e 60 kg MS/dia.')
    if s.get('padrao','NASEM')!='NASEM':raise ValueError('A comparação é exclusivamente NASEM.')
    f=Formulator(s);s=f.s
    if s['paridade']<2:raise ValueError('O estudo PuLP comparado é para vacas multíparas: use ordem de parto ≥2.')
    ref=reference_ration(f,native_requirements(s,30.).dry_matter)
    config0=f.config(native_requirements(s,30.))
    ration=RationOptimizer.convert_decision_vec_to_feeds(config0,ref)
    ndf=100*Supply._calculate_nutritive_content(ration,'NDF')/sum(ref)
    req=native_requirements(s,ndf);methane,urine=f.emissions(ration,float(sum(ref)),0)
    optimizer=RationOptimizer()
    initial={feed.rufas_id:float(v) for feed,v in zip(f.feeds,ref)}
    if progress:progress('Executando RationOptimizer.attempt_optimization() original do RuFaS…')
    config=f.config(req);config.pen_average_enteric_methane=methane;config.pen_average_urine_nitrogen=urine
    optimizer.set_constraints(config)
    native_started=time.perf_counter()
    try:
        start=time.perf_counter()
        result,config=optimizer.attempt_optimization(nutrient_standard=NutrientStandard.NASEM,
            pen_average_body_weight=s['peso_vivo'],pen_average_enteric_methane=methane,
            pen_average_urine_nitrogen=urine,requirements=req,
            initial_dry_matter_requirement=req.dry_matter,initial_protein_requirement=req.metabolizable_protein,
            pen_available_feeds=f.feeds,animal_combination=AnimalCombination.LAC_COW,previous_ration=initial)
        elapsed=time.perf_counter()-start
        if not np.all(np.isfinite(result.x)):raise ValueError("Candidata nativa não finita.")
        nx=np.asarray(result.x[:-1],float)
        physical_cost=float(f.prices@nx+f.q*f.qprice)
        if not math.isclose(physical_cost,float(result.fun),rel_tol=1e-6,abs_tol=1e-5):raise ValueError('Custo nativo inconsistente com as quantidades.')
        nc,nm=native_evaluate(f,optimizer,config,nx)
        native=dict(sucesso=bool(result.success and all(c['atendida'] for c in nc)),status=str(result.message),
                    status_solver=int(result.status),iteracoes=int(result.nit),tempo_segundos=elapsed,
                    custo_total_dia=float(f.prices@nx+f.q*f.qprice),restricoes=nc,metricas=nm,ingredientes=ingredients(f,nx),
                    premix_kg=float(result.x[-1]))
        if abs(result.x[-1]-f.q)>1e-6:native.update(sucesso=False,status='Dose fixa de premix violada.')
    except (ValueError,ArithmeticError,RuntimeError) as exc:
        nx=None
        native=dict(sucesso=False,status='Falha na execução nativa: '+str(exc),iteracoes=0,tempo_segundos=time.perf_counter()-native_started,restricoes=[],ingredientes=[])
    linear_model=LinearFormulation(f,intake)
    if progress:progress('Executando modelo linear iterativo com PuLP/CBC…')
    linear_started=time.perf_counter()
    try:
        linear,lx=linear_model.solve(progress)
    except (ValueError,ArithmeticError,pulp.PulpSolverError) as exc:
        lx=None
        linear=dict(sucesso=False,status='falha_linear',mensagem=str(exc),rodadas=0,tempo_segundos=time.perf_counter()-linear_started,historico=[],restricoes=[],ingredientes=[])
    for outcome in (native,linear):
        if outcome["sucesso"]:
            outcome["receita_leite_dia"]=s["leite_kg"]*s["preco_leite_kg"]
            outcome["margem_alimentar_dia"]=outcome["receita_leite_dia"]-outcome["custo_total_dia"]
    cross={}
    for label,values in [('dieta_nativa',nx),('dieta_linear',lx)]:
        if values is None:continue
        cross[label]={}
        for target,evaluate in [('no_modelo_nativo',lambda:native_evaluate(f,optimizer,config,values)),
                                ('no_modelo_linear',lambda:linear_model.evaluate(values))]:
            try:
                checks,_=evaluate()
                cross[label][target]=dict(atendida=all(c['atendida'] for c in checks),restricoes=checks)
            except (ValueError,ArithmeticError) as exc:
                cross[label][target]=dict(atendida=None,erro=str(exc),restricoes=[])
    differences=[
        'Mesmos perfil, meta, biblioteca, preços, alimentos, dose de premix e limites de estoque. Comparação por vaca/dia no DEL inicial; não executa o horizonte completo.',
        'Comparação de formulações: as equações e os conjuntos de restrições diferem. Menor custo não prova que um algoritmo seja superior.',
        'Não linear: chamada original RationOptimizer.attempt_optimization(), com as 11 restrições nativas. Sem as correções do adaptador anterior.',
        'Linear: adaptação explícita de dieta_pulp.py ao catálogo e cenário comuns; 26 restrições do estudo, mais disponibilidade e orçamento opcional. Tifton não é substituído silenciosamente por outro feno.',
        'O LP impõe PDR mínima, amido máximo, combinações de fibra, gordura suplementar e cinco macrominerais. O nativo tem FDN máxima e proteína metabolizável máxima; os conjuntos não são equivalentes.',
        'A absorção de Ca/P no LP usa coeficientes da biblioteca; o nativo usa seu próprio cálculo de oferta. As fórmulas de exigência energética e crescimento também diferem.',
        'O nativo usa exigências e perdas fixadas pela dieta inicial de referência; o LP atualiza seus estados nutricionais entre rodadas.',
        'O LP usa faixa de consumo entre a equação e o consumo de referência informado (em branco: a própria equação). O nativo usa sua faixa original, em geral ±30%.',
        'O teto de custo opcional é imposto no LP. O método nativo não aceita essa restrição adicional: o teto é conferido após sua execução, sem alterar o método original.',
        'O original nativo passa amido em kg/dia a uma correção com referência percentual; isso é mantido aqui e deve ser discutido na avaliação científica.',
        'O caso não gestante antes de DEL 100 pode apresentar exigência gestacional indevida no original nativo; é reportado, sem correção oculta.',
        'Cada dieta é conferida nos dois modelos. Uma falha numérica é reportada como falha, não como prova de inexistência de dieta.'
    ]
    sources=['RUFAS/biophysical/animal/ration/ration_optimizer.py','RUFAS/biophysical/animal/nutrients/nasem_requirements_calculator.py',
             'RUFAS/biophysical/animal/nutrients/nutrition_supply_calculator.py','helpful_scripts/nasem2021_dieta_lp/dieta_pulp.py',
             'helpful_scripts/interface_rufas/comparacao_nasem.py','input/data/feed/NASEM_Comp_with_TDN_urea.csv',
             'helpful_scripts/nrc2001_dieta_lp/alimentos_precos.csv']
    import scipy
    return dict(sucesso=True,tipo='comparacao_nasem',modelo=MODEL,cenario=s,
                duas_dietas_validas=native['sucesso'] and linear['sucesso'],
                nativo=native,linear=linear,verificacao_cruzada=cross,diferencas=differences,
                dados_comuns=dict(perfil=f.profile,referencia_ms=initial,ndf_referencia_pct=float(ndf),
                    metano_referencia_g_dia=float(methane),nitrogenio_urina_referencia_kg_dia=float(urine),
                    exigencias_nativas={k:float(getattr(req,k)) for k in ('maintenance_energy','growth_energy','pregnancy_energy','lactation_energy','metabolizable_protein','dry_matter')},
                    constantes_lp=linear_model.c,limites=f.limit_report()),
                proveniencia=dict(pulp=pulp.__version__,scipy=scipy.__version__,
                    chamada_nativa='RationOptimizer.attempt_optimization',
                    arquivos={p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in sources}))
