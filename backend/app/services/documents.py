"""Extract plain text from an uploaded document (PDF, Word .docx, plain text / Markdown).
Only the text is kept; the file itself is never stored."""
import io
import re
import zipfile
from xml.etree import ElementTree

MAX_UPLOAD_BYTES = 15 * 1024 * 1024
MAX_TEXT_CHARS = 200_000          # stored; prompts use less (see ai_service)
ACCEPTED = ".pdf, .docx, .txt or .md"

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class DocumentError(ValueError):
    """The file can't be used — the message is safe to show to the user."""


def _pdf_text(data: bytes) -> str:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise DocumentError("This PDF is password-protected. Please upload an unlocked copy.")
        return "\n\n".join((page.extract_text() or "") for page in reader.pages)
    except PdfReadError as e:
        raise DocumentError(f"Couldn't read this PDF ({e}).") from e


def _docx_text(data: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            root = ElementTree.fromstring(z.read("word/document.xml"))
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as e:
        raise DocumentError("Couldn't read this Word document. Save it as .docx or PDF and try again.") from e
    paragraphs = []
    for p in root.iter(f"{_W}p"):
        text = "".join(t.text or "" for t in p.iter(f"{_W}t"))
        if text.strip():
            paragraphs.append(text)
    return "\n".join(paragraphs)


def _plain_text(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-16", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise DocumentError("Couldn't read this text file.")


def _tidy(text: str) -> str:
    text = text.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n\s*\n+", "\n\n", text)
    return text.strip()


def extract_text(filename: str, data: bytes) -> str:
    if not data:
        raise DocumentError("The file is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise DocumentError(f"The file is too large (max {MAX_UPLOAD_BYTES // (1024 * 1024)} MB).")
    name = (filename or "").lower()
    if name.endswith(".pdf") or data[:5] == b"%PDF-":
        text = _pdf_text(data)
    elif name.endswith(".docx"):
        text = _docx_text(data)
    elif name.endswith((".txt", ".md", ".markdown")):
        text = _plain_text(data)
    else:
        raise DocumentError(f"Unsupported file type. Please upload a {ACCEPTED} file.")
    text = _tidy(text)
    if len(text) < 200:
        raise DocumentError("Couldn't find enough text in this document. If it's a scanned PDF, "
                            "upload a text-based copy (or paste the exam objectives into a .txt file).")
    return text[:MAX_TEXT_CHARS]
