import codecs
from io import BytesIO
import unittest
from zipfile import ZipFile

from inspect_file import inspect_file
from text_editor import decode_document


class FormatTests(unittest.TestCase):
    def test_edit_encodings_and_binary(self):
        self.assertEqual(decode_document(b'{"name":"sample"}')[0], '{"name":"sample"}')
        self.assertEqual(decode_document(b'plain text')[0], 'plain text')
        text = 'Résumé\r\n'
        for bom, encoding in [(codecs.BOM_UTF8,'utf-8'),(codecs.BOM_UTF16_LE,'utf-16-le'),
                              (codecs.BOM_UTF16_BE,'utf-16-be')]:
            self.assertEqual(decode_document(bom+text.encode(encoding)), (text, encoding, bom))
        with self.assertRaises(ValueError):
            decode_document(b'\x00\x01\xfa\xff')

    def test_document_and_archive(self):
        fixture = BytesIO()
        with ZipFile(fixture, 'w') as archive:
            archive.writestr('word/document.xml', '<w:document xmlns:w="example"><w:p><w:t>Sample</w:t></w:p></w:document>')
        for ext, expected in [('.docx','Sample'),('.zip','word/document.xml')]:
            fixture.seek(0)
            result = inspect_file(fixture, dict(extension=ext,size=len(fixture.getvalue())))
            self.assertIn(expected, result['text'])
