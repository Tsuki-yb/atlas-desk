"""Shared, bounded registration API for Atlas Desk and its MCP server."""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import tempfile
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from typing import Any

from catalog import AREAS, KINDS, STAGES, Catalog, clean, excluded, linked, safe_path
from acceptance import parse_artifacts
from progress import STAGES as PROJECT_STAGES, build_progress
from project_labels import classify, read_labels
from shelf import load_shelf
import portfolio

MAX_RECORDS = 40
MAX_BYTES = 131072
MCP_PREFIX = 'atlas-mcp-'
ID = re.compile(r'[\w.-]{1,96}', re.UNICODE)
TEMP_FILE = re.compile(r'(^~|\.tmp$|\.temp$|\.part$|\.pyc$|\.crdownload$|\.log$)', re.I)


def _text(value: Any, name: str, length: int, required: bool = False) -> str:
    if not isinstance(value, str) or len(value) > length or '\x00' in value:
        raise ValueError(f'{name} 应为不超过 {length} 字的文本。')
    value = value.strip()
    if required and not value:
        raise ValueError(f'{name} 不能为空。')
    return value


def _encode(records):
    data = (json.dumps(records, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf-8')
    if len(data) > MAX_BYTES:
        raise ValueError('此次登记超过 128 KB，请精简摘要或分为独立任务。')
    return data


def _default_index():
    from workspaces import storage
    return storage()


def _compact_activity(activity):
    return {key: activity.get(key) for key in ('stage', 'summary', 'nextStep', 'lastMeaningful')}


class RegistrationService:
    def __init__(self, root, *, language='zh', index_dir=None, scope='', allow_write=False, agent='AI'):
        self.root = Path(root).resolve(strict=True)
        self.language = _text(language, 'language', 20, True)
        self.index_dir = Path(index_dir) if index_dir else _default_index()
        self.scope = scope
        self.allow_write = allow_write
        self.agent = _text(agent, 'agent', 60, True)
        # Validate the workspace, with the same boundaries as the desktop.
        Catalog(self.root, self.index_dir, self.language)

    def catalog(self):
        catalog = Catalog(self.root, self.index_dir, self.language)
        catalog.versions = {}
        if self.scope and self.scope != '.':
            relative = self.relative(catalog, self.scope)
            if relative.split('/')[0] in ('work', 'projects', 'project') and (self.root / relative).is_dir():
                catalog.state['localRegistries'] = list(dict.fromkeys(
                    [*catalog.state.get('localRegistries', []), relative]))
        catalog.ai = catalog.registrations()
        return catalog

    def relative(self, catalog, value):
        if not isinstance(value, str) or not value.strip() or '\x00' in value:
            raise ValueError('请提供真实存在的路径。')
        raw = value.strip().replace('\\', '/')
        if any(part in ('.', '..') for part in raw.split('/')):
            raise ValueError('路径不能含上级目录或相对跳转。')
        path = Path(raw)
        if path.is_absolute():
            try:
                raw = path.relative_to(self.root).as_posix()
            except ValueError as error:
                raise ValueError('只能登记当前工作区内的路径。') from error
        key = catalog.key(raw)
        area = key.split('/')[0].casefold()
        if '/' not in key or area not in {*catalog.rules['areas'], 'project'}:
            raise ValueError('请登记工作区分类下的具体工程、工作、产物或资源。')
        if TEMP_FILE.search(PurePosixPath(key).name):
            raise ValueError('临时缓存和日志不能作为登记成果。')
        return key

    def snapshot(self, catalog=None):
        catalog = catalog or self.catalog()
        # Only registration metadata, without a directory scan, preview, hash or index write.
        rows = []
        active_keys = set(catalog.ai) | {k for k, edit in catalog.edits.items() if edit.get('manual')}
        for key in sorted(active_keys):
            try:
                path = catalog.source(key)
                if not path.is_file() and not path.is_dir():
                    continue
                catalog.stats.setdefault(key, {})
                row = catalog.row(key)
            except (ValueError, OSError, KeyError):
                continue
            row['missing'] = False
            rows.append(row)
        shelf = load_shelf(catalog)
        labels = classify(catalog, rows, shelf)
        groups = portfolio.view(catalog, rows, shelf, labels)
        activities = build_progress(catalog, rows)
        projects = {}
        by_id = {}
        for row in rows:
            p = projects.setdefault(row['project'], {'name': row['project'], 'ids': set(), 'locations': [], 'archives': []})
            identity = row.get('projectId') or catalog.ai.get(row['path'], {}).get('projectId')
            if identity:
                p['ids'].add(identity)
                by_id[identity] = p
            p['locations'].append({
                'path': row['path'], 'title': row['title'], 'kind': row['kind'],
                'summary': row.get('summary', ''), 'source': row['source'],
                'artifacts': [{'path': a['path'], 'title': a['title']} for a in row.get('artifacts', [])]})
        for ref in shelf:
            p = by_id.get(ref['projectId'])
            if p is None:
                p = projects.setdefault(ref['project'], {'name': ref['project'], 'ids': set(), 'locations': [], 'archives': []})
                p['ids'].add(ref['projectId'])
                by_id[ref['projectId']] = p
            p['archives'].append({'base': ref['base'], 'path': ref['display'], 'title': ref['title'],
                                  'artifacts': [{'path': a['display'], 'title': a['title']} for a in ref['artifacts']]})
        for name, p in projects.items():
            ids = sorted(p.pop('ids'))
            p['projectId'] = ids[0] if len(ids) == 1 else None
            p['identities'] = ids
            p['nature'] = labels.get(name, {}).get('projectType', '')
            p['tags'] = labels.get(name, {}).get('projectTags', [])
            entry = groups['projects'].get(name, {})
            p.update(category=entry.get('category', ''), parentId=entry.get('parentId'), parentTitle=entry.get('parentTitle'),
                     progress=_compact_activity(activities.get(name, {})))
        return catalog, list(projects.values()), groups

    def workspace_info(self):
        catalog, projects, groups = self.snapshot()
        return {'workspace': str(self.root), 'language': self.language,
                'writeEnabled': self.allow_write, 'projectCount': len(projects),
                'directoryKinds': KINDS, 'directoryStages': STAGES,
                'projectStages': list(PROJECT_STAGES), 'projectTypes': ['正式', '临时'],
                'categories': groups['categories'],
                'series': [p for p in groups['parents'] if p.get('virtual')],
                'maxLocations': MAX_RECORDS, 'maxBytes': MAX_BYTES,
                'warningCount': len(catalog.warnings)}

    @staticmethod
    def _brief(p):
        return {**{k: p[k] for k in ('name', 'projectId', 'nature', 'tags', 'category', 'parentTitle', 'progress')},
                'locations': [r['path'] for r in p['locations'][:6]], 'locationCount': len(p['locations']),
                'archiveCount': len(p['archives']),
                'artifactCount': sum(len(r['artifacts']) for r in p['locations'] + p['archives'])}

    @staticmethod
    def _match_project(projects, value):
        key = value.strip().casefold()
        exact = [p for p in projects if key in [i.casefold() for i in p['identities']] or p['name'].casefold() == key]
        if len(exact) > 1:
            raise ValueError('项目名称存在同名项，请先查询并指定 projectId。')
        return exact[0] if exact else None

    def find_projects(self, query='', category='', include_archived=True, limit=20):
        _, projects, _ = self.snapshot()
        words = _text(query, 'query', 300).lower().split()
        result = []
        for p in projects:
            if not include_archived and not p['locations']:
                continue
            if category and p['category'] != category:
                continue
            fields = [p['name'], p['projectId'] or '', p['parentTitle'] or '', *p['tags'],
                      *(r['path'] + ' ' + r['title'] for r in p['locations'] + p['archives'])]
            match = ' '.join(fields).lower().replace('\\', '/')
            if all(word.replace('\\', '/') in match for word in words):
                result.append(p)
        result.sort(key=lambda p: (not bool(p['locations']), -int(p['progress'].get('lastMeaningful') or 0), p['name']))
        limit = max(1, min(int(limit), 50))
        return {'total': len(result), 'projects': [self._brief(p) for p in result[:limit]]}

    def get_project(self, project):
        _, projects, _ = self.snapshot()
        p = self._match_project(projects, _text(project, 'project', 300, True))
        if not p:
            raise ValueError('未找到该项目。请先调用 find_projects。')
        return p

    def find_artifacts(self, query='', project='', limit=30):
        _, projects, _ = self.snapshot()
        if project:
            p = self._match_project(projects, project)
            if not p:
                raise ValueError('未找到该项目。')
            projects = [p]
        result = []
        seen = set()
        words = _text(query, 'query', 300).casefold().split()
        for p in projects:
            for location in p['locations'] + p['archives']:
                for a in location['artifacts']:
                    key = (p['name'], a['path'].casefold())
                    if key in seen:
                        continue
                    seen.add(key)
                    if all(w in (' '.join([a['title'], a['path'], p['name']])).casefold() for w in words):
                        result.append({**a, 'project': p['name'], 'projectId': p['projectId'], 'archive': location.get('base', '')})
        return {'total': len(result), 'artifacts': result[:max(1, min(int(limit), 100))]}

    def _identity(self, projects, name, project_id):
        match = self._match_project(projects, project_id or name)
        if match:
            ident = match['projectId']
            if not ident and len(match['identities']) > 1:
                raise ValueError('此项目合并了多个标识，请指定已有项目 ID。')
            ident = project_id or ident
            return match['name'], ident, match
        if project_id and self._match_project(projects, name):
            raise ValueError('已有同名项目，请沿用现有 projectId。')
        return name, project_id, None

    def prepare(self, catalog, project, locations, *, project_id=None, progress=None,
                project_stage=None, next_step=None, nature=None, tags=None,
                category=None, parent_id=None, evidence=None, task_key=None):
        project = _text(project, 'project', 300, True)
        if project_id is not None:
            project_id = _text(project_id, 'project_id', 96, True).casefold()
            if not ID.fullmatch(project_id):
                raise ValueError('项目 ID 只接受字母、汉字、数字、点、短划线和下划线。')
        catalog, projects, groups = self.snapshot(catalog)
        name, identity, existing = self._identity(projects, project, project_id)
        if not isinstance(locations, list) or not 1 <= len(locations) <= MAX_RECORDS:
            raise ValueError(f'需要提供 1 至 {MAX_RECORDS} 个实际位置。')
        owners = {r['path'].casefold(): p for p in projects for r in p['locations']}
        # Reuse a registered identity on an exact path if the caller only supplied a new title.
        if not existing and project_id is None:
            known = {owners[k]['name']: owners[k] for slot in locations
                     if (k := self.relative(catalog, dict(slot).get('path')).casefold()) in owners}
            if len(known) == 1:
                existing = next(iter(known.values()))
                name, identity = existing['name'], existing['projectId']
                if not identity and len(existing['identities']) > 1:
                    raise ValueError('此位置涉及多个项目标识，请指定 project_id。')
        if not identity:
            identity = 'atlas-' + hashlib.sha256(name.casefold().encode()).hexdigest()[:20]
        records = []
        requested = []
        used = set()
        artifact_paths = set()
        for slot in locations:
            item = dict(slot)
            key = self.relative(catalog, item.get('path'))
            item['path'] = key
            canonical = {k: v for k, v in item.items() if v is not None}
            requested.append(canonical)
            if key.casefold() in used:
                raise ValueError(f'同一批次中的目录重复：{key}')
            used.add(key.casefold())
            previous = owners.get(key.casefold())
            exact_owner = previous
            if not previous:
                previous = next((owners[str(p).casefold()] for p in PurePosixPath(key).parents
                                 if str(p).casefold() in owners), None)
            explicit_parent = bool(previous and parent_id and
                parent_id.removeprefix('id:') in previous['identities'])
            if previous and previous is not existing and (exact_owner or not explicit_parent):
                raise ValueError(f'{key} 已归属 {previous["name"]}。请沿用该项目或选择真实独立位置。')
            area = key.split('/')[0].casefold()
            old = catalog.ai.get(key, {})
            kind = item.get('kind') or old.get('kind') or catalog.rules['areas'].get(area) or AREAS.get(area) or 'work'
            title = item.get('title') or old.get('title') or PurePosixPath(key).name
            fields = clean({'project': name, 'title': title, 'kind': kind, 'lang': self.language,
                            'agent': self.agent, **{k: item[k] for k in ('summary', 'detail', 'stage', 'tags')
                                                    if item.get(k) is not None}})
            if not fields['title']:
                raise ValueError(f'{key} 的标题为空。')
            if fields.get('stage') is not None and fields['stage'] not in STAGES[kind]:
                raise ValueError(f'{key} 的阶段须符合 {kind} 的目录阶段。')
            if item.get('archive_default') is not None:
                if type(item['archive_default']) is not bool:
                    raise ValueError('archive_default 须为布尔值。')
                fields['archiveDefault'] = item['archive_default']
            fields.update(path=key, projectId=identity)
            # Existing artifacts are retained by default. Only an explicit replace flag changes the full list.
            incoming = item.get('artifacts')
            replace = item.get('replace_artifacts', False)
            if type(replace) is not bool:
                raise ValueError('replace_artifacts 须为布尔值。')
            if incoming is not None or replace:
                if incoming is None or not isinstance(incoming, list):
                    raise ValueError('replace_artifacts 需要明确提供新的 artifacts 数组。')
                merged = {} if replace else {a['path'].casefold(): {'path': a['path'], 'title': a['title']}
                                             for a in old.get('artifacts', [])}
                canonical['artifacts'] = []
                for a in incoming:
                    a = dict(a) if isinstance(a, dict) else {'path': a}
                    path = self.relative(catalog, a.get('path'))
                    parts = PurePosixPath(path)
                    # Prevent borrowing another project's explicitly owned folder or artifact.
                    other = next((owners[str(p).casefold()] for p in (parts, *parts.parents)
                                  if str(p).casefold() in owners), None)
                    within_location = parts.is_relative_to(PurePosixPath(key))
                    if other and other is not existing and not (
                            explicit_parent and other is previous and within_location and path.casefold() not in owners):
                        raise ValueError(f'产物 {path} 已归属 {other["name"]}，请在原项目中登记。')
                    title_a = _text(a.get('title') or parts.name, 'artifact title', 255, True)
                    if any(ord(ch) < 32 for ch in title_a):
                        raise ValueError('产物标题应为单行文字。')
                    merged[path.casefold()] = {'path': path, 'title': title_a}
                    canonical['artifacts'].append({'path': path, 'title': a.get('title')})
                    artifact_paths.add(path)
                warnings_before = len(catalog.warnings)
                values = list(merged.values())
                checked = parse_artifacts(catalog, values, 'MCP 预检')
                if len(catalog.warnings) != warnings_before or len(checked) != len(values):
                    raise ValueError('包含无效的产物路径。请使用 get_project 检查历史入口，必要时明确替换清单。')
                fields['artifacts'] = values
            records.append(fields)
        # A single representative row keeps progress and labels grouped.
        lead = next((r for r in records if r['kind'] in ('code', 'work')), records[0])
        for field, value, size in (('progress', progress, 800), ('nextStep', next_step, 300)):
            if value is not None:
                lead[field] = _text(value, field, size)
        if project_stage is not None:
            if project_stage not in PROJECT_STAGES:
                raise ValueError('未知项目阶段，请参照 workspace_info。')
            lead['projectStage'] = project_stage
        if nature is not None:
            lead['projectType'] = nature
        if tags is not None:
            lead['projectTags'] = tags
        if category is not None:
            lead['mainCategory'] = category
        if parent_id is not None:
            lead['parentProjectId'] = parent_id
        if evidence is not None:
            lead['evidence'] = _text(evidence, 'evidence', 400)
        issues = []
        validated_labels = read_labels(lead, issues, 'MCP')
        checked_group = portfolio.read_fields(lead, issues, 'MCP')
        if issues:
            raise ValueError('；'.join(issues))
        if validated_labels:
            lead.update(validated_labels)
        if 'projectCategory' in checked_group:
            lead.pop('mainCategory', None)
            lead['projectCategory'] = checked_group['projectCategory']
        if 'parentProjectId' in checked_group and checked_group['parentProjectId']:
            parent = next((p for p in groups['parents'] if p['id'] == checked_group['parentProjectId']), None)
            if parent is None:
                raise ValueError('父项目或项目系列未登记，请先查询已有项目。')
            chosen = checked_group.get('projectCategory') or (existing or {}).get('category')
            if chosen and chosen != parent['category']:
                raise ValueError('父项目的业务分类与当前项目不一致。')
            lead['projectCategory'] = parent['category']
            lead['parentProjectId'] = parent['id']
        if task_key is not None:
            task_key = _text(task_key, 'task_key', 160, True)
        # Receipt identity is tied to the caller's request, not to the merged
        # artifact list, which may grow after a successful submission.
        intent = dict(projectId=identity, locations=requested, progress=progress,
                      projectStage=project_stage, nextStep=next_step, nature=nature, tags=tags,
                      category=category, parentId=parent_id, evidence=evidence)
        request_digest = hashlib.sha256(json.dumps(intent, ensure_ascii=False,
                                                   sort_keys=True).encode('utf8')).hexdigest()
        lead['mcpRequestDigest'] = request_digest
        data = _encode(records)
        digest = hashlib.sha256(data).hexdigest()
        key = hashlib.sha256((identity + '\0' + task_key).encode()).hexdigest() if task_key else request_digest
        return {'batchId': MCP_PREFIX + key[:32], 'project': name, 'projectId': identity,
                'records': records, 'registeredLocations': len(records), 'newArtifactPaths': sorted(artifact_paths),
                'alreadyKnown': bool(existing), 'data': data, 'digest': digest,
                'requestDigest': request_digest}

    def preview(self, project, locations, **kwargs):
        batch = self.prepare(self.catalog(), project, locations, **kwargs)
        return {k: v for k, v in batch.items() if k != 'data'}

    def _folder(self, local=False):
        if local:
            if not self.scope or self.scope == '.':
                return None
            parent = safe_path(self.root, self.scope)
            if self.scope.split('/')[0] not in ('work', 'projects', 'project') or '/' not in self.scope:
                return None
            folder = parent / '.atlas-registry'
        else:
            parent = safe_path(self.root, 'work')
            folder = parent / 'atlas-registry'
        if not parent.is_dir():
            raise ValueError('登记父目录不可用。')
        if folder.exists():
            info = folder.lstat()
            if linked(info) or not stat.S_ISDIR(info.st_mode):
                raise ValueError('登记目录不可用或为链接。')
        return folder

    def _targets(self):
        for local in (False, True):
            try:
                folder = self._folder(local)
                if folder is not None:
                    yield folder
            except (OSError, ValueError):
                continue

    def _receipt(self, folder, batch_id, digest=None, *, request_digest=None):
        path = folder / (batch_id + '.json')
        try:
            info = path.lstat()
        except FileNotFoundError:
            return None
        if linked(info) or not stat.S_ISREG(info.st_mode) or info.st_size > MAX_BYTES:
            raise ValueError('回执文件不可读取。')
        data = path.read_bytes()
        actual = hashlib.sha256(data).hexdigest()
        rows = json.loads(data.decode('utf-8'))
        prior_request = next((r.get('mcpRequestDigest') for r in rows if r.get('mcpRequestDigest')), None)
        if (request_digest and prior_request and request_digest != prior_request
                or digest and (not request_digest or not prior_request) and digest != actual):
            raise ValueError('相同 task_key 已登记了不同内容。请查询该回执，使用新的 task_key 登记后续工作。')
        return {'batchId': batch_id, 'file': path.relative_to(self.root).as_posix(),
                'digest': actual, 'locations': [r['path'] for r in rows],
                'projectId': rows[0].get('projectId'), 'project': rows[0].get('project'),
                'registeredAt': info.st_mtime, 'status': 'registered'}

    def receipt(self, batch_id):
        if not re.fullmatch(MCP_PREFIX + '[0-9a-f]{32}', batch_id):
            raise ValueError('回执编号格式无效。')
        for folder in self._targets():
            if folder.exists() and (found := self._receipt(folder, batch_id)):
                return found
        return {'batchId': batch_id, 'status': 'not_found'}

    def commit(self, project, locations, **kwargs):
        if not self.allow_write:
            raise ValueError('本次 MCP 会话为只读。')
        failures = []
        for folder in self._targets():
            try:
                folder.mkdir(exist_ok=True)
                info = folder.lstat()
                if linked(info) or not stat.S_ISDIR(info.st_mode):
                    raise ValueError('登记目录不可用。')
                with _lock(folder):
                    batch = self.prepare(self.catalog(), project, locations, **kwargs)
                    for candidate in self._targets():
                        if not candidate.exists():
                            continue
                        found = self._receipt(candidate, batch['batchId'], batch['digest'],
                                              request_digest=batch['requestDigest'])
                        if found:
                            return {**found, 'duplicate': True}
                    destination = folder / (batch['batchId'] + '.json')
                    # Temporary file's name is intentionally excluded from the catalog.
                    fd, temporary = tempfile.mkstemp(prefix='.atlas-', suffix='.pending', dir=folder)
                    try:
                        with os.fdopen(fd, 'wb') as stream:
                            stream.write(batch['data'])
                            stream.flush()
                            os.fsync(stream.fileno())
                        if destination.exists():
                            raise ValueError('批次编号已存在，请查询回执。')
                        # On Windows rename is atomic and rejects an existing destination.
                        os.rename(temporary, destination)
                    finally:
                        if os.path.exists(temporary):
                            os.unlink(temporary)
                    return {**self._receipt(folder, batch['batchId'], batch['digest']), 'duplicate': False}
            except PermissionError as error:
                failures.append(str(error))
        raise ValueError('登记区无法写入。请继续使用当前会话已授权的位置。' + (' ' + failures[0] if failures else ''))


@contextmanager
def _lock(folder):
    path = folder / '.atlas-mcp-write.lock'
    if path.exists() and linked(path.lstat()):
        raise ValueError('登记锁不能为链接。')
    with path.open('a+b') as stream:
        if os.fstat(stream.fileno()).st_size == 0:
            stream.write(b'0')
            stream.flush()
        stream.seek(0)
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(stream, fcntl.LOCK_UN)
