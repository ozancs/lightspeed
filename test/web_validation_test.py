"""Rejected live edits must preserve the active Lightspeed configuration."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import smoke_klippy as S
from regressions_test import CFG


class WebValidationTest(unittest.TestCase):
    def setUp(self):
        printer, _ = S.build(CFG, 9)
        self.ls = printer.objects['lightspeed']

    def send(self, **params):
        self.ls._web_cmd(S.WebRequest(params))

    def test_rejected_edit_preserves_homing_fallback(self):
        before = self.ls._make_plan('homing', S.REACTOR.t, False)
        self.assertEqual(before['case'][2][0], 'breathe')
        for strip, effect in [('case', 'bogus'), ('missing', 'solid')]:
            with self.subTest(strip=strip), self.assertRaises(S.GCmdError):
                self.send(action='scene', state='homing', strip=strip, effect=effect)
            self.assertNotIn('homing', self.ls.scenes)
            self.assertEqual(self.ls._make_plan('homing', S.REACTOR.t, False), before)
        self.send(action='scene', state='homing', strip='case', effect='solid')
        self.assertIn('homing', self.ls.scenes)
        self.send(action='scene', state='homing', strip='case', effect='')
        self.assertEqual(self.ls._make_plan('homing', S.REACTOR.t, False), before)

    def test_nonfinite_brightness_preserves_previous_values(self):
        self.send(action='brightness', value=0.2)
        self.send(action='strip', strip='case', brightness=0.3)
        strip = self.ls._strip_named('case')
        for value in ('nan', 'inf', '-inf'):
            for item in [dict(action='brightness', value=value),
                         dict(action='strip', strip='case', brightness=value)]:
                with self.subTest(item=item):
                    with self.assertRaises(S.GCmdError):
                        self.send(action='batch', actions=[item])
                    self.assertEqual(self.ls.brightness, 0.2)
                    self.assertEqual(strip.brightness, 0.3)
        with self.assertRaises(S.GCmdError):
            self.send(action='brightness', value=float('nan'))
        self.assertEqual(self.ls.brightness, 0.2)

    def test_nonfinite_effect_parameters_are_rejected(self):
        for effect in ('breathe period=inf', 'chase size=nan',
                       'twinkle density=1e999'):
            with self.subTest(effect=effect), self.assertRaises(S.GCmdError):
                self.send(action='preview', strip='case', effect=effect)
        self.assertNotIn('case', self.ls.preview)
