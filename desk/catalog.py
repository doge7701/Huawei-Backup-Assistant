"""Read the local HarmonyOS media catalogue. No writes to the source archive."""

from __future__ import annotations

import os
import re
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path, PurePosixPath

IMAGES = frozenset(
    ".jpg .jpeg .jpe .jfif .png .heic .heif .avif .webp .gif .bmp .dng .tif .tiff .raw".split()
)
VIDEOS = frozenset(".mp4 .mov .3gp .m4v .mkv .webm .avi .wmv .m2ts .ts .mpg .mpeg".split())
MOTION = (".mp4", ".mov", ".m4v")
# The file manager and the Photos database use two paths for the same library.
ROOTS = (
    "storage/media/local/files/",
    "storage/cloud/files/",
    "storage/media/0/local/files/",
    "storage/media/0/files/",
    "storage/emulated/0/",
)
PREVIEWS = ("lcd.jpg", "lcd.jpeg", "lcd.webp", "thm.jpg", "thm.jpeg", "thm.webp")
SMALL = ("thm.jpg", "thm.jpeg", "thm.webp", "lcd.jpg", "lcd.jpeg", "lcd.webp")
_ORIGINALS = ("photo/", "video/", "dcim/", "pictures/", "movies/", "download/")
_INVALID = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def _normal(value):
    """A comparison key only. This is never used to access a host path."""
    s = str(value or "").replace("\\", "/").strip("/")
    while s.startswith("./"):
        s = s[2:]
    for prefix in ROOTS:
        if s.startswith(prefix):
            return s[len(prefix):]
    return s


def _integer(x):
    try:
        return int(x or 0)
    except (ValueError, OverflowError, TypeError):
        return 0


def _seconds(x):
    t = _integer(x)
    while t > 32_503_680_000:  # Unix seconds for 3000-01-01
        t //= 1000
    return max(0, t)


def _name(x, default):
    s = _INVALID.sub("_", str(x or "")).strip(" .")
    return s or default


def _write_copy(arc, entry, path):
    # Use the streaming API for the potentially large central media database.
    if callable(getattr(arc, "write", None)):
        arc.write(entry, path)
    else:
        with path.open("xb") as fp:
            fp.write(arc.read(entry))


def _query(dbpath):
    # Scratch is a private, disposable copy. Keep WAL support, but never execute
    # SQL from the backup or open a database in the original backup directory.
    with closing(sqlite3.connect(dbpath.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA temp_store=MEMORY")
        db.text_factory = lambda b: b.decode("utf-8", "replace")
        db.row_factory = sqlite3.Row
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 32 * 1024**2)
        tables = {r[0].lower() for r in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND lower(name) IN ('photos','photoalbum')"
        )}
        if "photos" not in tables:
            return []
        columns = {r[1].lower() for r in db.execute('PRAGMA table_info("Photos")')}
        if "data" not in columns:
            return []
        albums = {}
        if "photoalbum" in tables:
            album_cols = {r[1].lower() for r in db.execute('PRAGMA table_info("PhotoAlbum")')}
            if "album_id" in album_cols:
                fields = [k for k in ("album_id", "album_name", "lpath") if k in album_cols]
                for row in db.execute("SELECT " + ",".join(fields) + " FROM PhotoAlbum"):
                    a = dict(zip(fields, row))
                    albums[a["album_id"]] = a.get("album_name") or PurePosixPath(a.get("lpath") or "").name
        # Restrict to the columns that the UI needs, not EXIF blobs, coordinates
        # or unrelated user data. Names in the query are from this fixed allowlist.
        fields = [k for k in (
            "data", "display_name", "media_type", "date_taken", "date_added",
            "date_modified", "is_favorite", "date_trashed", "hidden",
            "owner_album_id", "width", "height", "relative_path", "orientation"
        ) if k in columns]
        query = "SELECT " + ",".join(fields) + " FROM Photos WHERE data IS NOT NULL"
        rows = []
        for item in db.execute(query):
            row = dict(zip(fields, item))
            row["album"] = albums.get(row.get("owner_album_id"))
            rows.append(row)
        return rows


def _database_rows(arc, files, scratch):
    db_keys = [k for k in files if k.rsplit("/", 1)[-1].lower() in
               ("media_library.db", "media_library_slave.db")]
    if not db_keys:
        return []
    db_keys.sort(key=lambda x: (
        not x.lower().endswith("media_library.db"),
        "/database/rdb/" not in x.lower(),
        -files[x].size,
    ))
    scratch = Path(scratch)
    scratch.mkdir(parents=True, exist_ok=True)
    for key in db_keys:
        with tempfile.TemporaryDirectory(prefix="gallery-", dir=scratch) as temp:
            target = Path(temp) / "media_library.db"
            _write_copy(arc, files[key], target)
            wal = files.get(key + "-wal")
            if wal is not None and wal.size:
                _write_copy(arc, wal, Path(temp) / "media_library.db-wal")
            try:
                rows = _query(target)
            except sqlite3.DatabaseError:
                # Unsupported, corrupt or unavailable schema. Files can still
                # be accessed independently as authenticated archive members.
                continue
            if rows:
                return rows
    return []


def _category(key, row):
    ext = os.path.splitext(key)[1].lower()
    mt = _integer(row.get("media_type"))
    if mt == 2 or ext in VIDEOS:
        return "video"
    if mt == 1 or ext in IMAGES:
        return "photo"
    return ""


def _catalog_name(row, key):
    orig = PurePosixPath(key)
    named = PurePosixPath(str(row.get("display_name") or "").replace("\\", "/")).name
    name = _name(named, orig.name)
    old_ext = orig.suffix
    if old_ext and PurePosixPath(name).suffix.lower() != old_ext.lower():
        name = PurePosixPath(name).stem + old_ext
    return name


def _fallback(files):
    """Ignore thumbnails, generated highlights and application cache folders."""
    keys = [k for k in files if k.lower().startswith(_ORIGINALS)
            and not any(part.startswith(".") for part in k.split("/"))
            and _category(k, {})]
    images = {os.path.splitext(k)[0] for k in keys if _category(k, {}) == "photo"}
    result = []
    for key in keys:
        stem, ext = os.path.splitext(key)
        if stem in images and ext.lower() in MOTION:
            continue
        d = PurePosixPath(key).parent.name
        if d.isdecimal() or d.lower() in ("photo", "video"):
            d = "未分类"
        result.append({"data": key, "album": d})
    return result


def _map_rows(rows, files):
    related, thumbs = {}, {}
    for k, entry in files.items():
        if k.startswith(".thumbs/"):
            stem, _, filename = k[8:].rpartition("/")
            if filename.lower() in PREVIEWS:
                thumbs.setdefault(stem, {})[filename.lower()] = entry
        else:
            stem, suffix = os.path.splitext(k)
            if suffix.lower() in MOTION:
                related.setdefault(stem, {})[suffix.lower()] = entry
    listed_videos = {_normal(row["data"]) for row in rows if _integer(row.get("media_type")) == 2}
    results = []
    seen = set()
    for row in rows:
        key = _normal(row["data"])
        if not key or key in seen:
            continue
        category = _category(key, row)
        if not category:
            continue
        name = _catalog_name(row, key)
        choices = thumbs.get(key, {})
        thumb = next((choices[n] for n in SMALL if n in choices), None)
        original = files.get(key)
        preview_only = original is None
        motion = None
        if original is None:
            original = next((choices[n] for n in PREVIEWS if n in choices), None)
            if original is None:
                continue
            name = PurePosixPath(name).stem + "_预览" + PurePosixPath(original.path).suffix.lower()
            category = "preview"
        elif category == "photo":
            pair = related.get(os.path.splitext(key)[0], {})
            motion = next((pair[ext] for ext in MOTION if ext in pair
                           and _normal(pair[ext].path) not in listed_videos), None)
        if _integer(row.get("date_trashed")) > 0:
            category = "trash"
        album = row.get("album") or PurePosixPath(row.get("relative_path") or "").name
        date = next((val for val in (
            _seconds(row.get("date_taken")), _seconds(row.get("date_added")),
            _seconds(row.get("date_modified")), _seconds(original.mtime)) if val), 0)
        seen.add(key)
        results.append({
            "entry": original, "name": name, "category": category,
            "album": _name(album, "未分类"), "date": date,
            "width": 0 if preview_only else max(0, _integer(row.get("width"))),
            "height": 0 if preview_only else max(0, _integer(row.get("height"))),
            "favorite": bool(_integer(row.get("is_favorite"))),
            "hidden": bool(_integer(row.get("hidden"))),
            "motion": motion, "thumb": thumb, "original_path": str(row["data"]),
            "preview_only": preview_only,
        })
    return results


def media_catalog(arc, entries: list, scratch: Path) -> list[dict]:
    """Map authenticated media entries to nonduplicated, display-ready assets."""
    files = {}
    for e in entries:
        if e.size > 0:
            files.setdefault(_normal(e.path), e)
    database = _database_rows(arc, files, scratch)
    rows = _map_rows(database, files) if database else []
    if not rows:
        rows = _map_rows(_fallback(files), files)
    rows.sort(key=lambda r: (-r["date"], r["name"].casefold()))
    return rows
