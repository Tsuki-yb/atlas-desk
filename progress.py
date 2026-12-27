"""Project timelines derived from the catalog. Only personal notes are writable."""

import time
import uuid
from bisect import bisect_right
from collections import Counter, defaultdict
from hashlib import sha256

from indexing import delivery_file, delivery_paths


STAGES = ('进行中', '待验收', '已完成', '已暂停', '受阻')
AUTO_LIMIT = 60
NOTES = 'progressNotes'


def _text(value):
    return value.strip() if isinstance(value, str) else ''


def _identity(fields):
    return _text(fields.get('projectId')).casefold()


def _relative(value):
    if not isinstance(value, str) or ':' in value or '\x00' in value:
        return ''
    value = value.replace('\\', '/')
    return value if all(p not in ('', '.', '..') for p in value.split('/')) else ''


class _Projects:
    """Resolve against the current view, including manual project renames."""

    def __init__(self, catalog, rows):
        self.rows = {r['path']: r for r in rows}
        self.names = dict.fromkeys(r['project'] for r in self.rows.values())
        self.ids = defaultdict(set)
        self.owners = defaultdict(set)
        self.by_path = {}
        self.transitions = {}
        for path, row in self.rows.items():
            # Catalog.row hides projectId on a manual rename.
            ident = _identity(row) or _identity(getattr(catalog, 'ai', {}).get(path, {}))
            self.by_path[path] = ident
            if ident:
                self.ids[row['project']].add(ident)
                self.owners[ident].add(row['project'])
            versions = catalog.versions.get(path, [])
            changes = [(rev['time'], rev['file'], _identity(rev['fields'])) for rev in versions
                       if rev['fields'].get('projectId')]
            if changes:
                changes.sort(key=lambda item: item[:2])
                self.transitions[path] = ([entry[0] for entry in changes], [entry[2] for entry in changes])

    def at(self, path, stamp):
        """Attribute a dated path-only event before an explicit reassignment."""
        if path in self.transitions:
            times, ids = self.transitions[path]
            index = bisect_right(times, stamp) - 1
            if index >= 0:
                return self.owner(path, {'projectId': ids[index]})
        return self.rows[path]['project']

    def owner(self, path, record):
        row = self.rows.get(path)
        name = row['project'] if row else ''
        ident = _identity(record)
        if ident:
            if name and self.by_path[path] == ident:
                return name
            owners = self.owners.get(ident, ())
            if len(owners) == 1:
                return next(iter(owners))
            if not name or self.by_path[path] or self.ids.get(name):
                return ''
        old = record.get('project')
        if old and old != name and old in self.names:
            return ''
        return name


def _event(kind, stamp, key, text, paths, artifacts=(), agent='', stage='', next_step=None):
    digest = sha256(repr((stamp, key)).encode()).hexdigest()[:24]
    return dict(id=f'{kind}-{digest}', time=stamp, type=kind, text=text,
                stage=stage if stage in STAGES else '', nextStep=next_step,
                agent=agent, meaningful=True, paths=list(dict.fromkeys(paths)), artifacts=list(dict.fromkeys(artifacts)))


def _joined(values, separator='；', limit=800):
    unique = dict.fromkeys(v for v in values if v)
    text = separator.join(unique)
    return text if len(text) <= limit else text[:limit - 1] + '…'


def _registrations(catalog, projects, events):
    tasks = defaultdict(list)
    for path, versions in catalog.versions.items():
        for revision in versions:
            fields = revision['fields']
            project = projects.owner(path, fields)
            if project and not _identity(fields) and path in projects.rows:
                project = projects.at(path, revision['time'])
            if project:
                tasks[project, revision['time'], revision['file']].append((path, fields))

    # Same timestamp resolution as registrations(): later file names win ties.
    previous_artifacts = defaultdict(set)
    decisions = {}
    for (project, stamp, source), entries in sorted(tasks.items(), key=lambda item: (item[0][1], item[0][2], item[0][0])):
        records = [fields for _, fields in entries]
        paths = sorted({path for path, _ in entries})
        text = _joined((_text(r.get('progress')) for r in records), '\n')
        if not text:
            summary = _joined(_text(r.get('summary')) or _text(r.get('detail')) for r in records)
            titles = _joined((_text(r.get('title')) for r in records), '、', 120)
            text = summary or '登记了' + (titles or f' {len(paths)} 个位置')
        stage = next((r['projectStage'] for r in reversed(records) if r.get('projectStage') in STAGES), '')
        steps = [_text(r['nextStep']) for r in records if isinstance(r.get('nextStep'), str)]
        agents = _joined((_text(r.get('agent')) for r in records), '、', 120)
        artifacts = []
        for record in records:
            for item in record.get('artifacts', []):
                key = _relative(item.get('path') if isinstance(item, dict) else item)
                if key:
                    artifacts.append(key)
        new_artifacts = set(artifacts) - previous_artifacts[project]
        previous_artifacts[project].update(artifacts)
        # Inventory artifacts establish historical knowledge without activity.
        if source.rsplit('/', 1)[-1].startswith('atlas-inventory-'):
            continue
        event = _event('ai', stamp, (source, paths), text, paths, artifacts,
                       agents or 'AI', stage, _joined(steps, '；', 300) if steps else None)
        # Metadata-only historical registrations remain available in the timeline.
        old_stage, old_step = decisions.get(project, ('', ''))
        new_stage = stage or old_stage
        new_step = event['nextStep'] if event['nextStep'] is not None else old_step
        if new_stage == '已完成':
            new_step = ''
        changed_decision = (new_stage, new_step) != (old_stage, old_step)
        decisions[project] = new_stage, new_step
        event['meaningful'] = bool(any(_text(r.get('progress')) for r in records)
                                   or changed_decision or new_artifacts)
        if not any(_text(r.get('progress')) for r in records):
            details = []
            if new_artifacts:
                details.append('登记有效产物：' + _joined(sorted(new_artifacts), '、'))
            if stage:
                details.append('项目阶段：' + stage)
            if steps:
                details.append('下一步：' + (_joined(steps) or '已清空'))
            if details:
                event['meaningfulText'] = _joined(details)
        events[project].append(event)


def _meaningful_group(group, artifacts, is_file=False):
    if 'meaningfulCount' in group:
        return group['meaningfulCount'], group.get('meaningfulFiles', [])
    names = [name for name in group.get('files', []) if group['kind'] != '移除' and delivery_file(group['path'], name, artifacts, is_file)]
    return len(names), names


def retain_changes(catalog):
    """Keep batch totals independent from the ten unread file lists."""
    artifacts = delivery_paths(catalog)
    snapshots = catalog.state.setdefault('progressChanges', [])
    known = {entry['time'] for entry in snapshots}
    for batch in catalog.state.get('inbox', []):
        if batch['time'] in known:
            continue
        groups, seen, meaningful_seen = [], set(), set()
        for group in batch['groups']:
            path, kind = group['path'], group['kind']
            if path not in catalog.stats or kind not in ('新增', '修改', '移除'):
                continue
            project = catalog.row(path)['project']
            count = group['count']
            for name in group.get('files', []):
                key = path if catalog.stats[path].get('isFile') else f'{path}/{name}'
                token = project, kind, key
                if token in seen:
                    count -= 1
                seen.add(token)
            if count > 0:
                effective, names = _meaningful_group(group, artifacts, catalog.stats[path].get('isFile', False))
                for name in names:
                    key = path if catalog.stats[path].get('isFile') else f'{path}/{name}'
                    token = project, kind, key
                    if token in meaningful_seen:
                        effective -= 1
                    meaningful_seen.add(token)
                groups.append(dict(path=path, kind=kind, count=count,
                                   meaningfulCount=max(0, effective)))
        if groups:
            snapshots.append(dict(time=batch['time'], groups=groups))
    snapshots.sort(key=lambda batch: batch['time'], reverse=True)
    # Heavy build churn must not evict the last delivery for a location.
    retained = snapshots[:60]
    seen_paths = set()
    for batch in snapshots:
        paths = {group['path'] for group in batch['groups'] if group.get('meaningfulCount', 0)}
        if paths - seen_paths and batch not in retained:
            retained.append(batch)
        seen_paths.update(paths)
    snapshots[:] = retained


def _file_changes(catalog, projects, events):
    # Only real deltas from indexing.refresh. Neither a scan nor a cached
    # directory's mtime is evidence of work on the project.
    artifacts = delivery_paths(catalog)
    batches = defaultdict(dict)
    batches_by_time = {batch['time']: batch for batch in catalog.state.get('progressChanges', [])}
    batches_by_time.update({batch['time']: batch for batch in catalog.state.get('inbox', [])})
    for batch in batches_by_time.values():
        for group in batch['groups']:
            path, kind, count = group['path'], group['kind'], group['count']
            if kind not in ('新增', '修改', '移除') or count <= 0 or path not in projects.rows:
                continue
            project = projects.at(path, batch['time'])
            if project:
                batches[project, batch['time']][path, kind] = group
    for (project, stamp), changes in batches.items():
        counts = Counter()
        effective = Counter()
        paths = set()
        seen, meaningful_seen = set(), set()
        for (path, kind), group in changes.items():
            paths.add(path)
            counts[kind] += group['count']
            amount, names = _meaningful_group(group, artifacts, projects.rows[path].get('isFile', False))
            effective[kind] += amount
            for name in names:
                key = path if projects.rows[path].get('isFile') else f'{path}/{name}'
                if (kind, key) in meaningful_seen:
                    effective[kind] -= 1
                meaningful_seen.add((kind, key))
            # A registered subdirectory can also be in its parent's inventory.
            # The index retains only the first 100 names in each group.
            for file in group.get('files', []):
                key = path if projects.rows[path].get('isFile') else f'{path}/{file}'
                if (kind, key) in seen:
                    counts[kind] -= 1
                seen.add((kind, key))
        text = '、'.join(f'{kind} {counts[kind]} 个文件' for kind in ('新增', '修改', '移除') if counts[kind])
        if text:
            event = _event('files', stamp, sorted(paths), text, sorted(paths))
            event['meaningfulText'] = '、'.join(f'{kind} {effective[kind]} 项交付文件'
                                              for kind in ('新增', '修改', '移除') if effective[kind] > 0)
            event['meaningful'] = bool(event['meaningfulText'])
            events[project].append(event)


def _milestones(catalog, projects, events):
    history = catalog.state.get('milestones', {})
    for path, row in projects.rows.items():
        finals = list(history.get(path, []))
        current = catalog.finals.get(path) or row.get('final')
        if current:
            finals.append(current)
        seen = set()
        for final in finals:
            name = _relative(final.get('name'))
            stamp = final.get('time')
            if not name or not stamp or (stamp, name) in seen:
                continue
            seen.add((stamp, name))
            text = '已定稿「' + name.rsplit('/', 1)[-1] + '」'
            project = projects.at(path, stamp)
            if project:
                events[project].append(_event('final', stamp, name, text, [path], [name]))

    seen = set()
    for entry in catalog.history:
        stamp = entry['created']
        paths = [p for p in entry.get('paths', []) if p in projects.rows]
        ownership = {p: projects.at(p, stamp) for p in paths}
        owners = set(ownership.values()) - {''}
        project = entry['project']
        if project not in owners:
            if len(owners) != 1 or project in projects.names:
                continue
            project = next(iter(owners))
        paths = [p for p in paths if ownership[p] == project]
        key = entry.get('file') or tuple(paths)
        if (project, stamp, key) in seen:
            continue
        seen.add((project, stamp, key))
        text = '增量归档' if entry.get('depth') else '完整归档'
        if 'count' in entry:
            text += f" · {entry['count']} 个文件"
        events[project].append(_event('archive', stamp, key, text, paths))


def build_progress(catalog, rows):
    projects = _Projects(catalog, rows)
    events = defaultdict(list)
    _registrations(catalog, projects, events)
    _file_changes(catalog, projects, events)
    _milestones(catalog, projects, events)
    for note in catalog.state.get(NOTES, []):
        project = projects.owner(note['path'], note)
        if project:
            event = _event('note', note['time'], note['id'], note['text'], [note['path']],
                           stage=note['stage'], next_step=note.get('nextStep'))
            event['id'] = note['id']
            events[project].append(event)

    result = {}
    for project in projects.names:
        timeline = sorted(events[project], key=lambda item: item['time'])
        stage = next_step = latest = ''
        # Replay before limiting. None means omitted, while '' explicitly clears.
        for item in timeline:
            stage = item['stage'] or stage
            if item['nextStep'] is not None:
                next_step = item['nextStep']
            item['nextStep'] = item['nextStep'] or ''
            if stage == '已完成':
                next_step = item['nextStep'] = ''
            if item['type'] in ('ai', 'note'):
                latest = item['text']
        timeline.reverse()
        if not latest:
            latest = next((event['text'] for event in timeline if event['type'] != 'files'), '')
        meaningful = [item for item in timeline if item['meaningful']]
        last = meaningful[0] if meaningful else None
        summary = ' '.join((last.get('meaningfulText') or last['text']).split()) if last else ''
        if len(summary) > 240:
            summary = summary[:239] + '…'
        # Preserve the latest effective event even when many metadata revisions follow.
        visible_ids = {item['id'] for item in timeline[:AUTO_LIMIT] + meaningful[:AUTO_LIMIT]}
        visible = [item for item in timeline if item['id'] in visible_ids or item['type'] == 'note']
        result[project] = dict(stage=stage, nextStep=next_step, updated=timeline[0]['time'] if timeline else 0,
                               latest=latest or (timeline[0]['text'] if timeline else ''),
                               lastMeaningful=last['time'] if last else 0,
                               summary=summary,
                               events=visible)
    return result


def _field(payload, key, limit):
    value = payload.get(key, '')
    if not isinstance(value, str) or len(value) > limit or '\x00' in value:
        raise ValueError(f'{key} 应为不超过 {limit} 字的文本。')
    return value.strip()


def _check_target(catalog, row, payload):
    # Legacy callers omit the entire snapshot. An empty ID still has to match.
    if {'expectedRoot', 'expectedProject', 'expectedProjectId'}.isdisjoint(payload):
        return
    expected_id = payload.get('expectedProjectId')
    # Compare the visible row, since manual renames can hide the historical AI ID.
    if (payload.get('expectedRoot') != str(catalog.root)
            or payload.get('expectedProject') != row['project']
            or not isinstance(expected_id, str) or expected_id.casefold() != _identity(row)):
        raise ValueError('工作区或目录所属项目已变化，未修改进展。请核对后重新打开时间线。')


def _change(catalog, payload, remove):
    if not isinstance(payload, dict):
        raise ValueError('进展内容无效。')
    path = payload.get('path')
    if not isinstance(path, str) or path not in catalog.stats or catalog.stats[path].get('missing'):
        raise ValueError('请选择项目中有效的目录。')
    note_id = payload.get('id', '')
    if not isinstance(note_id, str) or (remove and not note_id):
        raise ValueError('进展编号无效。')

    projects = _Projects(catalog, [catalog.row(key) for key in catalog.stats])
    _check_target(catalog, projects.rows[path], payload)
    project = projects.rows[path]['project']
    previous = catalog.state.get(NOTES)
    notes = list(previous or [])
    if note_id:
        index = next((i for i, note in enumerate(notes) if note['id'] == note_id), None)
        if index is None or projects.owner(notes[index]['path'], notes[index]) != project:
            raise ValueError('只能修改或删除本项目的个人进展。')
        note = notes.pop(index).copy()
    else:
        index = len(notes)
        note = dict(id=uuid.uuid4().hex, time=time.time(), path=path, project=project)
        ids = projects.ids.get(project, set())
        if len(ids) == 1:
            note['projectId'] = next(iter(ids))
        elif projects.by_path[path]:
            note['projectId'] = projects.by_path[path]

    if not remove:
        text = _field(payload, 'text', 800)
        stage = _field(payload, 'stage', 20)
        if not text:
            raise ValueError('请填写已完成的事项。')
        if stage and stage not in STAGES:
            raise ValueError('项目阶段无效。')
        note.update(text=text, stage=stage)
        if 'nextStep' in payload:
            note['nextStep'] = _field(payload, 'nextStep', 300)
        if stage == '已完成':
            note['nextStep'] = ''
        # Editing an older entry must not reorder later decisions.
        notes.insert(index, note)

    catalog.state[NOTES] = notes
    try:
        catalog.save()
    except Exception:
        if previous is None:
            del catalog.state[NOTES]
        else:
            catalog.state[NOTES] = previous
        raise


def save_progress(catalog, payload):
    _change(catalog, payload, remove=False)


def remove_progress(catalog, payload):
    _change(catalog, payload, remove=True)
