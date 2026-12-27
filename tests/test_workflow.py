"""Çalışma kitabından rapora giden uygulama akışı."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from openpyxl import load_workbook

from intake_optimizer.workflow import create_plan


EXAMPLE = Path(__file__).resolve().parents[1] / "samples" / "sample_input.xlsx"


class WorkbookWorkflowTests(unittest.TestCase):
    def test_report_matches_verified_solution(self):
        with TemporaryDirectory() as folder:
            target = Path(folder) / "plan.xlsx"
            plan = create_plan(EXAMPLE, target)
            book = load_workbook(target, read_only=True)
            try:
                self.assertEqual(
                    book.sheetnames, ["Ozet", "Sefer_Plani", "Ekip_Rotalari", "Hat_Ozeti"]
                )
                summary = dict(book["Ozet"].values)
                self.assertEqual(summary["Amaç değeri (puan)"], plan["objective"])
                self.assertEqual(summary["Sefer sayısı"], len(plan["trips"]))
                self.assertEqual(summary["Son kesim bitişi (dk)"], plan["totals"]["makespan"])
            finally:
                book.close()

    def test_invalid_cell_preserves_existing_report(self):
        with TemporaryDirectory() as folder:
            source = Path(folder) / "eksik.xlsx"
            target = Path(folder) / "onceki.xlsx"
            target.write_bytes(b"onceki rapor")
            book = load_workbook(EXAMPLE)
            book["Seferler"]["D2"] = None
            book.save(source)
            book.close()
            with self.assertRaisesRegex(ValueError, "Seferler!D2"):
                create_plan(source, target)
            self.assertEqual(target.read_bytes(), b"onceki rapor")

    def test_input_cannot_be_overwritten(self):
        with self.assertRaisesRegex(ValueError, "farklı bir çıktı"):
            create_plan(EXAMPLE, EXAMPLE)
