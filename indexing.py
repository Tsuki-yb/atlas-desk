import datetime
import json
import sqlite3
import zlib
from collections import Counter
from contextlib import closing
from pathlib import Path
from hashlib import sha256
from heapq import nsmallest

from preview import highlights


# Inventory remains complete for browsing and statistics. These paths only
# affect the interpretation of a scan delta as project progress.
NOISE_DIRS = {'build', 'dist', 'out', 'target', 'obj', 'bin', 'debug', 'release',
              'node_modules', '__pycache__', 'cache', 'caches', 'logs', 'coverage',
              'tmp', 'temp', 'venv', 'site-packages', '_internal'}
NOISE_SUFFIXES = {'.pyc', '.pyo', '.obj', '.o', '.pdb', '.log', '.tmp', '.bak', '.class'}


def meaningful_file(key, name):
    parts = (key + '/' + name).replace('\\', '/').casefold().split('/')
    # The registered project name itself may legitimately be 'release' or 'out'.
    folders = parts[2:-1]
    return not any(part in NOISE_DIRS or part.startswith(('build-', 'build_', 'cmake-build-', 'release-'))
                   or (part.startswith('build') and part[5:].isdigit()) for part in folders) and Path(parts[-1]).suffix not in NOISE_SUFFIXES


def delivery_paths(catalog):
    return {artifact['path'].casefold() for record in catalog.ai.values()
            for artifact in record.get('artifacts', [])}


def delivery_file(key, name, artifacts, is_file=False):
    path = (key if is_file else f'{key}/{name}').casefold()
    if path in artifacts:
        return True
    parent = path.rpartition('/')[0]
    while parent:
        if parent in artifacts:
            return meaningful_file('area/project', path[len(parent) + 1:])
        parent = parent.rpartition('/')[0]
    return key.split('/')[0].casefold() == 'deliverables' and meaningful_file(key, name)


def rule_match(key, exclusions):
    parts = key.lower().split('/')
    return any(entry in parts or key.lower() == entry or key.lower().startswith(entry + '/') for entry in exclusions)


def describe(source, files, notes, modified, key=None):
    types = Counter()
    size = 0
    latest = []
    content_modified = 0
    for name, (length, stamp) in files.items():
        size += length
        types[Path(name).suffix[1:].upper() or '无扩展名'] += 1
        modified = max(modified, stamp / 1e9)
        if meaningful_file(key or 'area/' + source.name, name):
            content_modified = max(content_modified, stamp / 1e9)
        if len(latest) < 4 or stamp > latest[-1][0]:
            latest.append((stamp, name))
            latest = sorted(latest, reverse=True)[:4]
    return dict(count=len(files), size=size, modified=modified,
                contentModified=content_modified, types=types.most_common(6),
                recent=[name for _, name in latest], highlights=highlights(files), errors=notes['errors'],
                skipped=notes['skipped'], isFile=source.is_file())


def refresh(catalog, candidates, progress, *, dirty_paths=None):
    """Refresh the complete catalog, or locations covered by trusted dirty paths.

    A caller must provide the complete candidate set and use a full scan on
    watcher overflow, offline recovery, rule changes or uncertain invalidation.
    """
    index = catalog.file.with_suffix('.sqlite')
    index.parent.mkdir(parents=True, exist_ok=True)
    stats = {}
    changes = []
    counts = Counter()
    baseline = not catalog.state.get('indexed')
    artifacts = delivery_paths(catalog)
    dirty = None if baseline or dirty_paths is None else {
        str(path).replace('\\', '/').strip('/').casefold() for path in dirty_paths
    }
    with closing(sqlite3.connect(index)) as store, store:
        store.execute('CREATE TABLE IF NOT EXISTS inventory (name TEXT PRIMARY KEY, files BLOB)')
        columns = {row[1] for row in store.execute('PRAGMA table_info(inventory)')}
        if 'signature' not in columns:
            store.execute('ALTER TABLE inventory ADD COLUMN signature TEXT')
        indexed = {row[0] for row in store.execute('SELECT name FROM inventory')}
        for number, key in enumerate(sorted(candidates), 1):
            prior = catalog.stats.get(key, {})
            normalized = key.casefold()
            if (dirty is not None and prior and key in indexed and not prior.get('missing')
                    and not prior.get('errors') and 'contentModified' in prior
                    and not any(not path or normalized == path or normalized.startswith(path + '/')
                                or path.startswith(normalized + '/') for path in dirty)):
                stats[key] = prior.copy()
                counts['cached'] += 1
                continue
            if progress:
                progress(f'正在核对 {number} / {len(candidates)}　{key}')
            try:
                source = catalog.source(key)
                notes = Counter()
                base = source.parent if source.is_file() else source
                files = {str(item)[len(str(base)) + 1:].replace('\\', '/'): [info.st_size, info.st_mtime_ns]
                         for item, info in catalog.walk(source, notes)}
                modified = source.stat().st_mtime
            except (OSError, ValueError) as error:
                catalog.warnings.append(f'{key}：{error}')
                continue
            encoded = json.dumps(files, ensure_ascii=False, separators=(',', ':')).encode()
            signature = sha256(encoded).hexdigest()
            cached = store.execute('SELECT signature FROM inventory WHERE name=?', (key,)).fetchone()
            reusable = (prior and 'contentModified' in prior and not prior.get('missing')
                        and not (prior.get('errors') or notes['errors']))
            if cached and cached[0] == signature and reusable and 'highlights' in prior:
                counts['cached'] += 1
                stats[key] = dict(prior, skipped=notes['skipped'])
                continue
            result = store.execute('SELECT files FROM inventory WHERE name=?', (key,)).fetchone()
            old = json.loads(zlib.decompress(result[0])) if result else {}
            if result and old == files and prior and 'contentModified' in prior and not prior.get('missing') and not (prior.get('errors') or notes['errors']):
                counts['cached'] += 1
                stats[key] = dict(prior, skipped=notes['skipped'])
                if 'highlights' not in prior:
                    stats[key]['highlights'] = highlights(files)
                store.execute('UPDATE inventory SET signature=? WHERE name=?', (signature, key))
                continue
            counts['updated'] += 1
            stats[key] = describe(source, files, notes, modified, key)
            if notes['errors']:
                catalog.warnings.append(f'{key}：目录读取不完整，保留上次文件对比基准。')
                continue
            # A newly discovered or registered location establishes its own baseline.
            if not baseline and result:
                for label, names in [('新增', files.keys() - old.keys()), ('移除', old.keys() - files.keys()),
                                     ('修改', {name for name in files.keys() & old.keys() if files[name] != old[name]})]:
                    counts[label] += len(names)
                    if names:
                        meaningful = [name for name in names if delivery_file(key, name, artifacts, stats[key]['isFile'])] if label != '移除' else []
                        changes.append(dict(path=key, kind=label, count=len(names), files=nsmallest(100, names),
                                            meaningfulCount=len(meaningful), meaningfulFiles=nsmallest(100, meaningful)))
            packed = zlib.compress(encoded, 1)
            store.execute('INSERT OR REPLACE INTO inventory (name, files, signature) VALUES (?,?,?)',
                          (key, packed, signature))
        for key, prior in catalog.stats.items():
            if key in stats or catalog.ignored(key):
                continue
            if key not in candidates and (catalog.root / key).exists():
                continue
            stats[key] = dict(prior, missing=True)
            if not prior.get('missing'):
                changes.append(dict(path=key, kind='路径失效', count=prior['count'], files=[]))
        for (key,) in store.execute('SELECT name FROM inventory').fetchall():
            if key not in stats:
                store.execute('DELETE FROM inventory WHERE name=?', (key,))
    catalog.state['indexed'] = True
    catalog.state['delta'] = dict(baseline=baseline, totals=counts, groups=changes)
    if changes:
        inbox = catalog.state.setdefault('inbox', [])
        inbox.insert(0, dict(time=datetime.datetime.now().timestamp(), groups=changes))
        del inbox[10:]
    return stats


def measure(catalog):
    today = datetime.date.today()
    week = (today - datetime.timedelta(days=today.weekday())).isoformat()
    totals = Counter()
    covered = set()
    for key in sorted(catalog.stats, key=lambda name: name.count('/')):
        item = catalog.row(key)
        if item.get('missing') or any(parent.as_posix() in covered for parent in Path(key).parents):
            continue
        covered.add(key)
        totals[item['project']] += item['size']
    history = catalog.state.setdefault('weeks', {})
    history[week] = dict(totals)
    for key in sorted(history)[:-13]:
        del history[key]
