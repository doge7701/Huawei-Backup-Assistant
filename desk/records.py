"""Local readers for supported HarmonyOS message, call and address-book tables.

All SQLite accesses use short-lived per-database copies, never the source.
Field conventions for SMS and calls are based on harmony-android-migrate (MIT).
"""
from __future__ import annotations

from collections import defaultdict
from contextlib import closing
import csv
from datetime import datetime
from pathlib import Path, PurePosixPath
import sqlite3
from tempfile import TemporaryDirectory
import time
import unicodedata


def _str(v):
    if v is None or isinstance(v, bytes):
        return ""
    return str(v).replace("\x00", "")


def _int(v, fallback=0):
    try:
        return int(v)
    except (TypeError, ValueError, OverflowError):
        return fallback


def _seconds(v):
    n = _int(v)
    if n >= 100_000_000_000_000:
        n //= 1_000_000
    elif n >= 100_000_000_000:
        n //= 1000
    return n if 0 < n < 253402300799 else 0


def _time(v):
    try:
        return datetime.fromtimestamp(v).strftime("%Y-%m-%d %H:%M:%S") if v else ""
    except (OverflowError, OSError, ValueError):
        return ""


def _yes(v):
    return {0: "否", 1: "是"}.get(_int(v, -1), "")


def _slot(v):
    n = _int(v, -1)
    return f"SIM {n+1}" if n in (0, 1, 2, 3) else _str(v)


def _record(cat, name, summary, date, album, values):
    return {
        "category": cat, "name": name, "summary": summary, "date": date,
        "album": album, "fields": {k: _str(v) for k, v in values.items()},
    }


def _select(c, table, required, optional=""):
    # Only hard-coded table and projection names enter SQL.
    kind = c.execute("SELECT type FROM sqlite_schema WHERE name=?", (table,)).fetchone()
    if not kind or kind[0] != "table":
        return
    cols = {row[1] for row in c.execute(f'PRAGMA table_info("{table}")')}
    proj = required.split()
    if not cols.issuperset(proj):
        return
    proj.extend(s for s in optional.split() if s in cols)
    sql = ",".join(f'"{name}"' for name in proj)
    for row in c.execute(f'SELECT {sql} FROM "{table}"'):
        yield dict(row)


def _messages(c):
    out = []
    rows = _select(c, "sms_mms_info",
                   "sender_number receiver_number start_time msg_content is_sender msg_type",
                   "msg_id msg_title slot_id msg_state is_read is_lock is_collect rcs_id delete_time is_blocked")
    for r in rows:
        incoming = _int(r["is_sender"], -1)
        sender, receiver = _str(r["sender_number"]), _str(r["receiver_number"])
        addr = (sender if incoming == 1 else receiver) or sender or receiver
        direction = {1: "接收", 0: "发送"}.get(incoming, "方向未知")
        mode = _int(r["msg_type"], -1)
        form = "RCS" if _int(r.get("rcs_id")) > 0 else {0: "短信", 1: "彩信"}.get(mode, "其他信息")
        failed = form == "短信" and incoming == 0 and _int(r.get("msg_state")) == 2
        album = form if form != "短信" else ("发送失败" if failed else direction)
        if _int(r.get("delete_time")) > 0:
            album = "已删除"
        elif _int(r.get("is_blocked")) == 1:
            album = "已拦截"
        stamp = _seconds(r["start_time"])
        text = _str(r["msg_content"])
        title = _str(r.get("msg_title"))
        fields = {"时间": _time(stamp), "类型": form, "方向": direction, "分组": album,
                  "对方号码": addr, "主题": title, "正文": text, "已读": _yes(r.get("is_read")),
                  "收藏": _yes(r.get("is_collect")), "卡槽": _slot(r.get("slot_id")),
                  "状态码": r.get("msg_state"), "记录编号": r.get("msg_id")}
        out.append(_record("sms", addr or "未知号码", text or title or f"［{form}］", stamp, album, fields))
    if out:
        return out
    for r in _select(c, "sms_tb", "address date type body", "read sub_id subject"):
        group = {1: "接收", 2: "发送", 3: "草稿", 4: "待发", 5: "发送失败", 6: "排队中"}.get(_int(r["type"]), "其他")
        stamp, addr, text = _seconds(r["date"]), _str(r["address"]), _str(r["body"])
        fields = {"时间": _time(stamp), "类型": "短信", "分组": group, "对方号码": addr,
                  "主题": r.get("subject"), "正文": text, "已读": _yes(r.get("read")),
                  "卡槽": _slot(r.get("sub_id"))}
        out.append(_record("sms", addr or "未知号码", text, stamp, group, fields))
    return out


def _calls(c):
    out = []
    native = _select(c, "calllog", "phone_number call_direction answer_state talk_duration begin_time",
                     "end_time create_time display_name slot_id number_location id is_block")
    for r in native:
        direction, answer = _int(r["call_direction"], -1), _int(r["answer_state"], -1)
        if direction == 1:
            group = "去电"
        elif direction == 0:
            group = {0: "未接", 1: "来电", 2: "已拒接", 4: "来电", 6: "已拦截"}.get(answer, "其他来电")
        else:
            group = "其他"
        if _int(r.get("is_block")) == 1:
            group = "已拦截"
        stamp = _seconds(r["begin_time"]) or _seconds(r.get("end_time")) or _seconds(r.get("create_time"))
        tel, name = _str(r["phone_number"]), _str(r.get("display_name"))
        duration = max(0, _int(r["talk_duration"]))
        fields = {"时间": _time(stamp), "类型": group, "姓名": name, "号码": tel,
                  "时长（秒）": duration, "归属地": r.get("number_location"),
                  "卡槽": _slot(r.get("slot_id")), "接听状态码": r["answer_state"], "记录编号": r.get("id")}
        summary = (tel + " · " if name and tel and tel != name else "") + f"{group} · {duration // 60}:{duration % 60:02d}"
        out.append(_record("call", name or tel or "未知号码", summary, stamp, group, fields))
    if out:
        return out
    for r in _select(c, "calls_tb", "number date type duration", "subscription_id geocoded_location"):
        group = {1: "来电", 2: "去电", 3: "未接", 4: "语音信箱", 5: "已拒接", 6: "已拦截"}.get(_int(r["type"]), "其他")
        stamp, tel, duration = _seconds(r["date"]), _str(r["number"]), max(0, _int(r["duration"]))
        fields = {"时间": _time(stamp), "类型": group, "号码": tel, "时长（秒）": duration,
                  "归属地": r.get("geocoded_location"), "卡槽": _slot(r.get("subscription_id"))}
        out.append(_record("call", tel or "未知号码", f"{group} · {duration // 60}:{duration % 60:02d}", stamp, group, fields))
    return out


def _contacts(c):
    # Multiple synchronized raw contacts can correspond to one visible person.
    merged = {r["id"]: r for r in _select(c, "contact", "id",
              "name_raw_contact_id contact_last_updated_timestamp company position")}
    grouped, owners, detail = defaultdict(list), {}, defaultdict(lambda: defaultdict(list))
    for r in _select(c, "raw_contact", "id contact_id", "is_deleted display_name favorite company position create_time"):
        if _int(r.get("is_deleted")):
            continue
        key = r["contact_id"] if r["contact_id"] in merged else ("raw", r["id"])
        owners[r["id"]] = key
        grouped[key].append(r)
    types = {r["id"]: _str(r["content_type"]).lower() for r in _select(c, "contact_type", "id content_type")}
    for r in _select(c, "contact_data", "type_id raw_contact_id detail_info", "format_phone_number"):
        owner = owners.get(r["raw_contact_id"])
        if owner is None:
            continue
        typ = types.get(r["type_id"])
        val = _str(r["detail_info"]) or (_str(r.get("format_phone_number")) if typ == "phone" else "")
        if typ and val and val not in detail[owner][typ]:
            detail[owner][typ].append(val)
    result = []
    for key, group in grouped.items():
        m = merged.get(key, {})
        order = sorted(group, key=lambda r: r["id"] != m.get("name_raw_contact_id"))
        info = detail[key]
        def first(col):
            return next((_str(it.get(col)) for it in order if it.get(col)), "")
        def allof(field):
            return "；".join(info[field])
        name = first("display_name") or next(iter(info["name"]), "")
        phones, emails = allof("phone"), allof("email")
        company = _str(m.get("company")) or first("company") or allof("organization")
        album = "星标联系人" if any(_int(r.get("favorite")) for r in order) else "联系人"
        stamp = _seconds(m.get("contact_last_updated_timestamp")) or _seconds(first("create_time"))
        fields = {"姓名": name, "电话": phones, "电子邮件": emails, "公司": company,
                  "职位": _str(m.get("position")) or first("position"), "昵称": allof("nickname"),
                  "地址": allof("postal_address"), "备注": allof("note"), "网址": allof("website"),
                  "分组": album, "更新时间": _time(stamp)}
        result.append(_record("contact", name or phones or emails or "未命名联系人",
                              phones or emails or company or "未填写号码", stamp, album, fields))
    return result


def record_catalog(arc, module: str, entries: list, scratch: Path) -> list[dict]:
    """Return one decoded row per record; never aggregate duplicate SQLite snapshots."""
    if module == "com.ohos.telephonydataability":
        jobs = [(_messages, ["sms_mms.db", "sms.db"])]
    elif module == "com.ohos.contactsdataability":
        jobs = [(_contacts, ["contacts.db", "contacts_new.db"]), (_calls, ["calls.db", "callslog.db"])]
    else:
        return []
    files = {e.path: e for e in entries if e.size > 0}
    out = []
    for parser, names in jobs:
        candidates = [p for p in files if PurePosixPath(p).name in names and "softdeleterdb" not in p.casefold()]
        candidates.sort(key=lambda p: (names.index(PurePosixPath(p).name),
                                       "/rdb/" not in p, "/database/" not in p, p))
        for key in candidates:
            main = files[key]
            if main.size > 256 * 1024**2:
                continue
            with TemporaryDirectory(prefix="records_", dir=scratch) as td:
                db = Path(td) / "records.db"
                db.write_bytes(arc.read(main))
                wal = files.get(key + "-wal")
                if wal and wal.size <= 256 * 1024**2:
                    db.with_name(db.name + "-wal").write_bytes(arc.read(wal))
                try:
                    with closing(sqlite3.connect(db, timeout=0.5)) as c:
                        c.row_factory = sqlite3.Row
                        c.text_factory = lambda b: b.decode("utf-8", "replace")
                        c.execute("PRAGMA trusted_schema=OFF")
                        c.execute("PRAGMA query_only=ON")
                        c.execute("PRAGMA temp_store=MEMORY")
                        started = time.monotonic()
                        c.set_progress_handler(lambda: int(time.monotonic() - started > 30), 10000)
                        results = parser(c)
                except sqlite3.DatabaseError:
                    continue
            if results:
                out.extend(results)
                break
    return out


def _cell(value):
    # Only prefix dangerous cells; preserve the remaining characters and newlines.
    s = _str(value)
    i = 0
    while i < len(s) and (s[i].isspace() or unicodedata.category(s[i]) in ("Cf", "Cc")):
        i += 1
    if s[:1] in ("\t", "\r", "\n") or s[i:i+1] in ("=", "+", "-", "@", "＝", "＋", "－", "＠"):
        return "'" + s
    return s


def export_records(records: list[dict], dest: Path):
    """Create a new UTF-8 BOM CSV. Never replace a user's existing file."""
    if not records:
        raise ValueError("未选择任何记录。")
    keys = list(dict.fromkeys(k for r in records for k in r["fields"]))
    dest = Path(dest)
    stream = dest.open("x", encoding="utf-8-sig", newline="")
    try:
        with stream:
            writer = csv.writer(stream, quoting=csv.QUOTE_ALL)
            writer.writerow([_cell(k) for k in keys])
            for r in records:
                writer.writerow([_cell(r["fields"].get(k, "")) for k in keys])
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
