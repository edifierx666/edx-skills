"""Recalculate an Excel workbook in isolation and publish only verified formula caches."""

import argparse
import json
import posixpath
import shutil
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from office.soffice import run_soffice

try:
    from lxml import etree
except ImportError:
    etree = None

SHEET = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL_ID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def read_sheets(path):
    """Match results by sheet name and cell address, independent of ZIP part numbering."""
    sheets = {}
    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    with ZipFile(path) as book:
        rels = etree.fromstring(book.read("xl/_rels/workbook.xml.rels"), parser)
        parts = {
            rel.get("Id"): posixpath.normpath(posixpath.join("xl", rel.get("Target"))).lstrip("/")
            for rel in rels
            if rel.get("Type", "").endswith("/worksheet")
        }
        workbook = etree.fromstring(book.read("xl/workbook.xml"), parser)
        for sheet in workbook.iter(SHEET + "sheet"):
            part = parts.get(sheet.get(REL_ID))
            if part:
                sheets[sheet.get("name")] = (part, etree.fromstring(book.read(part), parser))
    if not sheets:
        raise ValueError("No supported worksheets found")
    return sheets


def write_copy(source, output, updates):
    """Preserve original formulas, formats, VBA and unsupported parts outside the changed sheets."""
    with ZipFile(source) as src, ZipFile(output, "w") as dst:
        dst.comment = src.comment
        for entry in src.infolist():
            sheet = updates.get(entry.filename)
            data = src.read(entry) if sheet is None else etree.tostring(sheet, encoding="UTF-8")
            dst.writestr(entry, data)


def summarize(sheets, total_formulas):
    errors = defaultdict(list)
    for name, (_, sheet) in sheets.items():
        for cell in sheet.iter(SHEET + "c"):
            if cell.get("t") == "e":
                code = cell.findtext(SHEET + "v") or "unknown"
                errors[code].append(f"{name}!{cell.get('r')}")
    return {
        "status": "errors_found" if errors else "success",
        "total_formulas": total_formulas,
        "total_errors": sum(map(len, errors.values())),
        "error_summary": {
            code: {"count": len(locations), "locations": locations[:20]}
            for code, locations in errors.items()
        },
    }


def calculate(source, work, timeout):
    """Re-export a cache-free copy in a disposable profile. No user macros are installed."""
    result_dir = work / "calculated"
    result_dir.mkdir()
    result = run_soffice(
        [
            "--headless",
            "--norestore",
            f"-env:UserInstallation={(work / 'profile').as_uri()}",
            "--convert-to",
            "xlsx",
            "--outdir",
            str(result_dir),
            str(source),
        ],
        capture_output=True,
        timeout=timeout,
    )
    if result.returncode == 124:
        raise subprocess.TimeoutExpired("soffice", timeout)
    if result.returncode:
        raise ValueError(f"LibreOffice exited with code {result.returncode}")
    output = result_dir / (source.stem + ".xlsx")
    if not output.is_file():
        raise ValueError("LibreOffice produced no recalculated file")
    return read_sheets(output)


def copy_results(calculated, formulas):
    missing = set(formulas)
    for name, (_, sheet) in calculated.items():
        for cell in sheet.iter(SHEET + "c"):
            key = name, cell.get("r")
            if key not in missing or cell.find(SHEET + "f") is None:
                continue
            kind = cell.get("t", "n")
            value = cell.find(SHEET + "v")
            # An empty string is a valid formula result. An empty numeric cache isn't.
            if (
                kind not in {"n", "str", "e", "b", "d"}
                or value is None
                or (value.text is None and kind != "str")
            ):
                continue
            target = formulas[key]
            target.set("t", kind)
            target.find(SHEET + "f").addnext(etree.Element(SHEET + "v"))
            target.find(SHEET + "v").text = value.text
            missing.remove(key)
    if missing:
        sheet, address = sorted(missing)[0]
        raise ValueError(
            f"Unverified formula results: {len(missing)} missing, first at {sheet}!{address}"
        )


def recalc(filename, timeout=30):
    if etree is None:
        return {"error": "Install the Python package lxml to read Excel worksheets"}
    path = Path(filename).resolve()
    if not path.is_file():
        return {"error": f"File {filename} does not exist"}
    if path.suffix.lower() not in {".xlsx", ".xlsm"} or timeout <= 0:
        return {"error": "Expected an .xlsx or .xlsm file and a positive timeout"}
    try:
        before = path.stat()
        sheets = read_sheets(path)
        formulas = {}
        updates = {}
        for name, (part, sheet) in sheets.items():
            for cell in sheet.iter(SHEET + "c"):
                if cell.find(SHEET + "f") is None:
                    continue
                formulas[name, cell.get("r")] = cell
                updates[part] = sheet
                cell.attrib.pop("t", None)
                old = cell.find(SHEET + "v")
                if old is not None:
                    cell.remove(old)

        if not formulas:
            return summarize(sheets, 0)
        with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
            work = Path(tmp)
            source = work / ("input" + path.suffix.lower())
            write_copy(path, source, updates)
            copy_results(calculate(source, work, timeout), formulas)
            result = summarize(sheets, len(formulas))
            if result["total_errors"]:
                return result
            staged = work / path.name
            write_copy(path, staged, updates)
            shutil.copymode(path, staged)
            current = path.stat()
            if current.st_ino != before.st_ino or current.st_mtime_ns != before.st_mtime_ns:
                return {"error": "Workbook changed during recalculation. Original preserved."}
            staged.replace(path)
            return result
    except subprocess.TimeoutExpired:
        return {"error": f"LibreOffice timeout after {timeout}s. Original preserved."}
    except (OSError, BadZipFile, KeyError, TypeError, ValueError, etree.XMLSyntaxError) as error:
        return {"error": str(error)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("excel_file")
    parser.add_argument("timeout_seconds", type=int, nargs="?", default=30)
    args = parser.parse_args()
    result = recalc(args.excel_file, args.timeout_seconds)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 1 if "error" in result else 2 if result["total_errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
