"""Unified document format converter.

Handles .doc→.docx, .dotx→.docx, .docx→pdf, .docx→images in one command.

Usage:
    python scripts/convert_doc.py document.docx --to images    # per-page JPEGs
    python scripts/convert_doc.py document.docx --to pdf       # PDF
    python scripts/convert_doc.py legacy.doc --to docx         # .doc → .docx
    python scripts/convert_doc.py template.dotx --to docx      # .dotx → .docx
"""

import subprocess
import sys
import tempfile
from pathlib import Path

from office.render import convert, render_pages


def convert_to_pdf(input_path: Path, output_dir: Path) -> Path:
    return convert(input_path, output_dir, "pdf")


def convert_to_images(input_path: Path, output_dir: Path) -> list[Path]:
    with tempfile.TemporaryDirectory() as tmp:
        pdf = convert_to_pdf(input_path, Path(tmp))
        return render_pages(pdf, output_dir, "page", 150)


def convert_to_docx(input_path: Path, output_dir: Path) -> Path:
    if input_path.suffix.lower() not in {".dotx", ".doc"}:
        raise ValueError("Conversion to DOCX expects .doc or .dotx input")
    return convert(input_path, output_dir, "docx")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Convert documents between formats.")
    parser.add_argument("input", help="Input document file")
    parser.add_argument(
        "output_path", nargs="?", default=None, help="Optional output file or directory path"
    )
    parser.add_argument(
        "--to", required=True, choices=["pdf", "images", "docx"], help="Target format"
    )
    parser.add_argument(
        "--outdir", "--output", default=None, help="Output directory (default: current)"
    )

    args = parser.parse_args()
    input_path = Path(args.input)

    # Determine output directory from positional arg, --outdir, or default
    rename_to = None
    if args.output_path:
        out = Path(args.output_path)
        if out.suffix and not out.is_dir() and args.to != "images":
            output_dir = out.parent
            rename_to = out
        else:
            output_dir = out
    elif args.outdir:
        output_dir = Path(args.outdir)
    else:
        output_dir = Path(".")

    if not input_path.is_file():
        print(f"Error: {input_path} not found", file=sys.stderr)
        sys.exit(1)

    try:
        output_dir.mkdir(parents=True, exist_ok=True)
        if args.to == "images":
            images = convert_to_images(input_path, output_dir)
            print(f"Created {len(images)} image(s):")
            for img in images:
                print(f"  {img}")
        else:
            output = rename_to or output_dir / f"{input_path.stem}.{args.to}"
            if output.resolve() == input_path.resolve():
                raise ValueError("Choose a separate output file")
            if output.suffix.lower() != "." + args.to:
                raise ValueError(f"Expected a .{args.to} output file")
            converter = convert_to_pdf if args.to == "pdf" else convert_to_docx
            with tempfile.TemporaryDirectory(dir=output_dir) as temp:
                converter(input_path, Path(temp)).replace(output)
            print(f"Created: {output}")
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"Error: {error}")
