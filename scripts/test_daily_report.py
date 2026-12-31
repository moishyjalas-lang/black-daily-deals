#!/usr/bin/env python3
"""The daily report builds, whole, from the real files on disk.

22 Dec 2026: data/stores.json became the store registry and lost the "counts"
block the report's THE STORES section read. From that day to 31 Dec the report
crashed on every run with KeyError: 'counts'. Nobody saw it, because the
report step is allowed to fail without failing the self-check.

This runs the report offline against the real data/ folder (GitHub stubbed
out), so the next file whose shape changes fails the gate, not the report.
"""
import importlib.util
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("daily_report", ROOT / "scripts" / "daily-report.py")
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)


class DailyReport(unittest.TestCase):
    def build(self):
        report.runs_last_day = lambda: {}
        report.FAILED_SECTIONS.clear()
        return report.build()

    def test_builds_from_real_files_with_no_failed_section(self):
        text = self.build()
        self.assertEqual(report.FAILED_SECTIONS, [], text)
        self.assertNotIn("FAILED TO BUILD", text)

    def test_stores_section_reads_the_registry(self):
        text = self.build()
        reg = report.stores()
        self.assertIn("THE STORES", text)
        self.assertIn("%d stores:" % len(reg["stores"]), text)
        for s in reg["stores"]:
            if s.get("status") != "live":
                self.assertIn(s["name"][:24], text)

    def test_a_broken_section_is_shown_not_fatal(self):
        original = report.stores

        def broken():
            raise KeyError("counts")
        report.stores = broken
        try:
            text = self.build()
        finally:
            report.stores = original
        self.assertIn("THE STORES -- THIS SECTION FAILED TO BUILD", text)
        self.assertIn("KeyError", text)
        self.assertEqual(report.FAILED_SECTIONS, ["THE STORES"])
        self.assertIn("-" * 62, text)   # the rest of the report still built


if __name__ == "__main__":
    unittest.main(verbosity=2)
