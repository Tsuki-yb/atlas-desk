import hashlib
import json
import os
import re
import shutil
import tempfile
import time
import uuid
import zipfile
from collections import Counter
from pathlib import Path

from catalog import excluded, linked, walk


def stamp(info):
    return info.st_size, info.st_mtime_ns, info.st_dev, info.st_ino


def destination(catalog):
    target = Path(catalog.state['destination'])
    if not target.is_absolute() or target == target.parent:
        raise ValueError('请从文件夹选择器指定归档区。')
    if target.is_symlink() or (target.exists() and linked(target.lstat())):
        raise ValueError('归档区不能是链接。')
    target = target.resolve()
    if target.is_relative_to(catalog.root) and not target.is_relative_to(catalog.root / 'archives'):
        raise ValueError('工作区内仅允许写入 archives。也可选择其他位置的文件夹。')
    if target != catalog.root / 'archives' and not target.is_dir():
        raise ValueError('归档区不可用，请检查磁盘连接或重新选择。')
    return target


RESOURCE = re.compile(r'''["'(]\s*([^"'()\r\n<>]{1,240}?\.(?:png|jpe?g|webp|gif|bmp|svg|ico|tiff?|woff2?|ttf|otf|csv|tsv|json|xlsx?|pdf|docx|mp3|mp4|wav|exe|bat|cmd|ps1|py|sh))(?=["')])''', re.I)
# Additional development output that can be recreated from source.
DEV_CACHE = {'__pypackages__', '.venv', 'coverage', 'htmlcov', '.pytest_cache',
             '.mypy_cache', '.ruff_cache', '.tox', '.next', '.nuxt'}
TOOL_MANIFESTS = {'requirements.txt': 'python', 'pyproject.toml': 'python',
                  'Pipfile': 'python', 'package.json': 'node', 'package-lock.json': 'npm',
                  'pnpm-lock.yaml': 'pnpm', 'yarn.lock': 'yarn', 'Cargo.toml': 'cargo',
                  'go.mod': 'go', 'CMakeLists.txt': 'cmake', 'Makefile': 'make'}


def cache_path(name):
    return any(part.casefold() in DEV_CACHE for part in name.split('/'))


def owner_for(rows, name):
    return next((row for row in rows if name == row['path'] or name.startswith(row['path'] + '/')), {})


def availability(path):
    try:
        path.stat()
        return 'available'
    except FileNotFoundError:
        return 'missing' if Path(path.anchor).exists() else 'offline'
    except OSError:
        return 'unavailable'


def tool_dependencies(items):
    tools = {}
    for name in sorted(items):
        path = Path(name)
        command = TOOL_MANIFESTS.get(path.name)
        if command:
            tools.setdefault(command, dict(name=command, source=name,
                                            status='available' if shutil.which(command) else 'missing',
                                            type='command'))
    return list(tools.values())


READABLE = {'.md', '.html', '.css', '.js', '.py', '.tex', '.json', '.xml', '.ts', '.vue', '.tsx', '.jsx'}


def references(catalog, items):
    found = {}
    missed = set()
    external = {}
    tools = {}
    scanned = skipped = 0
    for name, original in sorted(items.items()):
        if Path(name).suffix.lower() not in READABLE:
            continue
        if original[0] > 1048576 or scanned >= 600:
            skipped += 1
            continue
        path = catalog.source(name)
        scanned += 1
        text = path.read_text(encoding='utf-8-sig', errors='ignore')
        for match in RESOURCE.finditer(text):
            value = match[1].strip().replace('\\', '/')
            if any(char in value for char in '{}$*?') or value.startswith('#'):
                continue
            if ':' in value or value.startswith('/'):
                candidate = Path(value)
                if (candidate.is_absolute() and not value.startswith('//') and
                        len(external) < 100 and not any(excluded(part) for part in candidate.parts[1:])):
                    if candidate.is_relative_to(catalog.root):
                        value = candidate.relative_to(catalog.root).as_posix()
                    else:
                        external[value] = dict(path=value, source=name, status=availability(candidate))
                        continue
                else:
                    continue
                candidate = catalog.root / value
            else:
                candidate = Path(os.path.normpath(path.parent / value))
            if not candidate.is_relative_to(catalog.root):
                continue
            key = candidate.relative_to(catalog.root).as_posix()
            if key.startswith('tools/') and key not in items:
                if len(tools) < 100 and not any(excluded(part) for part in key.split('/')):
                    tools[key] = dict(name=key, source=name, type='workspace',
                                      status=availability(candidate))
                continue
            if key in items or cache_path(key) or any(excluded(part) for part in key.split('/')):
                continue
            try:
                actual = catalog.key(key)
                if actual not in items and (catalog.root / actual).is_file():
                    found[actual] = name
            except FileNotFoundError:
                missed.add(value)
            except (OSError, ValueError):
                continue
    return dict(found=found, missing=sorted(missed)[:40], missingCount=len(missed),
                external=list(external.values()), tools=list(tools.values()), scanned=scanned, skipped=skipped)


def collect(catalog, payload):
    project = payload['project']
    selected = set(payload['paths'])
    if not selected or not project:
        raise ValueError('请至少选择一条记录。')
    notes = Counter()
    items = {}
    records = []
    resources = set()
    rows = sorted((catalog.row(key) for key in catalog.stats),
                  key=lambda row: len(row['path']), reverse=True)
    unselected = set(catalog.stats) - selected
    for key in sorted(selected):
        if key not in catalog.stats or catalog.stats[key].get('missing'):
            raise ValueError('所选记录已失效，请重新扫描。')
        row = catalog.row(key)
        if row['project'] != project and project not in row['shared']:
            raise ValueError('项目归属已改变，请刷新后重试。')
        source = catalog.source(key)
        records.append({field: row.get(field) for field in ('path', 'kind', 'project', 'title', 'stage', 'summary', 'detail', 'tags', 'source', 'agent', 'final', 'projectId', 'shared', 'artifacts', 'archiveDefault')})
        blocked = tuple(child + '/' for child in unselected if child.startswith(key + '/'))
        def ignore(filename):
            name = Path(filename).relative_to(catalog.root).as_posix()
            return cache_path(name) or catalog.ignored(name) or (blocked and (name + '/').startswith(blocked))
        if cache_path(key):
            raise ValueError('不能归档开发缓存。')
        for path, info in walk(source, notes, strict=True, ignore=ignore):
            name = path.relative_to(catalog.root).as_posix()
            if blocked and (name + '/').startswith(blocked):
                notes['skipped'] += 1
                continue
            items[name] = stamp(info)
            if owner_for(rows, name).get('kind', row['kind']) == 'asset':
                resources.add(name)
    deps = references(catalog, items) if payload.get('checkRefs') else dict(scanned=0, skipped=0, missing=[])
    deps.setdefault('found', {})
    # Explicitly registered deliverable files may live outside selected directories.
    for row in rows:
        if row['project'] != project:
            continue
        for artifact in row.get('artifacts', []):
            key = artifact['path']
            if key in items or cache_path(key):
                continue
            try:
                path = catalog.source(key)
                if path.is_file():
                    deps['found'].setdefault(key, row['path'])
            except (OSError, ValueError):
                pass
    for key in payload.get('extras', []):
        if key not in deps.get('found', {}):
            raise ValueError('依赖范围已变化，请重新检查。')
        items[key] = stamp(catalog.source(key).stat())
        if owner_for(rows, key).get('kind') not in ('out', 'code'):
            resources.add(key)
    if not items:
        raise ValueError('所选目录没有可打包的普通文件。')
    return items, records, notes, resources, deps


def review(catalog, payload, items, resources, deps, written):
    project = payload['project']
    selected = set(payload['paths'])
    rows = sorted((catalog.row(key) for key in catalog.stats),
                  key=lambda row: len(row['path']), reverse=True)
    scope = []
    for row in rows:
        if row['project'] != project and project not in row.get('shared', []):
            continue
        key = row['path']
        scope.append(dict(path=key, title=row['title'], kind=row['kind'], owner=row['project'],
                          shared=row.get('shared', []), default=row.get('archiveDefault', True),
                          status='missing' if row.get('missing') else 'selected' if key in selected else 'omitted'))
    ownership = []
    for name in sorted(set(resources) | set(deps.get('found', {}))):
        row = owner_for(rows, name)
        ownership.append(dict(path=name, owner=row.get('project'), shared=row.get('shared', []),
                              source=deps.get('found', {}).get(name), included=name in items))
    artifacts = []
    for row in rows:
        if row['project'] != project:
            continue
        for artifact in row.get('artifacts', []):
            key = artifact['path']
            included = key in items or any(name.startswith(key + '/') for name in items)
            status = 'included' if included else 'omitted'
            if not included:
                try:
                    catalog.source(key)
                except FileNotFoundError:
                    status = 'missing'
                except (OSError, ValueError):
                    status = 'unavailable'
            artifacts.append(dict(path=key, title=artifact['title'], status=status))
    tools = tool_dependencies(items) + deps.get('tools', [])
    for row in rows:
        if row['path'].startswith('tools/') and (row['project'] == project or
                project in row.get('shared', [])):
            tools.append(dict(name=row['path'], type='workspace', status='missing' if row.get('missing') else
                              'included' if row['path'] in selected else 'available', source=row['title']))
    return dict(scope=scope, ownership=ownership, artifacts=artifacts, tools=tools,
                external=deps.get('external', []), restoredRoot=str(catalog.root),
                inherited=len(items) - len(written),
                scanLimited=not payload.get('checkRefs') or bool(deps.get('skipped')),
                exclusions='按工作区排除规则、敏感名称、链接及开发缓存过滤；不检查正文中的凭据。')


def manifest(path):
    with zipfile.ZipFile(path) as bundle:
        return json.loads(bundle.read('atlas-manifest.json'))


def fingerprint(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def chain(path):
    current = Path(path)
    seen = set()
    expected = None
    while True:
        if current in seen or len(seen) >= 32 or linked(current.lstat()):
            raise ValueError('归档链无效，请改用完整快照。')
        seen.add(current)
        data = manifest(current)
        if expected and fingerprint(data) != expected:
            raise ValueError('归档基包与记录不符，不能继续。')
        yield current, data
        parent = data.get('base')
        if not parent:
            break
        filename = parent['file']
        if not re.fullmatch(r'[\w-]+\.zip', filename) or not parent.get('id'):
            raise ValueError('归档基包路径无效。')
        expected = parent['id']
        current = current.with_name(filename)


def location(name, entry):
    return ('resources/' if entry.get('resource') else 'workspace/') + name


def check_zip(path, expected=None, manifest_id=None):
    latest = None
    inherited = {}
    for current, data in chain(path):
        files = data['files']
        if latest is None:
            if manifest_id is not None and fingerprint(data) != manifest_id:
                raise ValueError('归档清单与完成核验时的指纹不一致。')
            latest = files
            if expected is not None and expected != files:
                raise ValueError('归档清单与预期不一致。')
        for name, entry in inherited.items():
            if files.get(name) != entry:
                raise ValueError(f'基包无法提供声明的文件：{name}')
        written = set(data.get('written', files))
        inherited = {name: entry for name, entry in files.items() if name not in written}
        with zipfile.ZipFile(current) as bundle:
            if len(bundle.namelist()) != len(written) + 1:
                raise ValueError('压缩包文件数与清单不一致。')
            for name in written:
                entry = files[name]
                if not name or '\\' in name or ':' in name or any(part in ('', '.', '..') for part in name.split('/')):
                    raise ValueError('压缩包包含非法路径。')
                arcname = location(name, entry)
                with bundle.open(arcname) as content:
                    if bundle.getinfo(arcname).file_size != entry['size'] or hashlib.file_digest(content, 'sha256').hexdigest() != entry['sha256']:
                        raise ValueError(f'文件校验失败：{name}')
    if inherited:
        raise ValueError('增量包缺少基包。')
    return len(latest)


def base_for(catalog, payload, target):
    if not payload.get('increment'):
        return None, {}
    for entry in catalog.history:
        path = Path(entry['file'])
        if entry['project'] == payload['project'] and path.parent == target:
            if entry.get('depth', 0) >= 9:
                raise ValueError('已有 9 层增量，请创建完整快照。')
            previous = manifest(path)
            recorded = (entry.get('verification') or {}).get('manifest')
            if recorded and fingerprint(previous) != recorded:
                raise ValueError('基包清单与归档完成时的指纹不一致。')
            if previous['project'] != payload['project']:
                raise ValueError('归档项目不匹配。')
            return dict(file=path.name, id=fingerprint(previous), depth=entry.get('depth', 0) + 1), previous['files']
    raise ValueError('当前归档区没有此项目的基包，请先创建完整快照。')


def plan(catalog, payload):
    target = destination(catalog)
    items, records, notes, resources, deps = collect(catalog, payload)
    base, previous = base_for(catalog, payload, target)
    inherited = {}
    if base:
        for name, original in items.items():
            prior = previous.get(name)
            if prior and prior['size'] == original[0] and bool(prior.get('resource')) == (name in resources):
                with catalog.source(name).open('rb') as stream:
                    if hashlib.file_digest(stream, 'sha256').hexdigest() == prior['sha256']:
                        inherited[name] = prior
    removed = sorted(previous.keys() - items.keys())
    written = sorted(items.keys() - inherited.keys())
    details = review(catalog, payload, items, resources, deps, written)
    # Conservative uncompressed estimate, including ZIP headers and manifest overhead.
    estimate = sum(items[name][0] + 512 + 8 * len(name.encode('utf-8')) for name in written)
    estimate += sum(512 + 8 * len(name.encode('utf-8')) for name in items)
    estimate += len(json.dumps([records, details], ensure_ascii=False).encode('utf-8')) + 1048576
    details['estimatedBytes'] = estimate
    signature = fingerprint([str(target), records, items, base, sorted(resources), written, details])
    summary = dict(token=signature, size=sum(info[0] for info in items.values()), count=len(items),
                   skipped=notes['skipped'], destination=str(target), resources=len(resources), deps=deps,
                   base=base, removed=removed, written=len(written), required=sum(items[name][0] for name in written),
                   sample=[('资源 / ' if name in resources else '') + name for name in written],
                   review=details, free=shutil.disk_usage(target if target.exists() else target.parent).free)
    return summary, (items, resources, inherited, written), records


def filename(target, project, mode):
    label = re.sub(r'[^\w-]+', '-', project).strip('-')[:52] or 'project'
    return target / f'{time.strftime("%Y%m%d-%H%M%S")}_{label}_{mode}_{uuid.uuid4().hex[:8]}.zip'


def publish(catalog, final, data, write, progress, guard=None):
    final.parent.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(prefix='.atlas-', suffix='.part', dir=final.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        with zipfile.ZipFile(temporary, 'w', zipfile.ZIP_DEFLATED, compresslevel=4, strict_timestamps=False) as bundle:
            write(bundle)
            bundle.writestr('atlas-manifest.json', json.dumps(data, ensure_ascii=False, indent=2))
        progress('正在逐文件校验归档及基包…')
        verified_count = check_zip(temporary, data['files'])
        if guard:
            guard()
        if final.exists():
            raise FileExistsError('归档目标已存在。')
        temporary.rename(final)
    finally:
        temporary.unlink(missing_ok=True)
    catalog.history.insert(0, dict(project=data['project'], created=data['created'], file=str(final),
                                   count=len(data['files']), paths=[row['path'] for row in data['records']],
                                   size=final.stat().st_size, original=sum(entry['size'] for entry in data['files'].values()),
                                   depth=(data.get('base') or {}).get('depth', 0), written=len(data['written']),
                                   verification=dict(algorithm='SHA-256', count=verified_count, time=time.time(),
                                                     manifest=fingerprint(data)), restore=data.get('restore')))
    catalog.save()
    return catalog.view()


def archive(catalog, payload, progress):
    summary, (items, resources, digests, written), records = plan(catalog, payload)
    if summary['token'] != payload.get('token'):
        raise ValueError('文件或项目已改变，请重新预览后归档。')
    if summary['free'] < summary['review']['estimatedBytes']:
        raise ValueError('归档区可用空间不足。')
    project = payload['project']
    final = filename(destination(catalog), project, 'delta' if summary['base'] else 'full')
    data = dict(project=project, created=time.time(), records=records, files=digests,
                base=summary['base'], removed=summary['removed'], written=written,
                review=summary['review'], restore=dict(root=str(catalog.root),
                mapping={'workspace/': '', 'resources/': ''}, mode='delta' if summary['base'] else 'full'))

    def write(bundle):
        last = 0
        for number, name in enumerate(written, 1):
            source = catalog.source(name)
            original = items[name]
            digest = hashlib.sha256()
            entry = dict(size=original[0], resource=name in resources)
            with source.open('rb') as reader:
                if stamp(os.fstat(reader.fileno())) != original:
                    raise ValueError(f'文件已改变：{name}')
                info = zipfile.ZipInfo.from_file(source, location(name, entry), strict_timestamps=False)
                info.compress_type = zipfile.ZIP_DEFLATED
                with bundle.open(info, 'w', force_zip64=True) as writer:
                    while chunk := reader.read(1048576):
                        writer.write(chunk)
                        digest.update(chunk)
                if stamp(os.fstat(reader.fileno())) != original:
                    raise ValueError(f'打包时文件发生变化：{name}')
            digests[name] = dict(entry, sha256=digest.hexdigest())
            if time.monotonic() - last > .25:
                progress(f'正在打包 {number} / {len(written)}')
                last = time.monotonic()

    def guard():
        if plan(catalog, payload)[0]['token'] != summary['token']:
            raise ValueError('打包过程中项目发生变化，请重新预览。')
        # Confirm the verified ZIP represents the live source at completion.
        for name, entry in digests.items():
            with catalog.source(name).open('rb') as stream:
                if (stamp(os.fstat(stream.fileno())) != items[name]
                        or hashlib.file_digest(stream, 'sha256').hexdigest() != entry['sha256']
                        or stamp(os.fstat(stream.fileno())) != items[name]):
                    raise ValueError(f'归档核验期间文件已改变：{name}')

    return publish(catalog, final, data, write, progress, guard)


def consolidate(catalog, index, progress):
    path = Path(catalog.history[index]['file'])
    recorded = (catalog.history[index].get('verification') or {}).get('manifest')
    check_zip(path, manifest_id=recorded)
    latest = manifest(path)
    needed = set(latest['files'])
    final = filename(path.parent, latest['project'], 'full')
    output = dict(latest, created=time.time(), written=sorted(needed), base=None, removed=[])
    if latest.get('restore'):
        output['restore'] = dict(latest['restore'], mode='full')
    if latest.get('review'):
        output['review'] = dict(latest['review'], inherited=0)

    def write(bundle):
        for current, data in chain(path):
            with zipfile.ZipFile(current) as source:
                for name in needed.intersection(data.get('written', data['files'])):
                    member = location(name, latest['files'][name])
                    with source.open(member) as reader, bundle.open(member, 'w', force_zip64=True) as writer:
                        shutil.copyfileobj(reader, writer)
                    needed.remove(name)
        if needed:
            raise ValueError('缺少依赖包。')

    return publish(catalog, final, output, write, progress)
