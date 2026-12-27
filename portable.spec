# -*- mode: python ; coding: utf-8 -*-
"""A portable GUI with a shared stdio helper, and a separate, headless one-file server."""
from pathlib import Path
from PyInstaller.utils.hooks import copy_metadata

source = Path(SPECPATH)
icon = str(source / 'packaging/atlas.ico')
omit = ['numpy','pandas','torch','matplotlib','scipy','tkinter','IPython','notebook','pytest',
        'pygame','flask','werkzeug','PIL','chardet','websockets','simplejson','itsdangerous']
shared = [(str(source / 'project_portfolio.json'), '.')]
gui = Analysis([str(source / 'main.py')], pathex=[str(source)],
               datas=shared + [(str(source / 'ui'), 'ui'), (str(source / 'packaging/portable.flag'), '.')],
               hiddenimports=['PySide6.QtSvg'], excludes=omit)
service = Analysis([str(source / 'mcp_server.py')], pathex=[str(source)],
                   datas=shared + copy_metadata('mcp'), excludes=omit + ['PySide6','PyQt6','PyQt5'])

# Qt WebEngine links Qt Quick but the UI uses no QML imports, 3D, charts or virtual keyboards.
qt = set('Core Gui Network OpenGL OpenGLWidgets Pdf Positioning PrintSupport Qml QmlMeta QmlModels '
         'QmlWorkerScript QmlCore QmlNetwork Quick QuickWidgets Svg SvgWidgets WebChannel WebEngineCore '
         'WebEngineWidgets Widgets Concurrent WebSockets'.lower().split())
def needed(name):
    path = name.replace('\\','/').lower()
    if not path.startswith('pyside6/'):
        return True
    if path.startswith(('pyside6/qml/', 'pyside6/plugins/qmltooling/', 'pyside6/plugins/platforminputcontexts/')):
        return False
    if path.startswith('pyside6/qt6') and path.endswith('.dll'):
        return path[len('pyside6/qt6'):-4] in qt
    return True

gui_binaries = [entry for entry in gui.binaries if needed(entry[0])]
gui_datas = [entry for entry in gui.datas if needed(entry[0])]
main_exe = EXE(PYZ(gui.pure), gui.scripts, [], exclude_binaries=True, name='AtlasDesk',
               console=False, upx=False, icon=icon)
srv_pyz = PYZ(service.pure)
helper = EXE(srv_pyz, service.scripts, [], exclude_binaries=True, name='AtlasDeskMCP',
             contents_directory='.', console=True, upx=False, icon=icon)
headless = EXE(srv_pyz, service.scripts, service.binaries, service.datas, [],
               name='AtlasDesk-MCP', console=True, upx=False, icon=icon)
bundle = COLLECT(main_exe, helper, gui_binaries, gui_datas, service.binaries, service.datas,
                 upx=False, name='AtlasDesk')
dist = Path(DISTPATH) / 'AtlasDesk'
if (dist / 'AtlasDeskMCP.exe').is_file():
    (dist / 'AtlasDeskMCP.exe').replace(dist / '_internal/AtlasDeskMCP.exe')
