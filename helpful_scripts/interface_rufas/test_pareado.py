import unittest
from temporal_pareado import indicators

class IndicatorTests(unittest.TestCase):
    def test_intervalo_10_real(self):
        import json,subprocess,sys,os
        from pathlib import Path
        root=Path(__file__).resolve().parents[2]
        run=subprocess.run([sys.executable,str(Path(__file__).with_name('worker_temporal.py'))],input=json.dumps(dict(dias=30,vacas=100,intervalo=10,preco_leite_kg=3)),text=True,capture_output=True,cwd=root,timeout=180,env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})
        result=json.loads(run.stdout.splitlines()[-1])['resultado']
        self.assertTrue(result['sucesso'],result)
        for run in result['trajetorias'].values():
            self.assertEqual(len(run['serie']),30)
            self.assertEqual(run['indicadores']['receita_total'],3*run['indicadores']['leite_total_kg'])
        audit=result['trajetorias']['linear']['auditoria_lp']
        self.assertTrue({0,10,20}.issubset({r['dia'] for r in audit}))
        self.assertTrue(all(r['sucesso'] and r['perfil']['paridade']>=2 for r in audit))

    def test_weighted_and_zero(self):
        series=[dict(leite_kg=100,custo_lactantes=50,ms_lactantes=50,lactantes=10),dict(leite_kg=10,custo_lactantes=20,ms_lactantes=5,lactantes=1)]
        r=indicators(series)
        self.assertAlmostEqual(r['custo_por_kg'],70/110)
        self.assertEqual(r['receita_total'],110*2.75)
        self.assertEqual(r['margem_alimentar_total'],110*2.75-70)
        self.assertEqual(indicators(series,0)['margem_alimentar_total'],-70)
        self.assertEqual(r['eficiencia_ms'],2)
        self.assertEqual(r['leite_por_lactante'],10)
        z=indicators([dict(leite_kg=0,custo_lactantes=0,ms_lactantes=0,lactantes=0)])
        self.assertIsNone(z['custo_por_kg']);self.assertIsNone(z['eficiencia_ms'])

if __name__=='__main__':unittest.main()
