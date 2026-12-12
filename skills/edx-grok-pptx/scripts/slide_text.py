"""Edit a specific text shape without relying on a unique shape name."""

import shutil
import tempfile
from pathlib import Path

import defusedxml.minidom


def children(node, *names):
    return [
        child
        for child in node.childNodes
        if child.nodeType == child.ELEMENT_NODE and child.tagName in names
    ]


def enable_autofit(shape):
    """Keep existing shrink settings and respect the order of DrawingML body properties."""
    if shape.tagName != "p:sp":
        return False
    for text_body in children(shape, "p:txBody"):
        for props in children(text_body, "a:bodyPr"):
            if children(props, "a:normAutofit"):
                return False
            for old in children(props, "a:noAutofit", "a:spAutoFit"):
                props.removeChild(old)
            following = children(props, "a:scene3d", "a:sp3d", "a:flatTx", "a:extLst")
            node = shape.ownerDocument.createElement("a:normAutofit")
            props.insertBefore(node, following[0] if following else None)
            return True
    return False


def save_slide(path: Path, dom):
    content = dom.toxml(encoding="utf-8")
    defusedxml.minidom.parseString(content)
    with tempfile.TemporaryDirectory(dir=path.parent) as temp:
        staged = Path(temp) / path.name
        staged.write_bytes(content)
        shutil.copymode(path, staged)
        staged.replace(path)
