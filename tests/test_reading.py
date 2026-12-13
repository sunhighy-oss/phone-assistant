import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from assistant.reading import ReadingLibrary,chunks,extract,decode_text


class ReadingTests(unittest.TestCase):
    def setUp(self):self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.library=ReadingLibrary(self.root)
    def tearDown(self):self.temp.cleanup()
    def test_verbatim_chunks_never_drop_or_rewrite_source(self):
        text=('第一句。Hello world!\n还有emoji😀和空格  。\n'*100)+'末尾'
        pieces=list(chunks(text));self.assertEqual(''.join(pieces),text);self.assertTrue(all(len(p)<=220 for p in pieces))
    def test_encodings_bookmark_survive_reimport_and_restart(self):
        original='你好😀，这是一本书。\n第二段。'*50
        path=self.root/'book.txt';path.write_bytes(original.encode('utf-16'))
        book=self.library.import_file(path,'book.txt');self.assertEqual(book['characters'],len(original))
        self.library.progress(book['id'],1,2,'story')
        reopened=ReadingLibrary(self.root).import_file(path,'another-name.txt')
        self.assertEqual((reopened['position'],reopened['offset'],reopened['style']),(1,2,'story'))
        page=self.library.page(book['id'],0,100)
        self.assertEqual(''.join(part['text'] for part in page['parts']),original)
        self.assertEqual(decode_text('简体中文'.encode('gb18030')),'简体中文')
    def test_epub_reads_spine_order_and_omits_scripts_and_markup(self):
        path=self.root/'book.epub'
        with zipfile.ZipFile(path,'w') as bundle:
            bundle.writestr('META-INF/container.xml','<container><rootfiles><rootfile full-path="OPS/book.opf"/></rootfiles></container>')
            bundle.writestr('OPS/book.opf','<package><manifest><item id="a" href="a.xhtml"/><item id="b" href="b.xhtml"/></manifest><spine><itemref idref="b"/><itemref idref="a"/></spine></package>')
            bundle.writestr('OPS/a.xhtml','<html><head><title>不朗读标题元数据</title></head><body><p>第二章 &amp; 结尾</p><script>bad()</script></body></html>')
            bundle.writestr('OPS/b.xhtml','<html><body><p>第一章</p></body></html>')
        book=self.library.import_file(path,'中文.epub');text=''.join(p['text'] for p in self.library.page(book['id'])['parts'])
        self.assertLess(text.index('第一章'),text.index('第二章'));self.assertNotIn('bad()',text);self.assertNotIn('元数据',text);self.assertIn('&',text)
    def test_invalid_positions_and_empty_documents_are_rejected(self):
        path=self.root/'a.txt';path.write_text('😀你好')
        book=self.library.import_file(path,'a.txt')
        for position,offset,style in ((-1,0,'normal'),(2,0,'normal'),(0,99,'normal'),(0,0,'unknown')):
            with self.assertRaises(ValueError):self.library.progress(book['id'],position,offset,style)
        with self.assertRaises(ValueError):self.library.page('../private')
        self.library.progress(book['id'],book['chunks'],0,'deep')
        path.write_text('  \n')
        with self.assertRaisesRegex(ValueError,'没有'):self.library.import_file(path,'empty.txt')
        with self.assertRaises(ValueError):self.library.import_file(path,'data.exe')
    def test_missing_pdf_parser_has_actionable_error(self):
        with patch.dict('sys.modules',{'pypdf':None}):
            with self.assertRaisesRegex(ValueError,'install-reading-support'):extract(self.root/'test.pdf','pdf')
    def test_pdf_pages_stay_in_order_and_scans_are_not_silently_skipped(self):
        import types
        page=lambda text:types.SimpleNamespace(extract_text=lambda:text)
        reader=types.SimpleNamespace(is_encrypted=False,pages=[page('第一页'),page('第二页')])
        module=types.SimpleNamespace(PdfReader=lambda path:reader)
        with patch.dict('sys.modules',{'pypdf':module}):
            self.assertEqual(extract('x.pdf','pdf'),[('第1页','第一页'),('第2页','第二页')])
            reader.pages.append(page(''))
            self.assertEqual(extract('x.pdf','pdf')[-1],('第3页',''))
            path=self.root/'partially-scanned.pdf';path.write_bytes(b'pdf sample')
            book=self.library.import_file(path,'partially-scanned.pdf');self.assertIn('1页',book['warning'])
            self.assertIn('OCR',book['warning'])
            reader.is_encrypted=True
            with self.assertRaisesRegex(ValueError,'加密'):extract('x.pdf','pdf')
