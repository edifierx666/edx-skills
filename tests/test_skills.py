"""Validate installed-package boundaries and evaluation data, not model answers."""

import ast
import re
import unittest
from pathlib import Path

import yaml

from tests.skill_cases import SKILLS, read_cases


class SkillTests(unittest.TestCase):
    def test_frontmatter_and_identity(self):
        for path in sorted(SKILLS.glob("*/SKILL.md")):
            with self.subTest(skill=path.parent.name):
                start, header, body = path.read_text().split("---", 2)
                self.assertEqual(start, "")
                data = yaml.safe_load(header)
                self.assertEqual(data["name"], path.parent.name)
                self.assertRegex(data["name"], r"^[a-z0-9]+(-[a-z0-9]+)*$")
                self.assertLessEqual(len(data["name"]), 64)
                self.assertTrue(0 < len(data["description"].strip()) <= 1024)
                self.assertNotRegex(data["description"], "[<>]")
                self.assertFalse(
                    set(data) - {"name", "description", "metadata", "license", "allowed-tools"}
                )
                self.assertTrue(body.strip())

    def test_local_links_and_tools(self):
        for directory in sorted(SKILLS.glob("edx-*")):
            with self.subTest(skill=directory.name):
                for md in directory.rglob("*.md"):
                    text = md.read_text()
                    for relative in re.findall(r"\]\(([^):]+?\.md)(?:#[^)]*)?\)", text):
                        self.assertTrue((md.parent / relative).is_file(), (md, relative))
                    for relative in re.findall(
                        r"\b(?:references/[\w-]+\.md|scripts/[\w/-]+\.py)\b", text
                    ):
                        self.assertTrue((directory / relative).is_file(), (md, relative))
                for script in directory.rglob("*.py"):
                    ast.parse(script.read_text(), filename=str(script))

    def test_each_skill_has_positive_negative_and_behavioral_examples(self):
        for directory in sorted(SKILLS.glob("edx-*")):
            with self.subTest(skill=directory.name):
                choices = set()
                for group in ("evals", "triggers"):
                    cases = list(read_cases(directory, group))
                    self.assertEqual(len(cases), len({c["id"] for c in cases}))
                    self.assertEqual(len(cases), len({c["prompt"] for c in cases}))
                    for case in cases:
                        self.assertTrue(case["prompt"].strip())
                        if group == "evals":
                            self.assertIsInstance(case["expected"], list)
                            self.assertTrue(case["expected"])
                            self.assertTrue(all(s.strip() for s in case["expected"]))
                        else:
                            self.assertIs(type(case["expected"]), bool)
                            choices.add(case["expected"])
                self.assertEqual(choices, {False, True})

    def test_independent_office_packages_stay_in_sync(self):
        def tree(kind):
            folder = SKILLS / f"edx-grok-{kind}" / "scripts" / "office"
            return {
                f.relative_to(folder): f.read_bytes()
                for f in folder.rglob("*")
                if f.is_file() and f.suffix in {".py", ".xsd"}
            }

        word, slides = tree("docx"), tree("pptx")
        self.assertEqual(set(word), set(slides))
        for name in word:
            self.assertTrue(word[name] == slides[name], str(name))
        self.assertEqual(tree("xlsx")[Path("soffice.py")], word[Path("soffice.py")])
