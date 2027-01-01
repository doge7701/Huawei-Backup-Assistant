"""Selective, non-destructive export of authenticated backup items."""
from __future__ import annotations

import datetime as dt
import errno
import hashlib
import io
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import tempfile
from collections import defaultdict


LABELS = {
    "photo": "照片", "video": "视频", "trash": "最近删除", "preview": "仅有预览图",
    "audio": "音频", "file": "文件", "sms": "短信", "call": "通话记录", "contact": "联系人",
}
_RECORDS = frozenset(("sms", "call", "contact"))
_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069\ud800-\udfff]')
_DEVICE = re.compile(r'(?:CON|AUX|NUL|PRN|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³])(?:\s*\..*)?', re.I)
_HEIC = {".heic", ".heif"}
_MB = 1024 * 1024


def _safe(text, limit=90):
    text = _BAD.sub("_", str(text or "")).strip(" .") or "未命名"
    if _DEVICE.fullmatch(text):
        text = "_" + text
    raw = text.encode("utf-16-le")
    if len(raw) > limit * 2:
        tag = hashlib.sha256(raw).hexdigest()[:8]
        text = raw[:(limit - 9) * 2].decode("utf-16-le", "ignore").rstrip(" .") + "_" + tag
    return text


def _units(path):
    return len(str(path).encode("utf-16-le")) // 2


def _is_link(path):
    try:
        st = path.lstat()
        return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & 0x400)
    except FileNotFoundError:
        return False


def _prepare_dir(path, parent):
    """Under a freshly created root, do not traverse newly introduced links."""
    if not path.is_relative_to(parent):
        raise ValueError("导出文件路径无效。")
    current = parent
    if _is_link(current):
        raise ValueError("导出目录已改变。")
    for part in path.relative_to(parent).parts:
        current = current / part
        if _is_link(current):
            raise ValueError("导出目录中出现链接，已停止写入此项。")
        current.mkdir(exist_ok=True)
    if current.resolve() != path:
        raise ValueError("导出目录已改变。")


def _destination(destination, source, needed):
    if not str(destination or "").strip():
        raise ValueError("请选择导出目录。")
    folder = Path(destination).expanduser().resolve()
    if folder.is_relative_to(Path(source).resolve()):
        raise ValueError("请选择源备份目录以外的位置。")
    if _units(folder) > 170:
        raise ValueError("目标目录路径过长，请改用更短的路径。")
    parent = folder
    while not parent.exists() and parent != parent.parent:
        parent = parent.parent
    if not parent.is_dir():
        raise ValueError("请选择有效的文件夹。")
    free = shutil.disk_usage(parent).free
    if free < needed + 8 * _MB:
        raise ValueError(f"该磁盘剩余 {free / _MB:,.0f} MB，预计至少需要 {needed / _MB + 8:,.0f} MB。请减少所选项或更换磁盘。")
    folder.mkdir(parents=True, exist_ok=True)
    if folder.resolve() != folder:
        raise ValueError("导出目录已改变，请重新选择。")
    stamp = dt.datetime.now().strftime("备份导出_%Y%m%d_%H%M%S")
    for i in range(10000):
        target = folder / (stamp + (f"_{i}" if i else ""))
        try:
            target.mkdir()
            return target
        except FileExistsError:
            continue
    raise ValueError("无法创建独立的导出目录，请重新选择。")


def _is_heic(item):
    entry = item.get("entry")
    return entry and PurePosixPath(entry.path).suffix.lower() in _HEIC


def _space(items, with_motion, heic):
    total = 0
    for item in items:
        if item["category"] in _RECORDS:
            total += len(str(item.get("fields", {})).encode("utf8", "replace")) + 256
            continue
        e = item["entry"]
        convert = _is_heic(item) and heic != "original"
        if not convert or heic == "both":
            total += e.size
        if convert:
            pixels = (item.get("width") or 0) * (item.get("height") or 0)
            total += max(e.size, min(pixels // 2, 64 * _MB))
        if with_motion and item.get("motion"):
            total += item["motion"].size
        total += 4096
    return total


def _month(seconds):
    try:
        if seconds and seconds > 0:
            return dt.datetime.fromtimestamp(seconds).strftime("%Y-%m")
    except (OSError, OverflowError, TypeError, ValueError):
        pass
    return "日期未知"


def _numbered_names(folder, stem, extensions):
    """Keep matching stems for originals, copies and motion companions."""
    max_length = 247 - _units(folder) - max(map(_units, extensions)) - 9
    if max_length < 12:
        raise ValueError("目标路径过长。")
    stem = _safe(stem, min(128, max_length))
    for number in range(100000):
        prefix = stem + (f" ({number})" if number else "")
        paths = [folder / (prefix + ext) for ext in extensions]
        if not any(os.path.lexists(p) for p in paths):
            return paths
    raise ValueError("重名文件过多。")


def _targets(root, item, layout, heic, with_motion):
    entry = item["entry"]
    android = PurePosixPath(str(entry.path).replace("\\", "/"))
    base = root / LABELS.get(item["category"], "其他")
    name = item.get("name") or android.name
    parts = []
    if layout == "original":
        parts = [entry.module] + [p for p in android.parts[:-1] if p not in ("/", "//", ".", "..")]
        name = android.name
    elif layout == "album":
        parts = [item.get("album") or entry.module or "未分类"]
    elif layout == "month":
        parts = [_month(item.get("date"))]
    folder = base
    for part in parts:
        folder /= _safe(part, 68)
    if _units(folder) > 197:
        # A deep mobile sandbox cannot always be represented in Win32 paths.
        key = hashlib.sha256(str(folder).encode("utf-8")).hexdigest()[:10]
        folder = base / ("长路径_" + key) if _units(base) < 180 else base
    _prepare_dir(folder, root)
    safe = _safe(name, 230)
    stem = PurePosixPath(safe).stem
    suffix = PurePosixPath(safe).suffix
    if android.suffix and (not suffix or suffix.lower() != android.suffix.lower()):
        suffix = android.suffix
    suffix = "." + _safe(suffix[1:], 18) if suffix else ""
    tasks = []
    if not _is_heic(item) or heic != "jpeg":
        tasks.append(("original", suffix, entry))
    if _is_heic(item) and heic in ("jpeg", "both"):
        tasks.append(("jpeg", ".jpg", entry))
    if with_motion and item.get("motion"):
        motion = item["motion"]
        ext = PurePosixPath(motion.path).suffix.lower()
        tasks.append(("motion", ext if ext in (".mp4", ".mov", ".m4v") else ".mp4", motion))
    paths = _numbered_names(folder, stem, [ext for _, ext, _ in tasks])
    return [(kind, src, path) for (kind, _, src), path in zip(tasks, paths)]


def _check(cancel):
    if cancel is not None and cancel.is_set():
        raise InterruptedError()


def _publish(temp, dest):
    if os.name == "nt":
        os.rename(temp, dest)
    else:
        os.link(temp, dest)


def _jpeg(arc, entry, dest, cancel):
    from PIL import Image, ImageOps
    import pillow_heif
    pillow_heif.register_heif_opener()
    base = arc.read(entry)
    _check(cancel)
    with Image.open(io.BytesIO(base)) as im:
        if im.width * im.height > 100_000_000:
            raise ValueError("照片过大，请改为导出原图。")
        pic = ImageOps.exif_transpose(im)
        if pic.mode != "RGB":
            pic = pic.convert("RGB")
        exif = pic.getexif()
        if exif:
            exif[274] = 1
        _check(cancel)
        fd, name = tempfile.mkstemp(dir=dest.parent, suffix=".partial", prefix=".hmos-")
        tmp = Path(name)
        try:
            with os.fdopen(fd, "wb") as stream:
                try:
                    pic.save(stream, format="JPEG", quality=94, exif=exif.tobytes() if exif else b"",
                             icc_profile=pic.info.get("icc_profile"))
                except (ValueError, OverflowError, TypeError):
                    stream.seek(0)
                    stream.truncate()
                    pic.save(stream, format="JPEG", quality=94)
            _check(cancel)
            if 0 < entry.mtime < 4102444800:
                os.utime(tmp, (entry.mtime, entry.mtime))
            _publish(tmp, dest)
        finally:
            tmp.unlink(missing_ok=True)


def _csv(group, root, category, cancel):
    from records import export_records
    dest = root / (LABELS[category] + ".csv")
    with tempfile.TemporaryDirectory(dir=root, prefix=".csv-") as folder:
        temp = Path(folder) / dest.name
        export_records(group, temp)
        _check(cancel)
        _publish(temp, dest)


def _explain(exc):
    if isinstance(exc, PermissionError):
        return "目标目录无法写入，或文件已被占用"
    if isinstance(exc, FileExistsError):
        return "目标文件已存在，未覆盖"
    if isinstance(exc, FileNotFoundError):
        return "源文件或目标目录已不存在"
    if getattr(exc, "errno", None) == errno.ENOSPC or getattr(exc, "winerror", None) == 112:
        return "目标磁盘空间不足"
    if isinstance(exc, MemoryError):
        return "内存不足，请分批导出"
    if type(exc).__name__ in ("ArchiveError", "InvalidTag"):
        return "备份读取或完整性校验失败"
    if isinstance(exc, OSError):
        return "无法读取、转换或写入文件"
    return "导出失败，请检查备份、文件格式及目标路径"


def export_items(arc, items: list[dict], destination: Path, options: dict, progress, cancel) -> dict:
    """Export the selected items. Do not overwrite. Only report committed files."""
    if not items:
        raise ValueError("请先选择需要导出的项目。")
    layout = options.get("layout", "album")
    heic = options.get("heic", "original")
    with_motion = bool(options.get("motion", True))
    if layout not in ("album", "month", "flat", "original") or heic not in ("original", "both", "jpeg"):
        raise ValueError("导出选项无效。")
    result = {"path": "", "success": 0, "failed": 0, "cancelled": False, "files": 0}
    if cancel is not None and cancel.is_set():
        result["cancelled"] = True
        return result
    root = _destination(destination, arc.root, _space(items, with_motion, heic))
    result["path"] = str(root)
    groups = defaultdict(list)
    files = []
    for item in items:
        if item["category"] in _RECORDS:
            groups[item["category"]].append(item)
        else:
            files.append(item)
    files.sort(key=lambda r: (r["entry"].module, r["entry"].volume, r["entry"].offset))
    total = len(items)
    failures = []

    def report(message):
        if progress:
            progress(result["success"] + result["failed"], total, message)

    try:
        report("正在准备导出")
        for category, group in groups.items():
            _check(cancel)
            try:
                _csv(group, root, category, cancel)
            except InterruptedError:
                raise
            except Exception as exc:
                result["failed"] += len(group)
                failures.append(f"{LABELS[category]}（{len(group)} 条）　{_explain(exc)}")
            else:
                result["success"] += len(group)
                result["files"] += 1
            report("正在导出" + LABELS[category])
        for item in files:
            _check(cancel)
            label = _safe(item.get("name"), 100)
            task = "原文件"
            try:
                jobs = _targets(root, item, layout, heic, with_motion)
                for kind, entry, path in jobs:
                    _check(cancel)
                    task = {"original": "原文件", "jpeg": "JPEG 副本", "motion": "动态视频"}[kind]
                    if kind == "jpeg":
                        _jpeg(arc, entry, path, cancel)
                    else:
                        arc.write(entry, path, cancel=cancel)
                    result["files"] += 1
            except InterruptedError:
                raise
            except Exception as exc:
                result["failed"] += 1
                failures.append(f"{label}（{task}）　{_explain(exc)}")
            else:
                result["success"] += 1
            report("正在导出 " + label)
    except InterruptedError:
        result["cancelled"] = True
    if failures:
        try:
            with (root / "导出失败记录.txt").open("x", encoding="utf-8-sig") as log:
                log.write("以下项目未完整导出。已成功写出的文件仍保留在本次目录中。\n\n")
                log.write("\n".join(failures) + "\n")
        except OSError:
            result["log_failed"] = True
    return result
