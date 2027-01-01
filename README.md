# 华为备份助手 · Huawei Backup Assistant

简体中文 · [English](README.en.md)

用备份密码直接浏览鸿蒙备份，按相册、日期、文件类型或关键词筛选，再导出所需文件和通讯记录。无需连接手机，也无需先将整个备份解到硬盘。

**独立开发的非官方应用，与华为公司无隶属或合作关系。** 程序界面使用简体中文。

适用于 Windows x64，使用电脑上安装的 Microsoft Edge WebView2 运行时。程序以只读方式打开与本项目实测格式一致的华为手机助手鸿蒙备份。无需安装 Python 即可运行发布版 EXE。

![主界面示例，使用合成设备信息](docs/welcome.png)

## 使用

1. 在仓库的 **Releases** 页面下载并双击“Huawei-Backup-Assistant.exe”。首页会读取本机 HiSuite 的备份目录设置，并检查“文档”下的默认备份目录。也可以点击“更换目录”，选择包含 .info.json 和 files 的备份日期文件夹，或上一级文件夹。
2. 核对机型和时间，输入创建备份时的密码。密码不会写入配置文件。程序只接受正常通过认证的数据。
3. 点击照片、视频、录音、信息、联系人或通话记录。首次进入图库时会逐个验证分卷、临时读取媒体库并建立内存索引。大备份可能需要数十秒。请保持源盘在线，可随时取消。
4. 在相册或分组、格式、日期和搜索框中设置范围。照片另支持动态和收藏筛选。“本页全选”只选本页，“全选筛选结果”涵盖当前条件下的所有页面。可跨页、跨分类勾选，再点“查看已选”检查或移除项目。点击文件名或图像可查看详情，左右键切换，Esc 关闭。
5. 点击“导出已选”，选择备份以外的目录。按相册、年月、分类或原始目录整理文件。可选保留 HEIC 原件、生成 JPEG 或两者都要。动态照片可同时导出配套视频。信息、联系人和通话记录分别写成 UTF-8 BOM CSV。应用文件可按原目录导出，文件名按 Windows 要求处理。
6. 每次导出使用独立的新目录，重名文件自动编号。若中途取消，已完成的文件保留。部分失败时请查看该目录内的“导出失败记录.txt”。导出为明文，请自行妥善保管。
7. 使用结束后点“锁定备份”或正常退出。备份索引、解密会话和缩略图缓存不在下次打开时复用。本机临时目录用于读取必要的 SQLite 文件和播放媒体，正常关闭时清理。仅在本机回环地址提供界面和临时媒体，不需要网络服务或云账号。

## 兼容范围

- 当前支持鸿蒙 JSON v1、加密类型 2 及其普通 TAR 分卷。旧版 info.xml、没有独立模块清单的系统目录、超出支持范围的分卷和其他私有格式无法读取。已测试的备份应用版本为 7.0.0.550。无需手机连接。
- “应用与系统文件”按模块列出原始文件，支持查看属性、常见图像、文本及部分音视频。应用内部的专用数据库、备忘录、日历等没有逐条还原界面。彩信和 RCS 显示文本及元数据，附件需从相应模块文件中查找。原文件列表包含应用缓存，与分类视图有重叠。
- 预览用 JPEG，导出原件保留原数据。单张图片预览上限为 100 MiB、9000 万像素。DNG 只支持部分嵌入式预览及无压缩传感器数据，颜色仅供参考。仅存预览图的照片已分列，不能还原缺失的原图。
- HEIC 图片解码随应用提供。视频、动态照片和录音按需读取，预览上限 1.5 GiB。HEVC 等需要转码的媒体依赖系统 PATH 中的 ffmpeg 和 ffprobe。非兼容长视频、临时空间不足或转码耗时过长时，请导出原件播放。未安装 FFmpeg 不影响普通文件导出。
- 可用空间按所选内容估算，JPEG 副本的实际大小可能不同。原始目录很深时会缩短名称或使用带标识的目录。请避免在同一批次同时勾选图库照片和原始文件中对应的副本。

## 源码运行和打包

源码包不含备份、媒体索引或用户密码。建议在较短的本地路径解压。以下命令在 Windows PowerShell 和 Python 3.12 x64 下运行。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r .\desk\requirements.txt
.\.venv\Scripts\python.exe .\desk\main.py
.\.venv\Scripts\python.exe .\test\engine_unittest.py
.\.venv\Scripts\python.exe .\test\catalog_test.py
.\.venv\Scripts\python.exe .\test\export_test.py
.\.venv\Scripts\python.exe .\package.py --clean
$process = Start-Process -FilePath '.\bin\Huawei-Backup-Assistant.exe' -ArgumentList '--self-test' -WindowStyle Hidden -Wait -PassThru
$process.ExitCode
```

打包日志写到 buildapp.log。自检会运行隐藏窗口，检查 WebView2、内置 HEIC 测试图和主要依赖，进程退出码 0 表示正常。测试使用合成数据，不需要提供真实备份。

## 代码位置与许可

- desk/main.py、desk/bridge.py 和 desk/web 负责桌面应用和交互。
- desk/archive.py 基于 [Harmony Android Migrate](https://github.com/MisakaStudio/harmony-android-migrate) 的已知密码认证读取实现，保留 MIT 许可。统一读取独立文件和普通 TAR 分卷。
- desk/catalog.py 和 desk/records.py 读取媒体目录与通讯记录，desk/preview.py 和 desk/streaming.py 负责本地预览，desk/exporter.py 负责选择性导出。
- 开源组件的许可文本在 desk/licenses 中。FFmpeg、WebView2 不随此源码包分发。
