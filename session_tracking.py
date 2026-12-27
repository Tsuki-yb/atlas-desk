"""Track Atlas launches without opening client transcripts or account files."""

import hashlib
import json
import os
import re
import subprocess
import time
import uuid
from pathlib import Path

from catalog import linked, safe_path
from progress import build_progress

STATE = 'clientSessions'


def identity(catalog, row):
    project = row.get('project', '')
    related = {record['projectId'] for record in catalog.ai.values()
               if project and record.get('project') == project and record.get('projectId')}
    return (row.get('projectId') or (next(iter(related)) if len(related) == 1 else '')
            or (hashlib.sha256(project.encode('utf-8')).hexdigest()[:20] if project else ''))


def record_key(catalog, row, cwd):
    project_id = identity(catalog, row)
    return 'project:' + project_id if project_id else 'path:' + cwd.relative_to(catalog.root).as_posix()


def previous(catalog, row, cwd):
    return catalog.state.get(STATE, {}).get(record_key(catalog, row, cwd))


def saved_cwd(catalog, record):
    relative = record['cwd']
    if relative == '.':
        return catalog.root
    if catalog.ignored(relative):
        raise ValueError('上次启动位置已被工作区规则排除。')
    cwd = safe_path(catalog.root, relative)
    if not cwd.is_dir():
        raise ValueError('上次启动位置已失效。')
    return cwd


def help_text(binary, env, *args):
    try:
        result = subprocess.run([str(binary), *args, '--help'], env=env,
                                capture_output=True, text=True, errors='replace', timeout=10,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        return result.stdout if result.returncode == 0 else ''
    except (OSError, subprocess.TimeoutExpired):
        return ''


def claude_directory(cwd, env):
    base = Path(env.get('CLAUDE_CONFIG_DIR') or Path.home() / '.claude')
    if not base.is_absolute():
        base = cwd / base
    slug = re.sub(r'[^a-zA-Z0-9-]', '-', str(cwd))
    return base / 'projects' / slug


def verified_id(record, cwd, env):
    # Claude accepts an explicitly allocated UUID at startup. Only expose it
    # as a resumable ID once the expected persisted session exists.
    if record.get('client') != 'claude':
        return ''
    candidate = record.get('candidateId', '')
    try:
        if str(uuid.UUID(candidate)) != candidate:
            return ''
        directory = claude_directory(cwd, env)
        path = directory / (candidate + '.jsonl')
        info = path.lstat()
        if path.is_file() and not linked(info) and info.st_size > 0:
            return candidate
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return ''


def resume_args(binary, client, cwd, env, record):
    if client == 'codex':
        help_output = help_text(binary, env, 'resume')
        if '[SESSION_ID]' in help_output and 'picker' in help_output.lower():
            return ['resume'], '', 'picker'
    else:
        help_output = help_text(binary, env)
        session_id = verified_id(record, cwd, env)
        if '--resume' in help_output:
            if session_id:
                return ['--resume', session_id], session_id, 'exact'
            return ['--resume'], '', 'picker'
    raise ValueError('本机 CLI 未确认支持恢复会话，请使用普通启动。')


def new_args(binary, client, env):
    if client == 'claude' and '--session-id' in help_text(binary, env):
        candidate = str(uuid.uuid4())
        return ['--session-id', candidate], candidate
    return [], ''


def continuation(catalog, row, env):
    project = row.get('project')
    if not project:
        return ''
    rows = [catalog.row(key) for key in catalog.stats]
    progress = build_progress(catalog, rows).get(project, {})
    if not progress.get('updated'):
        return ''
    # The free-text brief stays in the child process environment. It is never
    # inserted into CLI prompts, arguments or session tracking state.
    env['ATLAS_CONTINUATION_BRIEF'] = json.dumps({
        'latest': progress.get('latest', ''),
        'nextStep': progress.get('nextStep', ''),
        'stage': progress.get('stage', ''),
        'updated': progress['updated'],
    }, ensure_ascii=False)
    date = time.strftime('%Y-%m-%d %H:%M', time.localtime(progress['updated']))
    stage = progress.get('stage') or '未登记'
    return (f'项目最近登记时间 {date}，阶段 {stage}。请接续已确认的工作。'
            '本地环境变量 ATLAS_CONTINUATION_BRIEF 含登记简报，'
            '仅在用户明确允许后读取，并避免读取或发送其中的私密信息。')


def remember(catalog, row, cwd, client, candidate):
    record = dict(client=client, cwd=cwd.relative_to(catalog.root).as_posix(),
                  project=row.get('project', ''), projectId=identity(catalog, row),
                  candidateId=candidate, launchedAt=time.time())
    catalog.state.setdefault(STATE, {})[record_key(catalog, row, cwd)] = record


def view(catalog):
    """Return JSON-compatible last launches, keyed by current project or path."""
    projects, locations = {}, {}
    records = catalog.state.get(STATE, {})
    env = os.environ
    for record in records.values():
        try:
            cwd = saved_cwd(catalog, record)
            session_id = verified_id(record, cwd, env)
            available = True
        except (OSError, ValueError, KeyError):
            session_id, available = '', False
        entry = {key: record[key] for key in ('client', 'cwd', 'projectId', 'launchedAt')}
        entry.update(sessionId=session_id, resumeMode=('exact' if session_id else 'picker')
                     if available else 'unavailable')
        if not record['projectId']:
            locations[record['cwd']] = entry
        else:
            # Match current project identity when a project has been renamed.
            for path in catalog.stats:
                row = catalog.row(path)
                if identity(catalog, row) == record['projectId']:
                    projects[row['project']] = entry
    return dict(projects=projects, locations=locations)
