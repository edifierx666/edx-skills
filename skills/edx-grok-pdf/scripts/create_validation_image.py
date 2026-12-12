import json
import math
import sys

from check_bounding_boxes import coordinate_space
from PIL import Image, ImageDraw


def create_validation_image(page_number, fields_json_path, input_path, output_path):
    with open(fields_json_path, encoding="utf-8") as f:
        data = json.load(f)

    pages = [p for p in data["pages"] if p["page_number"] == page_number]
    if page_number < 1 or len(pages) != 1:
        raise ValueError("Expected one page description for the requested page")
    width, height, _ = coordinate_space(pages[0])
    with Image.open(input_path) as source:
        if not math.isclose(source.width / source.height, width / height, rel_tol=0.01):
            raise ValueError("Preview aspect ratio differs from the declared page")
        img = source.convert("RGB")
    draw = ImageDraw.Draw(img)
    num_boxes = 0
    for field in data["form_fields"]:
        if field["page_number"] != page_number:
            continue
        for kind, color in (("entry", "red"), ("label", "blue")):
            x0, y0, x1, y1 = field[kind + "_bounding_box"]
            box = (
                x0 * img.width / width,
                y0 * img.height / height,
                x1 * img.width / width,
                y1 * img.height / height,
            )
            draw.rectangle(box, outline=color, width=2)
            num_boxes += 1
    if not num_boxes:
        raise ValueError("No fields defined on the requested page")
    img.save(output_path)
    print(f"Created validation image at {output_path} with {num_boxes} bounding boxes")


if __name__ == "__main__":
    if len(sys.argv) != 5:
        print(
            "Usage: create_validation_image.py [page number] [fields.json file] [input image path] [output image path]"
        )
        sys.exit(1)
    try:
        create_validation_image(int(sys.argv[1]), *sys.argv[2:])
    except (OSError, KeyError, TypeError, ValueError) as error:
        sys.exit(f"Error: {error}")
