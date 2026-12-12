"""Accept all tracked changes in a staged Word document and verify the output."""

import argparse
import subprocess
import tempfile
from pathlib import Path
from xml.etree.ElementTree import ParseError
from xml.parsers.expat import ExpatError
from zipfile import BadZipFile, ZipFile

from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException
from office.helpers.word_types import MANIFEST, WORD_TYPES, word_manifest
from office.soffice import run_soffice

ACCEPT_CHANGES_MACRO = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE script:module PUBLIC "-//OpenOffice.org//DTD OfficeDocument 1.0//EN" "module.dtd">
<script:module xmlns:script="http://openoffice.org/2000/script" script:name="Module1" script:language="StarBasic">
    Sub AcceptAllTrackedChanges()
        Dim document As Object
        Dim dispatcher As Object
        document = ThisComponent.CurrentController.Frame
        dispatcher = createUnoService("com.sun.star.frame.DispatchHelper")
        dispatcher.executeDispatch(document, ".uno:AcceptAllTrackedChanges", "", 0, Array())
        ThisComponent.store()
        ThisComponent.close(True)
    End Sub
</script:module>"""

WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
REVISIONS = {
    "ins",
    "del",
    "delText",
    "delInstrText",
    "moveFrom",
    "moveTo",
    "numberingChange",
    "tblGridChange",
    "cellIns",
    "cellDel",
    "cellMerge",
    *(
        action + "Range" + edge
        for action in (
            "moveFrom",
            "moveTo",
            "customXmlIns",
            "customXmlDel",
            "customXmlMoveFrom",
            "customXmlMoveTo",
        )
        for edge in ("Start", "End")
    ),
}


def has_revisions(path: Path) -> bool:
    """Check all Word stories, including headers, notes and table/format changes."""
    with ZipFile(path) as package:
        word_manifest(package.read(MANIFEST), path.suffix)
        main = ElementTree.fromstring(package.read("word/document.xml"))
        if main.tag != WORD + "document" or main.find(WORD + "body") is None:
            raise ValueError("Invalid document body")
        for part in package.namelist():
            if not part.startswith("word/") or not part.endswith(".xml"):
                continue
            root = (
                main if part == "word/document.xml" else ElementTree.fromstring(package.read(part))
            )
            for element in root.iter():
                if element.tag.startswith(WORD):
                    name = element.tag[len(WORD) :]
                    if name in REVISIONS or name.endswith("PrChange"):
                        return True
    return False


def word_copy(source: Path, dest: Path) -> None:
    """Open templates as documents so LibreOffice can store changes in place."""
    with ZipFile(source) as src, ZipFile(dest, "w") as dst:
        for entry in src.infolist():
            data = src.read(entry)
            if entry.filename == MANIFEST:
                data = word_manifest(data, dest.suffix, convert=True)
            dst.writestr(entry, data)


def accept_in_profile(document: Path, profile: Path) -> None:
    flags = ["--headless", "--norestore", f"-env:UserInstallation={profile.as_uri()}"]
    run_soffice([*flags, "--terminate_after_init"], capture_output=True, timeout=20, check=True)
    folder = profile / "user/basic/Standard"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "Module1.xba").write_text(ACCEPT_CHANGES_MACRO, encoding="utf-8")
    macro = "vnd.sun.star.script:Standard.Module1.AcceptAllTrackedChanges?language=Basic&location=application"
    run_soffice([*flags, str(document), macro], capture_output=True, timeout=30, check=True)


def accept_changes(input_file: str, output_file: str) -> tuple[None, str]:
    source = Path(input_file).absolute()
    output = Path(output_file).absolute()
    if not source.is_file():
        return None, f"Error: Input file not found: {input_file}"
    if any(p.suffix.lower() not in WORD_TYPES for p in (source, output)):
        return None, "Error: Input and output must be .docx or .dotx files"
    if source.resolve() == output.resolve():
        return None, "Error: Choose a separate output file"

    try:
        needs_office = has_revisions(source)
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=output.parent) as temp:
            work = Path(temp)
            if needs_office:
                doc = work / "working.docx"
                word_copy(source, doc)
                accept_in_profile(doc, work / "profile")
                source = doc
            staged = work / ("accepted" + output.suffix)
            word_copy(source, staged)
            if has_revisions(staged):
                return None, "Error: Tracked changes remain in the processed file"
            staged.replace(output)
    except subprocess.TimeoutExpired:
        return None, "Error: LibreOffice timeout. No output was published."
    except subprocess.CalledProcessError as error:
        return None, f"Error: LibreOffice exited with code {error.returncode}"
    except (
        OSError,
        ValueError,
        KeyError,
        BadZipFile,
        ParseError,
        ExpatError,
        DefusedXmlException,
    ) as error:
        return None, f"Error: {error}"
    return None, f"Successfully accepted all tracked changes: {input_file} -> {output_file}"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_file")
    parser.add_argument("output_file")
    args = parser.parse_args()
    _, message = accept_changes(args.input_file, args.output_file)
    print(message)
    raise SystemExit(int(message.startswith("Error:")))
