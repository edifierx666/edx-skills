"""Check for overlapping shapes and off-slide overflow in unpacked PPTX slides.

Parses the bounding box of every shape in each slide and reports:
  1. Shape pairs that overlap significantly (text-on-text collisions)
  2. Shapes that extend beyond the slide boundaries (off-slide overflow)

Use --fix to auto-apply <a:normAutofit/> to all text shapes involved in
overlaps or overflows. This makes PowerPoint auto-shrink text to fit the
box without changing positions or sizes.

Usage:
    # Check all slides
    python scripts/check_overlaps.py unpacked/

    # Auto-fix: enable normAutofit on all overlapping/overflowing text shapes
    python scripts/check_overlaps.py unpacked/ --fix

    # Check a single slide
    python scripts/check_overlaps.py unpacked/ppt/slides/slide4.xml

    # Stricter threshold (default 10% of smaller shape)
    python scripts/check_overlaps.py unpacked/ --threshold 5

    # Show all shapes (even non-overlapping) for debugging
    python scripts/check_overlaps.py unpacked/ppt/slides/slide1.xml --verbose

Exit code 0 = no issues, 1 = unresolved layout issues, 2 = invalid input or failed check.
"""

import sys
from pathlib import Path
from xml.parsers.expat import ExpatError

import defusedxml.minidom
from defusedxml.common import DefusedXmlException
from slide_text import children, enable_autofit, save_slide

EMU_PER_INCH = 914400


def _emu_to_inches(emu: int) -> float:
    return emu / EMU_PER_INCH


def _get_xfrm(element):
    """Extract (x, y, cx, cy) from the first <a:xfrm> inside <p:spPr> or <p:grpSpPr>.

    Returns tuple of ints (EMU) or None if not found.
    """
    for props in children(element, "p:spPr", "p:grpSpPr"):
        for transform in children(props, "a:xfrm"):
            offsets = children(transform, "a:off")
            extents = children(transform, "a:ext")
            if offsets and extents:
                return (
                    int(offsets[0].getAttribute("x")),
                    int(offsets[0].getAttribute("y")),
                    int(extents[0].getAttribute("cx")),
                    int(extents[0].getAttribute("cy")),
                )
    return None


def _get_shape_name(element) -> str:
    """Extract shape name from <p:cNvPr name="...">."""
    for nv in children(element, "p:nvSpPr", "p:nvPicPr", "p:nvGrpSpPr"):
        for props in children(nv, "p:cNvPr"):
            return props.getAttribute("name") or "(unnamed)"
    return "(unnamed)"


def _get_shape_text_preview(element, max_len: int = 40) -> str:
    """Get a short text preview from shape's <a:t> elements."""
    texts = []
    for t in element.getElementsByTagName("a:t"):
        if t.firstChild and t.firstChild.nodeValue:
            texts.append(t.firstChild.nodeValue)
    full = " ".join(texts).strip()
    if len(full) > max_len:
        return full[:max_len] + "…"
    return full or ""


def _has_text(element) -> bool:
    """Check if shape contains any visible text."""
    for t in element.getElementsByTagName("a:t"):
        if t.firstChild and t.firstChild.nodeValue and t.firstChild.nodeValue.strip():
            return True
    return False


def _overlap_area(box_a, box_b) -> int:
    """Compute overlap area between two boxes (x, y, cx, cy) in EMU².

    Returns 0 if no overlap.
    """
    ax1, ay1, acx, acy = box_a
    bx1, by1, bcx, bcy = box_b
    ax2, ay2 = ax1 + acx, ay1 + acy
    bx2, by2 = bx1 + bcx, by1 + bcy

    ix1 = max(ax1, bx1)
    iy1 = max(ay1, by1)
    ix2 = min(ax2, bx2)
    iy2 = min(ay2, by2)

    if ix1 >= ix2 or iy1 >= iy2:
        return 0
    return (ix2 - ix1) * (iy2 - iy1)


def _get_slide_size(unpacked_dir: Path) -> tuple[int, int] | None:
    """Read slide dimensions from presentation.xml → <p:sldSz cx="..." cy="..."/>.

    Returns (width, height) in EMU, or None if not found.
    """
    pres_path = unpacked_dir / "ppt" / "presentation.xml"
    if not pres_path.is_file():
        return None
    try:
        dom = defusedxml.minidom.parse(str(pres_path))
        for sldSz in dom.getElementsByTagName("p:sldSz"):
            cx = sldSz.getAttribute("cx")
            cy = sldSz.getAttribute("cy")
            if cx and cy:
                return int(cx), int(cy)
    except (OSError, ValueError, ExpatError, DefusedXmlException) as error:
        raise ValueError('Invalid slide dimensions or presentation XML') from error
    return None


def _find_unpacked_root(slide_path: Path) -> Path | None:
    """Walk up from a slide XML to find the unpacked root (parent of ppt/)."""
    p = slide_path.parent
    while p != p.parent:
        if (p / "presentation.xml").is_file():
            return p.parent  # ppt/ → unpacked root
        p = p.parent
    return None


def check_slide(
    slide_path: Path,
    threshold_pct: float = 10.0,
    verbose: bool = False,
    slide_size: tuple[int, int] | None = None,
    fix: bool = False,
) -> dict:
    """Check a single slide for overlapping shapes and off-slide overflow.

    Args:
        slide_path: path to slide XML file
        threshold_pct: minimum overlap as % of smaller shape area to report
        verbose: print all shapes, not just overlaps
        slide_size: (width, height) in EMU; if None, overflow checks are skipped

    Returns dict with 'overlaps' and 'overflows' lists.
    """
    dom = defusedxml.minidom.parse(str(slide_path))

    if not dom.getElementsByTagName("p:spTree"):
        raise ValueError(f"{slide_path.name} contains no slide shape tree")
    # Collect top-level shapes from <p:spTree>
    targets = set()
    shapes = []
    for spTree in dom.getElementsByTagName("p:spTree"):
        for child in spTree.childNodes:
            if child.nodeType != child.ELEMENT_NODE:
                continue
            if child.tagName not in ("p:sp", "p:pic", "p:grpSp"):
                continue

            xfrm = _get_xfrm(child)
            if not xfrm:
                continue
            x, y, cx, cy = xfrm

            # Skip zero-size shapes (hidden/decorative)
            if cx <= 0 or cy <= 0:
                continue

            name = _get_shape_name(child)
            text = _get_shape_text_preview(child)
            has_txt = _has_text(child)
            area = cx * cy

            shapes.append(
                {
                    "element": child,
                    "name": name,
                    "text": text,
                    "has_text": has_txt,
                    "tag": child.tagName,
                    "x": x,
                    "y": y,
                    "cx": cx,
                    "cy": cy,
                    "area": area,
                }
            )

    if verbose:
        if slide_size:
            sw, sh = slide_size
            print(f'  Slide size: {_emu_to_inches(sw):.1f}"×{_emu_to_inches(sh):.1f}"')
        for i, s in enumerate(shapes):
            x_in = _emu_to_inches(s["x"])
            y_in = _emu_to_inches(s["y"])
            w_in = _emu_to_inches(s["cx"])
            h_in = _emu_to_inches(s["cy"])
            txt = f'  "{s["text"]}"' if s["text"] else ""
            print(
                f'  [{i}] {s["name"]}  pos=({x_in:.1f}",{y_in:.1f}") '
                f'size={w_in:.1f}"×{h_in:.1f}"{txt}'
            )

    # --- Check 1: shape-on-shape overlaps ---
    overlaps = []
    for i in range(len(shapes)):
        for j in range(i + 1, len(shapes)):
            a, b = shapes[i], shapes[j]

            # Only flag overlaps involving at least one text shape
            if not a["has_text"] and not b["has_text"]:
                continue

            box_a = (a["x"], a["y"], a["cx"], a["cy"])
            box_b = (b["x"], b["y"], b["cx"], b["cy"])
            ov = _overlap_area(box_a, box_b)
            if ov <= 0:
                continue

            smaller_area = min(a["area"], b["area"])
            pct = (ov / smaller_area) * 100 if smaller_area > 0 else 0

            if pct >= threshold_pct:
                if fix:
                    targets.update(s["element"] for s in (a, b) if s["has_text"])
                overlaps.append(
                    {
                        "shape_a": a["name"],
                        "shape_b": b["name"],
                        "text_a": a["text"],
                        "text_b": b["text"],
                        "overlap_pct": pct,
                    }
                )

    # --- Check 2: off-slide overflow ---
    overflows = []
    if slide_size:
        slide_w, slide_h = slide_size
        for s in shapes:
            if not s["has_text"]:
                continue

            right = s["x"] + s["cx"]
            bottom = s["y"] + s["cy"]

            clipped = []
            if s["x"] < 0:
                clipped.append(f'left by {_emu_to_inches(-s["x"]):.2f}"')
            if s["y"] < 0:
                clipped.append(f'top by {_emu_to_inches(-s["y"]):.2f}"')
            if right > slide_w:
                clipped.append(f'right by {_emu_to_inches(right - slide_w):.2f}"')
            if bottom > slide_h:
                clipped.append(f'bottom by {_emu_to_inches(bottom - slide_h):.2f}"')

            if clipped:
                if fix:
                    targets.add(s["element"])
                overflows.append(
                    {
                        "shape": s["name"],
                        "text": s["text"],
                        "edges": clipped,
                    }
                )

    fixed = sum(enable_autofit(element) for element in targets)
    if fixed:
        save_slide(slide_path, dom)
    return {"overlaps": overlaps, "overflows": overflows, "fixed": fixed}


def _print_issues(slide_name: str, result: dict) -> int:
    """Print overlaps and overflows for one slide. Returns total issue count."""
    overlaps = result["overlaps"]
    overflows = result["overflows"]
    count = len(overlaps) + len(overflows)

    if count == 0:
        return 0

    parts = []
    if overlaps:
        parts.append(f"{len(overlaps)} overlap(s)")
    if overflows:
        parts.append(f"{len(overflows)} off-slide overflow(s)")
    print(f"\n⚠ {slide_name}: {', '.join(parts)}")

    for ov in overlaps:
        a_label = f"{ov['shape_a']}"
        b_label = f"{ov['shape_b']}"
        if ov["text_a"]:
            a_label += f' ("{ov["text_a"]}")'
        if ov["text_b"]:
            b_label += f' ("{ov["text_b"]}")'
        print(f"  • {a_label}  ↔  {b_label}  ({ov['overlap_pct']:.0f}% overlap)")

    for of in overflows:
        label = f"{of['shape']}"
        if of["text"]:
            label += f' ("{of["text"]}")'
        edges = ", ".join(of["edges"])
        print(f"  ▸ {label} extends past {edges}")

    return count


def check_all(
    unpacked_dir: Path,
    threshold_pct: float = 10.0,
    verbose: bool = False,
    fix: bool = False,
) -> int:
    """Check all slides in unpacked directory, optionally auto-fixing.

    When fix=True, enables <a:normAutofit/> on all text shapes involved
    in overlaps or overflows, then re-checks to report remaining issues.

    Returns total number of issues found (after fix if applied).
    """
    slides_dir = unpacked_dir / "ppt" / "slides"
    if not slides_dir.is_dir():
        print(f"Error: {slides_dir} not found", file=sys.stderr)
        return -1

    slide_files = sorted(slides_dir.glob("slide*.xml"))
    if not slide_files:
        print("No slide XML files found", file=sys.stderr)
        return -1

    slide_size = _get_slide_size(unpacked_dir)
    if not slide_size or min(slide_size) <= 0:
        print("Error: Missing or invalid slide dimensions", file=sys.stderr)
        return -1
    if verbose:
        sw, sh = slide_size
        print(f'Slide size: {_emu_to_inches(sw):.1f}"×{_emu_to_inches(sh):.1f}"')

    total = 0
    total_fixed = 0
    for slide_path in slide_files:
        result = check_slide(slide_path, threshold_pct, verbose, slide_size=slide_size, fix=fix)
        count = _print_issues(slide_path.name, result)

        if result["fixed"]:
            total_fixed += result["fixed"]
            print(f"  Applied normAutofit to {result['fixed']} shape(s) in {slide_path.name}")

        if count:
            total += count
        elif verbose:
            print(f"\n✓ {slide_path.name}: no issues")

    if fix and total_fixed > 0:
        print(f"\n✔ Fixed: applied normAutofit to {total_fixed} shape(s) across all slides")
        # Re-check after fix
        recheck_total = 0
        for slide_path in slide_files:
            result = check_slide(slide_path, threshold_pct, False, slide_size=slide_size)
            recheck_count = len(result["overlaps"]) + len(result["overflows"])
            recheck_total += recheck_count
        if recheck_total == 0:
            print("✓ All issues resolved after autofit")
        else:
            print(f"⚠ {recheck_total} issue(s) remain — may need manual resize or text shortening")
        return recheck_total

    if total == 0:
        print("✓ No overlapping or overflowing shapes found")
    else:
        print(f"\n⚠ Total: {total} issue(s) found — run with --fix to auto-apply normAutofit")

    return total


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Check for overlapping shapes and off-slide overflow in PPTX slides.",
        epilog="Run after editing text to catch layout problems before rendering.",
    )
    parser.add_argument("path", help="Unpacked PPTX directory or single slide XML file")
    parser.add_argument(
        "--threshold",
        type=float,
        default=10.0,
        metavar="PCT",
        help="Minimum overlap %% of smaller shape to report (default: 10)",
    )
    parser.add_argument(
        "--fix",
        action="store_true",
        help="Auto-apply normAutofit to overlapping/overflowing text shapes",
    )
    parser.add_argument(
        "--verbose", "-v", action="store_true", help="Show all shapes, not just issues"
    )
    args = parser.parse_args()

    path = Path(args.path)
    if not 0 <= args.threshold <= 100:
        parser.error("Threshold must be between 0 and 100")
    if not path.exists():
        print(f"Error: {path} not found", file=sys.stderr)
        sys.exit(2)

    try:
        if path.is_file() and path.suffix == ".xml":
            # Single slide mode — try to find slide size from parent unpacked dir
            unpacked_root = _find_unpacked_root(path)
            slide_size = _get_slide_size(unpacked_root) if unpacked_root else None
            if not slide_size:
                print("Warning: Slide size unavailable. Only overlaps can be checked.", file=sys.stderr)
            result = check_slide(path, args.threshold, args.verbose, slide_size=slide_size, fix=args.fix)
            count = _print_issues(path.name, result)

            if result["fixed"]:
                print(f"  Applied normAutofit to {result['fixed']} shape(s)")

            if count == 0:
                print(f"✓ {path.name}: no issues")
            sys.exit(1 if count > 0 else 0)
        elif path.is_dir():
            count = check_all(path, args.threshold, args.verbose, fix=args.fix)
            sys.exit(2 if count < 0 else int(count > 0))
        else:
            print(f"Error: {path} must be a directory or .xml file", file=sys.stderr)
            sys.exit(2)
    except (OSError, ValueError, ExpatError, DefusedXmlException) as error:
        parser.error(str(error))
