import json
from pathlib import Path
import unittest
import pandas as pd
ROOT=Path(__file__).resolve().parents[1]
def strict(path):
    def invalid(value): raise ValueError(value)
    return json.loads(path.read_text(),parse_constant=invalid)
class TestPipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.full=strict(ROOT/'data/dashboard_full.json')
    def test_strict_json(self):
        for p in (ROOT/'data').glob('*.json'):strict(p)
    def test_same_origins_and_naive(self):
        for region,b in self.full['backtests_by_region'].items():
            methods=b['methods']; origins=lambda m:[x['origin_quarter_index'] for x in m['splits']]
            self.assertEqual(origins(methods['holt_damped']),origins(methods['seasonal_naive']))
            self.assertEqual(origins(methods['holt_damped']),[4,5,6])
            f=self.full['forecasts_by_region'][region]
            self.assertEqual(b['selected_method'],min(methods,key=lambda k:methods[k]['avg_mape_pct']))
            self.assertEqual(f['selected_method'],'seasonal_naive')
            self.assertEqual(f['forecast_values'],f['history_values'][-4:-2])
            self.assertGreater(f['forecast_quarters'][0],f['history_quarters'][-1])
    def test_generated_pages(self):
        for path in (ROOT/'dashboard/index.html',ROOT.parent/'docs/index.html'):
            html=path.read_text()
            data=json.loads(html.split('const DATA = ',1)[1].split(';\n',1)[0])
            self.assertEqual(data,self.full)
            self.assertNotIn('chinaScen[selectedChinaScenario].values.slice(-2)',html)
            self.assertIn('(1 + priceEffect) * (1 + volumeEffect)',html)
    def test_lifecycle_and_sources(self):
        self.assertEqual(self.full['n_launches'],len(self.full['launches']))
        self.assertEqual(self.full['n_censored'],sum(r['censored'] for r in self.full['launches']))
        self.assertTrue(all(r['weeks_to_half_life']>=r['peak_week'] for r in self.full['launches']))
        self.assertTrue(all(r['source_url'].startswith('https://') for r in self.full['competitor_benchmark']))
        loreal=next(r for r in self.full['competitor_benchmark'] if r['entity']=="L'Oreal Luxe")
        self.assertEqual(loreal['growth'],5.6)
if __name__=='__main__':unittest.main()
