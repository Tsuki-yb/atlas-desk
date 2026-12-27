import argparse
from copy import copy
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6.QtCore import QObject, QFileSystemWatcher, QLocale, QLockFile, QUrl, Signal, Slot, Qt
from PySide6.QtGui import QDesktopServices, QIcon
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from catalog import Catalog, save_json
from vault import plan, archive, check_zip, destination, consolidate
import workspaces
import studio
import clients
import portfolio
import deliverables_view
from threading import Lock
from progress import save_progress, remove_progress
from project_labels import change as change_labels
from organizer import Organizer, registry_stamp, infer
from preview import inspect_file, project_files, project_pulse
from acceptance import resolve_artifact
from shelf import resolve_shelf

BACKGROUND = {'refresh', 'projectPulse', 'refreshPreview'}
UI = Path(__file__).resolve().parent / 'ui'
HOME = QUrl.fromLocalFile(str(UI / 'index.html'))


class LocalPage(QWebEnginePage):
    def acceptNavigationRequest(self, url, navigation, main_frame):
        return main_frame and url == HOME


class Bridge(QObject):
    finished = Signal(str, str)
    status = Signal(str)
    watchPaths = Signal(str, list)
    workspaceChanged = Signal()

    def __init__(self, window, data, root):
        super().__init__(window)
        self.window = window
        self.data = data
        self.config = data / 'settings.json'
        self.root = root
        self.catalog = None
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.ai_pool = ThreadPoolExecutor(max_workers=1)
        self.preview_pool = ThreadPoolExecutor(max_workers=1)
        self.preview_catalog = None
        self.organizer = Organizer()
        self.stamp = ()
        self.language = QLocale.system().name().split('_')[0]
        self.busy = False
        self.watch = QFileSystemWatcher(self)
        self.dirty = set()
        self.dirty_lock = Lock()
        self.full_scan_time = 0
        self.watched_root = ''
        self.watchPaths.connect(self.set_watch_paths)
        self.watch.fileChanged.connect(self.mark_dirty)
        self.watch.directoryChanged.connect(self.mark_dirty)

    @Slot(str, list)
    def set_watch_paths(self, root, paths):
        if root != str(self.root):
            return
        desired = set(paths)
        actual = set(self.watch.files()) | set(self.watch.directories())
        if self.watched_root != root:
            with self.dirty_lock:
                self.dirty.clear()
            self.watched_root = root
            self.watch.removePaths(list(actual)) if actual else None
            actual = set()
        if actual - desired:
            self.watch.removePaths(sorted(actual - desired))
        if desired - actual:
            failed = self.watch.addPaths(sorted(desired - actual))
            if failed:
                self.full_scan_time = min(self.full_scan_time, time.time() - 240)

    @Slot(str)
    def mark_dirty(self, path):
        try:
            key = Path(path).relative_to(Path(self.watched_root)).as_posix()
            with self.dirty_lock:
                self.dirty.add(key)
            self.workspaceChanged.emit()
        except (OSError, ValueError):
            return

    def schedule_watches(self, catalog):
        paths = {str(folder) for folder in catalog.registry_folders()}
        priority = paths.copy()
        entries = [key for key, row in catalog.stats.items() if not row.get('missing')]
        for key in entries:
            row = catalog.row(key)
            candidates = [artifact['path'] for artifact in row.get('artifacts', [])]
            # Watch existing directory roots and specific registered outputs.
            for name in [key, *candidates]:
                try:
                    path = catalog.source(name)
                    paths.add(str(path))
                    if name != key:
                        priority.add(str(path))
                        paths.add(str(path.parent))
                except (OSError, ValueError):
                    continue
        for area in catalog.rules['areas']:
            p = catalog.root / area
            if p.is_dir():
                paths.add(str(p))
                priority.add(str(p))
        ordered = sorted(priority) + sorted(paths - priority)
        self.watchPaths.emit(str(catalog.root), ordered[:2048])

    @Slot(str)
    def remember(self, body):
        if not self.catalog or len(body) > 8192:
            return
        try:
            state = json.loads(body)
            if state.get('root') == str(self.catalog.root):
                save_json(self.catalog.file.with_suffix('.layout'), state)
        except (OSError, ValueError, AttributeError):
            return

    @Slot(str, str, str)
    def request(self, ticket, action, body):
        try:
            payload = json.loads(body)
            if self.busy:
                raise ValueError('请等待当前操作结束。')
            if action == 'copy':
                QApplication.clipboard().setText(payload['text'])
                self.reply(ticket, True)
                return
            if action == 'ledger':
                picked, _ = QFileDialog.getSaveFileName(self.window, '另存项目台账（请使用新文件名）',
                                                       str(Path.home() / '栖卷项目台账.xlsx'), 'Excel 工作簿 (*.xlsx)')
                if not picked:
                    self.reply(ticket, None)
                    return
                payload['picked'] = picked
            if action == 'pickWorkspace':
                picked = QFileDialog.getExistingDirectory(self.window, '选择存放项目的工作目录', str(self.root or Path.home()))
                self.reply(ticket, picked or None)
                return
            if action in ('choose', 'folder', 'location'):
                picked = QFileDialog.getExistingDirectory(self.window, '选择文件夹', str(self.root or Path.home()))
                if not picked:
                    self.reply(ticket, None)
                    return
                if action == 'folder':
                    relative = Path(picked).relative_to(self.catalog.root)
                    self.reply(ticket, self.catalog.key(relative))
                    return
                payload['picked'] = picked
            if action == 'openShelf':
                path = resolve_shelf(self.catalog, payload.get('key'), folder=payload.get('folder') is True)
                if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
                    raise ValueError('无法打开归档位置，请检查磁盘和系统的文件关联。')
                self.reply(ticket, True)
                return
            if action == 'openArtifact':
                path = resolve_artifact(self.catalog, payload['path'])
                if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
                    raise ValueError('系统没有可用的打开方式，请打开产物目录。')
                self.reply(ticket, True)
                return
            if action == 'open':
                if 'index' in payload:
                    path = Path(self.catalog.history[payload['index']]['file']).parent
                elif payload.get('path'):
                    path = self.catalog.source(payload['path'])
                    if path.is_file():
                        path = path.parent
                else:
                    path = self.catalog.root
                if not path.is_dir() or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
                    raise ValueError('无法打开该文件夹。')
                self.reply(ticket, True)
                return
            if action in ('projectPulse', 'refreshPreview'):
                self.preview_pool.submit(self.preview, ticket, action, payload, self.preview_catalog)
                return
            if action not in BACKGROUND:
                self.busy = True
            self.pool.submit(self.run, ticket, action, payload)
        except Exception as error:
            self.reply(ticket, error=str(error))

    def reply(self, ticket, value=None, error=''):
        self.finished.emit(ticket, json.dumps(dict(value=value, error=error), ensure_ascii=False))

    @staticmethod
    def validate_preview(catalog, payload):
        project = payload.get('expectedProject')
        if project is not None:
            key = payload.get('projectPath')
            if key not in catalog.stats or catalog.row(key)['project'] != project:
                raise ValueError('项目归属已更新，请重新选择文件。')

    def preview(self, ticket, action, payload, catalog):
        try:
            if not catalog or payload.get('root') != str(catalog.root):
                raise ValueError('工作区已切换。')
            self.validate_preview(catalog, payload)
            method = project_pulse if action == 'projectPulse' else inspect_file
            self.reply(ticket, method(catalog, payload))
        except Exception as error:
            self.reply(ticket, error=str(error) or type(error).__name__)

    def run(self, ticket, action, payload):
        try:
            result = self.call(action, payload)
            # Keep the last completed inventory available during a long background scan.
            if self.catalog:
                self.preview_catalog = copy(self.catalog)
        except Exception as error:
            if action not in BACKGROUND:
                self.busy = False
            self.reply(ticket, error=str(error) or type(error).__name__)
            return
        if action not in BACKGROUND:
            self.busy = False
        self.reply(ticket, result)

    def call(self, action, payload):
        if action == 'welcome':
            return dict(candidates=workspaces.discover(), portable=bool(workspaces.portable_home()),
                        storage=str(self.data), current=str(self.root) if self.catalog else '',
                        disconnected=not self.catalog and self.config.is_file() and not self.root)
        if action == 'describeWorkspace':
            return workspaces.describe(payload.get('path'))
        if action == 'startWorkspace':
            payload['picked'] = workspaces.open_root(payload.get('path'), payload.get('create') is True)
        if action in ('choose', 'init', 'startWorkspace'):
            root = payload.get('picked') or self.root
            if not root:
                return None
            catalog = Catalog(root, self.data, self.language)
            self.stamp = registry_stamp(catalog.root, catalog.registry_folders())
            cached = action == 'init' and bool(catalog.stats) and catalog.file.with_suffix('.sqlite').exists()
            if cached:
                catalog.inferred = infer(catalog)
                view = catalog.view()
                view['cached'] = True
            else:
                view = catalog.scan(self.status.emit)
            try:
                view['layout'] = json.loads(catalog.file.with_suffix('.layout').read_text(encoding='utf-8'))
            except (OSError, ValueError):
                view['layout'] = {}
            save_json(self.config, workspaces.location(catalog.root))
            self.catalog = catalog
            self.root = catalog.root
            self.full_scan_time = time.time() if not cached else 0
            self.schedule_watches(catalog)
            return view
        catalog = self.catalog
        if action == 'peek':
            self.validate_preview(catalog, payload)
            return inspect_file(catalog, payload)
        if action == 'projectFiles':
            return project_files(catalog, payload)
        if action == 'locations':
            return clients.locations(catalog, payload['path'])
        if action in ('saveProgress', 'removeProgress'):
            change = save_progress if action == 'saveProgress' else remove_progress
            change(catalog, payload)
            return catalog.view()
        if action == 'clientSessions':
            return clients.view(catalog)
        if action == 'projectPortfolio':
            return portfolio.change(catalog, payload)
        if action == 'reviewResult':
            return deliverables_view.review(catalog, payload)
        if action == 'launch':
            return clients.launch(catalog, payload)
        if action == 'preference':
            key = payload['key']
            if key not in ('poll', 'autoRegister', 'backgroundAI', 'mcpRegister') or type(payload.get('enabled')) is not bool:
                raise ValueError('无效偏好。')
            catalog.preferences[key] = payload['enabled']
            catalog.save()
            return catalog.view()
        if action == 'refresh':
            stamp = registry_stamp(catalog.root, catalog.registry_folders())
            changed = False
            full = bool(payload.get('force')) or time.time() - self.full_scan_time >= 300
            registrations_changed = stamp != self.stamp
            with self.dirty_lock:
                dirty = set(self.dirty)
                if payload.get('force') or catalog.preferences['poll']:
                    self.dirty.difference_update(dirty)
            if payload.get('force') or (catalog.preferences['poll'] and (full or registrations_changed or dirty)):
                try:
                    result = catalog.scan(dirty_paths=None if full else dirty)
                except Exception:
                    with self.dirty_lock:
                        self.dirty.update(dirty)
                    raise
                self.stamp = stamp
                if full:
                    self.full_scan_time = time.time()
                self.schedule_watches(catalog)
                changed = True
                if not self.organizer.tick(catalog, self.ai_pool):
                    return result
            if changed or self.organizer.tick(catalog, self.ai_pool) or payload.get('deferred'):
                return catalog.view()
            return None
        if action == 'scan':
            self.stamp = registry_stamp(catalog.root, catalog.registry_folders())
            result = catalog.scan(self.status.emit)
            self.full_scan_time = time.time()
            self.schedule_watches(catalog)
            return result
        if action == 'edit':
            return catalog.edit(payload)
        if action == 'files':
            return catalog.files(payload)
        if action == 'group':
            return catalog.group(payload)
        if action == 'star':
            return catalog.toggle(payload['path'])
        if action == 'projectLabels':
            return change_labels(catalog, payload)
        if action == 'projectStar':
            return catalog.toggle_project(payload['path'])
        if action == 'reset':
            return catalog.reset(payload['path'])
        if action == 'location':
            previous = catalog.state['destination']
            try:
                catalog.state['destination'] = payload['picked']
                destination(catalog)
                catalog.save()
            except Exception:
                catalog.state['destination'] = previous
                raise
            return catalog.view()
        if action == 'plan':
            return plan(catalog, payload)[0]
        if action == 'archive':
            return archive(catalog, payload, self.status.emit)
        if action == 'verify':
            record = catalog.history[payload['index']]
            return check_zip(record['file'], manifest_id=(record.get('verification') or {}).get('manifest'))
        if action == 'consolidate':
            return consolidate(catalog, payload['index'], self.status.emit)
        return studio.run(catalog, action, payload, self.status.emit)


class Window(QWebEngineView):
    def __init__(self, data, root):
        super().__init__()
        self.setWindowTitle('栖卷   /   Atlas Desk 4.8')
        self.setWindowIcon(QIcon(str(UI / 'mark.svg')))
        self.setMinimumSize(960, 620)
        self.resize(1480, 930)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.setAcceptDrops(False)
        self.profile = QWebEngineProfile(self)
        page = LocalPage(self.profile, self)
        self.setPage(page)
        page.settings().setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
        page.settings().setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False)
        self.channel = QWebChannel(page)
        self.bridge = Bridge(self, data, root)
        self.channel.registerObject('atlas', self.bridge)
        page.setWebChannel(self.channel)
        self.load(HOME)

    def closeEvent(self, event):
        if self.bridge.busy:
            self.bridge.status.emit('任务进行中，请等待完成后再退出。')
            event.ignore()
            return
        self.bridge.pool.shutdown(wait=False)
        self.bridge.preview_pool.shutdown(wait=False, cancel_futures=True)
        self.bridge.ai_pool.shutdown(wait=False, cancel_futures=True)
        super().closeEvent(event)


def default_root(data):
    return workspaces.restore(data)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--workspace', type=Path)
    parser.add_argument('--data', type=Path, default=workspaces.storage())
    args = parser.parse_args()
    app = QApplication([sys.argv[0]])
    app.setApplicationName('AtlasDesk')
    try:
        args.data.mkdir(parents=True, exist_ok=True)
        if not os.access(args.data, os.W_OK):
            raise PermissionError(str(args.data))
    except OSError:
        QMessageBox.warning(None, '栖卷', f'无法写入 {args.data}。请完整解压到有写入权限的文件夹。')
        return 1
    lock = QLockFile(str(args.data / 'running.lock'))
    if not lock.tryLock(0):
        QMessageBox.information(None, '栖卷', '已有栖卷窗口正在使用这份索引。' if lock.error() == QLockFile.LockError.LockFailedError
                                else '无法写入索引，请将栖卷完整解压到有写入权限的文件夹。')
        return 1
    window = Window(args.data, args.workspace or default_root(args.data))
    bounds = app.primaryScreen().availableGeometry()
    if bounds.width() < 1530 or bounds.height() < 980:
        window.showMaximized()
    else:
        window.show()
    return app.exec()


if __name__ == '__main__':
    sys.exit(main())
