"""Build the Windows x64 single-file desktop application."""
from pathlib import Path
import os
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
DESK = ROOT / 'desk'
NAME = 'Huawei-Backup-Assistant'


def build(clean=False):
    env = os.environ.copy()
    env['PYINSTALLER_CONFIG_DIR'] = str(ROOT / 'pyicache')
    command = [
        sys.executable, '-m', 'PyInstaller', '--noconfirm', '--noupx',
        '--windowed', '--onefile', '--name', NAME,
        '--icon', str(DESK / 'app.ico'),
        '--version-file', str(DESK / 'version_info.txt'),
        '--distpath', str(ROOT / 'bin'),
        '--specpath', str(ROOT / 'spec'),
        '--workpath', str(ROOT / 'pyibuild'),
        '--paths', str(DESK),
        '--add-data', str(DESK / 'web') + ';web',
        '--add-data', str(DESK / 'app.ico') + ';.',
        '--add-data', str(DESK / 'licenses') + ';licenses',
        '--collect-data', 'webview', '--collect-binaries', 'webview',
        '--collect-binaries', 'pillow_heif',
        '--collect-all', 'pythonnet', '--collect-all', 'clr_loader',
    ]
    if clean:
        command.append('--clean')
    for name in ('webview.platforms.edgechromium', 'webview.platforms.winforms',
                 'PIL.MpoImagePlugin', 'PIL.WebPImagePlugin', 'PIL.TiffImagePlugin'):
        command.extend(['--hidden-import', name])
    for name in ('PySide6', 'PyQt6', 'PyQt5', 'qtpy', 'tkinter', 'cv2', 'numpy',
                 'scipy', 'matplotlib', 'IPython', 'pandas', 'setuptools', 'pytest',
                 'notebook', 'sphinx', 'pydantic', 'webview.platforms.qt',
                 'webview.platforms.gtk', 'webview.platforms.cocoa',
                 'webview.platforms.android', 'webview.platforms.cef', 'gi', 'wx',
                 'torch', 'bokeh', 'yaml', 'OpenSSL', 'pyarrow', 'jupyter', 'zmq',
                 'lxml', 'test', 'unittest.mock', 'torchvision'):
        command.extend(['--exclude-module', name])
    command.append(str(DESK / 'main.py'))
    log = ROOT / 'buildapp.log'
    with log.open('wb') as f:
        result = subprocess.run(command, env=env, stdout=f, stderr=subprocess.STDOUT, cwd=ROOT)
    if result.returncode:
        print('Build failed. See', log, file=sys.stderr)
    else:
        print('Created', ROOT / 'bin' / (NAME + '.exe'))
    return result.returncode


if __name__ == '__main__':
    raise SystemExit(build('--clean' in sys.argv[1:]))
