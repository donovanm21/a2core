from pathlib import Path
import runpy
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
fw = runpy.run_path(str(ROOT/'generic/firewall.py'))
audit = runpy.run_path(str(ROOT/'scripts/security-audit'))


class SecurityTests(unittest.TestCase):
    def policy(self, *values):
        with patch.dict(fw['profile'].__globals__, nm=lambda *_: next(it)):
            it = iter(values)
            mode, addr = fw['profile']()
        return mode, fw['rules'](mode, addr)

    def test_closed(self):
        for args in [('',), ('rogue\nu\n10.0.0.1/24',), ('a2core-wifi\nu\n10.0.0.1/24','x'),
                     ('a2core-wifi\nu\ninvalid','u'), ('a2core-wifi\nu\n10.0.0.1/0','u')]:
            mode, rules = self.policy(*args)
            self.assertEqual(mode,'closed')
            self.assertNotIn('tcp dport',rules)
            self.assertEqual(rules.count('policy drop;'),2)
            self.assertNotIn('flush ruleset',rules)

    def test_hotspot(self):
        mode, rules = self.policy('a2core-setup\nu\n10.42.0.1/24')
        self.assertEqual(mode,'setup')
        self.assertIn('ip daddr 10.42.0.1 tcp dport 443',rules)
        self.assertNotIn('22',rules)
        self.assertNotIn('5353',rules)

    def test_saved(self):
        mode, rules = self.policy('a2core-wifi\nu\n10.3.4.5/23','u')
        self.assertEqual(mode,'lan')
        self.assertIn('ip saddr 10.3.4.0/23 ip daddr 10.3.4.5 tcp dport { 22, 443 }',rules)

    def test_origin_fix(self):
        packages = audit['packages']('P:sub\nV:1.2-r0\no:source\n')
        fixes = {'1.2-r1':['CVE-test']}
        feed = dict(distroversion='v3.25', reponame='main',
                    packages=[{'pkg':dict(name='source',secfixes=fixes)}])
        for is_older in (True, False):
            with patch.dict(audit['findings'].__globals__, older=lambda *_: is_older):
                matches = list(audit['findings'](packages, 'main', feed))
                self.assertEqual(bool(matches), is_older)
        with self.assertRaises(ValueError):
            list(audit['findings'](packages, 'community', feed))
