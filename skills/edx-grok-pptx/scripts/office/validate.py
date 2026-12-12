"""
Command line tool to validate Office document XML files against XSD schemas and tracked changes.

Usage:
    python validate.py <path> [--original <original_file>] [--auto-repair] [--author NAME]

The first argument can be either:
- An unpacked directory containing the Office document XML files
- A packed Office file (.docx/.dotx/.pptx) which will be unpacked to a temp directory

Auto-repair fixes:
- paraId/durableId values that exceed OOXML limits
- Missing xml:space="preserve" on w:t elements with whitespace
"""

import argparse
import sys
import tempfile
import zipfile
from pathlib import Path

from helpers.word_types import MANIFEST, WORD_TYPES, word_manifest
from validators import DOCXSchemaValidator, PPTXSchemaValidator, RedliningValidator


def main():
    parser = argparse.ArgumentParser(description="Validate Office document XML files")
    parser.add_argument(
        "path",
        help="Path to unpacked directory or packed Office file (.docx/.dotx/.pptx)",
    )
    parser.add_argument(
        "--original",
        required=False,
        default=None,
        help="Path to original file (.docx/.dotx/.pptx). If omitted, all XSD errors are reported and redlining validation is skipped.",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable verbose output",
    )
    parser.add_argument(
        "--auto-repair",
        action="store_true",
        help="Automatically repair common issues (hex IDs, whitespace preservation)",
    )
    parser.add_argument(
        "--author",
        default="Grok",
        help="Author name for redlining validation (default: Grok)",
    )
    args = parser.parse_args()

    path = Path(args.path)
    original_file = Path(args.original) if args.original else None
    if original_file and (
        not original_file.is_file() or original_file.suffix.lower() not in {*WORD_TYPES, ".pptx"}
    ):
        parser.error("Expected a .docx, .dotx or .pptx original file")
    if not path.exists():
        parser.error(f"File not found: {path}")

    if path.is_file():
        file_extension = path.suffix.lower()
        if file_extension not in {*WORD_TYPES, ".pptx"}:
            parser.error("Expected a .docx, .dotx or .pptx file")
        with tempfile.TemporaryDirectory() as work:
            try:
                with zipfile.ZipFile(path) as package:
                    package.extractall(work)
            except zipfile.BadZipFile:
                parser.error("Invalid Office package")
            validate(Path(work), file_extension, original_file, args)
    elif path.is_dir() and original_file:
        validate(path, original_file.suffix.lower(), original_file, args)
    else:
        parser.error("Use --original to identify the type of an unpacked directory")


def validate(unpacked_dir, file_extension, original_file, args):
    if file_extension in WORD_TYPES:
        try:
            word_manifest((unpacked_dir / MANIFEST).read_bytes(), file_extension)
        except (OSError, ValueError) as error:
            sys.exit(f"Error: {error}")

    match file_extension:
        case ".docx" | ".dotx":
            validators = [
                DOCXSchemaValidator(unpacked_dir, original_file, verbose=args.verbose),
            ]
            if original_file:
                validators.append(
                    RedliningValidator(
                        unpacked_dir, original_file, verbose=args.verbose, author=args.author
                    )
                )
        case ".pptx":
            validators = [
                PPTXSchemaValidator(unpacked_dir, original_file, verbose=args.verbose),
            ]
        case _:
            print(f"Error: Validation not supported for file type {file_extension}")
            sys.exit(1)

    if args.auto_repair:
        total_repairs = sum(v.repair() for v in validators)
        if total_repairs:
            print(f"Auto-repaired {total_repairs} issue(s)")

    success = all(v.validate() for v in validators)

    if success:
        print("All validations PASSED!")

    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
