"""Local, read-only media previews for the authenticated archive.

All public image results are metadata-free JPEGs. Playable files live in the
session scratch directory. The owner releases them on preview/session close.
"""
from __future__ import annotations

import io
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time
import warnings

from PIL import Image, ImageOps, TiffImagePlugin
import pillow_heif

pillow_heif.options.DECODE_THREADS = 2
pillow_heif.options.AUX_IMAGES = False
pillow_heif.options.DEPTH_IMAGES = False
pillow_heif.options.THUMBNAILS = False
pillow_heif.register_heif_opener()

_MIB = 1 << 20
_IMAGE_LIMIT = 100 * _MIB
_PIXEL_LIMIT = 90_000_000
_IMAGE_POOL = threading.BoundedSemaphore(3)
_MOVIE_POOL = threading.BoundedSemaphore(1)
_IMAGES = {".jpg", ".jpeg", ".jpe", ".png", ".gif", ".bmp", ".tif", ".tiff",
           ".webp", ".heic", ".heif", ".hif", ".avif", ".dng", ".jfif", ".ico"}
_AUDIO = {".aac", ".wav", ".mp3", ".m4a", ".flac", ".amr", ".ogg",
          ".oga", ".opus", ".wma", ".awb", ".ac3", ".caf"}
_VIDEO = {".mp4", ".mov", ".mkv", ".webm", ".3gp", ".3gpp", ".m4v", ".avi",
          ".mpeg", ".mpg", ".ts", ".m2ts", ".wmv", ".flv", ".3g2"}
_DEMUX = ("mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,mpeg,mpegts,flv,asf,"
          "wav,mp3,flac,ogg,amr,amrnb,amrwb,aac,ac3,caf")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _check(cancel):
    if cancel is not None and cancel.is_set():
        raise InterruptedError("已取消预览")


def _usable(data):
    if data is None or len(data) < 8:
        raise ValueError("图片数据不完整。")
    return data


def _orient(im, value):
    op = {2: Image.Transpose.FLIP_LEFT_RIGHT, 3: Image.Transpose.ROTATE_180,
          4: Image.Transpose.FLIP_TOP_BOTTOM, 5: Image.Transpose.TRANSPOSE,
          6: Image.Transpose.ROTATE_270, 7: Image.Transpose.TRANSVERSE,
          8: Image.Transpose.ROTATE_90}.get(value)
    return im.transpose(op) if op is not None else im


def _dng(data):
    """Embedded JPEG first. Otherwise render a simple 2x2 CFA contact image.

    This fallback handles uncompressed 16-bit, one-sample strip DNG images.
    It uses the camera's black level, white level and neutral balance. It is a
    viewing approximation, not a RAW development pipeline or export format.
    """
    stream = io.BytesIO(data)
    head = stream.read(8)
    directory = TiffImagePlugin.ImageFileDirectory_v2(head)
    stream.seek(directory.next)
    directory.load(stream)
    orient = directory.get(274, 1)
    pos = data.find(b'\xff\xd8\xff')
    best = None
    for _ in range(8):
        if pos < 0:
            break
        stop = data.find(b'\xff\xd9', pos + 3)
        if stop < 0:
            break
        try:
            with Image.open(io.BytesIO(data[pos:stop + 2]), formats=["JPEG"]) as candidate:
                if candidate.width * candidate.height < _PIXEL_LIMIT and (
                    best is None or candidate.width * candidate.height > best.width * best.height
                ):
                    candidate.load()
                    best = _orient(candidate.copy(), candidate.getexif().get(274, orient))
        except (OSError, ValueError, SyntaxError):
            pass
        pos = data.find(b'\xff\xd8\xff', pos + 3)
    width, height = int(directory.get(256, 0)), int(directory.get(257, 0))
    cfa = list(directory.get(33422, b""))
    bits = directory.get(258, (0,))
    bits = bits[0] if isinstance(bits, tuple) else bits
    can_render = (
        directory.get(259, 1) == 1 and directory.get(277, 1) == 1
        and sorted(cfa) == [0, 1, 1, 2] and bits == 16
        and 4 <= width <= 20000 and 4 <= height <= 20000
        and width * height <= 32_000_000 and width % 2 == height % 2 == 0
    )
    if best is not None and (not can_render or max(best.size) >= 1280):
        return best
    if not can_render:
        raise ValueError("此 DNG 没有可读取的内嵌预览。请导出原片查看。")
    offsets, counts = directory.get(273, ()), directory.get(279, ())
    if not isinstance(offsets, tuple):
        offsets = (offsets,)
    if not isinstance(counts, tuple):
        counts = (counts,)
    if len(offsets) != len(counts) or len(offsets) > 32768 or sum(counts) != width * height * 2:
        raise ValueError("DNG 数据块无效。")
    raw = b''.join(data[o:o+n] for o, n in zip(offsets, counts))
    mode = "I;16" if head[:2] == b"II" else "I;16B"
    sensor = Image.frombytes(mode, (width, height), raw)
    black = directory.get(50714, 0)
    black = float(black[0] if isinstance(black, tuple) else black)
    white = directory.get(50717, 65535)
    white = float(white[0] if isinstance(white, tuple) else white)
    neutral = directory.get(50728, (1, 1, 1))
    chans = [[], [], []]
    for i, col in enumerate(cfa):
        x, y = (i % 2) - 1, (i // 2) - 1
        samples = sensor.crop((x, y, width + x, height + y)).resize(
            (width // 2, height // 2), Image.Resampling.NEAREST
        ).convert('I')
        gain = 1.0 / max(1, (white - black) * float(neutral[col]))
        table = [round(255 * min(1., max(0., (v - black) * gain)) ** (1 / 2.2))
                 for v in range(65536)]
        chans[col].append(samples.point(table, mode='L'))
    rgb = Image.merge('RGB', (chans[0][0], Image.blend(*chans[1], 0.5), chans[2][0]))
    return _orient(rgb, orient)


def _decode_image(data, ext, thumb):
    data = _usable(data)
    if ext == ".dng":
        im = _dng(data)
        orientation = 1
    else:
        im = Image.open(io.BytesIO(data), formats=[
            'JPEG', 'PNG', 'WEBP', 'GIF', 'BMP', 'TIFF', 'HEIF', 'AVIF', 'ICO'
        ])
        try:
            orientation = im.getexif().get(274, 1)
        except (OSError, SyntaxError, ValueError):
            orientation = 1
    with im:
        width, height = im.size
        if width * height > _PIXEL_LIMIT or max(width, height) > 65000:
            raise ValueError("图片分辨率过高，请导出原件查看。")
        if thumb:
            # Keep a useful crop in square grid cells even for long screenshots.
            short = min(width, height)
            if im.format in ("JPEG", "MPO"):
                im.draft('RGB', (336, 336))
            if max(width, height) > short * 1.75:
                w, h = im.size
                side = min(w, h)
                x, y = (w - side) // 2, (h - side) // 2
                im = im.crop((x, y, x + side, y + side))
            target = 336
        elif max(width, height) > min(width, height) * 3:
            # Keep enough width for text in the full-screen viewer.
            target = min(20000, max(3200, int(1100 * max(width, height) / min(width, height))))
        else:
            target = 3072
        im.thumbnail((target, target), Image.Resampling.LANCZOS, reducing_gap=2)
        im = _orient(im, orientation)
        if "A" in im.getbands() or "transparency" in im.info:
            front = im.convert('RGBA')
            back = Image.new('RGB', im.size, '#f4f6fa')
            back.paste(front, mask=front.getchannel('A'))
            im = back
        elif im.mode != 'RGB':
            im = im.convert('RGB')
        out = io.BytesIO()
        im.save(out, 'JPEG', quality=83 if thumb else 92)
        return out.getvalue()


def preview_image(arc, item: dict, thumb: bool) -> bytes:
    """Decode only the requested entry. No unverified data is shown or saved."""
    src, cover = item.get("entry"), item.get("thumb")
    if src is None:
        raise ValueError("此记录没有图片文件。")
    tries = [cover, src] if thumb else [src, cover]
    with _IMAGE_POOL, warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="Corrupt EXIF data.*")
        for entry in tries:
            if entry is None or not (0 < entry.size <= _IMAGE_LIMIT):
                continue
            ext = Path(entry.path).suffix.lower()
            if entry is src and ext not in _IMAGES:
                ext = Path(item.get('name', '')).suffix.lower()
                if ext not in _IMAGES:
                    continue
            data = arc.read(entry)
            try:
                return _decode_image(data, ext, thumb)
            except (OSError, ValueError, SyntaxError, RuntimeError, KeyError, TypeError, Image.DecompressionBombError):
                ffmpeg = shutil.which('ffmpeg')
                if data[:3] == b'\xff\xd8\xff' and ffmpeg and len(data) <= 24 * _MIB:
                    # A few device files contain several JPEG/EXIF segments.
                    try:
                        proc = subprocess.run([
                            ffmpeg, '-hide_banner', '-loglevel', 'error',
                            '-protocol_whitelist', 'pipe', '-threads', '1',
                            '-f', 'mjpeg', '-i', 'pipe:0', '-frames:v', '1',
                            '-vf', "scale='min(iw,3072)':-2", '-c:v', 'mjpeg',
                            '-threads', '1', '-q:v', '2', '-f', 'image2pipe', 'pipe:1'
                        ], input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            timeout=12, creationflags=_NO_WINDOW, check=True)
                        return _decode_image(proc.stdout, '.jpg', thumb)
                    except (subprocess.SubprocessError, OSError, ValueError):
                        pass
    raise ValueError("没有可用的图片预览，请导出原件查看。")


def _run(cmd, cancel, seconds=60, capture=False):
    _check(cancel)
    deadline = time.monotonic() + seconds
    with subprocess.Popen(
        cmd, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, creationflags=_NO_WINDOW
    ) as proc:
        try:
            while True:
                _check(cancel)
                if time.monotonic() > deadline:
                    raise TimeoutError("媒体预览耗时过长，请导出原件查看。")
                try:
                    data, _ = proc.communicate(timeout=0.25)
                    break
                except subprocess.TimeoutExpired:
                    continue
            if proc.returncode:
                raise ValueError("媒体格式暂不支持，请导出原件查看。")
            return data
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()


def _probe(tool, file, cancel):
    info = json.loads(_run([
        tool, '-hide_banner', '-loglevel', 'error', '-protocol_whitelist', 'file',
        '-format_whitelist', _DEMUX, '-show_entries',
        'stream=codec_type,codec_name,pix_fmt,width,height,color_transfer:stream_disposition=attached_pic:format=duration',
        '-of', 'json', str(file)
    ], cancel, 18, True))
    streams = info.get('streams', [])
    video = next((s for s in streams if s.get('codec_type') == 'video'
                  and not s.get('disposition', {}).get('attached_pic')), None)
    audio = next((s for s in streams if s.get('codec_type') == 'audio'), None)
    if not video and not audio:
        raise ValueError("文件中没有找到可播放的音频或视频。")
    return video, audio, float(info.get('format', {}).get('duration', 0) or 0)


def playable(arc, entry, scratch: Path, cancel=None) -> Path:
    """Stage one authenticated local media file. No server or network required."""
    _check(cancel)
    suffix = Path(entry.path).suffix.lower()
    if suffix not in _VIDEO | _AUDIO:
        raise ValueError("该格式暂不支持播放。")
    if not 0 < entry.size <= 1536 * _MIB:
        raise ValueError("媒体文件为空或超过 1.5 GB 预览上限，请导出原件查看。")
    scratch = Path(scratch).resolve()
    scratch.mkdir(parents=True, exist_ok=True)
    while not _MOVIE_POOL.acquire(timeout=0.2):
        _check(cancel)
    tmp = None
    keep = False
    try:
        _check(cancel)
        if shutil.disk_usage(scratch).free < entry.size + 384 * _MIB:
            raise OSError("临时空间不足，请导出到其他磁盘查看。")
        tmp = Path(tempfile.mkdtemp(prefix="media-", dir=scratch))
        src = tmp / ('source' + suffix)
        arc.write(entry, src, cancel=cancel)
        _check(cancel)
        if src.stat().st_size != entry.size:
            raise OSError("媒体文件长度不一致。")
        probe = shutil.which('ffprobe')
        ffmpeg = shutil.which('ffmpeg')
        if not (probe and ffmpeg):
            keep = True
            return src
        v, a, seconds = _probe(probe, src, cancel)
        compatible_v = (not v or v.get('codec_name') == 'h264'
                        and v.get('pix_fmt') in ('yuv420p', 'yuvj420p'))
        compatible_a = not a or a.get('codec_name') == 'aac'
        if (v and compatible_v and compatible_a and suffix in ('.mp4', '.m4v')) or (
            not v and suffix in ('.mp3', '.m4a', '.wav', '.aac', '.flac', '.ogg', '.opus')
            and a and a.get('codec_name') in ('mp3', 'aac', 'pcm_s16le', 'flac', 'opus', 'vorbis')
        ):
            keep = True
            return src
        if v and not compatible_v and seconds > 600:
            raise ValueError("此视频转码耗时较长，请导出原件播放。")
        space = min(768 * _MIB, shutil.disk_usage(scratch).free - 256 * _MIB)
        if space < 48 * _MIB:
            raise OSError("转码临时空间不足，请导出原件播放。")
        dst = tmp / ('player.mp4' if v else 'player.m4a')
        args = [ffmpeg, '-n', '-nostdin', '-v', 'error', '-protocol_whitelist', 'file',
                '-format_whitelist', _DEMUX, '-filter_threads', '2', '-threads', '2',
                '-i', str(src), '-map_metadata', '-1', '-map_chapters', '-1', '-sn', '-dn']
        if v:
            args.extend(['-map', '0:V:0'])
            if compatible_v:
                args.extend(['-c:v', 'copy'])
            else:
                vf = "scale='min(1920,iw)':'min(1920,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2,format=yuv420p"
                if v.get('color_transfer') in ('smpte2084', 'arib-std-b67'):
                    vf = 'zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=mobius:desat=2,zscale=t=bt709:m=bt709:r=tv,' + vf
                args.extend(['-vf', vf, '-c:v', 'libx264', '-preset', 'veryfast',
                             '-crf', '21', '-threads:v', '3', '-pix_fmt', 'yuv420p'])
        if a:
            args.extend(['-map', '0:a:0'])
            args.extend(['-c:a', 'copy'] if compatible_a else ['-c:a', 'aac', '-b:a', '160k'])
        args.extend(['-movflags', '+faststart', '-fs', str(space), str(dst)])
        _run(args, cancel, 180)
        nv, na, duration = _probe(probe, dst, cancel)
        if (bool(v) != bool(nv) or bool(a) != bool(na)
                or (seconds > 0 and abs(seconds - duration) > 1.0)
                or not math.isfinite(duration) or dst.stat().st_size >= space):
            raise ValueError("媒体转码未完成，请直接导出原件播放。")
        _check(cancel)
        src.unlink()
        keep = True
        return dst
    finally:
        if not keep and tmp is not None:
            shutil.rmtree(tmp, ignore_errors=True)
        _MOVIE_POOL.release()
