"""NASEM comparison: unmodified native RuFaS optimizer vs iterative PuLP/CBC.

Current LPs approximate the original native conditions. The historical study
in helpful_scripts/nasem2021_dieta_lp remains unchanged as reference.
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

MODEL = 'comparacao-nasem-mesmas-11-v2'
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


class LinearFormulation:
    """LP sequencial das MESMAS 11 funções nativas, mesmo RationConfig."""
    def __init__(self,f,config,initial):
        from lp_nativo import NativeLinearProblem
        self.f=f;self.config=config;self.initial=np.array(initial,float)
        self.problem=NativeLinearProblem(config)
        req=config.animal_requirements
        from RUFAS.biophysical.animal.animal_module_constants import AnimalModuleConstants
        self.c=dict(energia=req.total_energy_requirement,pm_min=req.metabolizable_protein,
            pm_max=AnimalModuleConstants.PROTEIN_UPPER_LIMIT_FACTOR*config.initial_protein_requirement,
            dmi_min=req.dry_matter*(1-config.dmi_constraint_fraction),
            dmi_max=config.initial_dry_matter_requirement*(1+config.dmi_constraint_fraction),
            origem='mesmo RationConfig do otimizador original; nenhuma exigência própria do LP')

    def evaluate(self,values):
        return native_evaluate(self.f,self.problem.optimizer,self.config,values)

    def solve(self,progress=None):
        result,history=self.problem.solve(self.initial,progress)
        values=np.array(result.x[:-1],float)
        checks,metrics=self.evaluate(values)
        success=bool(result.success and all(c['atendida'] for c in checks))
        return dict(sucesso=success,status=result.message if success else 'nao_aprovado_'+result.message,
            mensagem='LPs com as 11 condições nativas; conferência final nas funções originais.' if success else 'LPs encerrados sem convergência ou sem aprovação nas condições originais.',
            tempo_segundos=result.tempo_segundos,rodadas=result.nit,
            erro_estado=history[-1]['erro_estado'] if history else 0.,historico=history,
            criterio_parada='Estacionariedade local e viabilidade nas 11 funções originais; sem garantia global.',
            restricoes=checks,metricas=metrics,custo_total_dia=float(result.fun),
            ingredientes=ingredients(self.f,values)),values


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
        raise ValueError('A referência de consumo exclusiva do LP foi removida: ambos usam os mesmos limites nativos.')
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
    linear_model=LinearFormulation(f,config,ref)
    if progress:progress('Executando LPs PuLP/CBC com as mesmas 11 condições do RuFaS…')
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
        'Mesmas quantidades de alimentos como variáveis de decisão, mesmos preços, estoques e limites, sem alterar o cadastro ou as disponibilidades.',
        'Mesmas 11 funções nutricionais NASEM do RuFaS, mesma configuração, exigências, perdas e dieta inicial de referência. O estudo antigo de 26 condições não é o motor desta comparação.',
        'RuFaS: SLSQP original. PuLP/CBC: LPs sequenciais; oito condições exatas após transformação e três condições (energia e PM mínima/máxima) aproximadas localmente. Não há equivalência linear global para as três condições não lineares.',
        'A dieta PuLP só é aprovada depois da conferência nas 11 funções ORIGINAIS. As funções de energia, PM, Ca/P e as faixas de consumo não são substituídas por equações próprias do LP.',
        'Regiões de confiança e restauração de viabilidade são mecanismos numéricos temporários do LP; não alteram os limites de estoque e uso de alimentos do cenário.',
        'O teto opcional de custo é conferido depois nos dois caminhos, preservando as mesmas condições de resolução da API original.',
        'O original nativo passa amido em kg/dia a uma correção com referência percentual; essa convenção é mantida em ambos para a comparação.',
        'O caso não gestante antes de DEL 100 pode apresentar exigência gestacional indevida no original; a mesma exigência é usada nos dois caminhos, sem correção oculta.',
        'As 11 condições não garantem nutrição completa nem que uma vaca real consuma a dieta. Não há vencedor predefinido nem garantia de ótimo global em nenhum dos caminhos.'
    ]
    sources=['RUFAS/biophysical/animal/ration/ration_optimizer.py','RUFAS/biophysical/animal/nutrients/nasem_requirements_calculator.py',
             'RUFAS/biophysical/animal/nutrients/nutrition_supply_calculator.py','helpful_scripts/nasem2021_dieta_lp/dieta_pulp.py',
             'helpful_scripts/interface_rufas/comparacao_nasem.py','helpful_scripts/interface_rufas/lp_nativo.py','input/data/feed/NASEM_Comp_with_TDN_urea.csv',
             'helpful_scripts/nrc2001_dieta_lp/alimentos_precos.csv']
    import scipy
    return dict(sucesso=True,tipo='comparacao_nasem',modelo=MODEL,cenario=s,
                duas_dietas_validas=native['sucesso'] and linear['sucesso'],
                nativo=native,linear=linear,mesmas_restricoes_nutricionais=linear_model.problem.names,
                mesmas_variaveis=[dict(id=feed.rufas_id,nome=feed.Name,unidade='kg MS/vaca/dia',inferior=feed.lower_limit,superior=feed.limit) for feed in f.feeds],verificacao_cruzada=cross,diferencas=differences,
                dados_comuns=dict(perfil=f.profile,referencia_ms=initial,ndf_referencia_pct=float(ndf),
                    metano_referencia_g_dia=float(methane),nitrogenio_urina_referencia_kg_dia=float(urine),
                    exigencias_nativas={k:float(getattr(req,k)) for k in ('maintenance_energy','growth_energy','pregnancy_energy','lactation_energy','metabolizable_protein','dry_matter')},
                    constantes_lp=linear_model.c,limites=f.limit_report()),
                proveniencia=dict(pulp=pulp.__version__,scipy=scipy.__version__,
                    chamada_nativa='RationOptimizer.attempt_optimization',
                    arquivos={p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in sources}))
