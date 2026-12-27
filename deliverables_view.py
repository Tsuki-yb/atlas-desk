"""Aggregate registered deliverables and retain local review decisions."""
import hashlib
import json
from collections import defaultdict
from pathlib import PurePosixPath

from shelf import load_shelf


def _key(*parts):
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


def _format(path, is_file):
    return (PurePosixPath(path).suffix.lstrip('.').upper() or '文件') if is_file else '目录'


def _digest(path, info, cache, key):
    signature = [info.st_size, info.st_mtime_ns, info.st_ctime_ns]
    prior = cache.get(key, {})
    if prior.get('signature') == signature and prior.get('sha256'):
        return prior
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    current = path.stat()
    if signature != [current.st_size, current.st_mtime_ns, current.st_ctime_ns]:
        raise OSError('产物在读取过程中发生变化')
    return dict(signature=signature, sha256=digest.hexdigest())


def _collect(catalog, rows, shelf, cache):
    members = {}
    identities = {row['projectId']: row['project'] for row in rows
                  if row.get('projectId') and not row.get('missing')}
    for row in rows:
        if row.get('missing') or row.get('source') != 'ai':
            continue
        for artifact in row.get('artifacts', []):
            relative = artifact['path']
            if PurePosixPath(relative).suffix.casefold() in ('.tmp', '.temp', '.pyc', '.pyo', '.part', '.crdownload'):
                continue
            try:
                path = catalog.source(relative)
                info = path.stat()
                is_file = path.is_file()
                if not is_file and not path.is_dir():
                    continue
                key = 'local:' + _key(row.get('projectId') or row['project'], relative.casefold())
                fingerprint = _digest(path, info, cache, key) if is_file else {
                    'signature': ['directory']}
            except (OSError, ValueError):
                continue
            member = dict(artifact, key=key, project=row['project'], source='ai',
                          archived=False, display=str(path), isFile=is_file,
                          format=_format(relative, is_file), modified=info.st_mtime,
                          fingerprint=fingerprint)
            members[key] = member
    for ref in shelf:
        project = identities.get(ref.get('projectId'), ref['project'])
        for artifact in ref['artifacts']:
            key = artifact['key']
            is_file = artifact.get('isFile', bool(PurePosixPath(artifact['path']).suffix))
            members[key] = dict(artifact, project=project, source='shelf', archived=True,
                                base=ref['base'], format=_format(artifact['path'], is_file),
                                modified=ref['modified'], fingerprint={})
    return list(members.values())


def _groups(members):
    """A matching filename, same-location stem, or measured content is evidence."""
    groups = {}
    parent = {item['key']: item['key'] for item in members}

    def root(key):
        while parent[key] != key:
            parent[key] = parent[parent[key]]
            key = parent[key]
        return key

    evidence = {}
    for item in members:
        path = PurePosixPath(item['path'])
        labels = []
        generic = {'index', 'readme', 'main', 'output', 'outputs', 'dist', 'assets', 'resources', 'src', 'build', 'final', 'preview', '说明', '使用说明', '产物', '资源'}
        if path.stem.casefold() not in generic and item['format'] != '目录':
            labels.append(('name', path.name.casefold(), False))
        if item['format'] != '目录':
            labels.append(('stem', item.get('base', 'local'), str(path.parent).casefold(),
                           path.stem.casefold()))
        if item['fingerprint'].get('sha256'):
            labels.append(('content', item['fingerprint']['sha256']))
        for label in labels:
            token = (item['project'], *label)
            previous = evidence.setdefault(token, item['key'])
            parent[root(item['key'])] = root(previous)
    for item in members:
        groups.setdefault(root(item['key']), []).append(item)
    return list(groups.values())


def _revision(item):
    # A metadata-only change to a file does not create another acceptance event.
    fp = item['fingerprint']
    return fp.get('sha256') or str(fp.get('signature', []))


def view(catalog, rows, shelf):
    """Return results grouped by current project name and a pending subset."""
    state = catalog.state.get('resultReview', {})
    old_members = state.get('members', {})
    old_items = state.get('items', {})
    initial = not state.get('initialized')
    members = _collect(catalog, rows, shelf, state.get('cache', {}))
    member_keys = dict(old_members)
    decisions = dict(old_items)
    seen = dict(state.get('seen', {}))
    cache = {}
    projects = defaultdict(list)
    results = []
    used_keys = set()
    for group in _groups(members):
        group.sort(key=lambda item: (item['archived'], not item.get('canOpen'),
                                     -item['modified'], item['key']))
        prior_keys = sorted({old_members[item['key']] for item in group
                             if item['key'] in old_members})
        available = [k for k in prior_keys if k not in used_keys]
        key = available[0] if available else 'result:' + _key(group[0]['key'])
        if key in used_keys:
            key = 'result:' + _key(*(item['key'] for item in group))
        used_keys.add(key)
        decision = dict(old_items.get(key, {}))
        status = decision.get('status', 'historical')
        fresh = False
        for member in group:
            member_keys[member['key']] = key
            if member['archived']:
                continue
            current = _revision(member)
            if not initial and seen.get(member['key']) != current:
                fresh = True
            seen[member['key']] = current
            cache[member['key']] = member['fingerprint']
        if fresh or any(old_items.get(k, {}).get('status') == 'pending' for k in prior_keys):
            status = 'pending'
        primary = next((item for item in group if item['key'] == decision.get('primary')), group[0])
        decision['status'] = status
        decisions[key] = decision
        versions = []
        for member in group:
            version = {field: value for field, value in member.items() if field != 'fingerprint'}
            version['sha256'] = member['fingerprint'].get('sha256', '')
            version['primary'] = member is primary
            versions.append(version)
        main = next(version for version in versions if version['primary'])
        item = dict(key=key, project=main['project'], title=main['title'],
                    path=main['path'], primary=main, primaryKey=main['key'],
                    versions=versions, versionCount=len(versions),
                    formats=sorted({v['format'] for v in versions}),
                    sources=sorted({v['source'] for v in versions}),
                    archived=all(v['archived'] for v in versions),
                    hasArchive=any(v['archived'] for v in versions),
                    modified=max(v['modified'] for v in versions), status=status)
        results.append(item)
    results.sort(key=lambda item: (item['archived'], -item['modified'], item['title'], item['key']))
    for item in results:
        projects[item['project']].append(item)
    updated = dict(initialized=True, members=member_keys, items=decisions, seen=seen, cache=cache)
    updated['projectPrimary'] = state.get('projectPrimary', {})
    if updated != state:
        catalog.state['resultReview'] = updated
        catalog.save()
    return dict(projects=dict(projects), all=results,
                pending=[item for item in results if item['status'] == 'pending'], projectPrimary=updated['projectPrimary'])


def review(catalog, payload):
    """Apply a decision only to a currently resolvable result or version."""
    action = payload.get('action')
    if action not in ('accept', 'later', 'restore', 'primary', 'projectPrimary'):
        raise ValueError('无效的成果操作。')
    current = view(catalog, [catalog.row(key) for key in catalog.stats], load_shelf(catalog))
    item = next((item for item in current['all'] if item['key'] == payload.get('key')), None)
    if item is None:
        raise ValueError('成果已变更，请重新扫描。')
    decision = catalog.state['resultReview']['items'][item['key']]
    if action == 'projectPrimary':
        catalog.state['resultReview'].setdefault('projectPrimary', {})[item['project']] = item['key']
    elif action == 'primary':
        version_key = payload.get('versionKey')
        if not any(version['key'] == version_key for version in item['versions']):
            raise ValueError('主产物不属于当前成果。')
        decision['primary'] = version_key
    else:
        decision['status'] = {'accept': 'accepted', 'later': 'later', 'restore': 'pending'}[action]
    catalog.save()
    return catalog.view()
