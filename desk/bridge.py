"""Read-only backup session and narrow desktop bridge for the offline UI."""
from __future__ import annotations
import base64, json, os, re, shutil, tempfile, threading, time, mimetypes, sqlite3
from pathlib import Path, PurePosixPath
from datetime import datetime
from collections import Counter, OrderedDict
import inspect
from functools import wraps
from archive import Archive, ArchiveError, _metadata
from catalog import media_catalog, IMAGES, VIDEOS
from records import record_catalog
from preview import preview_image, playable
from streaming import MediaServer
from exporter import export_items

MEDIA='com.ohos.medialibrary.medialibrarydata'
CONTACTS='com.ohos.contactsdataability'
MESSAGES='com.ohos.telephonydataability'
SOUND=('com.huawei.hmos.soundrecorder','com.huawei.hmos.callrecorder')
AUDIO=set('.wav .m4a .ogg .opus .3ga .aac .flac .ape .wma .amr .mp3 .awb .mp4a .m4b'.split())
TEXT=set('.txt .json .xml .ini .md .csv .log .conf .yaml .yml .vcf .ics .properties .sql'.split())
RECORDS=('sms','call','contact')
LABELS={'medialibrarydata':'媒体库','photos':'图库应用','contactsdataability':'联系人与通话','telephonydataability':'信息','mms':'彩信','calendar':'日历','calendardata':'日历数据','callrecorder':'通话录音','soundrecorder':'录音机','notepad':'备忘录','clock':'时钟','sceneboard':'桌面布局','settingsdata':'系统设置','advisor':'智慧建议','aidispatchservice':'智能服务','callsetting':'通话设置','emergencycommunication':'紧急通信','instantshare':'华为分享','newcallingdcsdk':'通话服务','parentcontrol':'健康使用设备','quickpay':'快捷支付','screenreader':'屏幕朗读','screenrecorder':'屏幕录制','simcardmanagement':'SIM 卡管理','spamshield':'骚扰拦截','tips':'使用技巧','vassistant':'语音助手','videoplayer':'视频播放器','textautofill':'自动填充','hisearch':'智慧搜索','callui':'电话','ringtonelibrarydata':'铃声库','privacycenter':'隐私中心'}
LABEL=lambda m: LABELS.get(m.rsplit('.',1)[-1],m)
def stamp(t):
    try:return datetime.fromtimestamp(t).strftime('%Y-%m-%d %H:%M:%S') if t>0 else ''
    except (ValueError,OverflowError,OSError):return ''
def hue(path):
    ext=PurePosixPath(path).suffix.lower()
    if ext in IMAGES:return 'image'
    if ext in VIDEOS:return 'video'
    if ext in AUDIO:return 'audio'
    if ext in TEXT:return 'text'
    return 'file'
def discover_paths():
    home=Path.home()
    roots=[home/'Documents'/'HiSuite'/'backup', home/'OneDrive'/'Documents'/'HiSuite'/'backup']
    if os.name=='nt':
        import ctypes
        buf=ctypes.create_unicode_buffer(1024)
        if not ctypes.windll.shell32.SHGetFolderPathW(None,5,None,0,buf):
            roots.append(Path(buf.value)/'HiSuite'/'backup')
    settings=Path(os.environ.get('LOCALAPPDATA',home))/'HiSuite'/'userdata'/'Setting.ini'
    if settings.is_file():
        try:
            raw=settings.read_bytes()[:524288]
            for enc in ('utf-8-sig','utf-16','gb18030'):
                try:
                    m=re.search(r'(?im)^\s*backupdir\s*=\s*(.+?)\s*$',raw.decode(enc))
                    if m:
                        roots.insert(0,Path(m[1].strip('"').replace('\\\\','\\')));break
                except UnicodeError:continue
        except OSError: pass
    return roots
def describe(p):
    data=_metadata(p)
    head=data.get('BackupFileHeaderInfo',{})
    mods=[x for x in data.get('BackupFileModuleInfo',[]) if isinstance(x,dict)]
    date=int(head.get('backupTime') or 0)
    if date>10**11: date//=1000
    return dict(path=str(p),model=str(head.get('deviceModel') or head.get('productModel') or p.name),product=str(head.get('productModel','')),date=stamp(date) or p.name,version=str(data.get('BackupFileVersionInfo',{}).get('versionName','')),size=sum(int(x.get('bundleDataSize') or 0) for x in mods),count=len(mods),supported=data.get('BackupFileTypeInfo',{}).get('encryptionType')==2)
def candidates(paths):
    output={}
    for p in paths:
        if str(p).startswith(('\\\\','//')): continue
        try:
            if not p.is_dir(): continue
            if any((p/n).is_file() for n in ('.info.json','info.json')):c=[p]
            else:c=[x for x in p.iterdir() if x.is_dir() and not x.is_symlink() and not x.is_junction()][:2000]
            for x in c:
                try:
                    if not (x/'files').is_dir():continue
                    d=describe(x.resolve());output[d['path']]=d
                except (ValueError,OSError,AttributeError,TypeError,OverflowError):pass
        except OSError: pass
    return sorted(output.values(),key=lambda a:a['date'],reverse=True)
def api(fn):
    @wraps(fn)
    def call(*args,**kw):
        try:return {'ok':True,'data':fn(*args,**kw)}
        except InterruptedError:return {'ok':False,'error':'已取消当前操作。','cancelled':True}
        except (ValueError,ArchiveError) as ex:return {'ok':False,'error':str(ex)[:190] or '无法读取所选内容。'}
        except PermissionError:return {'ok':False,'error':'当前目录不可访问，请检查读写权限。'}
        except OSError as ex:return {'ok':False,'error':'磁盘空间不足，请更换保存位置。' if getattr(ex,'winerror',0)==112 or ex.errno==28 else '文件访问失败，请检查路径、磁盘空间或文件是否被占用。'}
        except Exception as ex:return {'ok':False,'error':'此次操作未完成，请检查备份或切换到原始文件浏览。 ('+type(ex).__name__+')'}
    call.__signature__=inspect.signature(fn)
    return call

class Assistant:
    def __init__(self):
        self._window=None
        self._sources={}
        self._dest=None
        self._result=None
        self._arc=None
        self._scratch=None
        self._server=None
        self._running=threading.Lock()
        self._pictures=threading.BoundedSemaphore(3)
        self._media_lock=threading.Lock()
        self._cancel=threading.Event();self._stop=threading.Event()
        self._progress=(0,0,'准备就绪')
        self._reset()
    def _reset(self):
        self._lists={};self._all={};self._cache=OrderedDict();self._modulelist=[]
        self._rows=[];self._counts={};self._thumb_lock=threading.Lock()
        self._serial=0
    def _progress_cb(self,n,t,title='正在验证备份分卷'):
        self._progress=(int(n),int(t),str(title)[:160])
    @api
    def status(self):return self._progress
    @api
    def cancel(self):
        self._cancel.set(); self._stop.set()
    @api
    def detect(self):
        found=candidates(discover_paths())
        self._sources.update({d['path']:d for d in found})
        return found
    def _select(self,folder):
        import webview
        sel=self._window.create_file_dialog(webview.FileDialog.FOLDER,directory=str(folder) if folder and Path(folder).is_dir() else '')
        return Path(sel[0]).resolve() if sel else None
    @api
    def choose_source(self):
        sel=self._select(Path(next(iter(self._sources))).parent if self._sources else Path.home()/'Documents')
        if not sel:return None
        options=candidates([sel])
        if not options:raise ValueError('没有找到可识别的鸿蒙备份。请选择含 .info.json 和 files 的日期文件夹或其上一级目录。')
        self._sources.update({d['path']:d for d in options})
        return options
    @api
    def choose_destination(self):
        p=self._select(self._dest or (self._arc.root.parent if self._arc else None))
        if p is None:return None
        if any(p.is_relative_to(Path(src)) for src in self._sources):raise ValueError('请选择备份目录以外的文件夹。')
        self._dest=p
        return {'path':str(p),'free':shutil.disk_usage(p).free}
    @api
    def unlock(self,path,password):
        with self._running:
            if path not in self._sources or self._arc:raise ValueError('请先选择备份，或锁定已打开的备份。')
            a=Archive(Path(path),password)
            del password
            try:
                self._scratch=tempfile.TemporaryDirectory(prefix='HuaweiBackupAssistant-',ignore_cleanup_errors=True)
                self._arc=a
                sizes={str(x.get('moduleName','')):int(x.get('bundleDataSize',0) or 0) for x in a.info.get('BackupFileModuleInfo',[]) if isinstance(x,dict)}
                self._modulelist=sorted([dict(key=m,label=LABEL(m),size=sizes.get(m,0),group=a.categories[m]) for m in a.modules],key=lambda m:-m['size'])
                return dict(source=self._sources[path],modules=self._modulelist,skipped=len(a.skipped),media=MEDIA in a.modules,contacts=CONTACTS in a.modules,sms=MESSAGES in a.modules,audio=any(m in a.modules for m in SOUND))
            except Exception:
                self._close();raise
    def _close(self):
        self._stop.set();self._cancel.set()
        a=self._arc;self._arc=None
        if a:a.close()
        with self._media_lock:
            if self._server:self._server.asset=None
            if self._scratch:self._scratch.cleanup();self._scratch=None
        self._reset();self._dest=None;self._result=None
    @api
    def lock(self):
        self._cancel.set();self._stop.set()
        with self._running:self._close()
    def _require(self):
        if self._arc is None:raise ValueError('请先解锁备份。')
        return self._arc
    def _register(self,items,bucket=None):
        for it in items:
            self._serial+=1
            it['id']=str(self._serial)
            name=it['name'];entry=it.get('entry')
            it['ext']=PurePosixPath(name).suffix[1:].upper()[:20] if entry else ''
            it['size']=int(entry.size) if entry else 0
            it['kind']=hue(name) if entry else 'record'
            it['time']=stamp(it.get('date',0))
            it['summary']=str(it.get('summary',''))[:256]
            it['find']=' '.join((name,it.get('album',''),it['time'],it['summary'],(entry.path if entry and it['category']=='file' else ''),' '.join(str(v) for v in it.get('fields',{}).values()))).casefold()
            self._all[it['id']]=it;self._lists.setdefault(bucket or it['category'],[]).append(it)
    def _index(self,kind,module=''):
        arc=self._require()
        path=Path(self._scratch.name)
        bucket='file/'+module if kind=='file' else kind
        if bucket in self._lists:return bucket
        def entries(m):
            return arc.entries(m,progress=self._progress_cb,cancel=self._cancel)
        if kind in ('photo','video','trash','preview'):
            es=entries(MEDIA);self._progress_cb(0,0,'正在还原相册、原始文件名和动态照片')
            rows=media_catalog(arc,es,path)
            if self._cancel.is_set():raise InterruptedError
            self._register(rows)
            for k in ('photo','video','trash','preview'):self._lists.setdefault(k,[])
        elif kind in RECORDS:
            m=MESSAGES if kind=='sms' else CONTACTS
            es=entries(m);self._progress_cb(0,0,'正在整理记录')
            rows=record_catalog(arc,m,es,path)
            if self._cancel.is_set():raise InterruptedError
            self._register(rows)
            for k in (['sms'] if kind=='sms' else ['contact','call']):self._lists.setdefault(k,[])
        elif kind=='audio':
            rows=[]
            for m in SOUND:
                if m in arc.modules:
                    rows.extend(self._file(e,'audio',LABEL(m)) for e in entries(m) if hue(e.path)=='audio' and e.size)
            self._register(rows)
        elif kind=='file' and module in arc.modules:
            es=entries(module)
            self._progress_cb(0,0,'正在整理模块目录')
            self._register((self._file(e,'file',PurePosixPath(e.path).parent.as_posix()) for e in es),bucket)
        else:raise ValueError('此备份中没有选择的分类。')
        self._lists.setdefault(bucket,[])
        return bucket
    @staticmethod
    def _file(e,cat,album):
        return dict(name=PurePosixPath(e.path).name,category=cat,entry=e,date=e.mtime,album=album,summary=e.path)
    @api
    def listing(self,kind,module,filters):
        with self._running:
            self._cancel.clear();self._progress_cb(0,0,'正在索引模块')
            bucket=self._index(kind,module)
            source=self._lists[bucket]
            tokens=filters.get('q','').casefold().strip().split()
            start=filters.get('start','');end=filters.get('end','')
            album=filters.get('album','');typ=filters.get('ext','');flag=filters.get('flag','')
            def include(i):
                if album and i['album']!=album:return False
                if typ and (i['ext'] or '无后缀')!=typ:return False
                if flag and not i.get(flag):return False
                if (start and i['time'][:10]<start) or (end and (not i['time'] or i['time'][:10]>end)):return False
                return all(q in i['find'] for q in tokens)
            filtered=[i for i in source if include(i)]
            order=filters.get('order','new')
            filtered.sort(key=lambda i:i['name'].casefold() if order=='name' else i['size'] if order=='size' else i['date'],reverse=order in ('size','new'))
            self._rows=filtered
            facets=Counter(i['album'] for i in source if i.get('album'))
            return dict(total=len(filtered),count=len(source),bytes=sum(i['size'] for i in filtered),albums=facets.most_common(350) if kind=='file' else facets.most_common(),types=Counter(i['ext'] or '无后缀' for i in source).most_common(160),counts={k:len(v) for k,v in self._lists.items() if not k.startswith('file/')},page=self._page(0))
    def _page(self,index):
        return [dict(id=i['id'],name=i['name'],album=i['album'],date=i['time'],size=i['size'],ext=i['ext'],category=i['category'],kind=i['kind'],summary=i['summary'],motion=bool(i.get('motion')),thumb=bool(i.get('thumb')),fav=bool(i.get('favorite'))) for i in self._rows[index*48:(index+1)*48]]
    @api
    def page(self,index):
        self._require()
        return self._page(max(0,int(index)))
    @api
    def ids(self):
        self._require()
        return [i['id'] for i in self._rows]
    def _item(self,id):
        self._require();i=self._all.get(id)
        if not i:raise ValueError('此项目已失效，请重新打开分类。')
        return i
    @api
    def details(self,id):
        i=self._item(id);entry=i.get('entry')
        fields=i.get('fields',{}).copy()
        if entry:
            fields={'文件名称':i['name'],'分组':i['album'],'日期':i['time'] or '未知','大小':f'{entry.size:,} 字节'}
            if i.get('width') and i.get('height'):fields['分辨率']=f"{i['width']} × {i['height']}"
            if i.get('motion'):fields['动态照片']='含配套视频'
            fields['来源模块']=entry.module;fields['备份内路径']=entry.path
        text=''
        if i['kind']=='text' and entry.size<=2*1024**2:
            text=self._arc.read(entry)[:64000].decode('utf-8-sig','replace')
            if entry.size>64000:text+='\n…（仅显示文件开头）'
        return {'fields':fields,'text':text}
    @api
    def picture(self,id,thumb):
        a=self._require();i=self._item(id)
        if not i.get('entry'):raise ValueError('没有对应图像。')
        if thumb:
            with self._thumb_lock:
                if id in self._cache:return self._cache[id]
        with self._pictures:
            if a is not self._arc:raise InterruptedError
            data=preview_image(a,i,thumb)
            if a is not self._arc:raise InterruptedError
            result='data:image/jpeg;base64,'+base64.b64encode(data).decode('ascii')
            if thumb:
                with self._thumb_lock:
                    self._cache[id]=result
                    if len(self._cache)>480:self._cache.popitem(last=False)
            return result
    @api
    def play(self,id,motion):
        a=self._require();i=self._item(id)
        if not motion and i['kind'] not in ('audio','video'):raise ValueError('不支持该媒体格式。')
        e=i.get('motion') if motion else i.get('entry')
        if not e:raise ValueError('没有配套媒体文件。')
        with self._media_lock:
            if a is not self._arc:raise InterruptedError
            self._stop=threading.Event()
            if not self._server:self._server=MediaServer()
            self._drop_media()
            p=playable(a,e,Path(self._scratch.name),self._stop)
            if a is not self._arc or self._stop.is_set():raise InterruptedError
            return self._server.offer(p)
    def _drop_media(self):
        if self._server:self._server.asset=None
        if self._scratch:
            for p in Path(self._scratch.name).glob('media-*'):
                if p.is_dir() and not p.is_symlink():shutil.rmtree(p,ignore_errors=True)
    @api
    def end_play(self):
        self._stop.set()
        with self._media_lock:self._drop_media()
    @api
    def summary(self,ids):
        items=[self._item(k) for k in dict.fromkeys(ids)]
        return dict(total=len(items),size=sum(i['size'] for i in items),motion=sum(bool(i.get('motion')) for i in items),clipSize=sum(i['motion'].size for i in items if i.get('motion')),heic=sum(i['ext'] in ('HEIC','HEIF') for i in items),groups=dict(Counter(i['category'] for i in items)),dest=str(self._dest or ''),free=shutil.disk_usage(self._dest).free if self._dest and self._dest.is_dir() else None)
    @api
    def export_selected(self,ids,options):
        with self._running:
            self._cancel.clear();self._progress_cb(0,0,'正在检查可用空间')
            if not self._dest:raise ValueError('请先选择导出位置。')
            items=[self._item(k) for k in dict.fromkeys(ids)]
            if not items:raise ValueError('请选择需要导出的内容。')
            result=export_items(self._require(),items,self._dest,options,self._progress_cb,self._cancel)
            self._result=Path(result['path']) if result.get('path') else None
            return result
    @api
    def reveal(self):
        if self._result and self._result.is_dir():os.startfile(str(self._result))

    @api
    def review(self,ids):
        rows=[]
        for key in dict.fromkeys(ids):
            i=self._item(key)
            rows.append([key,i['category'],i['name'],i['album'][:144],i['time'],i['size']])
        return rows
