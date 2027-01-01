from pathlib import Path
import io
import sys
import time
import ctypes

import webview
from bridge import Assistant
from streaming import MediaServer


ROOT = Path(__file__).resolve().parent


def page():
    def asset(name):
        return (ROOT/'web'/name).read_text(encoding='utf-8-sig')
    license_text = (ROOT/'licenses/harmony-android-migrate.txt').read_text(encoding='utf-8')
    values = 'const LICENSE='+repr(license_text)+';const LOGO='+repr(asset('logo.svg'))+', ART='+repr(asset('art.svg'))+';'
    return (asset('index.html')
            .replace('/*STYLE*/', asset('style.css'))
            .replace('/*APP*/', values+asset('icons.js')+'\n'+asset('app.js')))


def makewindow(controller, hidden=False):
    controller._server = MediaServer()
    window = webview.create_window(
        '华为备份助手 · Huawei Backup Assistant', url=controller._server.home(page()), js_api=controller, width=1320, height=860,
        min_size=(1020, 690), background_color='#f5f7fc', text_select=True, hidden=hidden, zoomable=False)
    controller._window = window
    return window


def main():
    if sys.platform == 'win32':
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('Community.HuaweiBackupAssistant.1')
    diagnostic = '--self-test' in sys.argv[1:]
    result = [1 if diagnostic else 0]
    api = Assistant()
    win = makewindow(api, diagnostic)

    def closing():
        api._cancel.set()
        api._stop.set()

    def self_test():
        # This mode checks connectivity to the local page and bundled codecs only.
        try:
            from PIL import Image
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
            import sqlite3
            from preview import _decode_image
            raw = (ROOT/'web/check.heic').read_bytes()
            jpg = _decode_image(raw, '.heic', True)
            with Image.open(io.BytesIO(jpg)) as im:
                im.load()
                if im.width != 48:
                    return
            AESGCM.generate_key(bit_length=256)
            for _ in range(80):
                if win.evaluate_js("!!(window.pywebview?.api?.unlock && document.getElementById('unlock') && document.querySelector('.welcome'))"):
                    result[0] = 0
                    break
                time.sleep(.1)
        finally:
            win.destroy()

    win.events.closing += closing
    try:
        webview.start(self_test if diagnostic else None, gui='edgechromium', debug=False,
                      private_mode=True, icon=str(ROOT/'app.ico'))
    finally:
        api.lock()
        if api._server:
            api._server.close()
    return result[0]


if __name__=='__main__':
    raise SystemExit(main())
