import difflib
import hashlib
import os
import re
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from catalog import KINDS, STAGES, clean
from indexing import measure
from progress import retain_changes


def digest_file(path):
    with path.open('rb') as stream:
        before = os.fstat(stream.fileno())
        sha = hashlib.file_digest(stream, 'sha256').hexdigest()
        after = os.fstat(stream.fileno())
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise ValueError('文件读取时发生变化，请刷新后再试。')
        return sha


def inventory(catalog, keys):
    seen = set()
    for key in keys:
        if key not in catalog.stats or catalog.stats[key].get('missing'):
            raise ValueError('记录不可用，请重新扫描。')
        for item, info in catalog.walk(catalog.source(key), Counter(), strict=True):
            name = item.relative_to(catalog.root).as_posix()
            if name not in seen:
                seen.add(name)
                yield name, info


def duplicates(catalog, payload, progress):
    bins = defaultdict(list)
    for name, info in inventory(catalog, payload['paths']):
        if info.st_size:
            bins[info.st_size].append(name)
    candidates = [(length, name) for length, names in bins.items() if len(names) > 1 for name in names]
    hashes = defaultdict(list)
    last = 0
    for number, (length, name) in enumerate(candidates, 1):
        if time.monotonic() - last > .25:
            progress(f'正在按内容核对 {number} / {len(candidates)}')
            last = time.monotonic()
        path = catalog.source(name)
        if length != path.stat().st_size:
            raise ValueError('文件已变化，请重新检查。')
        hashes[length, digest_file(path)].append(name)
    groups = [dict(size=length, digest=digest, paths=names, waste=length * (len(names) - 1))
              for (length, digest), names in hashes.items() if len(names) > 1]
    return sorted(groups, key=lambda entry: entry['waste'], reverse=True)


def output(catalog, payload):
    key = catalog.key(payload['path'])
    if key not in catalog.stats or catalog.row(key)['kind'] != 'out':
        raise ValueError('请先选中产物记录。')
    return key


def member(catalog, key, name):
    path = catalog.source(name)
    if not path.is_relative_to(catalog.source(key)) or not path.is_file():
        raise ValueError('请选择该产物目录中的普通文件。')
    return path


def timeline(catalog, payload):
    key = output(catalog, payload)
    term = payload.get('query', '').strip().casefold()
    listing = sorted([(info.st_mtime, name, info.st_size) for name, info in inventory(catalog, [key])
                      if term in name.casefold()], reverse=True)
    offset = max(int(payload.get('offset', 0)), 0)
    final = catalog.finals.get(key)
    status = ''
    if final:
        try:
            path = member(catalog, key, final['name'])
            status = '与定稿一致' if digest_file(path) == final['digest'] else '定稿后已变更'
        except (OSError, ValueError):
            status = '定稿文件不可用'
    return dict(items=listing[offset:offset + 50], count=len(listing), offset=offset, status=status,
                history=catalog.state.get('milestones', {}).get(key, []))


def compare(catalog, payload):
    key = output(catalog, payload)
    paths = [member(catalog, key, name) for name in payload['names']]
    if len(paths) != 2 or paths[0] == paths[1]:
        raise ValueError('请勾选两个不同版本。')
    paths.sort(key=lambda path: path.stat().st_mtime)
    results = [dict(name=path.relative_to(catalog.root).as_posix(), size=path.stat().st_size, modified=path.stat().st_mtime, digest=digest_file(path))
               for path in paths]
    delta = ''
    if all(path.suffix.lower() in {'.txt', '.md', '.csv', '.json', '.py', '.html', '.css', '.js'}
           and path.stat().st_size <= 262144 for path in paths):
        try:
            lines = [path.read_text(encoding='utf-8-sig').splitlines() for path in paths]
            if max(map(len, lines)) <= 4000:
                delta = '\n'.join(difflib.unified_diff(*lines, fromfile='较早版本', tofile='较新版本', lineterm=''))[:24000]
        except UnicodeError:
            pass
    return dict(files=results, diff=delta)


def finalize(catalog, payload):
    key = output(catalog, payload)
    path = member(catalog, key, payload['name'])
    final = dict(name=payload['name'], digest=digest_file(path), time=time.time(), size=path.stat().st_size)
    catalog.finals[key] = final
    catalog.state.setdefault('milestones', {}).setdefault(key, []).insert(0, final)
    catalog.edits.setdefault(key, {}).update(stage='已定稿', detail=path.name[:300], manual=True)


def revisions(catalog, key):
    return dict(history=catalog.versions.get(key, []), latest=catalog.ai.get(key, {}), edit=catalog.edits.get(key, {}))


def resolve(catalog, payload):
    key = catalog.key(payload['path'])
    current = catalog.row(key)
    changes = clean(payload['fields'])
    if not changes.get('title') or not changes.get('project') or changes.get('stage') not in STAGES.get(changes.get('kind'), []):
        raise ValueError('显示名称、所属项目必须填写，阶段需与类型对应。')
    latest = catalog.ai.get(key, {})
    edit = catalog.edits.setdefault(key, {})
    for field, value in changes.items():
        if value == latest.get(field, ''):
            edit.pop(field, None)
        elif value != current.get(field, '') or field in latest:
            edit[field] = value
    edit['manual'] = any(field in edit for field in changes)
    catalog.state.setdefault('resolved', {})[key] = latest
    measure(catalog)


def aliases(catalog, payload):
    terms = {}
    for line in payload.get('terms', '').splitlines():
        if not line.strip():
            continue
        word, separator, meaning = line.partition('=')
        if not separator or not word.strip() or not meaning.strip() or len(line) > 120:
            raise ValueError('术语按 原词=译名 填写，每行一组，单行限 120 字。')
        terms[word.strip().lower()] = meaning.strip()
    changes = {catalog.key(key): clean({'title': title})['title'] for key, title in payload['titles'].items()}
    if not changes.keys() <= catalog.stats.keys():
        raise ValueError('存在未登记路径。')
    catalog.state['terms'] = catalog.terms = terms
    for key, title in changes.items():
        if title:
            catalog.edits.setdefault(key, {}).update(title=title, manual=True)
        elif key in catalog.edits:
            catalog.edits[key].pop('title', None)


def share(catalog, payload):
    key = catalog.key(payload['path'])
    row = catalog.row(key)
    available = {catalog.row(name)['project'] for name in catalog.stats}
    if row['kind'] != 'asset' or not set(payload['projects']) <= available:
        raise ValueError('仅允许将资源共享给已登记项目。')
    catalog.shared[key] = sorted(set(payload['projects']) - {row['project']})


def ledger(catalog, payload):
    import xlsxwriter

    target = Path(payload['picked'])
    if target.suffix.lower() != '.xlsx' or target.parent == catalog.root or not target.is_absolute():
        raise ValueError('请保存为 .xlsx 文件，不要直接放在工作区根目录。')
    if not payload['paths']:
        raise ValueError('当前没有可导出的记录。')
    rows = [catalog.row(key) for key in payload['paths']]
    labels = catalog.view()['projectLabels']
    headers = ['显示名称', '原名', '所属项目', '类型', '阶段', '文件数', '大小 (MB)', '最近更新',
               '来源', '目录标签', '相对路径', '当前定稿', '项目性质', '项目分类标签']
    with target.open('xb') as stream:
        with xlsxwriter.Workbook(stream, {'strings_to_formulas': False, 'strings_to_urls': False}) as book:
            sheet = book.add_worksheet('项目台账')
            sheet.hide_gridlines(2)
            sheet.freeze_panes(1, 2)
            sheet.autofilter(0, 0, len(rows), len(headers) - 1)
            title = book.add_format({'bold': True, 'font_color': 'white', 'bg_color': '#413C85', 'valign': 'vcenter'})
            sheet.set_row(0, 26)
            sheet.write_row(0, 0, headers, title)
            for column, width in enumerate([32, 33, 28, 14, 14, 12, 15, 23, 14, 26, 54, 44, 14, 42]):
                sheet.set_column(column, column, width)
            body = [book.add_format({'bg_color': fill, 'valign': 'vcenter'}) for fill in ('#F2F3FC', '#FFFFFF')]
            dates = book.add_format({'num_format': 'yyyy-mm-dd hh:mm'})
            for index, row in enumerate(rows, 1):
                origin = {'ai': 'AI 登记', 'manual': '手动登记', 'auto': '自动发现'}[row['source']]
                values = [row['title'], row['name'], row['project'], KINDS[row['kind']],
                          '路径失效' if row.get('missing') else row['stage'], row['count'], round(row['size'] / 1048576, 3),
                          None, origin, row.get('tags', ''), row['path'], (row.get('final') or {}).get('name', '')]
                label = labels.get(row['project'], {})
                values.extend([label.get('projectType', ''), '、'.join(label.get('projectTags', []))])
                sheet.set_row(index, 21)
                sheet.write_row(index, 0, values, body[index % 2])
                sheet.write_datetime(index, 7, datetime.fromtimestamp(row['modified']), dates)
    return len(rows)


def run(catalog, action, payload, progress):
    if action == 'changesRead':
        retain_changes(catalog)
        catalog.state['inbox'] = []
    elif action == 'rules':
        return catalog.configure(payload, progress)
    elif action == 'theme':
        if payload['theme'] not in ('light', 'dark', 'system'):
            raise ValueError('无效外观。')
        catalog.state['theme'] = payload['theme']
    elif action == 'duplicates':
        return duplicates(catalog, payload, progress)
    elif action == 'versions':
        return timeline(catalog, payload)
    elif action == 'compare':
        return compare(catalog, payload)
    elif action == 'revisions':
        return revisions(catalog, payload['path'])
    elif action == 'ledger':
        return ledger(catalog, payload)
    elif action in ('finalize', 'resolve', 'aliases', 'share'):
        {'finalize': finalize, 'resolve': resolve, 'aliases': aliases, 'share': share}[action](catalog, payload)
    else:
        raise ValueError('不支持此操作。')
    catalog.save()
    return catalog.view()
