"""Convert a PPTX to individual slide images + a contact sheet in one command.

Replaces the two-step soffice+pdftoppm workflow with a single call.
Creates individual slide images for detailed inspection and a combined
contact sheet for quick visual QA (read 1 image instead of N).

Usage:
    python scripts/render_slides.py output.pptx
    python scripts/render_slides.py output.pptx --outdir /tmp/slides
    python scripts/render_slides.py output.pptx --dpi 100

Output:
    slide-01.jpg, slide-02.jpg, ...   (individual slides)
    contact-sheet.jpg                  (grid of all slides — read this first)

For QA, read just contact-sheet.jpg to spot issues across all slides at once.
Only read individual slide-NN.jpg files for slides where you see a problem.
"""

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

from office.render import convert, render_pages

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    Image = None


def convert_pptx_to_images(
    pptx_path: Path,
    outdir: Path,
    dpi: int = 150,
) -> list[Path]:
    """Convert PPTX → PDF → individual JPEG images."""
    with tempfile.TemporaryDirectory() as tmpdir:
        pdf = convert(pptx_path, Path(tmpdir), "pdf")
        return render_pages(pdf, outdir, "slide", dpi)


def create_contact_sheet(
    images: list[Path],
    output_path: Path,
    cols: int = 3,
    thumb_width: int = 400,
) -> Path:
    """Create a grid contact sheet from individual slide images."""
    if Image is None:
        print("Warning: Pillow not available, skipping contact sheet", file=sys.stderr)
        return output_path

    if not images:
        return output_path

    # Load first image to get aspect ratio
    with Image.open(images[0]) as img:
        aspect = img.height / img.width
    thumb_height = int(thumb_width * aspect)

    rows = (len(images) + cols - 1) // cols
    padding = 10
    label_height = 20

    grid_w = cols * thumb_width + (cols + 1) * padding
    grid_h = rows * (thumb_height + label_height) + (rows + 1) * padding

    grid = Image.new("RGB", (grid_w, grid_h), "white")
    draw = ImageDraw.Draw(grid)

    try:
        font = ImageFont.load_default(size=14)
    except Exception:
        font = ImageFont.load_default()

    for i, img_path in enumerate(images):
        row, col = i // cols, i % cols
        x = col * thumb_width + (col + 1) * padding
        y = row * (thumb_height + label_height) + (row + 1) * padding

        # Label
        label = img_path.stem
        draw.text((x + 2, y), label, fill="black", font=font)

        # Thumbnail
        with Image.open(img_path) as img:
            img.thumbnail((thumb_width, thumb_height), Image.Resampling.LANCZOS)
            grid.paste(img, (x, y + label_height))

    grid.save(str(output_path), "JPEG", quality=90)
    return output_path


def main():
    parser = argparse.ArgumentParser(description="Convert PPTX to slide images + contact sheet")
    parser.add_argument("pptx", help="Input PPTX file")
    parser.add_argument("--outdir", default=None, help="Output directory (default: same as pptx)")
    parser.add_argument("--dpi", type=int, default=150, help="Resolution (default: 150)")
    parser.add_argument("--cols", type=int, default=3, help="Contact sheet columns (default: 3)")
    args = parser.parse_args()

    pptx_path = Path(args.pptx)
    if not pptx_path.is_file():
        print(f"Error: {pptx_path} not found", file=sys.stderr)
        sys.exit(1)

    outdir = Path(args.outdir) if args.outdir else pptx_path.parent
    outdir.mkdir(parents=True, exist_ok=True)

    print(f"Converting {pptx_path.name} → images ({args.dpi} DPI)...")
    if args.cols <= 0 or args.dpi <= 0:
        parser.error("DPI and columns must be positive")
    try:
        images = convert_pptx_to_images(pptx_path, outdir, dpi=args.dpi)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"Error: {error}")

    if not images:
        print("Error: No slide images produced", file=sys.stderr)
        sys.exit(1)

    print(f"Created {len(images)} slide image(s):")
    for img in images:
        print(f"  {img}")

    # Contact sheet
    sheet_path = outdir / "contact-sheet.jpg"
    create_contact_sheet(images, sheet_path, cols=args.cols)
    if sheet_path.exists():
        print(f"\nContact sheet (read this for QA):\n  {sheet_path}")


if __name__ == "__main__":
    main()
