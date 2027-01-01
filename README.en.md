# Huawei Backup Assistant · 华为备份助手

[简体中文](README.md) · English

Browse a local HarmonyOS backup on Windows and export just the photos, files, or records you need. You can open a backup without connecting the phone or extracting the entire archive first.

This is an independent, unofficial project. It is not affiliated with or endorsed by Huawei. The desktop interface is in Simplified Chinese. You need the password used to create the backup.

![Main window with a synthetic demonstration device](docs/welcome.png)

## Getting started

1. Download `Huawei-Backup-Assistant.exe` from the repository’s **Releases** page. Run it on Windows x64 with the Microsoft Edge WebView2 Runtime installed. The packaged app includes Python and HEIC decoding support.
2. Check the device and date shown on the opening screen. To select another backup, click **更换目录** (Change folder). Choose the dated folder containing `.info.json` and `files/`, or its parent.
3. Enter the backup password and click **解锁并浏览** (Unlock and browse). The app verifies the password and reads individual modules as you open them. Indexing a large gallery may take a while. Keep the source drive connected.
4. Open a category and filter by album or group, date, file format, or keyword. Click a thumbnail or row to inspect it. Use the arrow keys to move between items and Esc to close the viewer.
5. Select items across pages and categories. **本页全选** selects the current page. **全选筛选结果** selects every matching item across pages. Open **查看已选** to review the selection, then click **导出已选** and choose a destination outside the source backup.

## What you can export

| Category | Options |
| --- | --- |
| Photos and videos | Keep originals, convert HEIC or HEIF to JPEG, or save both. Include companion video clips for motion photos. Filter photos by favorites or motion. |
| Recordings | Preview supported audio and export the original files. |
| Messages, contacts, and calls | Select individual records and write a separate UTF-8 CSV with BOM for each category. MMS and RCS entries show text and metadata. Look for attachments under the corresponding app module. |
| App and system files | Browse files by module, search their paths, inspect properties, and preview supported media or text. Export files with their original directory structure where possible. |

Each export creates a new folder. You can organize files by album or group, month, category, or original path. The app adjusts names for Windows, shortens very long paths, and numbers duplicate names. Raw module files can overlap with gallery entries, so selecting both may produce duplicate copies.

Canceling an export keeps completed files. If some items fail, check `导出失败记录.txt` in the output folder. The disk space check is an estimate, especially when creating JPEG copies.

## Privacy and local storage

The app opens the source backup read-only and does not save your password. The desktop interface and media player use a local loopback address. Browsing requires neither a cloud account nor an internet connection.

The app uses temporary local copies of selected databases and media during a session. Click **锁定备份** (Lock backup) or close the app normally to clear the session and temporary files. **Exported files are unencrypted** and remain in the destination you chose. Use a private folder and avoid sharing backups, exports, or personal data in issue reports.

## Compatibility and limits

- The reader supports HarmonyOS JSON v1 backups with encryption type 2 and ordinary TAR volumes. It has been tested with backup app version `7.0.0.550`. Legacy `info.xml` backups, unsupported proprietary formats, and modules without an accessible manifest are outside this scope.
- **应用与系统文件** (App and system files) exposes raw files. There is no record-level viewer for every app database, including Notes and Calendar.
- Image previews are JPEGs. Individual previews are limited to 100 MiB and 90 megapixels. DNG support covers selected embedded previews and uncompressed sensor data, with approximate colors. **仅有预览图** lists items whose original files are missing.
- Audio and video previews are limited to 1.5 GiB. Some formats, including HEVC, need `ffmpeg` and `ffprobe` on the system `PATH` for local conversion. Videos that require transcoding and exceed ten minutes should be exported for playback. Original file export works without FFmpeg.

## Run from source and build

Use Windows PowerShell with Python 3.12 x64. From the repository root, create an environment and start the app.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r .\desk\requirements.txt
.\.venv\Scripts\python.exe .\desk\main.py
```

Run the tests with synthetic data, build the executable, and check the packaged runtime.

```powershell
.\.venv\Scripts\python.exe .\test\engine_unittest.py
.\.venv\Scripts\python.exe .\test\catalog_test.py
.\.venv\Scripts\python.exe .\test\export_test.py
.\.venv\Scripts\python.exe .\package.py --clean
$process = Start-Process -FilePath '.\bin\Huawei-Backup-Assistant.exe' -ArgumentList '--self-test' -WindowStyle Hidden -Wait -PassThru
$process.ExitCode
```

Build output goes to `bin/` and the build log is `buildapp.log`. The self-test checks the WebView2 interface, core dependencies, and a bundled synthetic HEIC image. Exit code `0` indicates success.

## Credits

The authenticated backup reader in [desk/archive.py](desk/archive.py) adapts code from [Harmony Android Migrate](https://github.com/MisakaStudio/harmony-android-migrate). Its [MIT license notice](desk/licenses/harmony-android-migrate.txt) is included alongside the [third-party notices](desk/licenses/). The source package does not bundle FFmpeg or the WebView2 Runtime.
