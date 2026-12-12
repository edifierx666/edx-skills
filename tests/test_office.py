"""Offline checks for Office operations. Run with python -m unittest discover -s tests."""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from openpyxl import Workbook, load_workbook

SKILLS = Path(__file__).resolve().parents[1] / "skills"
WORD = SKILLS / "edx-grok-docx" / "scripts"
EXCEL = SKILLS / "edx-grok-xlsx" / "scripts"


def load_script(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    with patch.object(sys, "path", [str(path.parent), *sys.path]):
        spec.loader.exec_module(module)
    return module


def cli(script, *args):
    return subprocess.run(
        [sys.executable, "-B", str(script), *map(str, args)],
        capture_output=True,
        text=True,
        timeout=90,
    )


class OfficeTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        env = patch.dict(os.environ, HOME=work.name, TMPDIR=work.name)
        env.start()
        self.addCleanup(env.stop)


class SpreadsheetTest(OfficeTest):
    def setUp(self):
        super().setUp()
        self.script = load_script(EXCEL / "recalc.py")
        self.file = self.root / "sample.xlsx"
        self.wb = Workbook()
        self.wb.active["A1"] = "=1/0"
        self.wb.save(self.file)
        for path in ("Library/Application Support/LibreOffice", ".config/libreoffice"):
            module = self.root / path / "4/user/basic/Standard/Module1.xba"
            module.parent.mkdir(parents=True)
            module.write_text("Sub KeepMe()\nEnd Sub")

    def run_office(self, code):
        with (
            patch("shutil.which", return_value="soffice"),
            patch("subprocess.run", return_value=subprocess.CompletedProcess([], code, "", "")),
        ):
            return self.script.recalc(self.file)

    def test_user_macro_is_untouched(self):
        self.run_office(1)
        for f in self.root.rglob("Module1.xba"):
            self.assertEqual(f.read_text(), "Sub KeepMe()\nEnd Sub")

    def test_timeout_never_claims_success_or_changes_input(self):
        before = self.file.read_bytes()
        result = self.run_office(124)
        self.assertIn("error", result)
        self.assertIn("timeout", result["error"].lower())
        self.assertEqual(self.file.read_bytes(), before)

    def test_no_saved_calculation_is_not_verified(self):
        self.assertIn("error", self.run_office(0))

    def test_text_is_not_a_cell_error(self):
        self.wb.active["A1"] = "An explanation of #REF!"
        self.wb.save(self.file)
        result = self.run_office(0)
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["total_formulas"], 0)

    def test_real_error_type_locations_are_reported(self):
        self.wb.active["A1"] = "#REF!"
        self.wb.active["A2"] = "See #REF!"
        self.wb.save(self.file)
        result = self.run_office(0)
        self.assertEqual(result["status"], "errors_found")
        self.assertEqual(result["error_summary"]["#REF!"]["locations"], ["Sheet!A1"])

    def test_missing_input_cli_fails_with_json(self):
        process = cli(EXCEL / "recalc.py", self.root / "missing.xlsx")
        self.assertNotEqual(process.returncode, 0)
        self.assertIn("error", json.loads(process.stdout))

    def test_unavailable_engine_preserves_input(self):
        before = self.file.read_bytes()
        with patch(
            "office.soffice.find_soffice", side_effect=FileNotFoundError("LibreOffice unavailable")
        ):
            result = self.script.recalc(self.file)
        self.assertIn("LibreOffice unavailable", result["error"])
        self.assertEqual(before, self.file.read_bytes())

    def test_missing_xml_dependency_returns_json(self):
        result = subprocess.run(
            [sys.executable, "-E", "-S", "-B", str(EXCEL / "recalc.py"), str(self.file)],
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("lxml", json.loads(result.stdout)["error"])


class WordTest(OfficeTest):
    def setUp(self):
        super().setUp()
        self.file = self.root / "source.docx"
        self.doc = Document()
        self.doc.add_paragraph("Sample")
        self.doc.save(self.file)

    def test_acceptance_requires_evidence_and_preserves_previous_output(self):
        change = OxmlElement("w:ins")
        change.set(qn("w:id"), "1")
        change.set(qn("w:author"), "Test")
        run = OxmlElement("w:r")
        text = OxmlElement("w:t")
        text.text = "Inserted"
        run.append(text)
        change.append(run)
        self.doc.paragraphs[0]._p.append(change)
        self.doc.save(self.file)
        script = load_script(WORD / "accept_changes.py")
        output = self.root / "result.docx"
        for simulation in (
            subprocess.TimeoutExpired("soffice", 30),
            subprocess.CalledProcessError(4, "soffice"),
            subprocess.CompletedProcess([], 0, "", ""),
        ):
            with (
                self.subTest(simulation=simulation),
                patch(
                    "subprocess.run",
                    side_effect=[subprocess.CompletedProcess([], 0, "", ""), simulation],
                ),
                patch("shutil.which", return_value="soffice"),
            ):
                output.write_bytes(b"previous")
                _, message = script.accept_changes(str(self.file), str(output))
                self.assertTrue(message.startswith("Error"), message)
                self.assertEqual(output.read_bytes(), b"previous")

    def test_template_edit_and_document_export(self):
        template = self.root / "Error budget.dotx"
        with ZipFile(self.file) as source, ZipFile(template, "w") as dest:
            for info in source.infolist():
                data = source.read(info)
                if info.filename == "[Content_Types].xml":
                    data = data.replace(
                        b"wordprocessingml.document.main+xml", b"wordprocessingml.template.main+xml"
                    )
                dest.writestr(info, data)
        unpacked = self.root / "unpacked"

        def invoke(name, *args):
            process = cli(WORD / name, *args)
            self.assertEqual(process.returncode, 0, process.stdout + process.stderr)
            return process.stdout

        invoke("office/unpack.py", template, unpacked)
        self.assertIn("Sample", invoke("inspect_doc.py", template, "--text"))
        invoke("replace_text.py", unpacked, "--match", "Sample", "--text", "Edited")
        for extension, kind in ((".dotx", "template"), (".docx", "document")):
            output = self.root / ("Error budget edited" + extension)
            invoke("office/pack.py", unpacked, output, "--original", template)
            invoke("office/validate.py", output, "--original", template)
            with ZipFile(output) as package:
                self.assertIn(
                    f"wordprocessingml.{kind}.main+xml".encode(),
                    package.read("[Content_Types].xml"),
                )
                self.assertIn(b"Edited", package.read("word/document.xml"))
            if extension == ".docx":
                self.assertEqual(Document(output).paragraphs[0].text, "Edited")


@unittest.skipUnless(
    shutil.which("soffice")
    or shutil.which("libreoffice")
    or os.access("/Applications/LibreOffice.app/Contents/MacOS/soffice", os.X_OK),
    "LibreOffice required for live Office round trips",
)
class LibreOfficeRoundTrip(OfficeTest):
    def test_conversion_does_not_overwrite_unrequested_files(self):
        source = self.root / "example.docx"
        sibling = self.root / "example.pdf"
        output = self.root / "requested.pdf"
        doc = Document()
        doc.add_paragraph("Sample")
        doc.save(source)
        before = source.read_bytes()
        sibling.write_bytes(b"previous")
        script = WORD / "convert_doc.py"
        result = cli(script, source, output, "--to", "pdf")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(output.read_bytes().startswith(b"%PDF-"))
        self.assertTrue(sibling.exists())
        self.assertEqual(sibling.read_bytes(), b"previous")
        self.assertNotEqual(cli(script, source, source, "--to", "pdf").returncode, 0)
        self.assertEqual(source.read_bytes(), before)

    def test_formula_values_and_preservation_on_error(self):
        file = self.root / "input file.xlsx"
        wb = Workbook()
        ws = wb.active
        ws.title = "样本"
        ws["B1"] = 2
        formulas = ["=B1*3", '=IF(B1=2,"","other")', "=1=1", '="ABC"', "=B1=0"]
        for row, formula in enumerate(formulas, 1):
            ws.cell(row, 1, formula)
        wb.create_sheet("Second")["A1"] = "='样本'!A1*2"
        wb.save(file)
        result = cli(EXCEL / "recalc.py", file, 60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(json.loads(result.stdout)["total_formulas"], 6)
        cached = load_workbook(file, data_only=True)
        self.assertEqual([c.value for c in cached.active["A"]], [6, None, True, "ABC", False])
        self.assertEqual(cached["Second"]["A1"].value, 12)
        self.assertEqual([c.value for c in load_workbook(file).active["A"]], formulas)
        ws["A1"] = "=1/0"
        wb.save(file)
        before = file.read_bytes()
        result = cli(EXCEL / "recalc.py", file, 60)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertEqual(json.loads(result.stdout)["total_errors"], 2)
        self.assertEqual(file.read_bytes(), before)

    def test_actual_acceptance_of_insertions_and_deletions(self):
        doc = Document()
        paragraph = doc.add_paragraph("Test ")
        for i, (kind, content) in enumerate([("del", "removed"), ("ins", "accepted")], 1):
            change = OxmlElement("w:" + kind)
            change.set(qn("w:id"), str(i))
            change.set(qn("w:author"), "Test")
            change.set(qn("w:date"), "2025-01-01T00:00:00Z")
            run = OxmlElement("w:r")
            text = OxmlElement("w:delText" if kind == "del" else "w:t")
            text.text = content
            run.append(text)
            change.append(run)
            paragraph._p.append(change)
        source = self.root / "input file.docx"
        output = self.root / "accepted.docx"
        doc.save(source)
        before = source.read_bytes()
        result = cli(WORD / "accept_changes.py", source, output)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(Document(output).paragraphs[0].text, "Test accepted")
        self.assertEqual(source.read_bytes(), before)
