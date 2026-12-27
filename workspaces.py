"""First-run discovery. Hints only inspect directory names, never index a candidate."""
import json
import os
import sys
from itertools import islice
from pathlib import Path


def portable_home():
    if getattr(sys, 'frozen', False):
        internal = Path(sys._MEIPASS)
        if (internal / 'portable.flag').is_file():
            return internal.parent.resolve()
    return None


def storage():
    app = portable_home()
    return app / 'Data' if app else Path(os.getenv('LOCALAPPDATA', Path.home())) / 'AtlasDesk'


def location(root):
    result = {'root': str(root)}
    app = portable_home()
    if app and app.is_relative_to(root):
        result['appInside'] = app.relative_to(root).as_posix()
    return result


def restore(data):
    try:
        values = json.loads((data / 'settings.json').read_text(encoding='utf-8'))
        root = Path(values['root'])
        app = portable_home()
        if app and values.get('appInside') and root.is_absolute():
            # Moving an entire tree to a different drive preserves its structure.
            for parent in app.parents:
                if (parent.name and parent.name.casefold() == root.name.casefold()
                        and app.relative_to(parent).as_posix().casefold() == values['appInside'].casefold()):
                    root = parent
                    break
        if root.is_absolute() and root.is_dir():
            return root
    except (ValueError, OSError, TypeError, KeyError, AttributeError):
        pass
    return None


def local_disks():
    if os.name == 'nt' and hasattr(os, 'listdrives'):
        from ctypes import windll
        for drive in os.listdrives():
            if windll.kernel32.GetDriveTypeW(drive) in (2, 3):
                yield Path(drive)


def nearby(base):
    from catalog import excluded, linked
    try:
        if not base.is_dir() or linked(base.lstat()):
            return
        with os.scandir(base) as entries:
            for entry in islice(entries, 64):
                try:
                    if (not excluded(entry.name) and entry.is_dir(follow_symlinks=False)
                            and not linked(entry.stat(follow_symlinks=False))):
                        yield Path(entry.path)
                except OSError:
                    continue
    except OSError:
        return


def search_paths():
    app = portable_home() or Path(__file__).resolve().parent
    try:
        current = Path.cwd()
    except OSError:
        current = app
    for start in (app, current):
        for directory in (start, *start.parents):
            if directory.parent != directory:
                yield directory
    home = Path.home()
    common = ('Claude', 'Workspace', 'Workspaces', 'Codex', 'AI', 'AIWork', 'AI-Workspace', '工作区', '工作目录')
    for base in dict.fromkeys([app.parent, home, home / 'Documents', home / 'Desktop', *local_disks()]):
        for name in common:
            yield base / name
    for base in dict.fromkeys([app.parent, home / 'Desktop', home / 'Documents']):
        yield from nearby(base)


def markers(path):
    return [name for name in ('work', 'projects', 'project', 'deliverables', 'outputs', 'tools', 'docs')
            if (path / name).is_dir() and not (path / name).is_symlink()
            and not getattr(path / name, 'is_junction', lambda: False)()]


def discover(paths=None):
    from catalog import workspace_root
    found = {}
    for order, path in enumerate(search_paths() if paths is None else paths):
        try:
            if not path.is_dir() or path.is_symlink() or getattr(path, 'is_junction', lambda: False)():
                continue
            root = workspace_root(path)
            if root in found:
                continue
            parts = markers(root)
            registry = 'work' in parts and (root / 'work/atlas-registry').is_dir()
            signals = sum(('work' in parts, bool({'projects', 'project'} & set(parts)),
                           bool({'outputs', 'deliverables'} & set(parts))))
            if not registry and signals < 2:
                continue
            score = 20 * registry + 4 * signals + len(parts)
            found[root] = (-score, order, dict(path=str(root), parts=parts, registry=registry))
        except (OSError, ValueError):
            continue
    return [item for _, _, item in sorted(found.values())[:6]]


def describe(path):
    from catalog import workspace_root
    if not path or not Path(path).is_absolute():
        raise ValueError('请选择一个有效的工作目录。')
    try:
        root = workspace_root(path)
        return dict(path=str(root), parts=markers(root), empty=next(root.iterdir(), None) is None)
    except OSError as error:
        raise ValueError('无法读取这个文件夹，请检查磁盘连接和访问权限。') from error


def open_root(path, create):
    target = describe(path)
    root = Path(target['path'])
    if create:
        if not target['empty']:
            raise ValueError('该目录已有内容，请直接使用现有结构。')
        for name in ('work', 'projects', 'deliverables'):
            (root / name).mkdir()
    return root
