import hashlib
import json
import os
import re
import stat
import tempfile
import time
from collections import Counter
from pathlib import Path, PurePosixPath

from names import translate
from workspaces import portable_home
from indexing import measure, refresh, rule_match
from acceptance import parse_artifacts, reconcile, OPEN_TYPES
from progress import build_progress, retain_changes
from shelf import load_shelf
from project_labels import adopt_identity, classify, read_labels, seeds
import portfolio
import deliverables_view


AREAS = {'work': 'work', 'projects': 'code', 'project': 'code', 'tools': 'code', 'deliverables': 'out',
         'docs': 'out', 'outputs': 'out', 'assets': 'asset', 'resources': 'asset'}
KINDS = {'work': '工作目录', 'code': '工程源码', 'out': '产物目录', 'asset': '资源素材'}
STAGES = {'work': ['进行中', '待复核', '已完成', '已暂停'], 'code': ['开发中', '维护中', '已封版'],
          'out': ['待验收', '已定稿', '已交付', '已替代'], 'asset': ['在用', '备用', '已停用']}
RESERVED = {'archives', 'archive', 'tmp', 'temp', 'quarantine', 'atlas-registry', 'node_modules',
            '__pycache__', 'venv', 'cache', 'caches', 'logs', 'credentials', 'apikey', 'secrets',
            'system volume information', '$recycle.bin', 'appdata', 'windows', 'programdata'}
SENSITIVE = re.compile(r'(^|[-_. ])(secrets?|api[-_ ]?keys?|access[-_ ]?keys?|passwords?|passwd|'
                       r'credentials?|private[-_ ]?key|tokens?|id_rsa|id_ed25519|cookies?|auth|'
                       r'github[-_ ]?key|config\.local)([-_. ]|$)|密钥|密码|凭据|授权码|'
                       r'\.(pem|key|pfx|p12|kdbx|jks|ppk|env)$', re.I)


def excluded(name):
    return (name.startswith(('.', '~$', '$')) or name.lower() in RESERVED or SENSITIVE.search(name)
            or name.rstrip(' .') != name or ':' in name or '\\' in name)


def linked(info):
    return (stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400
            or (stat.S_ISREG(info.st_mode) and info.st_nlink > 1))


def safe_path(root, relative, *, record=False):
    relative = str(relative).replace('\\', '/')
    parts = relative.split('/')
    if not relative or any(not part or excluded(part) for part in parts):
        raise ValueError('路径必须在工作区内，不能含隐藏项、敏感项或上级路径。')
    if record and len(parts) < 2 and parts[0].lower() in AREAS:
        raise ValueError('请选择分类下的具体项目，不能登记整个分类。')
    path = root
    for part in parts:
        if hasattr(os.path, 'isreserved') and os.path.isreserved(part):
            raise ValueError('不支持系统保留名称。')
        path = path / part
        if linked(path.lstat()):
            raise ValueError('不支持链接、联接点或多重硬链接。')
    if not path.resolve(strict=True).is_relative_to(root):
        raise ValueError('路径超出当前工作区。')
    return path


def save_json(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as stream:
        json.dump(content, stream, ensure_ascii=False)
    os.replace(stream.name, path)


def clean(data):
    if not isinstance(data, dict):
        raise ValueError('登记内容须为 JSON 对象。')
    fields = {}
    for key, limit in {'title': 100, 'project': 300, 'kind': 12, 'stage': 20, 'summary': 1200,
                       'detail': 300, 'tags': 200, 'agent': 60, 'lang': 20}.items():
        if key not in data:
            continue
        value = data[key]
        if not isinstance(value, str) or len(value) > limit or '\x00' in value:
            raise ValueError(f'{key} 应为不超过 {limit} 字的文本。')
        fields[key] = value.strip()
    if 'kind' in fields and fields['kind'] not in KINDS:
        raise ValueError('目录类型无效。')
    return fields


def walk(path, notes, strict=False, cached=None, ignore=None):
    try:
        info = cached or path.lstat()
        if linked(info) or excluded(path.name):
            notes['skipped'] += 1
            return
        if stat.S_ISREG(info.st_mode):
            yield path, info
        elif stat.S_ISDIR(info.st_mode):
            with os.scandir(path) as entries:
                for entry in entries:
                    if excluded(entry.name) or (ignore and ignore(entry.path)):
                        notes['skipped'] += 1
                    else:
                        try:
                            cached_info = None if strict else entry.stat(follow_symlinks=False)
                            yield from walk(Path(entry.path), notes, strict, cached_info, ignore)
                        except OSError:
                            if strict:
                                raise
                            notes['errors'] += 1
        else:
            notes['skipped'] += 1
    except OSError:
        if strict:
            raise
        notes['errors'] += 1


def summarize(path, walker=walk):
    notes = Counter()
    types = Counter()
    count = size = 0
    changed = path.stat().st_mtime
    is_file = path.is_file()
    base = path.parent if is_file else path
    recent = []
    for item, info in walker(path, notes):
        count += 1
        size += info.st_size
        changed = max(changed, info.st_mtime)
        types[item.suffix[1:].upper() or '无扩展名'] += 1
        if len(recent) < 4 or info.st_mtime > recent[-1][0]:
            recent.append((info.st_mtime, item.relative_to(base).as_posix()))
            recent = sorted(recent, reverse=True)[:4]
    return dict(count=count, size=size, modified=changed, types=types.most_common(6),
                recent=[name for _, name in sorted(recent, reverse=True)[:4]],
                skipped=notes['skipped'], errors=notes['errors'], isFile=is_file)


def workspace_root(root):
    path = Path(root).resolve(strict=True)
    if not path.is_dir() or path == path.parent or path == Path.home() or excluded(path.name):
        raise ValueError('请选择一个具体的工作区文件夹，不能选择整个磁盘、用户主目录或保留区。')
    app = portable_home()
    if app and path.is_relative_to(app):
        raise ValueError('请选择存放项目的文件夹，不能使用栖卷程序或其数据目录。')
    return path


class Catalog:
    def __init__(self, root, data, language):
        self.root = workspace_root(root)
        app = portable_home()
        self.app_key = app.relative_to(self.root).as_posix().casefold() if app and app.is_relative_to(self.root) else ''
        self.language = language
        identity = hashlib.sha256(os.path.normcase(str(self.root)).encode()).hexdigest()[:24]
        self.file = data / f'{identity}.json'
        self.state = json.loads(self.file.read_text(encoding='utf-8')) if self.file.exists() else {}
        self.edits = self.state.setdefault('edits', {})
        self.stats = self.state.setdefault('stats', {})
        self.history = self.state.setdefault('history', [])
        self.project_stars = self.state.setdefault('projectStars', [])
        self.state.setdefault('destination', str(self.root / 'archives'))
        self.warnings = []
        self.ai = self.state.get('ai', {})
        self.file_view = None
        self.rules = self.state.setdefault('rules', {'areas': dict(AREAS), 'depth': 1, 'exclude': []})
        self.versions = self.state.setdefault('versions', {})
        self.shared = self.state.setdefault('shared', {})
        self.finals = self.state.setdefault('finals', {})
        self.terms = self.state.setdefault('terms', {})
        self.reviewed = {}
        self.label_seeds = seeds(self.root)
        self.groups = {}
        self.inferred = {}
        self.organized = self.state.setdefault('organized', {})
        self.preferences = self.state.setdefault('preferences', {})
        self.preferences.setdefault('poll', True)
        self.preferences.setdefault('autoRegister', True)
        self.preferences.setdefault('mcpRegister', True)
        self.registration_batches = self.state.get('registrationBatches', [])
        self.preferences.setdefault('backgroundAI', False)

    def ignored(self, key):
        if self.app_key:
            normal = key.replace('\\', '/').casefold()
            if normal == self.app_key or normal.startswith(self.app_key + '/'):
                return True
        return rule_match(key, self.rules['exclude'])

    def source(self, key):
        if self.ignored(str(key).replace('\\', '/')):
            raise ValueError('已被工作区规则排除。')
        path = safe_path(self.root, key, record=True)
        if path.parent == self.root and path.name.lower() in self.rules['areas']:
            raise ValueError('不能将整个分区视作一条记录。')
        return path

    def walk(self, path, notes, strict=False):
        def ignore(filename):
            return self.ignored(filename[len(str(self.root)) + 1:].replace('\\', '/'))
        return walk(path, notes, strict, ignore=ignore if self.rules['exclude'] or self.app_key else None)

    def configure(self, payload, progress):
        depth = int(payload['depth'])
        areas = payload['areas']
        exclusions = [key.strip().lower().replace('\\', '/') for key in payload['exclude'] if key.strip()]
        if depth not in (1, 2, 3) or not isinstance(areas, dict) or not areas:
            raise ValueError('至少保留一个分区，层级为 1–3。')
        for key, kind in areas.items():
            if not key or '/' in key or excluded(key) or kind not in KINDS:
                raise ValueError(f'分区无效：{key}')
        if any(not part or part in ('.', '..') or ':' in part for key in exclusions for part in key.split('/')):
            raise ValueError('排除项请输入目录名或工作区相对路径。')
        self.rules = self.state['rules'] = dict(areas={key.lower(): kind for key, kind in areas.items()},
                                                depth=depth, exclude=exclusions)
        self.state['indexed'] = False
        return self.scan(progress)

    def save(self):
        save_json(self.file, self.state)

    def key(self, relative):
        path = self.source(relative)
        return path.resolve(strict=True).relative_to(self.root).as_posix()

    def registry_folders(self):
        for key in ['work', *self.state.get('localRegistries', [])]:
            try:
                if key != 'work':
                    if (not isinstance(key, str) or '/' not in key
                            or key.split('/')[0] not in ('work', 'projects', 'project') or self.ignored(key)):
                        continue
                parent = safe_path(self.root, key)
                folder = parent / ('atlas-registry' if key == 'work' else '.atlas-registry')
                if not linked(folder.lstat()) and folder.is_dir():
                    yield folder
            except (ValueError, OSError):
                continue

    def registrations(self):
        self.registration_batches = []
        entries = {}
        ordered = []
        for folder in self.registry_folders():
            try:
                for item in folder.glob('*.json'):
                    ordered.append((item.lstat().st_mtime_ns, item.as_posix(), item))
            except OSError as error:
                self.warnings.append(str(error))
        files = [item for _, _, item in sorted(ordered)]
        for item in files:
            warning_start = len(self.warnings)
            batch = dict(file=item.name, time=0, records=0, accepted=0, paths=[], projects=[], agents=[], artifacts=0,
                         method='MCP' if item.name.startswith('atlas-mcp-') else '盘点' if item.name.startswith('atlas-inventory-') else 'JSON')
            try:
                batch['relative'] = item.relative_to(self.root).as_posix()
            except ValueError:
                batch['relative'] = item.name
            try:
                info = item.lstat()
                batch['time'] = info.st_mtime
                if linked(info) or info.st_size > 131072 or not stat.S_ISREG(info.st_mode) or excluded(item.name):
                    raise ValueError('只接受 128 KB 内的普通 JSON 文件。')
                records = json.loads(item.read_text(encoding='utf-8-sig'))
                if not isinstance(records, list):
                    records = [records]
                batch['records'] = len(records)
                for ordinal, record in enumerate(records):
                    try:
                        fields = clean(record)
                        for name, limit in (('progress', 800), ('nextStep', 300), ('projectStage', 20)):
                            if name not in record:
                                continue
                            value = record[name]
                            if (not isinstance(value, str) or len(value) > limit or '\x00' in value
                                    or name == 'projectStage' and value.strip() not in ('进行中', '待验收', '已完成', '已暂停', '受阻')):
                                self.warnings.append(f'{item.name} 中的 {name} 无效，已忽略该字段。')
                                continue
                            fields[name] = value.strip()
                        key = self.key(record['path'])
                        if not fields.get('title') or not fields.get('project'):
                            raise ValueError('请提供译名 title 和项目 project。')
                        fields['agent'] = fields.get('agent') or 'AI'
                        project_id = record.get('projectId')
                        if project_id is not None:
                            if not isinstance(project_id, str) or not re.fullmatch(r'[\w.-]{1,96}', project_id):
                                raise ValueError('projectId 仅支持字母、数字、汉字、点、短划线和下划线。')
                            fields['projectId'] = project_id.casefold()
                        if 'archiveDefault' in record and type(record['archiveDefault']) is bool:
                            fields['archiveDefault'] = record['archiveDefault']
                        if 'artifacts' in record:
                            fields['artifacts'] = parse_artifacts(self, record['artifacts'], item.name)
                        labels = read_labels(record, self.warnings, item.name)
                        fields.update(labels)
                        fields.update(portfolio.read_fields(record, self.warnings, item.name))
                        versions = self.versions.setdefault(key, [])
                        source = item.name if item.parent.name == 'atlas-registry' else item.relative_to(self.root).as_posix()
                        revision = dict(file=source, time=info.st_mtime, fields=fields)
                        if revision not in versions:
                            versions.append(revision)
                        prior = entries.pop(key, {})
                        if fields.get('projectId') and prior.get('projectId') and fields['projectId'] != prior['projectId']:
                            prior = {}
                        entries[key] = {**prior, **fields}
                        if labels:
                            order = dict(prior.get('labelOrder', {}))
                            order.update({label: [info.st_mtime_ns, source, ordinal] for label in labels})
                            entries[key]['labelOrder'] = order
                        batch['accepted'] += 1
                        batch['artifacts'] += len(fields.get('artifacts', []))
                        if len(batch['paths']) < 40:
                            batch['paths'].append(key)
                        for field, target in [('project', 'projects'), ('agent', 'agents')]:
                            if fields[field] not in batch[target] and len(batch[target]) < 30:
                                batch[target].append(fields[field])
                    except (OSError, ValueError, TypeError, KeyError, RecursionError) as error:
                        location = record.get('path', '') if isinstance(record, dict) else ''
                        self.warnings.append(f'{item.name} · 第 {ordinal + 1} 条 {str(location)[:240]}：{error}')
            except (OSError, ValueError, TypeError, KeyError, RecursionError) as error:
                self.warnings.append(f'{item.name}：{error}')
            finally:
                batch['warningCount'] = len(self.warnings) - warning_start
                batch['warnings'] = self.warnings[warning_start:warning_start+12]
                self.registration_batches.append(batch)
        self.registration_batches = list(reversed(self.registration_batches[-200:]))
        return reconcile(self, entries)

    def discover(self):
        def descend(area, depth, docs):
            found = False
            for child in area.iterdir():
                key = child.relative_to(self.root).as_posix()
                if excluded(child.name) or self.ignored(key) or linked(child.lstat()):
                    continue
                if child.is_dir():
                    found = True
                    if depth > 1:
                        yield from descend(child, depth - 1, True)
                    else:
                        yield key
                elif docs:
                    found = True
                    yield key
            if not found and area.parent != self.root:
                yield area.relative_to(self.root).as_posix()

        for area in self.root.iterdir():
            if excluded(area.name) or self.ignored(area.name):
                continue
            try:
                if linked(area.lstat()) or not area.is_dir():
                    continue
                if area.name.lower() not in self.rules['areas']:
                    if area.name.lower() not in AREAS:
                        yield area.name
                    continue
                yield from descend(area, self.rules['depth'], area.name.lower() == 'docs')
            except OSError as error:
                self.warnings.append(str(error))

    def scan(self, progress=None, *, dirty_paths=None):
        from organizer import infer
        self.file_view = None
        self.warnings = []
        previous = self.ai
        self.ai = self.registrations()
        if dirty_paths is not None:
            # Registrations affect only their member inventories. Rebuild all project views below.
            changed = {key for key in previous.keys() | self.ai.keys()
                       if previous.get(key) != self.ai.get(key)}
            dirty_paths = set(dirty_paths) | changed
        candidates = set(self.discover()) | set(self.ai) | {key for key in self.edits if not self.ignored(key)}
        self.stats = self.state['stats'] = refresh(self, candidates, progress, dirty_paths=dirty_paths)
        self.inferred = infer(self)
        adopt_identity(self)
        measure(self)
        retain_changes(self)
        self.state['scanned'] = time.time()
        self.state['ai'] = self.ai
        self.state['registrationBatches'] = self.registration_batches
        self.save()
        return self.view()

    def row(self, relative):
        path = PurePosixPath(relative)
        ai = self.ai.get(relative, {})
        edit = self.edits.get(relative, {})
        group = self.groups.get(relative, {})
        suggestion = self.organized.get(relative, {})
        fields = {**ai, **edit}
        if edit.get('project') and edit['project'] != ai.get('project'):
            fields.pop('projectId', None)
            for field in ('projectType', 'projectTags', 'labelOrder'):
                fields.pop(field, None)
        kind = fields.get('kind') or self.rules['areas'].get(path.parts[0].lower(), 'work')
        name = path.name
        alias = self.reviewed.get(relative) or suggestion.get('title') or translate(name, self.language)
        if self.terms:
            words = sorted(self.terms, key=len, reverse=True)
            pattern = r'(?<![A-Za-z0-9])(?:' + '|'.join(map(re.escape, words)) + r')(?![A-Za-z0-9])'
            if re.search(pattern, name, re.I):
                alias = re.sub(pattern, lambda match: self.terms[match[0].lower()], name, flags=re.I)
        title = edit.get('title') or (ai.get('title') if ai.get('lang', self.language).split('-')[0] == self.language else '') or alias
        stage = fields.get('stage')
        project = (fields.get('project') or group.get('name') or self.inferred.get(relative)
                   or suggestion.get('project') or relative)
        overview = group.get('summary', '') if group.get('name') == project else ''
        if not fields.get('summary') and suggestion.get('summary'):
            fields['summary'] = suggestion['summary']
        return {**self.stats[relative], **fields, 'path': relative, 'name': name, 'title': title,
                'kind': kind, 'project': project, 'overview': overview,
                'inferred': not fields.get('project') and project != relative,
                'stage': stage if stage in STAGES[kind] else STAGES[kind][0],
                'source': 'ai' if ai else ('manual' if edit.get('manual') else 'auto'),
                'translated': title != name or not name.isascii() or self.language == 'en' or bool(edit.get('title')),
                'edited': bool(edit.get('manual')), 'alias': alias, 'reviewed': relative in self.reviewed,
                'shared': self.shared.get(relative, []) if kind == 'asset' else [],
                'final': self.finals.get(relative), 'revisions': len(self.versions.get(relative, [])),
                'revised': len(self.versions.get(relative, [])) > 1}

    def view(self):
        rows = [self.row(key) for key in self.stats]
        shelf = load_shelf(self)
        from clients import view as session_view
        from mcp_integration import status as mcp_status
        labels = classify(self, rows, shelf)
        portfolio_view = portfolio.view(self, rows, shelf, labels)
        results = deliverables_view.view(self, rows, shelf)
        return dict(root=str(self.root), lang=self.language, shelf=shelf, rows=rows, progress=build_progress(self, rows),
                    registration=dict(batches=self.registration_batches, mcp=mcp_status(self)),
                    projectLabels=labels, portfolio=portfolio_view, results=results, clientSessions=session_view(self),
                    history=self.history, destination=self.state['destination'], stages=STAGES, kinds=KINDS,
                    warnings=self.warnings, scanned=self.state.get('scanned', 0), rules=self.rules,
                    weeks=self.state.get('weeks', {}), delta=self.state.get('delta', {}), terms=self.terms,
                    theme=self.state.get('theme', 'dark'), inbox=self.state.get('inbox', []),
                    preferences=self.preferences, projectStars=self.project_stars, openTypes=sorted(OPEN_TYPES),
                    organizerStatus=self.state.get('organizerStatus', ''))

    def files(self, payload):
        key = payload['path']
        if key not in self.stats:
            raise ValueError('目录不在索引中。')
        if not self.file_view or self.file_view[0] != key or payload.get('refresh'):
            source = self.source(key)
            notes = Counter()
            files = [(info.st_mtime, path.relative_to(self.root).as_posix(), info.st_size)
                     for path, info in self.walk(source, notes)]
            self.file_view = key, sorted(files, reverse=True), notes
        _, files, notes = self.file_view
        query = payload.get('query', '').casefold().strip()
        if query:
            files = [entry for entry in files if query in entry[1].casefold()]
        offset = max(0, int(payload.get('offset', 0)))
        return dict(count=len(files), items=files[offset:offset + 50], offset=offset, errors=notes['errors'])

    def edit(self, payload):
        key = self.key(payload['path'])
        fields = clean(payload)
        if not fields.get('project') or not fields.get('title'):
            raise ValueError('请填写显示名称和所属项目。')
        if fields.get('stage') not in STAGES[fields['kind']]:
            raise ValueError('请选择与类型对应的阶段。')
        previous = self.row(key) if key in self.stats else None
        if not previous or self.stats[key].get('missing'):
            self.stats[key] = summarize(self.root / key, self.walk)
        if previous:
            fields = {field: value for field, value in fields.items() if value != previous.get(field, '')}
        self.edits.setdefault(key, {}).update(fields, manual=True)
        self.state.setdefault('resolved', {}).pop(key, None)
        measure(self)
        self.save()
        return self.view()

    def group(self, payload):
        keys = [self.key(relative) for relative in payload['paths']]
        project = clean(payload)['project']
        if not keys or not project or not set(keys) <= self.stats.keys():
            raise ValueError('请先选定项目和有效的目录。')
        for key in self.stats:
            row = self.row(key)
            if row['project'] == payload.get('previous') and key not in keys and not row.get('missing'):
                separate = key if key != project else '独立：' + key
                self.edits.setdefault(key, {})['project'] = separate
        for key in keys:
            self.edits.setdefault(key, {})['project'] = project
        measure(self)
        self.save()
        return self.view()

    def toggle_project(self, key):
        if isinstance(key, str) and key.startswith('@shelf/'):
            source = next((item for item in load_shelf(self) if item['key'] == key), None)
            if not source:
                raise ValueError('找不到该归档项目。')
            return self._star_project(source['project'])
        if key not in self.stats:
            raise ValueError('记录不存在。')
        return self._star_project(self.row(key)['project'])

    def _star_project(self, project):
        if project in self.project_stars:
            self.project_stars.remove(project)
        else:
            self.project_stars.append(project)
        self.save()
        return self.view()

    def toggle(self, key):
        if key not in self.stats:
            raise ValueError('记录不存在。')
        record = self.edits.setdefault(key, {})
        record['star'] = not record.get('star')
        self.save()
        return self.view()

    def reset(self, key):
        edit = self.edits.pop(key, {})
        self.state.setdefault('resolved', {}).pop(key, None)
        if self.stats.get(key, {}).get('missing'):
            self.shared.pop(key, None)
            self.finals.pop(key, None)
            self.stats.pop(key)
        else:
            self.edits[key] = {field: edit[field] for field in ('star', 'project') if field in edit}
        return self.scan()
