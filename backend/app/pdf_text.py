"""The text of an uploaded PDF. The file itself is never stored."""

import threading

import pypdfium2 as pdfium

MAX_BYTES = 5 * 1024 * 1024
MAX_PAGES = 60

# PDFium (the PDF engine of Chrome) puts Hebrew mixed with numbers in reading
# order, which other libraries do not. It is not thread-safe, and FastAPI runs
# routes in several threads, so one file is read at a time.
PDFIUM = threading.Lock()


class UnreadablePdf(ValueError):
    """str(error) says why, in words for the user."""


def pdf_text(content: bytes) -> str:
    if len(content) > MAX_BYTES:
        raise UnreadablePdf("the file is larger than 5 MB")
    if not content.startswith(b"%PDF-"):
        raise UnreadablePdf("this is not a PDF file")
    try:
        with PDFIUM, pdfium.PdfDocument(content) as document:
            if len(document) > MAX_PAGES:
                raise UnreadablePdf(f"the file has more than {MAX_PAGES} pages")
            pages = []
            for page in document:
                text_page = page.get_textpage()
                pages.append(text_page.get_text_range())
                text_page.close()
                page.close()
    except pdfium.PdfiumError as exc:
        if "password" in str(exc).lower():
            raise UnreadablePdf("the file is locked with a password") from exc
        raise UnreadablePdf("the file is damaged and cannot be read") from exc
    text = "\n".join(pages)
    if not text.strip():
        raise UnreadablePdf("there is no text in it; it may be a scanned picture")
    return text
