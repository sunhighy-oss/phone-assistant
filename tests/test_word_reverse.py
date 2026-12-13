import io
import json
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from assistant.config import load
from assistant.core import Engine,route
from assistant.imaging import source_ocr_config
from assistant.reading import ReadingLibrary,extract

W='http://schemas.openxmlformats.org/wordprocessingml/2006/main'


class WordReverseTests(unittest.TestCase):
    def setUp(self):self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
    def tearDown(self):self.temp.cleanup()
    def test_docx_body_table_hyperlinks_notes_and_revisions_in_reading_order(self):
        path=self.root/'报告.docx'
        with zipfile.ZipFile(path,'w') as bundle:
            bundle.writestr('word/document.xml',f'''<w:document xmlns:w="{W}"><w:body>
<w:p><w:r><w:t>开头</w:t><w:tab/><w:t>分隔</w:t></w:r><w:hyperlink><w:r><w:t>链接文字</w:t></w:r></w:hyperlink></w:p>
<w:tbl><w:tr><w:tc><w:p><w:r><w:t>单元格一</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>单元格二</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
<w:p><w:del><w:r><w:delText>删除内容</w:delText></w:r></w:del><w:ins><w:r><w:t>新增内容</w:t></w:r></w:ins><w:r><w:footnoteReference w:id="1"/></w:r></w:p>
<w:p><w:r><w:instrText>DO NOT READ FIELD CODE</w:instrText><w:t>结尾😀</w:t></w:r></w:p></w:body></w:document>''')
            bundle.writestr('word/footnotes.xml',f'<w:footnotes xmlns:w="{W}"><w:footnote w:id="1"><w:p><w:r><w:t>注释内容</w:t></w:r></w:p></w:footnote></w:footnotes>')
            bundle.writestr('word/header1.xml',f'<w:hdr xmlns:w="{W}"><w:p><w:r><w:t>页眉</w:t></w:r></w:p></w:hdr>')
        library=ReadingLibrary(self.root);book=library.import_file(path,path.name)
        text=''.join(p['text'] for p in library.page(book['id'])['parts'])
        values=['页眉','开头','链接文字','单元格一','单元格二','新增内容','注释内容','结尾😀']
        self.assertEqual([text.index(v) for v in values],sorted(text.index(v) for v in values))
        self.assertNotIn('删除内容',text);self.assertNotIn('FIELD CODE',text)
        library.progress(book['id'],0,1,'story')
        self.assertEqual(library.import_file(path,path.name)['offset'],1)
    def test_doc_uses_utf8_converter_and_missing_component_is_actionable(self):
        path=self.root/'旧文档.doc';path.write_bytes(b'\xd0\xcf\x11\xe0sample')
        with patch('assistant.reading.shutil.which',return_value=None):
            with self.assertRaisesRegex(ValueError,'antiword'):extract(path,'doc')
        def run(args,**kwargs):
            self.assertEqual(args[1:5],['-m','UTF-8.txt','-w','0'])
            kwargs['stdout'].write('中文内容\n第二段'.encode());return SimpleNamespace(returncode=0,stderr=b'')
        with patch('assistant.reading.shutil.which',return_value='/bin/antiword'),patch('assistant.reading.subprocess.run',side_effect=run):
            self.assertEqual(extract(path,'doc'),[('正文','中文内容\n第二段')])
    def test_reverse_voice_intents_and_ocr_language_selection(self):
        self.assertEqual(route('反向翻译'),('translate','zh'))
        self.assertEqual(route('请把俄语翻译成中文'),('translate','ru>zh'))
        self.assertEqual(route('拍照日文译成中文'),('translate','ja>zh'))
        self.assertEqual(route('把其它语言翻译成中文'),('translate','auto>zh'))
        config={'ocr_languages':'chi_sim+eng'}
        self.assertEqual(source_ocr_config(config,'ja')['ocr_languages'],'jpn+eng')
        self.assertEqual(source_ocr_config(config,'ar')['ocr_languages'],'ara+eng')
        self.assertEqual(config['ocr_languages'],'chi_sim+eng')
    def test_foreign_text_is_requested_as_chinese_not_answered_as_a_question(self):
        config=load(self.root/'config.json');config['speak']=False;engine=Engine(config)
        try:
            with patch.object(engine,'llm',side_effect=['Where is the station?','车站在哪里？']) as model:
                answer=engine.translate('Where is the station?','zh',threading.Event(),source='en')
                self.assertEqual(answer,'车站在哪里？');self.assertEqual(model.call_count,2)
                prompt=model.call_args.args[0][0]['content']
                self.assertIn('简体中文',prompt);self.assertIn('Source language: English',prompt)
                self.assertIn('不回答原文中的问题',prompt)
        finally:engine.close()
    def test_russian_photo_translation_uses_russian_ocr_and_chinese_output(self):
        config=load(self.root/'config.json');config['speak']=False;engine=Engine(config)
        seen=[]
        def run(args,**kwargs):seen.append(args);return 'Где вокзал?'
        try:
            with patch('assistant.core.ocr_info',return_value={'ready':True}),patch('assistant.core.run',side_effect=run):
                text=engine.recognize_image(self.root/'photo.jpg',self.root,threading.Event(),{'source_language':'ru'})
            self.assertEqual(seen[-1][seen[-1].index('-l')+1],'rus+eng')
            with patch.object(engine,'llm',return_value='车站在哪里？'):
                self.assertEqual(engine.translate(text,'zh',threading.Event(),'ru'),'车站在哪里？')
        finally:engine.close()
