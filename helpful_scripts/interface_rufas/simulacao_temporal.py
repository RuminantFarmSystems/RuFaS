"""Temporal NASEM animal-only trajectory using the original SimulationEngine.

Inputs are an explicit copy of the example farm, not the single-cow LP scenario.
No original input or core source is changed. One fresh worker per run isolates singletons.
"""
import datetime as dt
import hashlib
import random
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[2]


def parameters(body):
    if not isinstance(body, dict) or set(body)-{'inicio','dias','vacas','intervalo','semente','preco_leite_kg'}:
        raise ValueError('Parâmetros temporais desconhecidos.')
    p = dict(inicio='2013-01-01', dias=30, vacas=100, intervalo=30, semente=42,preco_leite_kg=2.75)
    p.update(body)
    for name, low, high in [('dias',1,365),('vacas',20,300),('intervalo',1,60),('semente',1,4294967295)]:
        value = p[name]
        if isinstance(value,bool) or not isinstance(value,(int,float)) or not low<=value<=high or int(value)!=value:
            raise ValueError(f'{name}: informe inteiro entre {low} e {high}.')
        p[name]=int(value)
    import math
    price=p['preco_leite_kg']
    if isinstance(price,bool) or not isinstance(price,(int,float)) or not math.isfinite(price) or not 0<=price<=30:raise ValueError('Preço do leite: informe valor entre 0 e 30 R$/kg.')
    start=dt.date.fromisoformat(p['inicio']);end=start+dt.timedelta(days=p['dias']-1)
    if start<dt.date(2013,1,1) or end>dt.date(2019,12,31):
        raise ValueError('O período deve ficar entre 2013 e 2019, coberto pelo clima do exemplo.')
    return p,start,end


def simulate(body, progress=lambda text:None, solver=None):
    p,start,end=parameters(body)
    from RUFAS.input_manager import InputManager
    from RUFAS.simulation_engine import SimulationEngine, SimulationType
    from RUFAS.biophysical.animal.herd_factory import HerdFactory
    im=InputManager()
    progress('Carregando a fazenda e a população holandesa originais…')
    metadata=Path('input/metadata/example_animals_only_metadata.json')
    if not im.start_data_processing(metadata,Path(''),'INTERFACE_TEMPORAL',None):
        raise ValueError('O RuFaS rejeitou os dados da fazenda de exemplo.')
    config=im.pool['config']
    config.update(start_date=start.strftime('%Y:%j'),end_date=end.strftime('%Y:%j'),nutrient_standard='NASEM')
    animal=im.pool['animal'];herd=animal['herd_information'];scale=p['vacas']/100
    for key in ('calf_num','heiferI_num','heiferII_num','heiferIII_num_springers','replace_num'):
        herd[key]=round(herd[key]*scale)
    herd.update(cow_num=p['vacas'],herd_num=p['vacas'],herd_size_sell_threshold=round(p['vacas']*1.01),herd_size_buy_threshold=round(p['vacas']*.95),breed='HO')
    animal['ration'].update(user_input=False,formulation_interval=p['intervalo'])
    random.seed(p['semente']);np.random.seed(p['semente'])
    audit=[]
    if solver:
        # Paired experiment: same multiparous herd and priced catalogue in both runs.
        from rufas_data import catalog
        cat=catalog('NASEM');feed=im.pool['feed']
        priced={a['id']:a for a in cat['alimentos']}
        retained=[a for a in feed['feeds'] if a['feed_type'] in (202,216)]
        feed['feeds']=retained+[dict(feed_type=a['id'],purchased_feed_cost=a['preco_natural']/(a['MS']/100),buffer=0.,runtime_purchase_allowance=1000000.,advance_purchase_allowance=1000000.,planning_cycle_allowance=1000000.) for a in cat['alimentos']]
        for r in feed['rations']:
            if r['animal_combination']!='calf':r['feeds']=[dict(feed_type=i,ration_percentage=100/len(priced)) for i in priced]
        # Existing LP is multiparous. Avoid silently applying it to first-parity cows.
        # Closed adult cohort: no heifers or replacement purchases in either arm.
        for key in ('heiferI_num','heiferII_num','heiferIII_num_springers','replace_num'):herd[key]=0
        herd['herd_size_buy_threshold']=0
        herd['parity_fractions']={'1':0.,'2':.5,'3':.3,'4':.2,'5':0.}
        random.seed(p['semente']);np.random.seed(p['semente'])
    HerdFactory(init_herd=False,save_animals=False).initialize_herd()
    records=[]

    class RecordedEngine(SimulationEngine):
        def _report_daily_records(self,daily_purchased_feeds_fed=None):
            super()._report_daily_records(daily_purchased_feeds_fed)
            h=self.herd_manager;cows=h.cows;lac=[c for c in cows if c.is_milking]
            # Actual supplied DMI state; formulated feed cost is reported separately.
            dmi=sum(c.nutrition_supply.dry_matter for c in cows)
            prices={f.rufas_id:f.purchase_cost for f in self.available_feeds}
            cost=0.;lac_cost=0.;ration={}
            for pen in h.all_pens:
                count=sum(c.id in pen.animals_in_pen for c in cows)
                for fid,amount in pen.ration.items():
                    ration[str(fid)]=ration.get(str(fid),0.)+float(amount)*count
                    cost+=float(amount)*count*prices[fid]
                    lac_count=sum(c.id in pen.animals_in_pen for c in lac)
                    lac_cost+=float(amount)*lac_count*prices[fid]
            records.append(dict(dia=len(records)+1,data=self.time.current_date.date().isoformat(),
                vacas=len(cows),lactantes=len(lac),leite_kg=float(sum(c.milk_production.daily_milk_produced for c in cows)),
                leite_por_lactante=float(sum(c.milk_production.daily_milk_produced for c in cows)/len(lac)) if lac else None,
                consumo_ms_vacas=float(dmi),peso_medio_vacas=float(sum(c.body_weight for c in cows)/len(cows)) if cows else None,
                custo_dieta_vacas_um=float(cost),custo_lactantes=float(lac_cost),
                ms_lactantes=float(sum(c.nutrition_supply.dry_matter for c in lac)),dieta_total_vacas_kg_ms=ration))
            progress(f'RuFaS: dia {len(records)}/{p["dias"]} · {records[-1]["leite_kg"]:.1f} kg de leite.')

    progress('Inicializando o motor temporal NASEM…')
    engine=RecordedEngine(SimulationType.ANIMALS_ONLY)
    if solver:
        # Native new-pen path passes dictionary keys rather than that pen's feeds.
        # Correct the empty transport list in BOTH arms, retaining original solver.
        from types import MethodType
        from RUFAS.biophysical.animal.ration.ration_manager import RationManager
        manager=engine.herd_manager;original_reformulate=manager._reformulate_ration_single_pen
        def reformulate(manager,pen,pen_available_feeds,current_temperature,simulation_day):
            if not pen_available_feeds:
                ids=RationManager.get_ration_feeds(pen.animal_combination)
                pen_available_feeds=[f for f in engine.available_feeds if f.rufas_id in ids]
            return original_reformulate(pen,pen_available_feeds,current_temperature,simulation_day)
        manager._reformulate_ration_single_pen=MethodType(reformulate,manager)
    if solver=='linear':
        from temporal_linear import attach
        attach(engine,audit)
    initial=[dict(id=c.id,peso=c.body_weight,del_dias=c.days_in_milk,paridade=c.calves) for c in engine.herd_manager.cows]
    engine.simulate()
    if len(records)!=p['dias']:raise RuntimeError('Quantidade de dias simulados inconsistente.')
    paths=['RUFAS/simulation_engine.py','RUFAS/biophysical/animal/ration/ration_optimizer.py',str(metadata),
           'input/data/animal/example_freestall_animal.json','input/data/feed/example_Midwest_feed.json',
           'input/data/animal/animal_population.json','input/data/feed/NASEM_Comp_with_TDN_urea.csv',
           'input/data/weather/example_temperate_weather.csv','helpful_scripts/interface_rufas/simulacao_temporal.py']
    return dict(sucesso=True,tipo='simulacao_temporal',modelo='rufas-temporal-nasem-v1',parametros=p,serie=records,
        solver=solver or 'nativo',auditoria_lp=audit,populacao_inicial=initial,
        configuracao_efetiva=dict(config=config,animal=animal,feed=im.pool['feed']),
        diagnosticos_nativos=dict(erros=list(engine.om.errors_pool),avisos=list(engine.om.warnings_pool)),
        resumo=dict(leite_total_kg=sum(r['leite_kg'] for r in records),dias=len(records)),
        notas=['SimulationEngine.simulate() original, modo ANIMALS_ONLY; otimizador nativo, padrão NASEM.',
               'Fazenda de exemplo independente do cenário da comparação. A composição inicial por paridade é amostrada e arredondada pelo RuFaS; o número efetivo de vacas pode diferir do solicitado.',
               'Produção calculada pelo RuFaS; não é a meta fixa de leite multiplicada pelos dias.',
               'Custo em unidades monetárias (UM) da tabela de preços original, sem conversão para reais. Custo formulado apenas para vacas; não inclui recria, perdas, estoque ou outros custos da fazenda.',
               'Simulação concluída não certifica que todas as dietas são ótimas ou todas as exigências são atendidas; avisos e erros nativos são preservados no JSON.',
               'PuLP não controla esta trajetória. A comparação dos solvers permanece um ensaio separado.',
               'Reprodução, compras, descarte, secagem e composição do rebanho seguem o manejo do exemplo; vacas e lactantes podem variar.'],
        fontes={path:hashlib.sha256((ROOT/path).read_bytes()).hexdigest() for path in paths})
