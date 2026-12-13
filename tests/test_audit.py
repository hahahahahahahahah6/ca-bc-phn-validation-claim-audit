import importlib.util
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from ca_bc_phn_validation_claim_audit.audit import audit, claims, evidence, prose
from ca_bc_phn_validation_claim_audit.phrases import PHNVALIDATION, NOPHNVALIDATION, GENERIC_NAMES


class AuditTests(unittest.TestCase):
    def test_phrases(self):
        for items, count in ((PHNVALIDATION, 50), (NOPHNVALIDATION, 24), (GENERIC_NAMES, 24)):
            self.assertEqual(len(items), count)
            self.assertEqual(len(set(items)), count)
        for phrase in NOPHNVALIDATION:
            self.assertTrue(any(p in phrase for p in PHNVALIDATION), phrase)
            self.assertEqual(claims(phrase), (False, True))
        for phrase in PHNVALIDATION:
            self.assertEqual(claims(phrase), (True, False), phrase)
        self.assertEqual(claims('Does not validate BC PHN; verify BC PHN number.'), (True, True))
        self.assertEqual(claims(prose('```\nvalidate bc phn\n```')), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.ca.bc_phn\nstdnum.ca.bc_phn.validate(x)', 'from stdnum.ca import bc_phn as card\ncard.is_valid(x)', 'from stdnum.ca.bc_phn import validate as check\ncheck(x)', 'from custom import is_valid_bc_phn\nis_valid_bc_phn(x)', 'obj.check_british_columbia_personal_health_number(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.ca.bc_phn import validate\nvalidate = other\nvalidate(x)', 'from stdnum.ca import bc_phn\nbc_phn = other\nbc_phn.validate(x)', 'def validate(x): pass\nvalidate(x)', 'broken !'):
            self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate BC PHN.\n')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.ca.bc_phn import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'ca_bc_phn_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-ca-bc-phn-validation-claim-false'
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'app.py').write_text('from stdnum.ca.bc_phn import is_valid\nis_valid(x)\n')
            (root / 'README.md').write_text('It does not validate BC PHN.\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-ca-bc-phn-validation-claim-false')
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--bad').returncode, 1)
            self.assertEqual(run(str(root / 'missing')).returncode, 1)

    def test_self_audit_and_text(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))
        for path in ROOT.rglob('*'):
            if path.is_file() and '__pycache__' not in path.parts and path.suffix != '.pyc':
                text = path.read_text().lower()
                for banned in ('r' + 'ic', 'chi' + 'nese', 'chi' + 'na'):
                    self.assertIsNone(re.search(r'(?<![a-z])' + banned + r'(?![a-z])', text), str(path))

    def test_version(self):
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
        result = subprocess.run([sys.executable, '-m', 'ca_bc_phn_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_bc_phn(self):
        from stdnum.ca import bc_phn
        from stdnum.exceptions import InvalidLength, InvalidFormat, InvalidChecksum, InvalidComponent
        for name in ('validate', 'is_valid', 'compact', 'clean', 'format', 'calc_check_digit'):
            self.assertTrue(callable(getattr(bc_phn, name)))
        self.assertFalse(hasattr(bc_phn, 'checksum'))
        for value in ('9698658215', '9698 658 215', '9698-658-215', ' 9698 658 215 '):
            self.assertTrue(bc_phn.is_valid(value), value)
        cases = ((InvalidLength, ('', '969865821', '96986582155', '9698.658.215')), (InvalidFormat, ('9736A04212', '969865821a')), (InvalidComponent, ('5736504210', '8698658215')), (InvalidChecksum, ('9698648215',)))
        for exception, values in cases:
            for value in values:
                with self.subTest(value=value), self.assertRaises(exception):
                    bc_phn.validate(value)
        self.assertEqual(bc_phn.calc_check_digit('69865821'), '5')
        self.assertEqual(bc_phn.calc_check_digit('00000004'), '10')
        self.assertEqual(bc_phn.format('9698658215'), '9698 658 215')
        self.assertEqual(bc_phn.format('123'), '123  ')
        self.assertEqual(bc_phn.format(''), '  ')


if __name__ == '__main__':
    unittest.main()
