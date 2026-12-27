import base64
import heapq
import json
import os
import re
import sqlite3
import stat
import time
import zipfile
import zlib
from contextlib import closing
from itertools import islice
from pathlib import Path
from xml.etree import ElementTree

# The headless registration service uses highlights() without loading Qt.


TEXT = {'txt', 'md', 'csv', 'tsv', 'log', 'json', 'py', 'js', 'ts', 'css', 'html', 'xml',
        'yaml', 'yml', 'tex', 'srt', 'sql', 'java', 'rs', 'cpp', 'c', 'h', 'vue', 'toml'}
IMAGES = {'png', 'jpeg', 'jpg', 'webp', 'bmp', 'gif', 'tiff', 'tif'}
OFFICE = {'docx', 'xlsx', 'pptx'}
FINISHED = IMAGES | OFFICE | {'pdf', 'html', 'exe', 'msi', 'zip', 'mp4', 'mov', 'mp3', 'apk',
                              'aab', '7z', 'wav', 'doc', 'xls', 'ppt', 'epub'}
INTERNAL = {'_internal', 'node_modules', 'site-packages', '__pycache__', 'venv', 'cmakefiles',
            'cache', 'logs', 'obj', 'temp', 'tmp', 'build-config', 'target'}
NOISE = {'pyc', 'dll', 'log', 'pdb', 'pyd', 'so', 'tmp', 'bak', 'map', 'lock', 'obj',
         'db-wal', 'db-shm', 'sqlite-shm', 'sqlite-wal', 'aux', 'dylib', 'class'}


def rank(name):
    parts = name.casefold().split('/')
    suffix = parts[-1].rpartition('.')[-1]
    if suffix in NOISE or INTERNAL.intersection(parts[:-1]):
        return 0
    if suffix in FINISHED:
        return 3 if len(parts) <= 2 or 'outputs' in parts[:-1] or 'deliverables' in parts[:-1] else 2
    if suffix in TEXT or suffix == 'svg':
        return 2
    return 1


def highlights(files):
    choices = ((score, stamp, name, length) for name, (length, stamp) in files.items()
               if (score := rank(name)))
    return [[name, length, stamp / 1e9, score]
            for score, stamp, name, length in heapq.nlargest(8, choices)]


def _locations(catalog):
    # Keep missing locations as boundaries until the index drops them.
    return {key.casefold(): key for key in catalog.stats}


def _owner(locations, key):
    """Find the nearest indexed file or directory, on whole path components."""
    name = key.replace('\\', '/').casefold()
    while name:
        if name in locations:
            return locations[name]
        name = name.rpartition('/')[0]
    return None


def _project(catalog, key):
    if (not isinstance(key, str) or key not in catalog.stats or catalog.stats[key].get('missing')
            or catalog.ignored(key)):
        raise ValueError('项目不在当前工作区。')
    return catalog.row(key)['project']


def _project_rows(catalog, project):
    for key, info in catalog.stats.items():
        if info.get('missing') or catalog.ignored(key):
            continue
        row = catalog.row(key)
        if project is None or row['project'] == project:
            yield key, row


def project_files(catalog, payload):
    project = _project(catalog, payload['path'])
    locations = _locations(catalog)
    rows = dict(_project_rows(catalog, project))
    pinned = {}
    for row in rows.values():
        for item in row.get('artifacts', []):
            if item['isFile']:
                pinned.setdefault(item['path'], len(pinned))
    scope = payload.get('scope', 'all')
    words = str(payload.get('query', ''))[:300].casefold().replace('\\', '/').split()
    offset = max(0, int(payload.get('offset', 0)))
    matches = []
    with closing(sqlite3.connect(catalog.file.with_suffix('.sqlite'))) as db:
        for relative, row in rows.items():
            if scope != 'all' and row['kind'] != scope:
                continue
            record = db.execute('SELECT files FROM inventory WHERE name=?', (relative,)).fetchone()
            if not record:
                continue
            files = json.loads(zlib.decompress(record[0]))
            for name, (length, stamp) in files.items():
                path = relative if row.get('isFile') else relative + '/' + name
                if _owner(locations, path) != relative or catalog.ignored(path):
                    continue
                if words and not all(word in path.casefold() for word in words):
                    continue
                score = 1
                if payload.get('top', True) and not words:
                    score = rank(name)
                    if score and row['kind'] == 'out':
                        score += 4
                    if path in pinned:
                        score = 10 + len(pinned) - pinned[path]
                matches.append((score, stamp, path, length, row['kind']))
    selected = heapq.nlargest(offset + 60, matches)[offset:]
    return dict(total=len(matches), offset=offset, items=[
        dict(path=path, size=length, modified=stamp / 1e9, kind=kind)
        for score, stamp, path, length, kind in selected])


# Inventory rows already contain the recent/highlight names. The SQLite
# inventory is a single compressed blob per location, too costly per tick.
_PULSE_TYPES = TEXT | IMAGES | OFFICE | {'pdf'}
_PULSE_SKIP = NOISE | {'pyo', 'part', 'partial', 'temp', 'crdownload', 'download', 'swp', 'swo'}
_PULSE_DIRS = INTERNAL | {'__macosx', 'coverage', 'caches', 'build'}
_PULSE_LIMIT = 24
_BINARY_PREVIEW_LIMIT = 64 * 1024 ** 2


def _pulse_allowed(key, requested):
    parts = key.casefold().split('/')
    name = parts[-1]
    return ((key == requested or name.rpartition('.')[2] in _PULSE_TYPES)
            and not _PULSE_DIRS.intersection(parts[:-1]) and not name.startswith('~')
            and not _PULSE_SKIP.intersection(name.split('.')[1:]))


def _pulse_nearby(catalog, folders, locations):
    # Imported here because catalog -> indexing -> preview.
    from catalog import excluded, linked

    # Prioritize known locations, then recently changed subdirectories. Bound
    # even ignored entries and empty directories, with no open handles across calls.
    queue = [(-1, pos, key) for pos, key in enumerate(folders)]
    remaining = 1024
    for _ in range(24):
        if not queue or not remaining:
            break
        _, _, folder = heapq.heappop(queue)
        try:
            with os.scandir(catalog.source(folder)) as entries:
                for entry in islice(entries, min(remaining, 256)):
                    remaining -= 1
                    name = entry.name
                    key = folder + '/' + name
                    if (excluded(name) or name.casefold() in _PULSE_DIRS or catalog.ignored(key)
                            or key.casefold() in locations):
                        continue  # Nested indexed locations have their own project scope.
                    try:
                        info = entry.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    if linked(info):
                        continue
                    if stat.S_ISDIR(info.st_mode):
                        if key not in folders:
                            heapq.heappush(queue, (0, -info.st_mtime_ns, key))
                    elif stat.S_ISREG(info.st_mode):
                        yield key, info
        except (OSError, ValueError):
            continue


def _pulse_rows(catalog, paths, requested):
    if not isinstance(paths, list) or not isinstance(requested, str):
        raise ValueError('项目目录或文件路径无效。')
    rows = {}
    for key in paths:
        if not isinstance(key, str) or key not in catalog.stats:
            raise ValueError('项目不在当前工作区。')
        if not catalog.stats[key].get('missing') and not catalog.ignored(key):
            rows[key] = catalog.row(key)
    if len({row['project'] for row in rows.values()}) > 1:
        raise ValueError('只能预览同一项目的文件。')
    return rows


def _pulse_files(catalog, rows, requested):
    locations = _locations(catalog)
    # A registered file outside the index is valid only by exact path.
    allowed = {None, *rows}
    pinned = {item['path'] for row in rows.values() for item in row.get('artifacts', [])
              if item.get('isFile') and _owner(locations, item['path']) in allowed}

    def member(key):
        return _owner(locations, key) in rows

    if requested:
        if (not member(requested) and requested not in pinned) or '..' in requested.split('/'):
            raise ValueError('文件不属于当前项目。')
        try:
            canonical = catalog.key(requested)
        except (OSError, ValueError):
            requested = ''
        else:
            if canonical not in pinned and not member(canonical):
                raise ValueError('文件不属于当前项目。')
            requested = canonical

    seeds = set(pinned)
    if requested:
        seeds.add(requested)
    folders = {}
    for key, row in rows.items():
        if row.get('isFile'):
            seeds.add(key)
        else:
            folders[key] = None
            seeds.update(key + '/' + name for name in row.get('recent', []))
            seeds.update(key + '/' + item[0] for item in row.get('highlights', []))

    # Recheck known names even when they fall outside the directory query budget.
    candidates = {}
    for key in sorted(seeds):
        if not _pulse_allowed(key, requested) or (key not in pinned and not member(key)):
            continue
        parent = key.rpartition('/')[0]
        if member(parent):
            folders[parent] = None
        try:
            info = catalog.source(key).stat()
        except (OSError, ValueError):
            continue
        if stat.S_ISREG(info.st_mode):
            candidates[key] = info
    for key, info in _pulse_nearby(catalog, folders, locations):
        if key not in seeds and _pulse_allowed(key, requested):
            candidates[key] = info

    def priority(key):
        return key == requested, key in pinned, candidates[key].st_mtime_ns, key

    files = []
    for key in sorted(candidates, key=priority, reverse=True):
        if len(files) == _PULSE_LIMIT:
            break
        info = candidates[key]
        if (key != requested and info.st_size > _BINARY_PREVIEW_LIMIT
                and key.rpartition('.')[2].casefold() not in TEXT):
            continue
        if key not in seeds:  # DirEntry.stat can omit file IDs and hard-link counts on Windows.
            try:
                info = catalog.source(key).stat()
            except (OSError, ValueError):
                continue
            if not stat.S_ISREG(info.st_mode):
                continue
        item = dict(path=key, name=key.rpartition('/')[2], size=info.st_size, modified=info.st_mtime)
        files.append((item, _preview_stamp(key, info, 0)))
    return files, requested


def project_pulse(catalog, payload):
    """Resolve the current project preview on the bridge worker, without refreshing the catalog."""
    requested = payload.get('path', '')
    rows = _pulse_rows(catalog, payload.get('paths'), requested)
    entries, requested = _pulse_files(catalog, rows, requested)
    files = [item for item, _ in entries]
    # Only retain failed stamps from this shortlist in memory. A new stamp
    # retries immediately, a temporary read failure retries after ten seconds.
    now = time.monotonic()
    previous = getattr(catalog, '_pulse_failures', {})
    failures = catalog._pulse_failures = {}
    for item, stamp in entries:
        key = item['path']
        if key != requested and previous.get(stamp, 0) > now:
            failures[stamp] = previous[stamp]
            continue
        if payload.get('stamp') == stamp:
            return dict(files=files, preview=None, path=key, stamp=stamp, unchanged=True)
        try:
            preview = inspect_file(catalog, dict(path=key, projectPath=next(iter(rows))))
        except (OSError, ValueError):
            files.remove(item)
            continue
        item.update(size=preview['size'], modified=preview['modified'])
        if preview['kind'] != 'other' or key == requested:
            return dict(files=files, preview=preview, path=key, stamp=preview['stamp'], unchanged=False)
        failures[preview['stamp']] = now + 10
    return dict(files=files, preview=None, path='', stamp='', unchanged=False)


def xml_part(package, name):
    info = package.getinfo(name)
    if info.file_size > 5 * 1024 ** 2:
        raise ValueError('文档内容过大')
    data = package.read(info)
    if b'<!DOCTYPE' in data or b'<!ENTITY' in data or b'\0' in data:
        raise ValueError('不支持的 XML 类型')
    return ElementTree.fromstring(data)


def office_text(path, suffix, page):
    with zipfile.ZipFile(path) as package:
        if suffix == 'xlsx':
            shared = []
            if 'xl/sharedStrings.xml' in package.namelist():
                bank = xml_part(package, 'xl/sharedStrings.xml')
                shared = [''.join(node.itertext()) for node in bank]
            names = sorted((entry for entry in package.namelist() if re.fullmatch(r'xl/worksheets/sheet\d+\.xml', entry)),
                           key=lambda name: int(re.search(r'\d+', name)[0]))
            sheet = xml_part(package, names[page])
            lines = []
            for row in sheet.findall('.//{*}row')[:80]:
                cells = []
                for cell in row.findall('{*}c')[:20]:
                    value = cell.findtext('{*}v', default='')
                    if cell.get('t') == 's' and value.isdigit():
                        value = shared[int(value)]
                    elif cell.get('t') == 'inlineStr':
                        value = ''.join(cell.itertext())
                    column = re.sub(r'[^A-Z]', '', cell.get('r', ''))
                    number = 0
                    for character in column[:3]:
                        number = number * 26 + ord(character) - 64
                    if number > 20:
                        break
                    cells.extend([''] * max(0, number - len(cells) - 1))
                    cells.append(value[:240])
                lines.append(cells)
            return dict(kind='table', cells=lines, pages=len(names), label='工作表摘录 · 前 80 行 × 20 列')
        names = ['word/document.xml'] if suffix == 'docx' else sorted(
            (entry for entry in package.namelist() if re.fullmatch(r'ppt/slides/slide\d+\.xml', entry)),
            key=lambda name: int(re.search(r'\d+', name)[0]))
        tree = xml_part(package, names[page])
        lines = [''.join(node.text or '' for node in para.findall('.//{*}t'))
                 for para in tree.findall('.//{*}p')[:500]]
        return dict(kind='text', text='\n'.join(filter(None, lines))[:16000], pages=len(names), label='正文摘录')


def image_data(image):
    from PySide6.QtCore import QBuffer, QIODevice
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if image.isNull() or not image.save(buffer, 'PNG'):
        raise ValueError('图片读取失败')
    return 'data:image/png;base64,' + base64.b64encode(bytes(buffer.data())).decode('ascii')


def _preview_stamp(key, info, page):
    # An editor can replace a file without changing its size or modification time.
    return (f'{key}:{page}:{info.st_dev}:{info.st_ino}:{info.st_size}:'
            f'{info.st_mtime_ns}:{info.st_ctime_ns}')


def inspect_file(catalog, payload):
    from PySide6.QtCore import QSize, Qt
    from PySide6.QtGui import QImageReader
    from PySide6.QtPdf import QPdfDocument

    key = payload['path']
    project = _project(catalog, payload['projectPath']) if 'projectPath' in payload else None
    owner = _owner(_locations(catalog), key)
    if owner is not None:
        actual = _project(catalog, owner)
        if project is not None and actual != project:
            raise ValueError('文件不属于当前项目。')
    elif not any(item['path'] == key and item['isFile']
                 for _, row in _project_rows(catalog, project) for item in row.get('artifacts', [])):
        raise ValueError('仅可预览已索引的项目文件或已登记产物。')
    path = catalog.source(key)
    # Short names on Windows must not bypass a more specific directory boundary.
    if path.resolve(strict=True).relative_to(catalog.root).as_posix().casefold() != key.casefold():
        raise ValueError('请使用文件的工作区相对路径。')
    info = path.stat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError('文件已移动或无法访问。')
    page = max(0, int(payload.get('page', 0)))
    stamp = _preview_stamp(key, info, page)
    if payload.get('stamp') == stamp:
        return dict(unchanged=True, path=key, stamp=stamp)
    suffix = path.suffix.lower().lstrip('.')
    meta = dict(path=key, stamp=stamp, size=info.st_size, modified=info.st_mtime, page=page, pages=1, kind='other',
                label='提供文件信息，可前往所在目录查看原件')
    try:
        if suffix in TEXT:
            with path.open('rb') as stream:
                head = stream.read(49152)
            if head.startswith((b'\xff\xfe', b'\xfe\xff')):
                text = head.decode('utf-16', 'replace')
            elif b'\x00' in head:
                return meta
            else:
                text = head.decode('utf-8-sig', 'replace')
                if text.count('\ufffd') > 2:
                    text = head.decode('gb18030', 'replace')
            meta.update(kind='text', text=text[:16000],
                        label='文本摘录' if info.st_size > len(head) or len(text) > 16000 else '纯文本')
        elif info.st_size > _BINARY_PREVIEW_LIMIT:
            meta['label'] = '大文件仅显示信息，可前往所在目录查看'
        elif suffix in OFFICE:
            meta.update(office_text(path, suffix, page))
        elif suffix == 'pdf':
            pdf = QPdfDocument(None)
            if pdf.load(str(path)) != QPdfDocument.Error.None_ or page >= pdf.pageCount():
                raise ValueError('PDF 不可读')
            target = pdf.pagePointSize(page).toSize().scaled(QSize(1420, 1750), Qt.AspectRatioMode.KeepAspectRatio)
            meta.update(kind='image', image=image_data(pdf.render(page, target)), pages=pdf.pageCount(), label='PDF')
            pdf.close()
        elif suffix in IMAGES:
            reader = QImageReader(str(path), suffix.encode('ascii'))
            reader.setAutoDetectImageFormat(False)
            reader.setAutoTransform(True)
            source = reader.size()
            if not source.isValid() or source.width() * source.height() > 32000000:
                raise ValueError('图片尺寸超限')
            if source.width() > 1600 or source.height() > 1400:
                reader.setScaledSize(source.scaled(QSize(1600, 1400), Qt.AspectRatioMode.KeepAspectRatio))
            meta.update(kind='image', image=image_data(reader.read()), label=f'{source.width()} × {source.height()}')
    except (OSError, ValueError, KeyError, IndexError, zipfile.BadZipFile, zlib.error,
            ElementTree.ParseError, RuntimeError):
        meta['label'] = '无法生成预览，文件可能已加密、内容过大或格式不受支持'
    return meta
