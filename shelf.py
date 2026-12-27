"""栖卷的只读归档登记。列表只读本地登记，打开时才访问归档路径。"""

import hashlib
import os
import json
import re
import stat
from pathlib import Path

from acceptance import can_open


REGISTRY = Path('work/atlas-registry/archives.atlas')
MAX_BYTES = 4 * 1024 * 1024
MAX_WARNINGS = 50
AREAS = {'E': {'archives'}, 'S': {'archives', '40_项目归档'}}
# 在所有平台按 Windows 路径语义检查，禁止设备名、数据流和 DOS 短名别名。
INVALID = re.compile(r'[\x00-\x1f<>:"\\|?*]|~\d+(?:\.|$)|'
                     r'^(?:con|prn|aux|nul|conin\$|conout\$|(?:com|lpt)[0-9¹²³]) *(?:\.|$)', re.I)
PRIVATE = re.compile(
    r'隔离|凭据|凭证|秘钥|密钥|私钥|口令|令牌|记忆备份|备份记忆|记忆库|记忆归档|'
    r'邮[件箱](?:原|备份)|(?:原始|备份)邮[件箱]|手机|'
    r'quarantine|credentials?|secrets?|memories|memorybackup|backupmemory|claudememory|codexmemory|'
    r'(?:raw|original|backup)e?mails?|e?mails?(?:raw|backup|originals?)|mailbox|iphone|androidbackup|androiddata|keymgmt|cckeybackup|'
    r'(?:^|[-_. ])(?:keys?|mtp|phone|eml|mbox|pst|ost)(?:[-_. ]|$)|phonebackup', re.I)
WARNING = 'archives.atlas '


def _root(base, workspace):
    if base == 'E':
        return workspace
    path = Path(os.getenv('ATLAS_ARCHIVE_ROOT', ''))
    if path.is_absolute() and path.parent != path and not path.drive.startswith('\\\\'):
        return path
    return None


def _inspect(path):
    """从盘根逐级检查，登记文件及固定分区本身也不能是链接。"""
    from catalog import linked

    current = Path(path.anchor)
    for part in path.parts[1:]:
        current /= part
        info = current.lstat()
        if linked(info):
            raise ValueError('归档路径不允许链接、联接点或多重硬链接。')
        if current != path and not stat.S_ISDIR(info.st_mode):
            raise ValueError('归档路径的上级不是目录。')
        if current.resolve(strict=True) != current:
            raise ValueError('归档路径包含别名或指向其他位置。')
    return info


def _read(workspace):
    path = workspace / REGISTRY
    info = _inspect(path)
    if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_BYTES:
        raise ValueError('登记必须为不超过 4 MiB 的普通文件。')
    with path.open('rb') as stream:
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError('登记超过 4 MiB。')
    records = json.loads(data.decode('utf-8-sig'))
    if not isinstance(records, list):
        raise ValueError('登记顶层应为 JSON 数组。')
    return records


def _path(base, value):
    from catalog import excluded

    if not isinstance(value, str) or len(value) > 32767:
        raise ValueError('path 应为分区内的相对路径。')
    parts = value.split('/')
    if len(parts) < 2 or parts[0] not in AREAS[base]:
        raise ValueError('请登记允许分区下的具体项目。')
    # 首段已精确匹配白名单，只有此处允许 本地归档保留名称 archives。
    for part in parts[1:]:
        if (not part or len(part) > 255 or excluded(part) or INVALID.search(part)
                or PRIVATE.search(part) or PRIVATE.search(re.sub(r'[-_. ]+', '', part))):
            raise ValueError('路径含非法、保留或敏感名称。')
    value.encode('utf-8')
    return value


def _text(item, name, limit):
    value = item.get(name)
    if (not isinstance(value, str) or len(value) > limit or '\0' in value
            or (name != 'summary' and not value.strip())):
        raise ValueError(f'{name} 应为不超过 {limit} 字的文本。')
    value.encode('utf-8')
    return value.strip()


def _location(item, base, workspace, owner=None):
    if not isinstance(item, dict):
        raise ValueError('位置和产物须为 JSON 对象。')
    path = _path(base, item.get('path'))
    if owner is not None and path != owner and not path.startswith(owner + '/'):
        raise ValueError('产物不在登记位置内。')
    identity = '\0'.join((base, owner or '', path))
    root = _root(base, workspace)
    result = dict(path=path, title=_text(item, 'title', 255),
                  key='@shelf/' + hashlib.sha256(identity.encode()).hexdigest(),
                  display=str(root / path) if root else '外部归档 / ' + path)
    if 'isFile' in item:
        if type(item['isFile']) is not bool:
            raise ValueError('isFile 应为布尔值。')
        result['isFile'] = item['isFile']
    return result


def _record(item, index, warn, workspace):
    if not isinstance(item, dict) or item.get('base') not in ('E', 'S'):
        raise ValueError('base 应为 E 或 S。')
    base = item['base']
    row = _location(item, base, workspace)
    ident = _text(item, 'projectId', 96)
    if not re.fullmatch(r'[\w-][\w.-]*', ident):
        raise ValueError('projectId 格式无效。')
    modified = item.get('modified')
    if type(modified) not in (int, float) or not 0 <= modified < 253402300800:
        raise ValueError('modified 应为秒级时间戳。')
    artifacts = item.get('artifacts')
    if not isinstance(artifacts, list):
        raise ValueError('artifacts 应为数组。')
    row.update(base=base, projectId=ident, project=_text(item, 'project', 300),
               summary=_text(item, 'summary', 1200), modified=modified, artifacts=[])
    seen = set()
    for number, entry in enumerate(artifacts, 1):
        try:
            artifact = _location(entry, base, workspace, row['path'])
            same = artifact['path'] == row['path']
            if (same and (row.get('isFile') is False or artifact.get('isFile') is False)
                    or not same and row.get('isFile')):
                raise ValueError('产物与登记位置的文件类型冲突。')
            if artifact['key'] in seen:
                raise ValueError('产物路径重复。')
            seen.add(artifact['key'])
            artifact['canOpen'] = artifact.get('isFile') is False or can_open(artifact['path'])
            row['artifacts'].append(artifact)
        except ValueError as error:
            warn(f'第 {index} 条的产物 {number} 已忽略，{error}')
    return row


def load_shelf(catalog):
    """仅为指定工作区返回登记快照，不探测归档盘是否在线。"""
    warnings = getattr(catalog, 'warnings', [])
    warnings[:] = [m for m in warnings if not (isinstance(m, str) and m.startswith(WARNING))]
    start = len(warnings)

    def warn(message):
        count = len(warnings) - start
        if count < MAX_WARNINGS:
            warnings.append(WARNING + message)
        elif count == MAX_WARNINGS:
            warnings.append(WARNING + '其余登记错误已省略。')

    try:
        records = _read(catalog.root)
    except FileNotFoundError:
        return []
    except (OSError, ValueError, RecursionError) as error:
        warn(f'读取失败，{error}')
        return []

    rows = []
    seen = set()
    for index, item in enumerate(records, 1):
        try:
            row = _record(item, index, warn, catalog.root)
            if row['key'] in seen:
                raise ValueError('位置路径重复。')
            seen.add(row['key'])
            rows.append(row)
        except ValueError as error:
            warn(f'第 {index} 条已忽略，{error}')
    return rows


def resolve_shelf(catalog, key, folder=False):
    """只解析当前登记中的不透明键。文件类型以点击时的物理对象为准。"""
    if not isinstance(key, str) or not re.fullmatch(r'@shelf/[0-9a-f]{64}', key):
        raise ValueError('归档登记键无效。')
    for row in load_shelf(catalog):
        target = row if row['key'] == key else next(
            (item for item in row['artifacts'] if item['key'] == key), None)
        if target is not None:
            break
    else:
        raise ValueError('找不到该归档登记，可能已移除或失效。')

    base = row['base']
    root = _root(base, catalog.root)
    if root is None:
        raise ValueError('请在启动前通过 ATLAS_ARCHIVE_ROOT 指定外部归档根目录。')
    path = root / target['path']
    try:
        info = _inspect(path)
    except OSError as error:
        raise ValueError('无法访问归档位置，请检查归档盘是否在线、路径是否存在及读取权限。') from error
    if stat.S_ISDIR(info.st_mode):
        if target is not row and target['path'] == row['path']:
            raise ValueError('与登记位置相同的产物必须是文件。')
        return path
    if not stat.S_ISREG(info.st_mode):
        raise ValueError('归档位置只支持普通文件或目录。')
    if folder:
        return path.parent
    if not can_open(path):
        raise ValueError('不允许直接打开此类型的归档文件，请打开所在目录。')
    return path
