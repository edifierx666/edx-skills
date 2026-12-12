"""Verify page bounds, collisions and font fit before adding PDF form annotations."""

import argparse
import json
import math
import sys


def positive(value):
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def coordinate_space(page):
    image = "image_width" in page or "image_height" in page
    if image and ("pdf_width" in page or "pdf_height" in page):
        raise ValueError("Choose one coordinate system per page")
    unit = "image" if image else "pdf"
    width, height = page[unit + "_width"], page[unit + "_height"]
    if not positive(width) or not positive(height):
        raise ValueError("Invalid page dimensions")
    return width, height, image


def page_geometry(page, pdf_sizes):
    number = page["page_number"]
    if type(number) is not int or number < 1 or (pdf_sizes is not None and number not in pdf_sizes):
        raise ValueError("Invalid page number")
    width, height, image = coordinate_space(page)
    if pdf_sizes is not None:
        actual_width, actual_height = pdf_sizes[number]
        if not image and (abs(width - actual_width) > 1 or abs(height - actual_height) > 1):
            raise ValueError(f"Page {number} does not match PDF dimensions")
        if image and not math.isclose(width / height, actual_width / actual_height, rel_tol=0.01):
            raise ValueError(f"Page {number} does not match the rendered aspect ratio")
    if not image:
        return width, height, 1.0
    pt = pdf_sizes[number][1] if pdf_sizes is not None else page.get("page_height_pt")
    if not positive(pt):
        raise ValueError("Pixel coordinates require --pdf or page_height_pt for point conversion")
    return width, height, pt / height


def intersects(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def get_bounding_box_messages(fields_json_stream, pdf_sizes=None):
    return check_fields(json.load(fields_json_stream), pdf_sizes)


def check_fields(data, pdf_sizes=None):
    fields = data["form_fields"]
    if not isinstance(fields, list) or not fields:
        raise ValueError("No form fields supplied")
    pages = {}
    for page in data["pages"]:
        geometry = page_geometry(page, pdf_sizes)
        number = page["page_number"]
        if number in pages:
            raise ValueError(f"Duplicate page {number}")
        pages[number] = geometry

    messages = [f"Read {len(fields)} fields"]
    boxes = {}
    for index, field in enumerate(fields, 1):
        number = field["page_number"]
        if type(number) is not int or number not in pages:
            raise ValueError(f"Invalid page for field {index}")
        width, height, scale = pages[number]
        seen = boxes.setdefault(number, [])
        for kind in ("label", "entry"):
            box = field[kind + "_bounding_box"]
            where = f"page {number}, field {index} ({kind})"
            if (
                not isinstance(box, list)
                or len(box) != 4
                or not all(type(x) in (int, float) and math.isfinite(x) for x in box)
                or not (0 <= box[0] < box[2] <= width and 0 <= box[1] < box[3] <= height)
            ):
                messages.append(f"FAILURE: Invalid or out-of-bounds rectangle at {where}")
                continue
            for other, earlier in seen:
                if intersects(box, other):
                    messages.append(f"FAILURE: Overlap between {earlier} and {where}")
                    if len(messages) >= 20:
                        return messages
            seen.append((box, where))
            if kind == "entry" and "entry_text" in field:
                size = field["entry_text"].get("font_size", 14)
                if not positive(size) or (box[3] - box[1]) * scale < size:
                    messages.append(f"FAILURE: Invalid font or insufficient height at {where}")
    if len(messages) == 1:
        messages.append("SUCCESS: All bounding boxes are valid")
    return messages


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fields")
    parser.add_argument("--pdf", help="Original PDF for page and measurement checks")
    args = parser.parse_args()
    try:
        sizes = None
        if args.pdf:
            from pypdf import PdfReader

            with open(args.pdf, "rb") as stream:
                reader = PdfReader(stream)
                sizes = {
                    i: (float(p.mediabox.width), float(p.mediabox.height))
                    for i, p in enumerate(reader.pages, 1)
                }
        with open(args.fields, encoding="utf-8") as fields:
            messages = get_bounding_box_messages(fields, sizes)
    except (ImportError, OSError, KeyError, ValueError, TypeError, AttributeError) as error:
        print(f"FAILURE: {error}", file=sys.stderr)
        return 2
    for message in messages:
        print(message)
    return int(any(message.startswith("FAILURE:") for message in messages))


if __name__ == "__main__":
    sys.exit(main())
