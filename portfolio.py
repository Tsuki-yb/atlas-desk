"""Project portfolio built exclusively from current catalog and shelf entries."""
import json
import re
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from project_labels import classify


@lru_cache(maxsize=1)
def _seed():
    return json.loads(Path(__file__).with_name('project_portfolio.json').read_text(encoding='utf-8-sig'))


def _parent(value):
    if value == '':
        return ''
    if not isinstance(value, str) or not re.fullmatch(r'(?:(?:id|series):)?[\w.-]{1,96}', value):
        raise ValueError('父项目须使用项目 ID 或系列 ID。')
    return value if ':' in value else 'id:' + value.casefold()


def read_fields(record, warnings, filename):
    """Validate registration fields and resolve standard category aliases."""
    fields = {}
    categories = _seed()['categories']
    aliases = {item['title']: item['id'] for item in categories}
    aliases.update({item['id']: item['id'] for item in categories})
    category = record.get('projectCategory', record.get('mainCategory'))
    if category is not None:
        if isinstance(category, str) and category.strip() in aliases:
            fields['projectCategory'] = aliases[category.strip()]
        else:
            warnings.append(f'{filename} 的主分类无法识别，继续采用自动归类。')
    parent = record.get('parentProjectId')
    if parent is None and isinstance(record.get('parentTitle'), str):
        title = record['parentTitle'].strip()
        parent = next((p['id'] for p in _seed()['parents'] if p['title'] == title), None)
    if parent is not None:
        try:
            value = _parent(parent)
            if value == 'id:' + str(record.get('projectId', '')).casefold():
                raise ValueError('不能将自身设为父项目。')
            fields['parentProjectId'] = value
        except (TypeError, ValueError) as error:
            warnings.append(f'{filename} 的 parentProjectId 已忽略。{error}')
    evidence = record.get('evidence')
    if isinstance(evidence, str) and 0 < len(evidence.strip()) <= 400 and '\x00' not in evidence:
        fields['portfolioEvidence'] = evidence.strip()
    return fields


def _evidence(kind, detail, path=None):
    result = dict(kind=kind, detail=detail)
    if path:
        result['path'] = path
    return result


def _auto_category(tags, categories):
    for title, category in [('教学资料', 'teaching'), ('课程作业', 'coursework'),
                            ('电商运营', 'commerce'), ('校园活动', 'campus'),
                            ('硬件工程', 'hardware')]:
        if title in tags:
            return category
    titles = {item['title']: item['id'] for item in categories}
    return next((titles[tag] for tag in tags if tag in titles), 'other')


def _infer_parent(name, tags, category):
    if category != 'teaching':
        return None
    text = name.lower()
    subjects = set(tags)
    physics = '物理' in subjects or bool(re.search(r'物理|力学|physics', text))
    chemistry = '化学' in subjects or bool(re.search(r'化学|chemistry', text))
    biology = '生物' in subjects or bool(re.search(r'生物|biology', text))
    if sum((physics, chemistry, biology)) > 1:
        return 'series:science-integrated'
    if physics:
        if re.search(r'电学|电场|电路|电磁|电容|电势|电表', text):
            return 'series:physics-electricity'
        if re.search(r'力学|运动|动量|动态平衡|力的|牛顿|速度|天体|受力|静力|自由落体|追及|动能', text):
            return 'series:physics-mechanics'
        return 'series:physics-curriculum'
    if chemistry:
        if re.search(r'水溶液|离子|水解|溶解平衡|粒子浓度|电离|酸碱', text):
            return 'series:chem-aqueous'
        if re.search(r'有机|organic', text):
            return 'series:chem-organic'
        return 'series:chem-curriculum'
    if biology:
        return 'series:bio-curriculum'
    return None


def view(catalog, rows, shelf, labels):
    seed = _seed()
    categories = seed['categories']
    series = {item['id']: item for item in seed['parents']}
    reviewed = seed['projects']
    groups = defaultdict(list)
    names = {row['projectId']: row['project'] for row in rows
             if not row.get('missing') and row.get('projectId')}
    for row in rows:
        if not row.get('missing'):
            groups[row['project']].append(row)
    for row in shelf:
        groups[names.get(row['projectId'], row['project'])].append(row)

    projects = {}
    edits = catalog.state.get('projectPortfolioEdits', {})
    for name, items in groups.items():
        label = labels[name]
        key = label['key']
        tags = label.get('projectTags', [])
        initial = reviewed.get(key[3:], {}) if key.startswith('id:') else {}
        category = initial.get('category', _auto_category(tags, categories))
        parent = initial.get('parentId') if initial else _infer_parent(name, tags, category)
        source = '项目盘点' if initial else '自动识别'
        sources = dict(category=source, parentId=source)
        evidence = list(initial.get('evidence', [])) or [_evidence('labels', ' / '.join(tags))]
        # Registration revisions are dated; choose latest explicit field across locations.
        for field, target in [('projectCategory', 'category'), ('parentProjectId', 'parentId')]:
            candidates = []
            for row in items:
                registration = catalog.ai.get(row.get('path'), {}) if not row.get('base') else {}
                if field not in registration or registration.get('project') != row['project']:
                    continue
                if registration.get('projectId') and key != 'id:' + registration['projectId']:
                    continue
                revisions = getattr(catalog, 'versions', {}).get(row['path'], [])
                revision = max((v for v in revisions if field in v.get('fields', {})
                                and v['fields'][field] == registration[field]),
                               key=lambda v: (v.get('time', 0), v.get('file', '')), default={})
                candidates.append((revision.get('time', 0), revision.get('file', ''), row['path'], registration[field]))
            if candidates:
                _, filename, path, value = max(candidates)
                if target == 'category':
                    category = value
                else:
                    parent = value
                sources[target] = 'AI 登记'
                evidence.append(_evidence('registration', field + '：' + str(value) + (' · ' + filename if filename else ''), path))
        if not initial and sources['parentId'] == '自动识别':
            parent = _infer_parent(name, tags, category)
        for row in items:
            if row.get('base'):
                continue
            registration = catalog.ai.get(row.get('path'), {})
            detail = registration.get('portfolioEvidence')
            if detail and registration.get('project') == row['project']:
                entry = _evidence('registration', detail, row['path'])
                if entry not in evidence:
                    evidence.append(entry)
        local = edits.get(key, {})
        for field in ('category', 'parentId'):
            if field in local:
                if field == 'category':
                    category = local[field]
                else:
                    parent = local[field]
                sources[field] = '手动设置'
                evidence.append(_evidence('manual', field + '：' + str(local[field])))
        projects[name] = dict(key=key, category=category, parentId=parent or None,
                              parentTitle=None, source='手动设置' if local else
                              ('AI 登记' if 'AI 登记' in sources.values() else source),
                              sources=sources, evidence=evidence, relations=[])

    by_key = {item['key']: (name, item) for name, item in projects.items()}
    # Ambiguous IDs do not constitute usable relationship targets.
    counts = defaultdict(int)
    for item in projects.values():
        counts[item['key']] += 1
    by_key = {key: value for key, value in by_key.items() if counts[key] == 1}
    parents = dict(series)
    parents.update({key: dict(id=key, title=name, category=item['category'])
                    for key, (name, item) in by_key.items()})

    def detach(item, reason):
        item['evidence'].append(_evidence('validation', reason))
        item['parentId'] = None

    for item in projects.values():
        parent = item['parentId']
        if parent and (parent not in parents or parent == item['key']
                       or parents[parent]['category'] != item['category']):
            detach(item, '父项目不存在、分类不同或为自身，归属已忽略。')
    # Detect every member of a cycle before modifying any edges.
    cyclic = set()
    for key, (_, item) in by_key.items():
        visited = []
        while key in by_key:
            if key in visited:
                cyclic.update(visited[visited.index(key):])
                break
            visited.append(key)
            key = by_key[key][1]['parentId']
    for key in cyclic:
        detach(by_key[key][1], '父项目关系形成循环，归属已忽略。')

    def relate(left, right, kind, evidence):
        if left == right or left not in by_key or right not in by_key:
            return
        name, item = by_key[right]
        relation = dict(key=right, title=name, type=kind, evidence=[evidence])
        existing = next((r for r in by_key[left][1]['relations']
                         if r['key'] == right and r['type'] == kind), None)
        if existing is None:
            by_key[left][1]['relations'].append(relation)
        elif evidence not in existing['evidence']:
            existing['evidence'].append(evidence)

    for item in projects.values():
        parent = item['parentId']
        if parent:
            item['parentTitle'] = parents[parent]['title']
            evidence = _evidence('parent', item['sources']['parentId'] + '：' + parents[parent]['title'])
            relate(item['key'], parent, 'parent', evidence)
            relate(parent, item['key'], 'child', evidence)

    paths = []
    for name, items in groups.items():
        key = projects[name]['key']
        for row in items:
            path = row.get('path', '').replace('\\', '/')
            if not path:
                continue
            location = (row.get('base', 'E'), path.casefold())
            paths.append((key, location, path))
            for target in row.get('shared', []):
                if not isinstance(target, str):
                    continue
                other = projects.get(target, {}).get('key', target)
                if 'id:' + other in by_key:
                    other = 'id:' + other
                evidence = _evidence('shared', '共享资源登记', path)
                relate(key, other, 'shared', evidence)
                relate(other, key, 'shared', evidence)
    for index, (key, (base, path), display) in enumerate(paths):
        for other, (other_base, other_path), other_display in paths[index + 1:]:
            if key == other or base != other_base:
                continue
            if path == other_path or path.startswith(other_path + '/') or other_path.startswith(path + '/'):
                evidence = _evidence('path', '登记位置相同或包含：' + display + ' / ' + other_display)
                relate(key, other, 'relatedPath', evidence)
                relate(other, key, 'relatedPath', evidence)

    parent_counts = defaultdict(int)
    category_counts = defaultdict(int)
    for item in projects.values():
        parent_counts[item['parentId']] += 1
        category_counts[item['category']] += 1
    return dict(projects=projects,
                categories=[dict(item, count=category_counts[item['id']]) for item in categories],
                parents=[dict(item, virtual=key in series, count=parent_counts[key])
                         for key, item in parents.items()])


def change(catalog, payload):
    from shelf import load_shelf

    if not isinstance(payload, dict):
        raise ValueError('编辑请求须为 JSON 对象。')
    rows = [catalog.row(path) for path in catalog.stats]
    shelf = load_shelf(catalog)
    labels = classify(catalog, rows, shelf)
    current = view(catalog, rows, shelf, labels)
    item = current['projects'].get(payload.get('project'))
    if not item or item['key'] != payload.get('key'):
        raise ValueError('项目归属已变化，请重新选择项目。')
    key = item['key']
    if sum(p['key'] == key for p in current['projects'].values()) != 1:
        raise ValueError('项目 ID 重复，无法安全编辑。')
    previous = catalog.state.get('projectPortfolioEdits', {})
    edits = dict(previous)
    local = dict(edits.get(key, {}))
    for field in ('category', 'parentId'):
        if field not in payload:
            continue
        value = payload[field]
        if value is None:
            local.pop(field, None)
        elif field == 'category':
            if value not in [c['id'] for c in current['categories']]:
                raise ValueError('未知主分类。')
            local[field] = value
        else:
            if value != '' and value not in [p['id'] for p in current['parents']]:
                raise ValueError('父项目不存在。')
            local[field] = value
    if local:
        edits[key] = local
    else:
        edits.pop(key, None)
    catalog.state['projectPortfolioEdits'] = edits
    try:
        updated = view(catalog, rows, shelf, labels)
        expected = local.get('parentId')
        if expected and updated['projects'][payload['project']]['parentId'] != expected:
            raise ValueError('父项目关系无效：分类不一致、自身引用或循环。')
        catalog.save()
    except Exception:
        catalog.state['projectPortfolioEdits'] = previous
        raise
    return catalog.view()
