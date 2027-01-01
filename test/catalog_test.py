"""Synthetic media fixtures only. No device, user files or passwords."""
import dataclasses
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

W = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(W / "desk"))
from catalog import media_catalog


@dataclasses.dataclass
class Entry:
    path: str
    contents: bytes = b"synthetic"
    mtime: int = 1710673200

    @property
    def size(self):
        return len(self.contents)


class Archive:
    def write(self, e, p):
        with p.open("xb") as fp:
            fp.write(e.contents)


class ReadOnly:
    def read(self, e):
        return e.contents


class CatalogTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=W / "test",prefix="catalog-fixture-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.scratch = self.root / "scratch"
        self.scratch.mkdir()
        self.dbfile = self.root / "fixture.db"
        self.db = sqlite3.connect(self.dbfile)
        self.addCleanup(self.db.close)

    def mkdb(self):
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA wal_autocheckpoint=0")
        self.db.executescript("""
            CREATE TABLE Photos (data TEXT,display_name TEXT,media_type INTEGER,
              date_taken INTEGER, date_modified INTEGER, is_favorite INTEGER,
              date_trashed INTEGER, hidden INTEGER, owner_album_id INTEGER,
              width INTEGER,height INTEGER);
            CREATE TABLE PhotoAlbum(album_id INTEGER, album_name TEXT, lpath TEXT);
            INSERT INTO PhotoAlbum VALUES(42, '相机','DCIM/Camera');
            INSERT INTO PhotoAlbum VALUES(43, NULL,'Pictures/Screenshots');
        """)
        self.db.execute("PRAGMA wal_checkpoint(truncate)")
        prefix = "/storage/cloud/files/Photo/10/"
        rows = [
            ("img.heic","Camera.HEIC",1,1700000000123,0,1,0,0,42,3000,2000),
            ("empty.png","Screen.png",1,1600000000,0,0,0,0,43,800,1600),
            ("old.jpg","Abc.jpeg",1,1600000000,0,0,1111,1,42,800,1600),
            ("clip.mp4","Clip.mp4",2,1680000000000000,0,0,0,0,42,3000,2000),
            ("cloudonly.jpg","Cloud.jpg",1,0,0,0,0,0,42,3000,2000),
            ("img.heic","Dup.HEIC",1,0,0,0,0,0,42,3000,2000),
        ]
        self.db.executemany("INSERT INTO Photos VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                            [(prefix + name, *rest) for name,*rest in rows])
        self.db.commit()
        folder = "/data/storage/el2/database/rdb/media_library.db"
        return [Entry(folder,self.dbfile.read_bytes()),
                Entry(folder+"-wal",Path(str(self.dbfile)+"-wal").read_bytes())]

    def test_wal_pairing_and_preview(self):
        parts = self.mkdb()
        f = "/storage/media/local/files/"
        parts.extend(Entry(f+n) for n in (
            "Photo/10/img.heic", "Photo/10/img.mp4", "Photo/10/old.jpg",
            "Photo/10/clip.mp4", ".thumbs/Photo/10/empty.png/LCD.jpg",
            ".thumbs/Photo/10/empty.png/THM.jpg", ".thumbs/Photo/10/img.heic/THM.jpg",
            ".thumbs/Photo/10/img.heic/LCD.jpg", ".thumbs/Photo/10/clip.mp4/THM.jpg",
            ".editData/Photo/10/img.heic/source.mp4", "highlight/1.jpg"
        ))
        parts.append(Entry(f+"Photo/10/empty.png",b""))
        results = media_catalog(Archive(),parts,self.scratch)
        self.assertEqual(len(results),4)
        by_type={r["category"]:r for r in results}
        self.assertEqual(set(by_type),{"photo","trash","preview","video"})
        img=by_type["photo"]
        self.assertEqual((img["name"],img["album"],img["date"]),("Camera.HEIC","相机",1700000000))
        self.assertEqual(img["thumb"].path,f+".thumbs/Photo/10/img.heic/THM.jpg")
        self.assertTrue(img["favorite"])
        self.assertEqual(img["motion"].path,f+"Photo/10/img.mp4")
        self.assertTrue(by_type["trash"]["hidden"])
        self.assertEqual(by_type["trash"]["name"],"Abc.jpg")
        self.assertEqual(by_type["video"]["date"],1680000000)
        preview=by_type["preview"]
        self.assertEqual(preview["name"],"Screen_预览.jpg")
        self.assertTrue(preview["entry"].path.endswith("/LCD.jpg"))
        self.assertEqual(preview["album"],"Screenshots")
        self.assertFalse(list(self.scratch.iterdir()))

    def test_missing_or_invalid_db(self):
        files = [Entry("storage/media/local/files/"+name) for name in (
            "Photo/17/IMG_A.heic","Photo/17/IMG_A.mp4","DCIM/Camera/movie.mov",
            "Pictures/test.webp",".thumbs/Photo/17/IMG_A.heic/LCD.jpg",
            "highlight/package/synthetic.jpg","Photo/17/.hidden/test.jpg",
            ".editData/Photo/17/test.heic/source.jpg")]
        for add_db in (False,True):
            if add_db:
                files.append(Entry("/data/medialib/media_library.db",b"x" * 8192))
            results=media_catalog(ReadOnly(),files,self.scratch)
            self.assertEqual(len(results),3)
            self.assertEqual(sum(bool(r["motion"]) for r in results),1)
            self.assertEqual(sum(r["category"]=="video" for r in results),1)
            self.assertFalse(list(self.scratch.iterdir()))

    def test_narrow_schema_no_albums(self):
        self.db.execute("CREATE TABLE Photos(data TEXT, date_added INTEGER)")
        self.db.execute("INSERT INTO Photos VALUES('/storage/cloud/files/Photo/4/test.jpg',1600999000000)")
        self.db.commit()
        res=media_catalog(ReadOnly(),[Entry("/data/media_library.db",self.dbfile.read_bytes()),
                                     Entry("storage/media/local/files/Photo/4/test.jpg")],self.scratch)
        self.assertEqual(res[0]["date"],1600999000)
        self.assertEqual(res[0]["album"],"未分类")
        self.assertFalse(list(self.scratch.iterdir()))

    def test_auth_errors_propagate_and_cleanup(self):
        class Corrupt:
            def write(self,entry,path):
                path.write_bytes(b"partial")
                raise ValueError("unauthenticated")
        with self.assertRaisesRegex(ValueError,"unauthenticated"):
            media_catalog(Corrupt(),[Entry("/storage/media_library.db")],self.scratch)
        self.assertFalse(list(self.scratch.iterdir()))

if __name__=="__main__":
    unittest.main()
