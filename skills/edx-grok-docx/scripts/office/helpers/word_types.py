"""Keep the Word main part consistent with the requested OOXML file type."""

from defusedxml.minidom import parseString

WORD_TYPES = {
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml",
    ".dotx": "application/vnd.openxmlformats-officedocument.wordprocessingml.template.main+xml",
}
MANIFEST = "[Content_Types].xml"


def word_manifest(data: bytes, suffix: str, *, convert: bool = False) -> bytes:
    dom = parseString(data)
    parts = [
        node
        for node in dom.getElementsByTagNameNS("*", "Override")
        if node.getAttribute("PartName") == "/word/document.xml"
    ]
    if len(parts) != 1 or parts[0].getAttribute("ContentType") not in WORD_TYPES.values():
        raise ValueError("Missing or unsupported Word main content type")
    expected = WORD_TYPES[suffix.lower()]
    if parts[0].getAttribute("ContentType") == expected:
        return data
    if not convert:
        raise ValueError(f"Word main content type does not match {suffix}")
    parts[0].setAttribute("ContentType", expected)
    return dom.toxml(encoding="UTF-8")
