"""Synthetic adapter unit tests only: no metrics, Oracle, or model inference."""
import copy
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'adapters'))
from normalize_formula_representation import normalize_formula, normalize_markdown, normalize_native
from prepare_layout_predictions import prepare


class AdapterTests(unittest.TestCase):
    def test_generic_formula(self):
        x = '$a+b$: positive\n$x=2$'
        y = r'\[\begin{aligned}&a+b:\ \text{positive}\\&x=2\end{aligned}\]'
        self.assertEqual(normalize_formula(x), y)
        self.assertEqual(normalize_formula(y), y)
        self.assertEqual(normalize_formula('$$' + x + '$$'), y)
        self.assertEqual(normalize_formula('$x=2$'), '$x=2$')

    def test_markdown_scope(self):
        ordinary = '$a+b$: positive\n$x=2$'
        self.assertEqual(normalize_markdown(ordinary), (ordinary, []))
        out, audit = normalize_markdown('Intro\n$$' + ordinary + '$$\nEnd')
        self.assertIn(r'\begin{aligned}', out)
        self.assertEqual(len(audit), 1)

    def test_json_nonmutation(self):
        raw = [{'page_info': {'image_path': 'synthetic.png'}, 'layout_dets': [
            {'category_type': 'equation_isolated', 'latex': '$a$: odd\n$x=2$'}]}]
        before = copy.deepcopy(raw)
        out, audit = normalize_native(raw)
        self.assertEqual(raw, before)
        self.assertNotEqual(out, raw)
        self.assertEqual(len(audit), 1)

    def setup_case(self):
        m = [{'image_path': 'input/rendered_png_300dpi/SYNTH.png', 'width': 100, 'height': 100, 'page_no': 0}]
        cats = {'gt_cat_mapping': {'reference': 'text'}, 'eval_cat': {'block_level': ['text']}}
        block = {'category_type': 'reference', 'poly': [0,0,10,0,10,10,0,10], 'score': 0.9}
        pred = [{'page_info': {'image_path': 'SYNTH.png'}, 'layout_dets': [block]}]
        return m, cats, pred

    def test_ignore_boundary(self):
        m, c, p = self.setup_case()
        z = [{'image_path': m[0]['image_path'], 'anno_id': 'ignore1', 'bbox': [0,0,5,10]}]
        before = copy.deepcopy(p)
        out, audit = prepare(p, m, c, z)
        self.assertEqual(audit['suppressed_count'], 1)
        self.assertEqual(out[0]['layout_dets'], [])
        self.assertEqual(p, before)

    def test_do_not_sum_ignore_zones(self):
        m, c, p = self.setup_case()
        z = [{'image_path': m[0]['image_path'], 'anno_id': str(i), 'bbox': bbox}
             for i, bbox in enumerate([[0,0,4,10], [6,0,10,10]])]
        out, audit = prepare(p, m, c, z)
        self.assertEqual(audit['suppressed_count'], 0)
        self.assertEqual(len(out[0]['layout_dets']), 1)

    def test_invalid_scores_and_categories(self):
        for bad in [0, -1, 1.1, float('nan'), True]:
            m,c,p = self.setup_case()
            p[0]['layout_dets'][0]['score'] = bad
            with self.assertRaises(ValueError):
                prepare(p,m,c,[])
        m,c,p = self.setup_case()
        p[0]['layout_dets'][0]['category_type'] = 'unknown'
        with self.assertRaises(ValueError):
            prepare(p,m,c,[])

    def test_missing_scores_explicit(self):
        m,c,p = self.setup_case()
        del p[0]['layout_dets'][0]['score']
        with self.assertRaises(ValueError):
            prepare(p,m,c,[])
        out,audit = prepare(p,m,c,[],True)
        self.assertEqual(out[0]['layout_dets'][0]['score'], 1.0)
        self.assertEqual(len(audit['explicit_missing_confidence_defaults']), 1)

    def test_missing_duplicate_wrong_canvas(self):
        m,c,p = self.setup_case()
        for bad in [[], p+p]:
            with self.assertRaises(ValueError):
                prepare(bad,m,c,[])
        p[0]['page_info']['width'] = 99
        with self.assertRaises(ValueError):
            prepare(p,m,c,[])


if __name__ == '__main__':
    unittest.main()
