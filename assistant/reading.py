"""Verbatim document extraction and transactional, restart-safe reading positions."""
import hashlib
import io
import posixpath
import re
import sqlite3
import shutil
import subprocess
import tempfile
import time
import zipfile
import xml.etree.ElementTree as ET
from contextlib import closing
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote

MAX_FILE=32*1024*1024
MAX_TEXT=2_000_000
STYLES=('normal','lively','deep','story')


class TextHTML(HTMLParser):
    def __init__(self):super().__init__(convert_charrefs=True);self.parts=[];self.skip=0
    def handle_starttag(self,tag,attrs):
        if tag in ('head','script','style'):self.skip+=1
        elif not self.skip and tag in ('p','div','br','li','h1','h2','h3','section','tr'):self.parts.append('\n')
    def handle_endtag(self,tag):
        if tag in ('head','script','style'):self.skip=max(0,self.skip-1)
        elif not self.skip and tag in ('p','div','li','h1','h2','h3','section','tr'):self.parts.append('\n')
    def handle_data(self,data):
        if not self.skip:self.parts.append(data)


def decode_text(data):
    encodings=['utf-8-sig','gb18030']
    if data.startswith((b'\xff\xfe',b'\xfe\xff')):encodings=['utf-16']+encodings
    for encoding in encodings:
        try:return data.decode(encoding).replace('\r\n','\n').replace('\r','\n')
        except UnicodeError:continue
    raise ValueError('文本编码无法识别，请另存为UTF-8')



def extract_word(path,kind):
    if kind=='doc':
        binary=shutil.which('antiword')
        if not binary:raise ValueError('DOC解析组件未安装，请运行 scripts/install-reading-support.sh 安装antiword')
        with tempfile.TemporaryFile() as output:
            try:result=subprocess.run([binary,'-m','UTF-8.txt','-w','0',str(path)],stdout=output,stderr=subprocess.PIPE,timeout=90)
            except subprocess.TimeoutExpired:raise ValueError('DOC解析超时，请将文件分卷或另存为DOCX') from None
            if result.returncode:raise ValueError('DOC解析失败，可能已加密或格式不受支持：'+result.stderr.decode('utf-8','replace')[-500:])
            output.seek(0);data=output.read(MAX_TEXT*4+1)
        if len(data)>MAX_TEXT*4:raise ValueError('DOC文字过多，请分卷导入')
        return [('正文',data.decode('utf-8').replace('\r\n','\n').replace('\f','\n'))]
    with zipfile.ZipFile(path) as bundle:
        entries=bundle.infolist()
        if len(entries)>20000 or sum(item.file_size for item in entries)>100*1024*1024:raise ValueError('DOCX解压内容过大')
        if any(item.flag_bits&1 for item in entries):raise ValueError('DOCX已加密，请先另存为未加密文件')
        if 'word/document.xml' not in bundle.namelist():raise ValueError('DOCX缺少正文，请使用Word另存为标准DOCX')
        namespaces=('http://schemas.openxmlformats.org/wordprocessingml/2006/main','http://purl.oclc.org/ooxml/wordprocessingml/main')
        notes={}
        def xml(name):
            if bundle.getinfo(name).file_size>16*1024*1024:raise ValueError('DOCX章节过大')
            return ET.fromstring(bundle.read(name))
        def text_of(element,with_notes=True):
            pieces=[]
            def walk(node):
                namespace,_,local=node.tag[1:].partition('}') if node.tag.startswith('{') else ('','',node.tag)
                if namespace not in namespaces:return
                if local in ('del','moveFrom','instrText','delText'):return
                if local=='altChunk':raise ValueError('DOCX包含嵌入正文，请在Word中另存为标准DOCX后导入')
                if local=='t':pieces.append(node.text or '');return
                if local in ('br','cr'):pieces.append('\n');return
                if local=='tab':pieces.append('\t');return
                if with_notes and local in ('footnoteReference','endnoteReference'):
                    note_id=next((v for k,v in node.attrib.items() if k.endswith('}id')),'')
                    pieces.append('\n'+notes.get((local,note_id),'')+'\n');return
                for child in node:walk(child)
                if local in ('p','tr'):pieces.append('\n')
                elif local=='tc':pieces.append('\t')
            walk(element);return ''.join(pieces).strip()
        for filename,tag,reference in [('word/footnotes.xml','footnote','footnoteReference'),('word/endnotes.xml','endnote','endnoteReference')]:
            if filename in bundle.namelist():
                for note in xml(filename):
                    note_id=next((v for k,v in note.attrib.items() if k.endswith('}id')),'')
                    if note.tag.rsplit('}',1)[-1]==tag and note_id not in ('-1','0',''):notes[(reference,note_id)]=text_of(note,False)
        sections=[]
        for filename in sorted(name for name in bundle.namelist() if re.fullmatch(r'word/header[0-9]+\.xml',name)):
            sections.append(('页眉',text_of(xml(filename))))
        sections.append(('正文',text_of(xml('word/document.xml'))))
        for filename in sorted(name for name in bundle.namelist() if re.fullmatch(r'word/footer[0-9]+\.xml',name)):
            sections.append(('页脚',text_of(xml(filename))))
        return sections

def extract(path,kind):
    if kind in ('doc','docx'):return extract_word(path,kind)
    if kind=='txt':return [('正文',decode_text(Path(path).read_bytes()))]
    if kind=='pdf':
        try:from pypdf import PdfReader
        except ImportError:raise ValueError('PDF解析组件尚未安装，请运行 scripts/install-reading-support.sh')
        reader=PdfReader(str(path))
        if reader.is_encrypted:raise ValueError('PDF已加密，请先导出未加密的文件')
        if len(reader.pages)>3000:raise ValueError('PDF超过3000页，请分卷导入')
        sections=[];total=0;empty=0
        for index,page in enumerate(reader.pages):
            text=page.extract_text() or '';total+=len(text)
            if total>MAX_TEXT:raise ValueError('文本超过200万字，请分卷导入')
            if not text.strip():empty+=1
            sections.append(('第'+str(index+1)+'页',text))
        return sections
    if kind!='epub':raise ValueError('仅支持TXT、PDF、EPUB、DOC和DOCX')
    with zipfile.ZipFile(path) as bundle:
        entries=bundle.infolist()
        if len(entries)>20000 or sum(item.file_size for item in entries)>100*1024*1024:raise ValueError('EPUB解压内容过大')
        if any(item.flag_bits&1 for item in entries):raise ValueError('加密或受保护EPUB暂不支持，请导出未加密文本')
        if 'META-INF/encryption.xml' in bundle.namelist():
            encryption=ET.fromstring(bundle.read('META-INF/encryption.xml'))
            algorithms=[node.attrib.get('Algorithm','') for node in encryption.iter() if node.tag.rsplit('}',1)[-1]=='EncryptionMethod']
            if not algorithms or any(algorithm not in ('http://www.idpf.org/2008/embedding','http://ns.adobe.com/pdf/enc#RC') for algorithm in algorithms):
                raise ValueError('加密或受保护EPUB暂不支持，请导出未加密文本')
        container=ET.fromstring(bundle.read('META-INF/container.xml'))
        root=next((node.attrib.get('full-path') for node in container.iter() if node.tag.rsplit('}',1)[-1]=='rootfile'),None)
        if not root:raise ValueError('EPUB缺少正文目录')
        package=ET.fromstring(bundle.read(root));items={};spine=[]
        for node in package.iter():
            local=node.tag.rsplit('}',1)[-1]
            if local=='item':items[node.attrib['id']]=node.attrib
            elif local=='itemref':spine.append(node.attrib.get('idref'))
        sections=[];total=0
        for index,key in enumerate(spine):
            item=items.get(key)
            if not item:raise ValueError('EPUB正文目录损坏')
            filename=posixpath.normpath(posixpath.join(posixpath.dirname(root),unquote(item['href'].split('#')[0])))
            if filename.startswith(('../','/')):raise ValueError('EPUB正文路径无效')
            content=bundle.read(filename)
            if len(content)>8*1024*1024:raise ValueError('EPUB章节过大')
            parser=TextHTML();parser.feed(decode_text(content))
            text=re.sub(r'\n[ \t\n]*\n','\n\n',''.join(parser.parts)).strip();total+=len(text)
            if total>MAX_TEXT:raise ValueError('文本超过200万字，请分卷导入')
            if text:sections.append(('第'+str(index+1)+'节',text))
        return sections


def chunks(text,limit=220):
    # Every source character is retained; boundaries affect TTS pacing only.
    start=0
    while start<len(text):
        end=min(start+limit,len(text))
        if end<len(text):
            boundaries=[m.end() for m in re.finditer(r'[。！？!?；;\n.]',text[start:end]) if m.end()>=limit//3]
            if boundaries:end=start+boundaries[-1]
        yield text[start:end];start=end


class ReadingLibrary:
    def __init__(self,folder):
        self.db=Path(folder)/'reading.sqlite3'
        with closing(self.connect()) as conn:
            conn.executescript('''CREATE TABLE IF NOT EXISTS books(id TEXT PRIMARY KEY,title TEXT,format TEXT,characters INTEGER,chunks INTEGER,position INTEGER DEFAULT 0,offset INTEGER DEFAULT 0,style TEXT DEFAULT 'normal',updated REAL,warning TEXT DEFAULT '');
            CREATE TABLE IF NOT EXISTS chunks(book TEXT,number INTEGER,section TEXT,text TEXT,PRIMARY KEY(book,number));''')
            if 'warning' not in [row[1] for row in conn.execute('PRAGMA table_info(books)')]:conn.execute("ALTER TABLE books ADD COLUMN warning TEXT DEFAULT ''")
            conn.commit()
    def connect(self):
        conn=sqlite3.connect(str(self.db),timeout=15);conn.row_factory=sqlite3.Row;return conn
    @staticmethod
    def valid_id(value):
        if not isinstance(value,str) or not re.fullmatch('[0-9a-f]{64}',value):raise ValueError('书籍编号无效')
        return value
    def books(self):
        with closing(self.connect()) as conn:return [dict(row) for row in conn.execute('SELECT * FROM books ORDER BY updated DESC LIMIT 100')]
    def book(self,book):
        self.valid_id(book)
        with closing(self.connect()) as conn:row=conn.execute('SELECT * FROM books WHERE id=?',(book,)).fetchone()
        if not row:raise ValueError('书籍不存在')
        return dict(row)
    def import_file(self,path,name):
        if not isinstance(name,str) or not name or len(name)>250:raise ValueError('文件名无效')
        kind=Path(name).suffix.lower().lstrip('.')
        if kind not in ('txt','pdf','epub','doc','docx'):raise ValueError('仅支持TXT、PDF、EPUB、DOC和DOCX')
        if Path(path).stat().st_size>MAX_FILE:raise ValueError('文件超过32MB，请分卷导入')
        digest=hashlib.sha256(Path(path).read_bytes()).hexdigest()
        try:return self.book(digest)
        except ValueError:pass
        try:sections=extract(path,kind)
        except ValueError:raise
        except Exception as error:raise ValueError('文件解析失败，请检查格式或重新导出：'+str(error)[:160]) from None
        rows=[];total=0
        empty=sum(not text.strip() for _,text in sections)
        warning=('有'+str(empty)+'页没有可提取文字（可能为空白或扫描页），这些页未朗读；扫描文字需先OCR。') if kind=='pdf' and empty else ''
        for section,text in sections:
            total+=len(text)
            if total>MAX_TEXT:raise ValueError('文本超过200万字，请分卷导入')
            if text.strip():
                for part in chunks(text):rows.append((digest,len(rows),section,part))
        if not rows:raise ValueError('没有可朗读的文字；扫描页或图片文字需先OCR')
        with closing(self.connect()) as conn:
            with conn:
                # Reimporting an identical file never resets its saved position.
                inserted=conn.execute('INSERT OR IGNORE INTO books(id,title,format,characters,chunks,updated,warning) VALUES(?,?,?,?,?,?,?)',(digest,Path(name).name,kind,total,len(rows),time.time(),warning)).rowcount
                if inserted:conn.executemany('INSERT INTO chunks VALUES(?,?,?,?)',rows)
        return self.book(digest)
    def page(self,book,start=0,limit=20):
        meta=self.book(book)
        if type(start) is not int or start<0 or start>meta['chunks'] or type(limit) is not int or not 1<=limit<=100:raise ValueError('阅读位置无效')
        with closing(self.connect()) as conn:parts=[dict(row) for row in conn.execute('SELECT number,section,text FROM chunks WHERE book=? AND number>=? ORDER BY number LIMIT ?',(book,start,limit))]
        return {'book':meta,'parts':parts}
    def progress(self,book,position,offset=0,style='normal'):
        meta=self.book(book)
        if type(position) is not int or not 0<=position<=meta['chunks'] or type(offset) is not int or offset<0 or style not in STYLES:raise ValueError('阅读进度或风格无效')
        length=0
        if position<meta['chunks']:
            text=self.page(book,position,1)['parts'][0]['text'];length=len(text.encode('utf-16-le'))//2
        if offset>length:raise ValueError('段落内位置无效')
        with closing(self.connect()) as conn:
            conn.execute('UPDATE books SET position=?,offset=?,style=?,updated=? WHERE id=?',(position,offset,style,time.time(),book));conn.commit()
        return self.book(book)
