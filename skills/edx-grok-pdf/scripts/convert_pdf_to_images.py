import os
import shutil
import sys
from importlib.util import find_spec


def pages(pdf_path):
    if shutil.which("pdftoppm") and shutil.which("pdfinfo"):
        try:
            from pdf2image import convert_from_path
        except ImportError:
            pass
        else:
            yield from convert_from_path(pdf_path, dpi=200)
            return
    try:
        import pypdfium2
        if find_spec("PIL") is None:
            raise ImportError("Pillow")
    except ImportError:
        sys.exit("Install pypdfium2 with Pillow, or pdf2image with Poppler")
    with pypdfium2.PdfDocument(pdf_path) as document:
        for page in document:
            bitmap = page.render(scale=200 / 72)
            yield bitmap.to_pil().copy()
            bitmap.close()
            page.close()


def convert(pdf_path, output_dir, max_dim=1000):
    os.makedirs(output_dir, exist_ok=True)
    count = 0
    for count, image in enumerate(pages(pdf_path), 1):
        width, height = image.size
        if width > max_dim or height > max_dim:
            scale_factor = min(max_dim / width, max_dim / height)
            new_width = int(width * scale_factor)
            new_height = int(height * scale_factor)
            image = image.resize((new_width, new_height))

        image_path = os.path.join(output_dir, f"page_{count}.png")
        image.save(image_path)
        print(f"Saved page {count} as {image_path} (size: {image.size})")

    if not count:
        sys.exit("No pages rendered")
    print(f"Converted {count} pages to PNG images")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: convert_pdf_to_images.py [input pdf] [output directory]")
        sys.exit(1)
    pdf_path = sys.argv[1]
    output_directory = sys.argv[2]
    convert(pdf_path, output_directory)
