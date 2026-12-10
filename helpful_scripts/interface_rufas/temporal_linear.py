"""CBC LPs of the same native eleven conditions for each lactating pen.
Native requirements, losses, feed objects and bounds are reused without a new
averaged physiological formula. Other animal groups retain the native solver.
"""
from types import MethodType
import numpy as np
from rufas_solver import RationOptimizer, RationConfig, AnimalCombination, NutrientStandard
from lp_nativo import NativeLinearProblem
from RUFAS.biophysical.animal.ration.ration_manager import RationManager


def attach(engine,audit):
    for pen in engine.herd_manager.all_pens:
        original=pen.formulate_optimized_ration
        def formulate(self,is_ration_defined_by_user,pen_available_feeds,temperature,max_daily_feeds,advance_purchase_allowance,simulation_day,_original=original):
            if self.animal_combination is not AnimalCombination.LAC_COW:
                return _original(is_ration_defined_by_user,pen_available_feeds,temperature,max_daily_feeds,advance_purchase_allowance,simulation_day)
            self.reset_milk_production_reduction()
            self.set_animal_nutritional_requirements(temperature=temperature,available_feeds=pen_available_feeds)
            req=self.average_nutrition_requirements
            methane,urine=self._calculate_pen_nasem_averages()
            feeds=pen_available_feeds
            config=RationConfig(nutrient_standard=NutrientStandard.NASEM,animal_requirements=req,
                pen_available_feeds=feeds,initial_dry_matter_requirement=RationManager.resolve_target_dmi(self.animal_combination,self),
                initial_protein_requirement=req.metabolizable_protein,pen_average_body_weight=self.average_body_weight,
                pen_average_enteric_methane=methane,pen_average_urine_nitrogen=urine,animal_combination=self.animal_combination)
            previous=dict(sorted(self.ration.items())) if self.ration else None
            initial=np.array(RationOptimizer._build_initial_value(previous,config),float)
            initial=RationOptimizer._check_initial_bounds(RationOptimizer._build_bounds(config),initial)
            problem=NativeLinearProblem(config);result,history=problem.solve(initial)
            checks=problem.checks(result.x)
            audit.append(dict(dia=simulation_day,lote=self.id,sucesso=bool(result.success),rodadas=result.nit,
                restricoes=checks,mesmas_11=problem.names,perfil=dict(paridade=sum(c.calves for c in self.animals_in_pen.values())/len(self.animals_in_pen)),
                exigencias=dict(energia=req.total_energy_requirement,pm=req.metabolizable_protein,dmi=req.dry_matter),historico=history))
            if not result.success:raise ValueError('LP temporal não aprovado nas 11 funções nativas: '+str(result.message))
            self._apply_successful_solution(result,feeds)
            # Native application rounds food quantities; never silently accept a
            # rounded diet that violates the original constraints.
            applied=np.array([self.ration[f.rufas_id] for f in feeds],float)
            if not problem.feasible(applied):raise ValueError('Dieta arredondada não atende às 11 funções nativas.')
        pen.formulate_optimized_ration=MethodType(formulate,pen)
