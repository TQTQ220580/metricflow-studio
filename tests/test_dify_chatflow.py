import json
import unittest
from pathlib import Path

import yaml

from dify.build_dsl import build_dsl


class DifyChatflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dsl = build_dsl()
        graph = cls.dsl['workflow']['graph']
        cls.nodes = {node['id']: node['data'] for node in graph['nodes']}
        namespace = {}
        exec(cls.nodes['ab_python']['code'], namespace)
        cls.run_ab = staticmethod(namespace['main'])

    def test_generated_dsl_has_four_wired_intents(self):
        path = Path(__file__).resolve().parents[1] / 'dify' / 'metricflow_chatflow.yml'
        self.assertEqual(yaml.safe_load(path.read_text(encoding='utf-8')), self.dsl)
        routes = {
            edge['sourceHandle']: edge['target']
            for edge in self.dsl['workflow']['graph']['edges']
            if edge['source'] == 'classifier_node'
        }
        self.assertEqual(routes, {
            'cls_ab': 'ab_extractor', 'cls_diag': 'diag_kb',
            'cls_sql': 'sql_kb', 'cls_other': 'other_answer',
        })
        self.assertEqual({item['id'] for item in self.nodes['classifier_node']['classes']}, routes.keys())

    def test_missing_daily_traffic_does_not_generate_duration(self):
        for traffic in (None, 0, -1):
            with self.subTest(traffic=traffic):
                result = json.loads(self.run_ab('sample_size', .05, .01, .05, .8, traffic, 0, 0, 0, 0)['result'])
                self.assertEqual((result['n_per_group'], result['total_sample']), (8158, 16316))
                self.assertNotIn('daily_traffic', result)
                self.assertNotIn('estimated_days', result)

    def test_daily_traffic_produces_rounded_up_duration(self):
        result = json.loads(self.run_ab('sample_size', .05, .01, .05, .8, 1200, 0, 0, 0, 0)['result'])
        self.assertEqual((result['daily_traffic'], result['estimated_days']), (1200, 14))

    def test_sample_size_question_overrides_an_incorrect_significance_label(self):
        question = '显著性水平 0.05。每组需要多少样本、总共需要多少？'
        result = json.loads(self.run_ab('significance', .05, .01, .05, .8, 0, 0, 0, 0, 0, question)['result'])
        self.assertEqual(result['calc_type'], 'sample_size')
        self.assertNotIn('estimated_days', result)

    def test_observed_groups_still_use_significance(self):
        question = '两组的实际转化差异是否显著？'
        result = json.loads(self.run_ab('significance', 0, 0, .05, .8, 0, 8158, 408, 8164, 498, question)['result'])
        self.assertEqual(result['calc_type'], 'significance_and_srm')


if __name__ == '__main__':
    unittest.main()
