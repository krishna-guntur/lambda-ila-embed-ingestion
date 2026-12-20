from io import BytesIO
from pathlib import Path

from pypdf import PdfReader


def load_pdf(filename: Path | bytes, source: str | None = None) -> list[dict[str, str | int]]:

    pages = []

    source = source or str(filename)
    pdf_file = BytesIO(filename) if isinstance(filename, bytes) else filename
    reader = PdfReader(pdf_file)
    for pagenumber, page in enumerate(reader.pages, start=1):
        content = (page.extract_text() or "").strip()
        pages.append({
            "page_number": pagenumber,
            "content": content,
            "source": source,
        })

    return pages

def load_documents(filepath: Path) -> list[str]:

    print("Loading documents...")
    if not filepath.exists():
        raise FileNotFoundError(f"Directory not found: {filepath}")

    pdf_files = list(filepath.glob("*.pdf"))

    if not pdf_files:
        print("No pdf files found\n")
        return []

    documents = []

    for pdf in pdf_files:
        #print(f"Loading file: {pdf}")
        pages = load_pdf(pdf)

        documents.extend(pages)

    return documents
    
