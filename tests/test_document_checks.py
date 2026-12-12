"""Public command checks for PDF geometry, presentation discovery and QA."""

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from xml.dom import minidom

from PIL import Image

SKILLS = Path(__file__).resolve().parents[1] / "skills"
PPT = SKILLS / "edx-grok-pptx"
PDF = SKILLS / "edx-grok-pdf"


def run(script, *args):
    return subprocess.run(
        [sys.executable, "-B", str(script), *map(str, args)],
        capture_output=True,
        text=True,
        timeout=15,
    )


class FormChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.input = Path(tmp.name) / "fields.json"
        self.page = {"page_number": 1, "pdf_width": 612, "pdf_height": 792}
        self.field = {
            "page_number": 1,
            "description": "Sample",
            "entry_text": {"text": "X", "font_size": 12},
            "label_bounding_box": [0, 0, 50, 20],
            "entry_bounding_box": [50, 0, 80, 20],
        }

    def check(self):
        self.input.write_text(json.dumps({"pages": [self.page], "form_fields": [self.field]}))
        return run(PDF / "scripts/check_bounding_boxes.py", self.input)

    def test_touching_edges_are_valid(self):
        self.assertEqual(self.check().returncode, 0)

    def test_documented_form_data_passes_validation(self):
        doc = (PDF / "forms.md").read_text()
        examples = [
            json.loads(blob)
            for blob in re.findall(r"```json\n(.*?)\n```", doc, re.S)
            if '"form_fields"' in blob
        ]
        self.assertGreaterEqual(len(examples), 2)
        for sample in examples:
            for page in sample["pages"]:
                if "image_height" in page:
                    page["page_height_pt"] = 792
            self.input.write_text(json.dumps(sample))
            result = run(PDF / "scripts/check_bounding_boxes.py", self.input)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_preview_scales_boxes_to_rendered_page(self):
        source = self.input.with_name("input.png")
        preview = self.input.with_name("preview.png")
        Image.new("RGB", (1224, 1584), "white").save(source)
        for width, height in (("pdf_width", "pdf_height"), ("image_width", "image_height")):
            self.page = {"page_number": 1, width: 612, height: 792}
            self.input.write_text(json.dumps({"pages": [self.page], "form_fields": [self.field]}))
            result = run(PDF / "scripts/create_validation_image.py", 1, self.input, source, preview)
            self.assertEqual(result.returncode, 0, result.stderr)
            with Image.open(preview) as img:
                self.assertEqual(img.getpixel((160, 30)), (255, 0, 0))
                self.assertEqual(img.getpixel((10, 40)), (0, 0, 255))

    def test_invalid_boxes_fail_cli(self):
        for box in (
            [25, 0, 80, 20],
            [620, 0, 700, 20],
            [75, 0, 66, 20],
            [65, -1, 90, 20],
            [65, 0, 90, 8],
            [65, 0, 65, 40],
        ):
            with self.subTest(box=box):
                self.field["entry_bounding_box"] = box
                self.assertNotEqual(self.check().returncode, 0)

    def test_page_must_exist(self):
        self.field["page_number"] = 2
        self.assertNotEqual(self.check().returncode, 0)

    def test_image_coordinates_scale_before_comparing_point_sizes(self):
        for size in (8, 16):
            for factor in (1, 2):
                with self.subTest(size=size, factor=factor):
                    self.page = {
                        "page_number": 1,
                        "image_width": 612 * factor,
                        "image_height": 792 * factor,
                        "page_height_pt": 792,
                    }
                    self.field["label_bounding_box"] = [0, 0, 50 * factor, 10 * factor]
                    self.field["entry_bounding_box"] = [55 * factor, 0, 80 * factor, size * factor]
                    self.assertEqual(self.check().returncode == 0, size >= 12)


class PresentationChecks(unittest.TestCase):
    def search(self, *args):
        result = run(PPT / "scripts/search_templates.py", *args, "--no-shuffle", "--limit", "500")
        self.assertEqual(result.returncode, 0, result.stderr)
        return [item["stem"] for item in json.loads(result.stdout)]

    def test_localized_searches(self):
        for zh, en in (("极简", "minimalist"), ("白色", "white"), ("商务", "corporate")):
            self.assertTrue(self.search(zh))
            self.assertEqual(self.search(zh), self.search(en))
        self.assertEqual(self.search("--color", "白色"), self.search("--color", "white"))

    def test_unavailable_templates_excluded_from_normal_results(self):
        self.assertNotIn("geospatial_data_analysis_training", self.search("geospatial"))
        self.assertNotIn("childcare_operator_partnership_pitch", self.search("childcare"))
        self.assertIn(
            "geospatial_data_analysis_training", self.search("geospatial", "--include-reference")
        )

    def test_template_index_and_outputs_are_portable(self):
        entries = json.loads((PPT / "template_taxonomy.json").read_text())
        scripts = {p.stem: p for p in (PPT / "templates").glob("*.js")}
        self.assertCountEqual([item["stem"] for item in entries], list(scripts))
        fixed = [
            name
            for name, p in scripts.items()
            if re.search(r"""/home/assets/[^'"\n`]*\.pptx""", p.read_text())
        ]
        self.assertEqual(fixed, [])

    def test_render_example_uses_supported_options(self):
        commands = [
            line
            for line in (PPT / "SKILL.md").read_text().splitlines()
            if line.startswith("python scripts/render_slides.py")
        ]
        self.assertTrue(commands)
        for command in commands:
            with tempfile.TemporaryDirectory() as tmp:
                args = command.split()[2:]
                args[0] = str(Path(tmp) / "absent.pptx")
                result = run(PPT / "scripts/render_slides.py", *args)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("not found", result.stderr)

    def test_missing_slides_must_not_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            for flags in ([], ["--fix"]):
                self.assertEqual(run(PPT / "scripts/check_overlaps.py", tmp, *flags).returncode, 2)
            (Path(tmp) / "ppt/slides").mkdir(parents=True)
            self.assertEqual(run(PPT / "scripts/check_overlaps.py", tmp).returncode, 2)

    def test_layout_exit_status_and_targeted_autofit(self):
        def shape(i, x):
            return f'''<p:sp>
              <p:nvSpPr><p:cNvPr id="{i}" name="Same name"/></p:nvSpPr>
              <p:spPr><a:xfrm><a:off x="{x}" y="0"/><a:ext cx="100" cy="100"/></a:xfrm></p:spPr>
              <p:txBody><a:bodyPr/><a:p><a:r><a:t>Text {i}</a:t></a:r></a:p></p:txBody>
            </p:sp>'''

        with tempfile.TemporaryDirectory() as tmp:
            slides = Path(tmp) / "ppt/slides"
            slides.mkdir(parents=True)
            (slides.parent / "presentation.xml").write_text(
                '<p:presentation xmlns:p="urn:p"><p:sldSz cx="500" cy="500"/></p:presentation>'
            )
            slide = slides / "slide1.xml"
            script = PPT / "scripts/check_overlaps.py"
            slide.write_text("<malformed")
            self.assertEqual(run(script, tmp).returncode, 2)
            for x, expected in ((200, 0), (350, 1)):
                slide.write_text(
                    '<p:sld xmlns:p="urn:p" xmlns:a="urn:a"><p:cSld><p:spTree>'
                    + shape(1, 0)
                    + shape(2, 300)
                    + shape(3, x)
                    + "</p:spTree></p:cSld></p:sld>"
                )
                before = slide.read_bytes()
                self.assertEqual(run(script, tmp).returncode, expected)
                self.assertEqual(slide.read_bytes(), before)
            for path in (tmp, slide):
                result = run(script, path, "--fix")
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                dom = minidom.parse(str(slide))
                bodies = dom.getElementsByTagName("a:bodyPr")
                self.assertEqual(
                    [len(b.getElementsByTagName("a:normAutofit")) for b in bodies], [0, 1, 1]
                )
            self.assertEqual(run(script, tmp, "--threshold", "101").returncode, 2)

    def test_text_replacement_targets_only_matched_shape(self):
        with tempfile.TemporaryDirectory() as tmp:
            slide = Path(tmp) / "slide1.xml"
            template = """<p:sp><p:nvSpPr><p:cNvPr name="Shared"/></p:nvSpPr>
              <p:txBody><a:bodyPr><a:noAutofit/></a:bodyPr>
              <a:p><a:pPr algn="ctr"/><a:r><a:rPr sz="1200"><a:ea typeface="Example CJK"/></a:rPr><a:t>{}</a:t></a:r></a:p>
              </p:txBody></p:sp>"""
            slide.write_text(
                '<p:sld xmlns:p="urn:p" xmlns:a="urn:a"><p:cSld><p:spTree>'
                + "".join(template.format(t) for t in ("Keep", "Target", "Last"))
                + "</p:spTree></p:cSld></p:sld>"
            )
            script = PPT / "scripts/replace_text.py"
            runs = [{"text": "A & B", "font": "A & B"}, {"br": True}, {"text": "中文"}]
            args = [slide, "--match", "Target", "--runs", json.dumps(runs)]
            before = slide.read_bytes()
            self.assertEqual(run(script, *args, "--dry-run").returncode, 0)
            self.assertEqual(slide.read_bytes(), before)
            result = run(script, *args)
            self.assertEqual(result.returncode, 0, result.stderr)
            dom = minidom.parse(str(slide))
            texts = [t.firstChild.data for t in dom.getElementsByTagName("a:t")]
            self.assertEqual(texts, ["Keep", "A & B", "中文", "Last"])
            self.assertEqual(len(dom.getElementsByTagName("a:noAutofit")), 2)
            target = dom.getElementsByTagName("p:sp")[1]
            self.assertEqual(len(target.getElementsByTagName("a:normAutofit")), 1)
            self.assertEqual(target.getElementsByTagName("a:pPr")[0].getAttribute("algn"), "ctr")
            self.assertEqual(target.getElementsByTagName("a:rPr")[0].getAttribute("sz"), "1200")
            self.assertEqual(
                target.getElementsByTagName("a:latin")[0].getAttribute("typeface"), "A & B"
            )
            self.assertEqual(
                target.getElementsByTagName("a:ea")[0].getAttribute("typeface"), "Example CJK"
            )


class PDFRoundTrip(unittest.TestCase):
    def test_annotation_validation_and_output(self):
        try:
            import pypdf
        except ImportError:
            self.skipTest("pypdf required for PDF round trip")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "sample.pdf"
            target = root / "filled.pdf"
            writer = pypdf.PdfWriter()
            writer.add_blank_page(width=612, height=792)
            writer.write(source)
            fields = root / "fields.json"
            data = {
                "pages": [{"page_number": 1, "image_width": 1224, "image_height": 1584}],
                "form_fields": [
                    {
                        "page_number": 1,
                        "description": "Label",
                        "label_bounding_box": [20, 20, 80, 60],
                        "entry_bounding_box": [100, 20, 300, 60],
                        "entry_text": {"text": "Sample", "font_size": 12},
                    }
                ],
            }
            fields.write_text(json.dumps(data))
            result = run(PDF / "scripts/check_bounding_boxes.py", fields, "--pdf", source)
            self.assertEqual(result.returncode, 0, result.stderr)
            script = PDF / "scripts/fill_pdf_form_with_annotations.py"
            result = run(script, source, fields, target)
            self.assertEqual(result.returncode, 0, result.stderr)
            page = pypdf.PdfReader(target).pages[0]
            annotation = page["/Annots"][0].get_object()
            self.assertEqual(list(annotation["/Rect"]), [50, 762, 150, 782])
            self.assertEqual(annotation["/Contents"], "Sample")
            before = target.read_bytes()
            data["form_fields"][0]["entry_bounding_box"] = [100, 20, 300, 28]
            fields.write_text(json.dumps(data))
            self.assertNotEqual(run(script, source, fields, target).returncode, 0)
            self.assertEqual(target.read_bytes(), before)
