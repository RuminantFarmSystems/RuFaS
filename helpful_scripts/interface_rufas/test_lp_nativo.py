"""CBC approximates the same 11 native conditions; no feed edits or NLP fallback."""
import unittest
from unittest.mock import patch

import numpy as np
from comparacao_nasem import (
    Formulator, reference_ration, native_requirements, RationOptimizer,
    Supply, AnimalCombination,
)
from lp_nativo import NativeLinearProblem, RATIO_NAMES


def native_case(scenario=None):
    """One common original RationConfig and deterministic initial diet."""
    f = Formulator(scenario or {})
    initial = reference_ration(f, native_requirements(f.s, 30.).dry_matter)
    config0 = f.config(native_requirements(f.s, 30.))
    ration = RationOptimizer.convert_decision_vec_to_feeds(config0, initial)
    ndf = 100 * Supply._calculate_nutritive_content(ration, 'NDF') / sum(initial)
    config = f.config(native_requirements(f.s, ndf))
    config.pen_average_enteric_methane, config.pen_average_urine_nitrogen = f.emissions(
        ration, float(sum(initial)), 0)
    return f, config, initial


class NativeLPTests(unittest.TestCase):
    def test_exact_native_eleven_and_original_parameters(self):
        f, config, initial = native_case()
        problem = NativeLinearProblem(config)
        original = RationOptimizer()
        original.set_constraints(config)
        conditions = original._select_constraints(AnimalCombination.LAC_COW)
        self.assertEqual(len(problem.names), 11)
        self.assertEqual(problem.names, [c['fun'].__name__ for c in conditions])
        np.testing.assert_allclose(problem.original(initial),
            [c['fun'](initial, config) for c in conditions], rtol=0, atol=0)
        self.assertIs(problem.config, config)
        np.testing.assert_array_equal(problem.prices, config.price_list)
        np.testing.assert_array_equal(problem.bounds,
            RationOptimizer._build_bounds(config))

    def test_only_feed_variables_and_same_bounds(self):
        _, config, initial = native_case()
        problem = NativeLinearProblem(config)
        model, variables = problem.build(initial, 1e9)
        self.assertEqual(len(variables), len(config.feeds_used))
        self.assertEqual(set(model.constraints), set(problem.names))
        self.assertEqual(len(model.constraints), 11)
        self.assertEqual({v.name for v in model.variables()},
            {f'x_{f.rufas_id}' for f in config.feeds_used})
        for variable, (lo, hi) in zip(variables, problem.bounds):
            self.assertEqual(variable.lowBound, lo)
            self.assertEqual(variable.upBound, hi)
        self.assertNotIn('pdr_util', {v.name for v in variables})

    def test_eight_affine_conditions_match_at_distinct_diets(self):
        _, config, initial = native_case()
        problem = NativeLinearProblem(config)
        value, jac = problem.linearize(initial)
        affine = [j for j, name in enumerate(problem.names)
                  if 'protein' not in name and 'energy' not in name]
        self.assertEqual(len(affine), 8)
        for factor in (.7, 1.3):
            other = np.clip(initial * factor, problem.bounds[:, 0], problem.bounds[:, 1])
            exact = problem.transformed(other)
            predicted = value + jac @ (other - initial)
            np.testing.assert_allclose(exact[affine], predicted[affine], rtol=1e-7, atol=1e-7)
            raw = problem.original(other)
            for j, name in enumerate(problem.names):
                if name in RATIO_NAMES:
                    self.assertAlmostEqual(exact[j], raw[j] * sum(other) / problem.affine_scales[j])

    def test_zero_and_undernourished_diets_are_not_approved(self):
        _, config, initial = native_case()
        problem = NativeLinearProblem(config)
        with self.assertRaises(ValueError):
            problem.original(np.zeros_like(initial))
        inadequate = problem.bounds[:, 0].copy()
        self.assertFalse(problem.feasible(inadequate))
        self.assertTrue(any(not c['atendida'] for c in problem.checks(inadequate)))

    def test_real_cbc_solution_passes_original_conditions_without_nlp(self):
        _, config, initial = native_case()
        problem = NativeLinearProblem(config)
        bounds_before = problem.bounds.copy()
        with patch('scipy.optimize.minimize', side_effect=AssertionError('LP must not call SciPy minimize')), \
             patch('rufas_solver.minimize', side_effect=AssertionError('LP must not call legacy NLP')), \
             patch.object(RationOptimizer, 'attempt_optimization', side_effect=AssertionError('LP must not fall back to native optimizer')):
            result, history = problem.solve(initial)
        self.assertTrue(result.success, result.message)
        self.assertGreater(len(history), 0)
        self.assertTrue(problem.feasible(result.x))
        self.assertTrue(all(c['atendida'] for c in problem.checks(result.x)))
        self.assertAlmostEqual(result.fun, float(np.dot(config.price_list, result.x)), places=8)
        np.testing.assert_array_equal(problem.bounds, bounds_before)
        np.testing.assert_allclose(result.x[-1], initial[-1], rtol=0, atol=1e-8)

    def test_exclusion_stock_and_prices_remain_original_inputs(self):
        f, config, initial = native_case(dict(
            alimentos_bloqueados=[51], estoques={'44': 9000}, precos_custom={'44': 1.23}))
        problem = NativeLinearProblem(config)
        self.assertNotIn(51, [a.rufas_id for a in config.feeds_used])
        maize = next(i for i, a in enumerate(config.feeds_used) if a.rufas_id == 44)
        self.assertAlmostEqual(problem.bounds[maize, 1], 3.)  # 9000 / (100 cows * 30 days)
        self.assertAlmostEqual(problem.prices[maize], 1.23 / (config.feeds_used[maize].DM / 100))
        before = [(a.rufas_id, a.limit, a.lower_limit, a.purchase_cost) for a in config.feeds_used]
        problem.linearize(initial)
        self.assertEqual(before, [(a.rufas_id, a.limit, a.lower_limit, a.purchase_cost) for a in config.feeds_used])


if __name__ == '__main__':
    unittest.main()
