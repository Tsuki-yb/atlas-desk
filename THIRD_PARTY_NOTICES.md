# 第三方声明

栖卷的第一方代码与界面适用 PolyForm Noncommercial License 1.0.0。第三方组件分别适用其上游许可，栖卷的许可不限制这些组件的上游权利。

## Windows 运行环境

程序包含 [CPython](https://www.python.org/)、[PyInstaller 引导程序](https://pyinstaller.org/)、[MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)、Pydantic 及依赖。桌面版另含 XlsxWriter、Qt、PySide6 和 Shiboken。构建用版本列于 `requirements-win-build.txt`。发行包的 `licenses/` 目录收录上游提供的许可和声明以及本次依赖版本。

## Qt 桌面组件

桌面版本使用 Qt 6.11.2、PySide6 6.11.2 和 Shiboken 6.11.2，按 GNU LGPL v3 提供相应动态库。包内含 LGPL v3 与 GPL v3 文本。可在退出程序并备份后，用兼容的修改版组件替换 `_internal/PySide6/` 和 `_internal/shiboken6/` 下的动态库与插件。允许为调试对这些组件的修改而对组合软件进行逆向工程。

Qt WebEngine 与 Qt PDF 包含 Chromium、PDFium 及其他第三方代码，详见 [Qt WebEngine 许可和声明](https://doc.qt.io/qt-6/qtwebengine-licensing.html) 和 [Qt PDF](https://doc.qt.io/qt-6/qtpdf-index.html)。[发行页](https://github.com/Tsuki-yb/atlas-desk/releases)提供对应源码归档。可用 `python packaging/qt_sources.py Qt-6.11.2-source.zip` 下载并校验同版本上游源码，来源为 [Qt 模块源码](https://download.qt.io/archive/qt/6.11/6.11.2/submodules/) 和 [Qt for Python](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.11.2-src/)。发布者须保留对应的源码、许可和通知。
