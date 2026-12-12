"""Replace text in a PPTX slide placeholder while preserving formatting.

Handles the common template-filling pattern: find a placeholder by type or
text content, replace its text with new content, and inherit the template's
fonts, colors, and sizes automatically.

Usage:
    # Simple replacement — inherits formatting from template's first run
    python scripts/replace_text.py slide.xml --ph ctrTitle --text "New Title"

    # Multi-line — \\n creates <a:br> line breaks within one paragraph
    python scripts/replace_text.py slide.xml --ph subTitle --text "Line 1\\nLine 2"

    # Custom formatting per run (JSON array)
    python scripts/replace_text.py slide.xml --ph ctrTitle --runs '[
      {"text": "Gift the Glow", "size": 4800, "color": "accent1"},
      {"br": true},
      {"text": "Subtitle here", "size": 2000, "color": "accent4"}
    ]'

    # Match by text content instead of placeholder type
    python scripts/replace_text.py slide.xml --match "Christmas" --text "Holiday"

    # Auto-shrink text inside the existing text box
    python scripts/replace_text.py slide.xml --ph ctrTitle --text "Long Title" --autofit

    # Preview without modifying (dry run)
    python scripts/replace_text.py slide.xml --ph ctrTitle --text "New" --dry-run

Run inspect_slide.py first to see placeholder types, dimensions, and autofit mode.

JSON run format:
    {"text": "...", "size": 4800, "color": "accent1", "font": "Arial", "bold": true}
    {"br": true}   — line break

    - size: hundredths of a point (4800 = 48pt)
    - color: scheme name (accent1, dk1, lt1) or hex (#FF0000)
    - font: typeface name
    - bold/italic: boolean
    - Omitted properties inherit from template's first run
"""

import json
import sys
from pathlib import Path

import defusedxml.minidom
from slide_text import children, enable_autofit, save_slide


def _get_text(node):
    """Get all text from a node and children."""
    if node.nodeType == node.TEXT_NODE:
        return node.data
    return "".join(_get_text(c) for c in node.childNodes)


def _extract_run_format(rPr):
    """Extract formatting dict from <a:rPr> element."""
    if rPr is None:
        return {}
    fmt = {}

    sz = rPr.getAttribute("sz")
    if sz:
        fmt["size"] = int(sz)

    if rPr.getAttribute("b") == "1":
        fmt["bold"] = True
    if rPr.getAttribute("i") == "1":
        fmt["italic"] = True

    lang = rPr.getAttribute("lang")
    if lang:
        fmt["lang"] = lang

    for latin in rPr.getElementsByTagName("a:latin"):
        tf = latin.getAttribute("typeface")
        if tf:
            fmt["font"] = tf
        break

    for solid in rPr.getElementsByTagName("a:solidFill"):
        for scheme in solid.getElementsByTagName("a:schemeClr"):
            fmt["color"] = scheme.getAttribute("val")
        for srgb in solid.getElementsByTagName("a:srgbClr"):
            fmt["color"] = f"#{srgb.getAttribute('val')}"
        break

    return fmt


def _format_summary(fmt):
    """One-line summary of a format dict."""
    parts = []
    if "font" in fmt:
        parts.append(fmt["font"])
    if "size" in fmt:
        parts.append(f"{fmt['size'] // 100}pt")
    if fmt.get("bold"):
        parts.append("bold")
    if "color" in fmt:
        parts.append(fmt["color"])
    return " ".join(parts) or "(default)"


def _find_target_shapes(dom, ph_type=None, match_text=None):
    """Find ALL matching <p:sp> elements by placeholder type or text match.

    Returns list of (sp_element, shape_name, placeholder_type) tuples.
    """
    results = []
    for sp in dom.getElementsByTagName("p:sp"):
        name = sp_ph_type = ""
        for nvSpPr in sp.getElementsByTagName("p:nvSpPr"):
            for cNvPr in nvSpPr.getElementsByTagName("p:cNvPr"):
                name = cNvPr.getAttribute("name")
            for nvPr in nvSpPr.getElementsByTagName("p:nvPr"):
                for ph in nvPr.getElementsByTagName("p:ph"):
                    sp_ph_type = ph.getAttribute("type") or "body"
            break

        if ph_type and sp_ph_type == ph_type:
            results.append((sp, name, sp_ph_type))

        elif match_text:
            full_text = ""
            for txBody in sp.getElementsByTagName("p:txBody"):
                for t in txBody.getElementsByTagName("a:t"):
                    full_text += _get_text(t)
            if match_text.lower() in full_text.lower():
                results.append((sp, name, sp_ph_type))

    return results


def _first_run_properties(body):
    for paragraph in children(body, "a:p"):
        for run in children(paragraph, "a:r"):
            if any(_get_text(t) for t in children(run, "a:t")):
                return next(iter(children(run, "a:rPr")), None)
    return None


def _get_old_text(txBody):
    """Get all text from a txBody for display."""
    parts = []
    for p in txBody.childNodes:
        if p.nodeType != p.ELEMENT_NODE or p.tagName != "a:p":
            continue
        p_texts = []
        for child in p.childNodes:
            if child.nodeType != child.ELEMENT_NODE:
                continue
            if child.tagName == "a:r":
                for t in child.getElementsByTagName("a:t"):
                    p_texts.append(_get_text(t))
            elif child.tagName == "a:br":
                p_texts.append("↵")
        parts.append("".join(p_texts))
    return " | ".join(parts)


def _add(parent, tag, **attributes):
    node = parent.ownerDocument.createElement("a:" + tag)
    for key, value in attributes.items():
        node.setAttribute(key, str(value))
    parent.appendChild(node)
    return node


def _apply_format(props, overrides):
    """Override only explicit settings, keeping theme colors, scripts and language intact."""
    for key, attr in (("lang", "lang"), ("size", "sz")):
        if key in overrides:
            props.setAttribute(attr, str(overrides[key]))
    for key, attr in (("bold", "b"), ("italic", "i")):
        if key in overrides:
            props.setAttribute(attr, "1" if overrides[key] else "0")
    color = overrides.get("color")
    if color:
        for old in children(props, "a:noFill", "a:solidFill", "a:gradFill",
                            "a:blipFill", "a:pattFill", "a:grpFill"):
            props.removeChild(old)
        fill = props.ownerDocument.createElement("a:solidFill")
        following = next((n for n in props.childNodes
                          if n.nodeType == n.ELEMENT_NODE and n.tagName != "a:ln"), None)
        props.insertBefore(fill, following)
        kind = "srgbClr" if color.startswith("#") else "schemeClr"
        _add(fill, kind, val=color.removeprefix("#"))
    if "font" in overrides:
        latin = next(iter(children(props, "a:latin")), None)
        if latin is None:
            latin = props.ownerDocument.createElement("a:latin")
            following = children(props, "a:ea", "a:cs", "a:sym", "a:hlinkClick",
                                 "a:hlinkMouseOver", "a:rtl", "a:extLst")
            props.insertBefore(latin, following[0] if following else None)
        latin.setAttribute("typeface", overrides["font"])


def _replace_paragraphs(body, runs, template):
    """Build text directly in the selected body and preserve paragraph properties."""
    paragraphs = children(body, "a:p")
    paragraph = body.ownerDocument.createElement("a:p")
    if paragraphs:
        for props in children(paragraphs[0], "a:pPr"):
            paragraph.appendChild(props.cloneNode(deep=True))

    for run in runs:
        if run.get("br"):
            _add(paragraph, "br")
            continue
        text = run.get("text", "")
        if not text:
            continue
        item = _add(paragraph, "r")
        if template is not None:
            props = item.appendChild(template.cloneNode(deep=True))
        else:
            props = _add(item, "rPr")
        _apply_format(props, run)
        node = _add(item, "t")
        if text.strip() != text:
            node.setAttribute("xml:space", "preserve")
        node.appendChild(body.ownerDocument.createTextNode(text))
    if paragraphs:
        for end in children(paragraphs[0], "a:endParaRPr"):
            paragraph.appendChild(end.cloneNode(deep=True))
    for old in paragraphs:
        body.removeChild(old)
    body.appendChild(paragraph)


def replace_text_in_slide(
    slide_path: Path,
    *,
    ph_type: str | None = None,
    match_text: str | None = None,
    new_text: str | None = None,
    new_runs: list[dict] | None = None,
    autofit: bool = True,
    dry_run: bool = False,
) -> bool:
    """Replace text in ALL matching slide placeholders.

    Args:
        slide_path: path to slide XML file
        ph_type: placeholder type to match (ctrTitle, subTitle, body, etc.)
        match_text: text substring to match (case-insensitive)
        new_text: simple replacement text (\\n for line breaks)
        new_runs: list of run dicts for custom formatting
        autofit: if True, enable text auto-shrink to prevent overflow
        dry_run: if True, print what would change without modifying

    Returns True if at least one replacement was made.
    """
    dom = defusedxml.minidom.parse(str(slide_path))

    # Find ALL matching shapes
    matches = _find_target_shapes(dom, ph_type=ph_type, match_text=match_text)
    if not matches:
        target_desc = f"ph={ph_type}" if ph_type else f"match='{match_text}'"
        print(f"Error: No shape found matching {target_desc}", file=sys.stderr)
        return False

    if len(matches) > 1:
        print(f"Found {len(matches)} matching shapes — replacing all")

    # Build the runs list (same for all matches)
    if new_runs is not None:
        runs = new_runs
    elif new_text is not None:
        lines = new_text.split("\\n") if "\\n" in new_text else new_text.split("\n")
        runs = []
        for i, line in enumerate(lines):
            if i > 0:
                runs.append({"br": True})
            runs.append({"text": line})
    else:
        print("Error: Specify --text or --runs", file=sys.stderr)
        return False

    new_text_preview = ""
    for r in runs:
        if r.get("br"):
            new_text_preview += "↵"
        elif r.get("text"):
            new_text_preview += r["text"]

    replaced = 0

    for sp, name, found_ph in matches:
        # Get txBody for this shape
        txBodies = children(sp, "p:txBody")
        if len(txBodies) != 1:
            print(f"Error: No unique text body in shape [{name}]. No changes saved.", file=sys.stderr)
            return False
        txBody = txBodies[0]

        old_text = _get_old_text(txBody)
        template = _first_run_properties(txBody)
        default_fmt = _extract_run_format(template)
        ph_desc = f" ({found_ph})" if found_ph else ""
        print(f"Shape: [{name}]{ph_desc}")
        print(f'  old: "{old_text}"')
        print(f'  new: "{new_text_preview}"')
        print(f"  fmt: {_format_summary(default_fmt)}")

        if dry_run:
            print("  [DRY RUN] would replace")
            replaced += 1
            continue

        _replace_paragraphs(txBody, runs, template)
        if autofit and enable_autofit(sp):
            print("  autofit: enabled")
        replaced += 1

    if not dry_run and replaced:
        save_slide(slide_path, dom)
        print(f"Updated: {slide_path.name} ({replaced} shape(s) replaced)")
    return replaced > 0


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Replace text in a PPTX slide placeholder.",
        epilog="Run inspect_slide.py first to see placeholder types.",
    )
    parser.add_argument("slide", help="Path to slide XML file")
    parser.add_argument(
        "--ph", metavar="TYPE", help="Placeholder type (ctrTitle, subTitle, body, ...)"
    )
    parser.add_argument(
        "--match", metavar="TEXT", help="Match shape by text content (case-insensitive)"
    )
    parser.add_argument("--text", metavar="TEXT", help="Replacement text (use \\n for line breaks)")
    parser.add_argument("--runs", metavar="JSON", help="Custom formatted runs as JSON array")
    parser.add_argument(
        "--autofit",
        action="store_true",
        default=True,
        help="Allow text to shrink inside its existing box (default: on)",
    )
    parser.add_argument(
        "--no-autofit",
        action="store_false",
        dest="autofit",
        help="Disable auto-shrink (keep original autofit mode)",
    )
    parser.add_argument("--dry-run", action="store_true", help="Preview without modifying")

    args = parser.parse_args()

    if not args.ph and not args.match:
        parser.error("Specify --ph TYPE or --match TEXT to identify the target")
    if not args.text and not args.runs:
        parser.error("Specify --text or --runs for replacement content")

    slide_path = Path(args.slide)
    if not slide_path.is_file():
        print(f"Error: {slide_path} not found", file=sys.stderr)
        sys.exit(1)

    new_runs = None
    if args.runs:
        try:
            new_runs = json.loads(args.runs)
            if not isinstance(new_runs, list) or not new_runs or not all(
                isinstance(run, dict) and (run.get("br") or isinstance(run.get("text"), str))
                for run in new_runs
            ):
                parser.error("Expected a nonempty list of text or line-break runs")
        except json.JSONDecodeError as e:
            print(f"Error: Invalid JSON in --runs: {e}", file=sys.stderr)
            sys.exit(1)

    ok = replace_text_in_slide(
        slide_path,
        ph_type=args.ph,
        match_text=args.match,
        new_text=args.text,
        new_runs=new_runs,
        autofit=args.autofit,
        dry_run=args.dry_run,
    )
    sys.exit(0 if ok else 1)
