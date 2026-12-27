"""Launch a private copy of the packaged Qt application without a visible desktop."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from zipfile import ZipFile

release = Path(__file__).resolve().parents[1]/'release'
with tempfile.TemporaryDirectory(prefix='Atlas Desk 验收 ',ignore_cleanup_errors=True) as temp:
    parent = Path(temp).resolve()
    root = parent/'工作区'
    (root/'work/demo').mkdir(parents=True)
    (root/'projects/demo').mkdir(parents=True)
    with ZipFile(release/'AtlasDesk-4.8-Windows-x64.zip') as z:
        z.extractall(parent)
    app = parent/'AtlasDesk'
    assert not (app/'Data').exists()
    env = dict(os.environ, QT_QPA_PLATFORM='offscreen',
               QTWEBENGINE_CHROMIUM_FLAGS='--disable-gpu --disable-extensions')
    env['PATH'] = os.environ['SystemRoot'] + r'\System32'
    instance = subprocess.Popen([str(app/'AtlasDesk.exe'),'--workspace',str(root)],cwd=app,env=env,
                                creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        config=app/'Data/settings.json'
        for _ in range(240):
            if instance.poll() is not None:
                raise RuntimeError('Desktop exited before creating an index')
            if config.is_file():
                break
            time.sleep(.25)
        assert json.loads(config.read_text(encoding='utf-8'))['root']==str(root)
        assert list((app/'Data').glob('*.sqlite'))
        print('PASS desktop index')
    finally:
        if instance.poll() is None:
            instance.terminate()
            instance.wait(10)
