"""Synthetic local tests for Archive. No user backup or credentials required."""
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import json
import os
from pathlib import Path
import secrets
import sys
import tarfile
import tempfile
import threading
import unittest

here = Path(__file__).resolve().parent
sys.path[:0] = [str(here.parent / 'lib'), str(here.parent / 'desk')]
from archive import Archive, ArchiveError
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def encode(b):
    return base64.b64encode(b).decode('ascii')


def derive(data, salt):
    return hashlib.pbkdf2_hmac('sha256', data, salt, 10000, 32)


class ReaderTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(dir=here, prefix='engine-fixture-')
        self.addCleanup(directory.cleanup)
        self.dest = Path(directory.name) / 'dst'
        self.source = Path(directory.name) / 'backup'
        self.folder = self.source / 'files' / 'SYSTEM' / 'test.app'
        self.folder.mkdir(parents=True)
        self.password = secrets.token_hex(16)
        self.master = secrets.token_bytes(32)
        salt = secrets.token_bytes(32)
        n = secrets.token_bytes(16)
        encrypted = AESGCM(derive(self.password.encode(), salt)).encrypt(n, self.master, None)
        mid = secrets.token_bytes(16)
        salt2 = secrets.token_bytes(32)
        meta = {'BackupFileTypeInfo': {
            'encryptionType': 2, 'backupSalt': encode(salt), 'backupIv': encode(n),
            'backupKey': encode(bytes.fromhex('0000000c0000001000000000') + n + encrypted)
        }}
        module = {'BackupFileModuleInfo': [
            {'moduleName': 'test.app', 'encryptionSalt': encode(salt2), 'encryptionIv': encode(mid)}
        ]}
        (self.source / 'info.json').write_text(json.dumps(meta))
        (self.folder / '.info.json').write_text(json.dumps(module))
        self.content = os.urandom(64*1024)
        container = io.BytesIO()
        with tarfile.open(mode='w:', fileobj=container) as tf:
            for path, data in [('/one/two/中文.bin', b'123'),('entry/second', b''),('/data/part:suffix/th',b'valid')]:
                member = tarfile.TarInfo(path)
                member.size = len(data)
                tf.addfile(member, io.BytesIO(data))
        tar = container.getvalue()
        records = [
            {'fileName': name, 'isBigFile': direct,
             'information': {'path': internal, 'stat': {'st_size': len(data), 'st_mtim': {'tv_sec': 1600000000}}}}
            for name, direct, internal, data in [
                ('object-1', True, '/data/ab.bin', self.content), ('part.0.tar', False, '/part.0.tar', tar)
            ]
        ]
        self.key = derive(self.master, salt2)
        for filename, data in [('manage.json', json.dumps(records).encode()), ('part.0.tar', tar), ('object-1', self.content)]:
            (self.folder / filename).write_bytes(AESGCM(self.key).encrypt(mid, data, None))
        self.arc = Archive(self.source, self.password)
        self.addCleanup(self.arc.close)

    def test_reject_wrong_password(self):
        with self.assertRaises(ArchiveError):
            Archive(self.source, self.password + 'not-it')

    def test_read_write_and_no_overwrite(self):
        self.assertEqual(self.arc.modules, ['test.app'])
        direct, = self.arc.direct_entries('test.app')
        self.assertEqual(self.arc.read(direct), self.content)
        seen = []
        entries = self.arc.entries('test.app', lambda d,t:seen.append((d,t)))
        self.assertEqual(seen, [(0,1),(1,1)])
        self.assertEqual([x.size for x in entries], [len(self.content),3,0,5])
        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(list(pool.map(self.arc.read, entries)), [self.content,b'123',b'',b'valid'])
        for i,e in enumerate(entries):
            dest = self.dest / (str(i)+'.bin')
            self.arc.write(e, dest)
            self.assertEqual(dest.read_bytes(), self.arc.read(e))
            with self.assertRaises(FileExistsError):
                self.arc.write(e, dest)
        self.arc.close()
        with self.assertRaises(InterruptedError):
            self.arc.read(direct)

    def test_guard_destinations(self):
        e, = self.arc.direct_entries('test.app')
        for name in [self.source/'bad',self.dest/'a:b',self.dest/'filename:ads',self.dest/'NUL.bin',self.dest/'..'/'foo',self.dest/'trailing.']:
            with self.assertRaises(ArchiveError):
                self.arc.write(e, name)
        stop = threading.Event()
        stop.set()
        with self.assertRaises(InterruptedError):
            self.arc.write(e, self.dest / 'canceled.bin', cancel=stop)

    def test_modified_data_rollback(self):
        e, = self.arc.direct_entries('test.app')
        data = bytearray((self.folder/'object-1').read_bytes())
        data[-1] ^= 1
        (self.folder/'object-1').write_bytes(data)
        with self.assertRaises(ArchiveError):
            self.arc.write(e, self.dest/'bad.bin')
        self.assertEqual(list(self.dest.iterdir()), [])
        with self.assertRaises(ArchiveError):
            self.arc.read(e)

if __name__ == '__main__':
    unittest.main()
