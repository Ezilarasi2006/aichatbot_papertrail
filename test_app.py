import io
import unittest
import zipfile

import app


class DocumentParsingTests(unittest.TestCase):
    def test_text_file_is_split_into_retrievable_passages(self):
        document = app.extract_document(
            "notes.txt",
            b"The mission is to help every student learn. We measure progress each year.",
        )
        self.assertEqual(document["name"], "notes.txt")
        self.assertTrue(document["chunks"])
        matches = app.find_relevant_chunks(document["chunks"], "How do students learn?")
        self.assertIn("student learn", matches[0]["text"])

    def test_docx_paragraphs_are_extracted(self):
        content = io.BytesIO()
        xml = (
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            "<w:body><w:p><w:r><w:t>Quarterly revenue increased.</w:t></w:r></w:p>"
            "</w:body></w:document>"
        )
        with zipfile.ZipFile(content, "w") as archive:
            archive.writestr("word/document.xml", xml)
        document = app.extract_document("report.docx", content.getvalue())
        self.assertIn("Quarterly revenue increased.", document["chunks"][0]["text"])

    def test_empty_and_unsupported_documents_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "No readable text"):
            app.extract_document("empty.txt", b" \n ")
        with self.assertRaisesRegex(ValueError, "Unsupported file type"):
            app.extract_document("archive.zip", b"not a document")

    def test_no_shared_terms_returns_no_retrieval_matches(self):
        chunks = [{"text": "The garden needs water every morning.", "page": 1}]
        self.assertEqual(app.find_relevant_chunks(chunks, "How does revenue grow?"), [])
        self.assertEqual(app.find_relevant_chunks(chunks, "What is the budget?"), [])
        self.assertEqual(app.find_relevant_chunks(chunks, "Is there a budget?"), [])


if __name__ == "__main__":
    unittest.main()
