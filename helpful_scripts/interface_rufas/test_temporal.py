"""Real worker tests: temporal state, repeatability and calendar boundary."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from simulacao_temporal import parameters
ROOT=Path(__file__).resolve().parents[2]

class TemporalTests(unittest.TestCase):
    def test_validation(self):
        for body in ({'dias':0},{'dias':1.5},{'vacas':True},{'inicio':'2026-01-01'}, {'inicio':'2019-12-31','dias':2},{'intervalo':0},{'semente':0},{'padrao':'NRC'}):
            with self.subTest(body=body),self.assertRaises((ValueError,TypeError)):
                parameters(body)
        self.assertEqual(parameters({'inicio':'2016-02-28','dias':3})[2].isoformat(),'2016-03-01')

    def run_worker(self,body):
        completed=subprocess.run([sys.executable,str(ROOT/'helpful_scripts/interface_rufas/worker_temporal.py'),'--trajetoria','nativo'],
            input=json.dumps(body),text=True,capture_output=True,cwd=ROOT,timeout=180,
            env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})
        events=[json.loads(line) for line in completed.stdout.splitlines()]
        r=events[-1]['resultado']
        self.assertTrue(r['sucesso'],r)
        self.assertEqual(completed.returncode,0,completed.stderr[-2000:])
        return r

    def test_real_days_and_repeatability(self):
        body={'dias':3,'inicio':'2013-12-30','vacas':20,'intervalo':1,'semente':42}
        a=self.run_worker(body);b=self.run_worker(body)
        self.assertEqual(a['serie'],b['serie'])
        self.assertEqual([r['data'] for r in a['serie']],['2013-12-30','2013-12-31','2014-01-01'])
        self.assertEqual(a['resumo']['leite_total_kg'],sum(r['leite_kg'] for r in a['serie']))
        self.assertTrue(all(r['lactantes']<=r['vacas'] for r in a['serie']))
        self.assertGreater(len({r['leite_kg'] for r in a['serie']}),1)
        prices={str(f['feed_type']):f['purchased_feed_cost'] for f in a['configuracao_efetiva']['feed']['feeds']}
        for r in a['serie']:
            self.assertAlmostEqual(r['custo_dieta_vacas_um'],sum(v*prices[k] for k,v in r['dieta_total_vacas_kg_ms'].items()))
            self.assertGreater(r['consumo_ms_vacas'],0)
        self.assertFalse(a['configuracao_efetiva']['animal']['ration']['user_input'])
        self.assertEqual(a['configuracao_efetiva']['config']['nutrient_standard'],'NASEM')

if __name__=='__main__':unittest.main()
