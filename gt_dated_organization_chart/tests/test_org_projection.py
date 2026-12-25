import logging
from datetime import timedelta
from time import perf_counter
from odoo.tests.common import BaseCase

from odoo import fields
from odoo.exceptions import ValidationError

from ..models.org_projection import project
from .common import PlanningCase


class TestProjection(PlanningCase):
    def test_dates(self):
        """T09-16"""
        base = self.plan.baseline_date
        with self.assertRaises(ValidationError):
            self.change("Ravi", "Raj", base)
        self.change("Ravi", "Neha")
        with self.assertRaises(ValidationError):
            self.change("Ravi", "Raj")
        self.change("Ravi", "Raj", self.later)
        for invalid in (base - timedelta(days=1), False, "invalid", base.isoformat() + "junk"):
            with self.assertRaises(ValidationError):
                self.plan.get_projection(invalid)
        for day, name in [(base, "Amit"), (self.day - timedelta(days=1), "Amit"),
                          (self.day, "Neha"), (self.later + timedelta(days=1), "Raj")]:
            result = self.plan.get_projection(day)
            self.assertEqual(result["projected_managers"][self.ids["Ravi"]], self.ids[name])
        self.assertFalse(self.capture().get_projection(self.later)["changed_ids"])


class TestScale(BaseCase):
    def test_scale(self):
        """T54 Deep chain, two roots, disconnected cycle, deterministic repeat."""
        today = fields.Date.today()
        day = today + timedelta(days=1)
        for n in (100, 500, 1000, 20000):
            graph = {i: i + 1 if i < n else None for i in range(1, n + 1)}
            graph.update({n + 1: None, n + 2: n + 3, n + 3: n + 2})
            args = (today, day, graph, set(), {n, n + 1}, [(day, 1, 2)])
            start = perf_counter()
            result = project(*args)
            logging.getLogger(__name__).info("Projection chain=%s + 3 nodes: %.3f ms",
                                             n, (perf_counter() - start) * 1000)
            self.assertEqual(result, project(*args))
            self.assertEqual(result["findings"], [("CIRCULAR_REPORTING", [n + 2, n + 3])])
            self.assertEqual(result["root_ids"], [n, n + 1])
