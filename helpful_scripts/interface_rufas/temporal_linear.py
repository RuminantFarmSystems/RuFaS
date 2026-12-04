"""Lactating-pen adapter for the existing LinearFormulation, not a new LP.
Other animal groups keep the original optimizer. Failure stops the trajectory.
"""
from types import SimpleNamespace, MethodType
from scipy.optimize import OptimizeResult
import numpy as np
from comparacao_nasem import LinearFormulation
from rufas_solver import Formulator, AnimalCombination
from RUFAS.biophysical.animal.milk.milk_production import MilkProduction


def attach(engine, audit):
    dummy=Formulator({}).feeds[-1]
    dummy.lower_limit=dummy.limit=0.
    for pen in engine.herd_manager.all_pens:
        original=pen.formulate_optimized_ration
        def formulate(self,is_ration_defined_by_user,pen_available_feeds,temperature,max_daily_feeds,advance_purchase_allowance,simulation_day,_original=original):
            if self.animal_combination is not AnimalCombination.LAC_COW:
                return _original(is_ration_defined_by_user,pen_available_feeds,temperature,max_daily_feeds,advance_purchase_allowance,simulation_day)
            self.reset_milk_production_reduction()
            self.set_animal_nutritional_requirements(temperature=temperature,available_feeds=pen_available_feeds)
            cows=list(self.animals_in_pen.values())
            if any(c.calves<2 for c in cows):raise ValueError('LP temporal: estudo válido apenas para multíparas; entrou primípara no lote.')
            avg=lambda fn:sum(fn(c) for c in cows)/len(cows)
            s=dict(peso_vivo=avg(lambda c:c.body_weight),peso_adulto=avg(lambda c:c.mature_body_weight),
                dias_gestacao=avg(lambda c:c.days_in_pregnancy),paridade=avg(lambda c:c.calves),
                intervalo_partos=avg(lambda c:c.calving_interval),variacao_tecido=0.,
                gordura_pct=MilkProduction.fat_percent,proteina_pct=MilkProduction.true_protein_percent,
                lactose_pct=MilkProduction.lactose_percent,leite_kg=self.average_milk_production,
                escore_corporal=avg(lambda c:c.body_condition_score_5),del_dias=avg(lambda c:c.days_in_milk),orcamento_dia=None)
            feeds=sorted(pen_available_feeds,key=lambda f:f.rufas_id)
            f=SimpleNamespace(s=s,feeds=feeds+[dummy],q=0.,qprice=0.,prices=np.array([a.purchase_cost for a in feeds]),
                records=[dict(id=a.rufas_id,nome=a.Name) for a in feeds])
            report,values=LinearFormulation(f,None).solve()
            audit.append(dict(dia=simulation_day,lote=self.id,perfil=s,sucesso=report['sucesso'],rodadas=report.get('rodadas'),restricoes=report.get('restricoes',[])))
            if not report['sucesso']:raise ValueError('LP temporal sem dieta aprovada: '+str(report.get('mensagem',report['status'])))
            self._apply_successful_solution(OptimizeResult(x=values,success=True),feeds)
        pen.formulate_optimized_ration=MethodType(formulate,pen)
