from pathlib import Path
import sys,tempfile,threading,time,io,collections,os,stat,csv
W=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(W/'desk'))
from exporter import export_items,_safe
from dataclasses import dataclass
from PIL import Image,ImageOps
import pillow_heif
pillow_heif.register_heif_opener()
@dataclass(frozen=True)
class E:
    path:str
    data:bytes=b'hi'
    module:str='test.module'
    volume:str='data'
    offset:int=0
    mtime:int=1700000000
    @property
    def size(self):return len(self.data)
class A:
    def __init__(self,root):self.root=root
    def read(self,e):
        if e.path.endswith('bad.txt'):raise ValueError('test internal must never reach logging')
        return e.data
    def write(self,e,dest,cancel=None):
        if cancel and cancel.is_set():raise InterruptedError()
        data=self.read(e)
        with Path(dest).open('xb') as f:f.write(data)
def item(n,e,cat='photo',album='相机',mode=None):
    return dict(name=n,album=album,category=cat,date=1700000990,entry=e,motion=mode)
with tempfile.TemporaryDirectory(dir=W/'test',prefix='export-') as td:
    folder=Path(td)
    src=folder/'src';src.mkdir()
    a=A(src);log=[]
    ce=threading.Event()
    dst=folder/'out'
    def run(items,layout='album',heic='both',motion=True):
        log.clear()
        r=export_items(a,items,dst,dict(layout=layout,heic=heic,motion=motion),lambda *x:log.append(x),ce)
        assert r['failed']+r['success']==len(items)
        assert log[-1][0]==len(items)
        d=Path(r['path'])
        assert d.resolve().is_relative_to(dst)
        assert all(x.is_relative_to(dst) for x in d.rglob('*'))
        return r,d
    p=W/'desk/web/check.heic'
    h=E('/user/0/photo/IMG123.heic',p.read_bytes())
    with Image.open(io.BytesIO(h.data)) as im:wh=ImageOps.exif_transpose(im).size
    v=E('/user/0/photo/IMG123.mp4',b'motion')
    hitem=item('test.heic',h,mode=v)
    files=[hitem,hitem,item('CON.txt',E('/log/notes.txt'),'file','NUL'),item('..//..//aux.txt',E('/data/test.txt'),'file','/..//系统:文件'),item('bad.txt',E('/test/bad.txt'),'file'),dict(category='sms',name='SMS',fields={'名称':'=9','正文':'example'}),dict(category='sms',name='SMS',fields={'名称':'test','正文':'x\r\ny'}),dict(category='contact',name='Contact',fields={'姓名':'@abc'}),dict(category='call',name='Call',fields={'姓名':'+86'})]
    r,d=run(files)
    print('result',r['success'],r['failed'],r['files'])
    assert (r['success'],r['failed'],r['files'])==(8,1,11)
    assert not any('internal' in x.read_text(encoding='utf-8-sig') for x in d.glob('*.txt'))
    assert (d/'照片/相机/test.heic').read_bytes()==h.data
    assert (d/'照片/相机/test (1).mp4').read_bytes()==v.data
    for jpg in d.rglob('*.jpg'):
        with Image.open(jpg) as im: im.load();assert im.size==wh
    assert len(list(d.glob('*.csv')))==3
    assert (d/'短信.csv').read_bytes().startswith(b'\xef\xbb\xbf')
    assert "'=9" in (d/'短信.csv').read_text('utf-8-sig')
    r,d=run([hitem],layout='month',heic='jpeg',motion=False)
    assert r['files']==1 and (d/'照片/2023-11/test.jpg').is_file()
    assert not list(d.glob('*.txt'))
    r,d=run([hitem],layout='flat',heic='original',motion=False)
    assert r['files']==1 and (d/'照片/test.heic').is_file()
    r,d=run([hitem],layout='original',heic='original')
    assert r['files']==2 and (d/'照片/test.module/user/0/photo/IMG123.heic').is_file()
    invalid=item('NUL.txt',E('/user/../C:/系统/'+'a'*200+'/very/nested/relative.txt'),'file','相册')
    r,d=run([invalid],layout='original')
    assert r['success']==1
    for q in (src,src/'sub',src/'../src/next'):
        try:export_items(a,[hitem],q,{},None,ce);raise AssertionError()
        except ValueError:pass
    assert not any(src.iterdir())
    def stop(i,n,s):
        if i>=1:ce.set()
    r=export_items(a,[hitem,hitem],dst,{},stop,ce)
    assert r['cancelled'] and r['success']==1 and r['files']==2
    r=export_items(a,[hitem,hitem],dst,{},stop,ce)
    assert r['cancelled'] and r['success']==0 and r['files']==0 and not r['path']
    print('All tests passed')
