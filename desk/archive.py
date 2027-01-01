"""Read-only HarmonyOS JSON backups. Only normal, password-authenticated access.

Metadata verification and key loading adapted from hmos_migrate/backup.py.
Copyright (c) 2026 Harmony Android Migrate contributors, MIT License.
See licenses/harmony-android-migrate.txt in the application sources.
"""
from __future__ import annotations

import base64
from collections import OrderedDict
from dataclasses import dataclass
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import tarfile
import tempfile
from threading import Event, RLock

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_MIB = 1024 * 1024
_MEM_LIMIT = 512 * _MIB
_CACHE_LIMIT = 204 * _MIB
_MAX_METADATA = 4 * _MIB
_MAX_MANIFEST = 96 * _MIB
_BLOCK = 4 * _MIB
_NOT_FILE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_DEVICE = re.compile(r'(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|COM[0-9¹²³]|LPT[0-9¹²³])(?:\s*\..*)?', re.I)


class ArchiveError(ValueError):
    """Readable error safe for display without file contents or credentials."""


@dataclass(frozen=True, slots=True)
class Entry:
    module: str
    path: str
    size: int
    mtime: int
    volume: str
    offset: int = 0


def _abort(cancel):
    if cancel is not None and cancel.is_set():
        raise InterruptedError("操作已取消")


def _name(name):
    if (not isinstance(name, str) or not name or name in ('.', '..')
            or name.endswith((' ', '.')) or _NOT_FILE.search(name) or _DEVICE.fullmatch(name)):
        raise ArchiveError("文件名无效，已拒绝访问。")
    return name


def _android(path):
    # Logical names are never used directly to construct a host filename.
    if not isinstance(path, str) or not path or '\x00' in path or len(path) > 32768:
        raise ArchiveError("清单中的内部文件路径无效。")
    path = path.replace('\\', '/')
    parts = PurePosixPath('/' + path.lstrip('/')).parts[1:]
    if not parts or '..' in parts or re.match(r'^[a-zA-Z]:', parts[0]):
        raise ArchiveError("清单或分卷包含不安全路径。")
    return '/' + '/'.join(parts)


def _reparse(p):
    # Includes junctions, symbolic links and other Windows reparse points.
    try:
        s = p.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(s.st_mode) or bool(getattr(s, 'st_file_attributes', 0) & 0x400)


def _safe_file(path):
    if _reparse(path) or not path.is_file():
        raise ArchiveError("缺少备份文件或文件类型不受支持。")
    return path


def _metadata(folder, optional=False):
    for name in ('.info.json', 'info.json'):
        p = folder / name
        if p.exists():
            if _safe_file(p).stat().st_size > _MAX_METADATA:
                raise ArchiveError("备份索引过大。")
            try:
                obj = json.loads(p.read_bytes().decode('utf-8-sig'))
                if not isinstance(obj, dict):
                    raise ValueError
                return obj
            except (ValueError, UnicodeError, RecursionError):
                raise ArchiveError("备份索引不是有效的 JSON 文件。") from None
    if not optional:
        raise ArchiveError("请打开包含 .info.json 或 info.json 的备份日期文件夹。")


def _decode(value):
    try:
        return base64.b64decode(value, validate=True)
    except (ValueError, TypeError):
        raise ArchiveError("备份认证参数无效。") from None


def _kdf(secret, salt):
    return hashlib.pbkdf2_hmac('sha256', secret, salt, 10000, 32)


def _unlock(info, password):
    try:
        cfg = info['BackupFileTypeInfo']
        blob, nonce, salt = (_decode(cfg[k]) for k in ('backupKey', 'backupIv', 'backupSalt'))
        if (cfg.get('encryptionType') != 2 or len(blob) < 45
                or blob[:12] != bytes.fromhex('0000000c0000001000000000')
                or blob[12:28] != nonce or len(salt) != 32):
            raise ArchiveError("当前支持鸿蒙 JSON 格式、加密类型 2 的备份。")
        return AESGCM(_kdf(password.encode('utf-8'), salt)).decrypt(nonce, blob[28:], None)
    except InvalidTag:
        raise ArchiveError("密码不正确，或备份索引已损坏。") from None
    except (KeyError, TypeError, AttributeError):
        raise ArchiveError("索引缺少必要的备份认证信息。") from None


def _check_dest(path, source):
    if path.drive and not path.is_absolute():
        raise ArchiveError('导出路径不能包含相对盘符。')
    if '..' in path.parts:
        raise ArchiveError("导出路径不能包含上级目录引用。")
    p = path.absolute()
    for part in p.parts[1:]:
        _name(part)
    if p.resolve().is_relative_to(source):
        raise ArchiveError("请将文件导出到备份目录之外。")
    for parent in reversed(p.parents):
        if _reparse(parent):
            raise ArchiveError("为防止覆盖其他文件，请选择不经过链接的导出路径。")
        parent.mkdir(exist_ok=True)
    if _reparse(p) or p.exists():
        raise FileExistsError("目标文件已存在。")
    return p


class Archive:
    """On-demand module index with authenticated previews and streamed exports."""

    def __init__(self, root: Path, password: str):
        self.root = Path(root).resolve(strict=True)
        self.info = _metadata(self.root)
        self._master = _unlock(self.info, password)
        self._lock = RLock()
        self._stopped = Event()
        self._volume_lock = RLock()
        self._keys = {}
        self._plans = {}
        self._indices = {}
        self._known = {}
        self._sizes = {}
        self._cache = OrderedDict()
        self._cached = 0
        self.categories = {}
        self.skipped = []
        self._folders = {}
        for category in ('BASIC', 'SYSTEM', 'APPLICATION', 'APP'):
            container = self.root / 'files' / category
            if not container.is_dir():
                continue
            if _reparse(container.parent) or _reparse(container):
                raise ArchiveError("备份目录包含无法安全读取的链接。")
            for folder in sorted(container.iterdir(), key=lambda p: p.name):
                if not folder.is_dir() or _reparse(folder):
                    continue
                module = _name(folder.name)
                if module in self._folders or not (folder / 'manage.json').is_file():
                    self.skipped.append(module)
                    continue
                self._folders[module] = folder
                self.categories[module] = category
        self.modules = list(self._folders)
        self._module_locks = {m: RLock() for m in self.modules}
        if not self.modules:
            self.close()
            raise ArchiveError("未找到可读取的模块清单 manage.json。")

    def _check(self, module=None, cancel=None):
        _abort(cancel)
        if self._stopped.is_set():
            raise InterruptedError("备份已关闭。")
        if module is not None and module not in self._folders:
            raise ArchiveError("当前备份中没有此模块。")

    def _credentials(self, module):
        with self._lock:
            self._check(module)
            if module not in self._keys:
                local = _metadata(self._folders[module], optional=True)
                entries = []
                for obj in (local, self.info):
                    if not obj:
                        continue
                    meta = obj.get('BackupFileModuleInfo') or []
                    entries = [x for x in meta if isinstance(x, dict) and x.get('moduleName') == module]
                    if entries:
                        break
                if len(entries) != 1:
                    raise ArchiveError("模块索引不存在或包含重复记录。")
                salt, iv = (_decode(entries[0].get(k)) for k in ('encryptionSalt', 'encryptionIv'))
                if len(salt) != 32 or len(iv) not in (12, 16):
                    raise ArchiveError("该模块的认证格式暂不支持。")
                self._keys[module] = (_kdf(self._master, salt), iv)
            return self._keys[module]

    def _file(self, module, volume):
        self._check(module)
        path = self._folders[module] / _name(volume)
        if not path.resolve().is_relative_to(self.root) or _reparse(path.parent):
            raise ArchiveError("文件路径不在备份目录内。")
        return _safe_file(path)

    def _decrypt(self, module, volume, size=None, limit=_MEM_LIMIT):
        file = self._file(module, volume)
        actual = file.stat().st_size
        if actual < 16 or (size is not None and actual != size + 16):
            raise ArchiveError("备份文件长度不符，可能缺失部分数据。")
        if actual > limit + 16:
            raise ArchiveError("文件过大，请通过导出功能保存。")
        key, iv = self._credentials(module)
        try:
            data = AESGCM(key).decrypt(iv, file.read_bytes(), None)
        except InvalidTag:
            raise ArchiveError("备份内容未通过完整性校验。") from None
        if size is not None and len(data) != size:
            raise ArchiveError("解包长度与清单不一致。")
        self._check(module)
        return data

    def _plan(self, module):
        self._check(module)
        with self._module_locks[module]:
            if module in self._plans:
                return self._plans[module]
            raw = self._decrypt(module, 'manage.json', limit=_MAX_MANIFEST)
            try:
                items = json.loads(raw.decode('utf-8-sig'))
                if not isinstance(items, list):
                    raise TypeError
                files, volumes, seen = [], [], set()
                for item in items:
                    name = _name(item['fileName'])
                    if name.casefold() in seen or name.casefold() in ('manage.json','.info.json','info.json'):
                        raise ArchiveError("模块清单包含重名文件。")
                    seen.add(name.casefold())
                    info = item['information']
                    attrs = info['stat']
                    size = attrs['st_size']
                    if type(size) is not int or size < 0:
                        raise TypeError
                    if not item.get('isBigFile', False) and name.lower().endswith('.tar'):
                        volumes.append((name, size))
                        continue
                    ts = attrs.get('st_mtim', 0)
                    mtime = int(ts.get('tv_sec', 0) if isinstance(ts, dict) else ts)
                    files.append(Entry(module, _android(info['path']), size, mtime, name))
            except ArchiveError:
                raise
            except (TypeError, ValueError, KeyError, AttributeError, OverflowError, RecursionError):
                raise ArchiveError("模块文件清单损坏或包含不支持的记录。") from None
            with self._lock:
                self._check(module)
                self._known[module] = set(files)
                self._sizes[module] = dict(volumes)
                self._plans[module] = (files, volumes)
            return self._plans[module]

    def direct_entries(self, module: str) -> list[Entry]:
        """Return direct files only. This does not walk any embedded tar volume."""
        return list(self._plan(module)[0])

    def _volume(self, module, volume):
        key = module, volume
        with self._volume_lock:
            with self._lock:
                self._check(module)
                if key in self._cache:
                    self._cache.move_to_end(key)
                    return self._cache[key]
                size = self._sizes[module][volume]
            data = self._decrypt(module, volume, size)
            with self._lock:
                self._check(module)
                if len(data) <= _CACHE_LIMIT:
                    while self._cached + len(data) > _CACHE_LIMIT:
                        self._cached -= len(self._cache.popitem(last=False)[1])
                    self._cache[key] = data
                    self._cached += len(data)
            return data

    def entries(self, module: str, progress=None, cancel=None) -> list[Entry]:
        """Return regular files in manifest order. Progress units are tar volumes."""
        self._check(module, cancel)
        with self._module_locks[module]:
            self._check(module, cancel)
            if module in self._indices:
                if progress:
                    progress(1, 1)
                return list(self._indices[module])
            direct, volumes = self._plan(module)
            indexed = list(direct)
            total = max(1, len(volumes))
            if progress:
                progress(0, total)
            for pos, (name, size) in enumerate(volumes, 1):
                self._check(module, cancel)
                data = self._volume(module, name)
                try:
                    with tarfile.open(fileobj=io.BytesIO(data), mode='r:', errors='replace') as tf:
                        for member in tf:
                            self._check(module, cancel)
                            if not member.isfile() or member.issparse():
                                continue
                            offset = member.offset_data
                            if member.size < 0 or offset < 0 or offset + member.size > len(data):
                                raise ArchiveError("分卷中的文件长度无效。")
                            indexed.append(Entry(module, _android(member.name), member.size,
                                                 int(member.mtime or 0), name, offset))
                            if len(indexed) > 2_000_000:
                                raise ArchiveError("当前模块中有过多文件。")
                except (tarfile.TarError, EOFError, OverflowError):
                    raise ArchiveError("分卷损坏或不是受支持的 TAR 文件。") from None
                del data
                if progress:
                    progress(pos, total)
            if not volumes and progress:
                progress(1, 1)
            with self._lock:
                self._check(module, cancel)
                self._indices[module] = indexed
                self._known[module] = set(indexed)
            return list(indexed)

    def _validate(self, entry):
        with self._lock:
            self._check(entry.module)
            if entry not in self._known.get(entry.module, ()):
                raise ArchiveError("此文件不在已认证清单中。")

    def read(self, entry: Entry) -> bytes:
        self._validate(entry)
        if entry.offset:
            data = self._volume(entry.module, entry.volume)
            return data[entry.offset:entry.offset + entry.size]
        return self._decrypt(entry.module, entry.volume, entry.size)

    def _stream(self, entry, output, cancel):
        file = self._file(entry.module, entry.volume)
        key, iv = self._credentials(entry.module)
        with file.open('rb') as source:
            if os.fstat(source.fileno()).st_size != entry.size + 16:
                raise ArchiveError("备份长度不符，未导出此项。")
            source.seek(entry.size)
            tag = source.read(16)
            if len(tag) != 16:
                raise ArchiveError("备份文件不完整。")
            source.seek(0)
            dec = Cipher(algorithms.AES(key), modes.GCM(iv, tag)).decryptor()
            left = entry.size
            while left:
                self._check(entry.module, cancel)
                data = source.read(min(left, _BLOCK))
                if not data:
                    raise ArchiveError("备份文件不完整。")
                output.write(dec.update(data))
                left -= len(data)
            try:
                output.write(dec.finalize())
            except InvalidTag:
                raise ArchiveError("备份文件未通过认证，已取消写入。") from None

    def write(self, entry: Entry, dest: Path, cancel=None):
        """Write a fresh file. Verify authentication and size before publication."""
        self._check(entry.module, cancel)
        self._validate(entry)
        path = _check_dest(Path(dest), self.root)
        fd, name = tempfile.mkstemp(suffix='.partial', prefix='.hmos-', dir=path.parent)
        tmp = Path(name)
        try:
            with os.fdopen(fd, 'wb') as out:
                if entry.offset:
                    data = self._volume(entry.module, entry.volume)
                    view = memoryview(data)[entry.offset:entry.offset+entry.size]
                    for start in range(0, len(view), _BLOCK):
                        self._check(entry.module, cancel)
                        out.write(view[start:start+_BLOCK])
                else:
                    self._stream(entry, out, cancel)
                if out.tell() != entry.size:
                    raise ArchiveError("导出文件长度不符。")
            self._check(entry.module, cancel)
            if 0 < entry.mtime < 4102444800:
                os.utime(tmp, (entry.mtime, entry.mtime))
            if os.name == 'nt':
                os.rename(tmp, path)  # On Windows this fails if 'path' exists.
            else:
                os.link(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)

    def close(self):
        self._stopped.set()
        with self._lock:
            self._master = None
            self._keys.clear()
            self._cache.clear()
            self._cached = 0
            self._indices.clear()
            self._known.clear()
            self._plans.clear()
            self._sizes.clear()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
