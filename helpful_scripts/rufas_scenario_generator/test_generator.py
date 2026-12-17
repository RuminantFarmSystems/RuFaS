import importlib.util
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location('generator', Path(__file__).with_name('generator.py'))
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)

class GeneratorTests(unittest.TestCase):
    def test_wildcard(self):
        d={'bedding_configs':[{'bedding_mass_per_day':1.0},{'bedding_mass_per_day':2.0}]}
        changes=g.change(d,['bedding_configs','*','bedding_mass_per_day'],0.84)
        self.assertEqual(len(changes),2)
        self.assertEqual([x['bedding_mass_per_day'] for x in d['bedding_configs']],[0.84,0.84])
    def test_index(self):
        d={'storage':[{'cover':'none'},{'cover':'none'}]}
        g.change(d,['storage','1','cover'],'cover')
        self.assertEqual(d['storage'][1]['cover'],'cover')
    def test_type_rejection(self):
        with self.assertRaises(ValueError):g.change({'x':1},['x'],'not a number')
    def test_case_rows(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'x.csv';p.write_text('case_id,RUFAS.include\ncase_id,\n,\nB001,\nB002,no\n')
            self.assertEqual([r[1] for r in g.scenarios(p)],['B001'])

if __name__ == '__main__':unittest.main()

class IntegrationTests(unittest.TestCase):
    def test_generate_minimal(self):
        import csv, json
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);(root/'input'/'metadata').mkdir(parents=True)
            (root/'input'/'animal').mkdir()
            (root/'input'/'animal'/'a.json').write_text(json.dumps({'bedding_configs':[{'bedding_mass_per_day':1.0},{'bedding_mass_per_day':2.0}]}))
            (root/'input'/'metadata'/'m.json').write_text(json.dumps({'Animal_file':'input/animal/a.json'}))
            csvfile=root/'cases.csv'
            with csvfile.open('w',newline='') as f:
                w=csv.writer(f);w.writerow(['case_id','RUFAS_metadata_template','RUFAS.Animal.bedding_configs.*.bedding_mass_per_day']);w.writerow(['B000','input/metadata/m','0.84'])
            out=root/'new'
            result=g.generate(csvfile,root,out,10,False)
            self.assertEqual(result['tasks'],1) if 'tasks' in result else self.assertEqual(result['scenarios'],1)
            self.assertEqual(json.loads((out/'tasks.json').read_text())['tasks'][0]['multi_run_counts'],10)
            self.assertEqual(json.loads((root/'input'/'animal'/'a.json').read_text())['bedding_configs'][0]['bedding_mass_per_day'],1.0)
