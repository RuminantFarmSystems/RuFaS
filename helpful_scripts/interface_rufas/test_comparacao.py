"""Regressions for the actual native-vs-PuLP comparison, not the previous adapter."""
import unittest
from unittest.mock import patch
import numpy as np
from comparacao_nasem import compare, RationOptimizer, Formulator


class ComparisonTests(unittest.TestCase):
    def test_calls_original_native_optimizer_and_never_local_solve(self):
        original=RationOptimizer.attempt_optimization
        calls=[]
        def record(obj,*args,**kwargs):
            calls.append(kwargs);return original(obj,*args,**kwargs)
        with patch.object(RationOptimizer,'attempt_optimization',record),patch.object(Formulator,'solve',side_effect=AssertionError('local adapter must not solve')):
            r=compare({})
        self.assertEqual(len(calls),1)
        self.assertEqual(r['proveniencia']['chamada_nativa'],'RationOptimizer.attempt_optimization')
        self.assertTrue(r['nativo']['sucesso'])
        self.assertTrue(r['linear']['sucesso'])
        self.assertEqual(len(calls[0]['pen_available_feeds']),len(r['nativo']['ingredientes']))

    def test_costs_bounds_and_fixed_premix_are_recomputed(self):
        r=compare({})
        limits={i['id']:i['kg_ms_vaca_dia'] for i in r['dados_comuns']['limites']}
        for key in ('nativo','linear'):
            result=r[key];self.assertTrue(result['sucesso'])
            self.assertAlmostEqual(sum(i['custo_dia'] for i in result['ingredientes']),result['custo_total_dia'],places=6)
            for item in result['ingredientes']:
                if item['id']==999:self.assertAlmostEqual(item['kg_ms'],.49)
                else:self.assertLessEqual(item['kg_ms'],limits[item['id']]+1e-5)
            self.assertTrue(all(c['atendida'] for c in result['restricoes']))
        self.assertEqual(len(r['mesmas_restricoes_nutricionais']),11)
        self.assertIn('Estacionariedade',r['linear']['criterio_parada'])

    def test_cross_checks_do_not_confuse_the_two_formulations(self):
        r=compare({})
        cross=r['verificacao_cruzada']
        self.assertTrue(cross['dieta_nativa']['no_modelo_nativo']['atendida'])
        self.assertTrue(cross['dieta_linear']['no_modelo_linear']['atendida'])
        # Each boolean is exactly the result of the exported constraints.
        for diet in cross.values():
            for check in diet.values():self.assertEqual(check['atendida'],all(c['atendida'] for c in check['restricoes']))
        self.assertTrue(all(c['atendida'] for c in cross['dieta_nativa']['no_modelo_linear']['restricoes']))
        self.assertTrue(cross['dieta_linear']['no_modelo_nativo']['atendida'])

    def test_budget_failure_is_not_hidden_as_a_valid_solution(self):
        r=compare({'orcamento_dia':1})
        self.assertTrue(r['sucesso']) # experiment delivered, not two approved diets
        self.assertFalse(r['duas_dietas_validas'])
        self.assertFalse(r['nativo']['sucesso']);self.assertFalse(r['linear']['sucesso'])
        self.assertTrue(any(not c['atendida'] and 'Teto de custo' in c['nome'] for c in r['linear']['restricoes']))
        self.assertTrue(any(not c['atendida'] and 'Teto de custo' in c['nome'] for c in r['nativo']['restricoes']))

    def test_block_and_stock_apply_to_both_models(self):
        for scenario in ({'alimentos_bloqueados':[51]},{'estoques':{'51':10000}}):
            with self.subTest(scenario=scenario):
                r=compare(scenario)
                for key in ('nativo','linear'):
                    self.assertTrue(r[key]['sucesso'],r[key]['status'])
                    rows={i['id']:i['kg_ms'] for i in r[key]['ingredientes']}
                    if 'alimentos_bloqueados' in scenario:self.assertNotIn(51,rows)
                    else:self.assertLessEqual(rows[51]*100*30,10000+.01)

    def test_native_nonpregnant_calculator_is_not_silently_corrected(self):
        r=compare({'dias_gestacao':0})
        self.assertGreater(r['dados_comuns']['exigencias_nativas']['pregnancy_energy'],15.)
        self.assertEqual(r['dados_comuns']['constantes_lp']['origem'],'mesmo RationConfig do otimizador original; nenhuma exigência própria do LP')
        self.assertTrue(any('não gestante' in d for d in r['diferencas']))

    def test_no_separate_lp_intake_requirement(self):
        with self.assertRaisesRegex(ValueError,'referência de consumo exclusiva'):
            compare({'consumo_referencia':29.4})
        r=compare({})
        native=r['dados_comuns']['exigencias_nativas']['dry_matter']
        self.assertAlmostEqual(r['dados_comuns']['constantes_lp']['dmi_min'],native*.7)
        self.assertAlmostEqual(r['dados_comuns']['constantes_lp']['dmi_max'],native*1.3)

    def test_one_native_failure_preserves_the_linear_result(self):
        with patch.object(RationOptimizer,'attempt_optimization',side_effect=RuntimeError('teste de falha nativa')):
            r=compare({})
        self.assertTrue(r['sucesso'])
        self.assertFalse(r['nativo']['sucesso'])
        self.assertTrue(r['linear']['sucesso'])
        self.assertIn('dieta_linear',r['verificacao_cruzada'])

    def test_linear_failure_preserves_the_native_result(self):
        from comparacao_nasem import LinearFormulation
        with patch.object(LinearFormulation,'solve',side_effect=ValueError('teste de domínio linear')):
            r=compare({})
        self.assertTrue(r['sucesso'])
        self.assertTrue(r['nativo']['sucesso'])
        self.assertFalse(r['linear']['sucesso'])

    def test_invalid_comparison_inputs_are_rejected(self):
        for scenario in ({'padrao':'NRC'},{'paridade':1},{'consumo_referencia':-1},{'estoques':{str(i):0 for i in (33,44,51,58,60,67,106,154,156,163,167,169,193,231,234,239)}}):
            with self.assertRaises(ValueError):compare(scenario)


if __name__=='__main__':unittest.main()
