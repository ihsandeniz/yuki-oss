from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.services.doc_reader import extract_text


def test_pdf_text_keeps_page_numbers_after_blank_page(tmp_path):
    path = tmp_path / "sample.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=100)
    page = writer.add_blank_page(width=200, height=100)
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
    })
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 10 50 Td (Sample text) Tj ET")
    page.replace_contents(stream)
    writer.write(path)

    expected = "--- Sayfa 2 ---\nSample text"
    assert extract_text(path) == {
        "text": expected, "chars": len(expected), "truncated": False, "error": None,
    }
