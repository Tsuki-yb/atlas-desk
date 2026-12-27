from collections import defaultdict
from pathlib import PurePosixPath


OPEN_TYPES = frozenset('pdf docx xlsx pptx doc xls ppt rtf odt ods odp md txt csv tsv html htm png jpg jpeg webp gif bmp tif tiff mp4 mov mkv webm avi mp3 wav flac m4a epub'.split())


def can_open(path):
    return PurePosixPath(path).suffix.lower().lstrip('.') in OPEN_TYPES


def parse_artifacts(catalog, value, filename):
    if not isinstance(value, list) or len(value) > 100:
        raise ValueError('artifacts 必须是最多 100 项的数组。')
    artifacts = {}
    for entry in value:
        try:
            if isinstance(entry, str):
                entry = {'path': entry}
            if not isinstance(entry, dict) or not isinstance(entry.get('path'), str):
                raise ValueError('登记的产物必须提供路径。')
            key = catalog.key(entry['path'])
            title = entry.get('title') or PurePosixPath(key).name
            if not isinstance(title, str) or len(title) > 255 or any(ord(char) < 32 for char in title):
                raise ValueError('产物标题无效。')
            is_file = (catalog.root / key).is_file()
            artifacts[key] = dict(path=key, title=title, isFile=is_file, canOpen=not is_file or can_open(key))
        except (OSError, ValueError, TypeError) as error:
            catalog.warnings.append(f'{filename} 中有无法定位的验收项，{error}')
    return list(artifacts.values())


def reconcile(catalog, entries):
    identities = defaultdict(set)
    labels = {}
    legacy = {}
    for entry in entries.values():
        name, project_id = entry['project'], entry.get('projectId')
        label = name.casefold()
        if project_id:
            labels[project_id] = name
            identities[label].add(project_id)
        else:
            legacy[label] = name
    unique = {}
    for name in labels.values():
        unique[name.casefold()] = unique.get(name.casefold(), 0) + 1
    for entry in entries.values():
        label = entry['project'].casefold()
        candidates = identities[label]
        if 'projectId' not in entry and len(candidates) == 1:
            entry['projectId'] = next(iter(candidates))
        if entry.get('projectId'):
            ident = entry['projectId']
            name = labels[ident]
            entry['project'] = name if unique[name.casefold()] == 1 else f'{name[:190]} · {ident}'
        else:
            entry['project'] = legacy[label]
    inferred = {}
    ambiguous = set()
    for key, entry in entries.items():
        for artifact in entry.get('artifacts', []):
            path = PurePosixPath(artifact['path'])
            if any(str(item) in entries for item in (path, *path.parents)):
                continue
            if len(path.parts) < 2 or path.parts[0] not in ('outputs', 'deliverables'):
                continue
            owner = '/'.join(path.parts[:2])
            if owner in inferred and inferred[owner]['project'] != entry['project']:
                ambiguous.add(owner)
            linked = dict(kind='out', title=path.parts[1], project=entry['project'], agent=entry['agent'],
                          archiveDefault=False, linkedOutput=True)
            if entry.get('projectId'):
                linked['projectId'] = entry['projectId']
            inferred[owner] = linked
    entries.update({key: entry for key, entry in inferred.items() if key not in ambiguous})
    return entries


def resolve_artifact(catalog, key):
    target = catalog.source(key)
    registered = False
    for entry, stats in catalog.stats.items():
        if stats.get('missing'):
            continue
        row = catalog.row(entry)
        if any(artifact['path'] == key for artifact in row.get('artifacts', [])):
            registered = True
            break
        if row['kind'] == 'out' and (key == entry or key.startswith(entry + '/')):
            registered = True
            break
    if not registered:
        raise ValueError('未找到对应的交付记录。')
    if target.is_file() and not can_open(key):
        raise ValueError('此类型请打开所在目录后自行验收。')
    if not (target.is_file() or target.is_dir()):
        raise ValueError('产物已失效，请重新扫描。')
    return target
