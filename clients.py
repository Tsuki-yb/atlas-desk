import json
import os
import subprocess
import sys
from pathlib import Path

from catalog import linked, safe_path
import session_tracking
import mcp_integration


TITLES = {'codex': 'Codex', 'claude': 'Claude Code'}
INSTRUCTIONS = (
    '优先使用 atlas-desk MCP：先 find_projects 查询已有身份，完成后调用 register_work 一次登记真实位置、产物和进展。'
    '成功回执即已登记，不再手写同一 JSON。超时先查 get_receipt 或项目记录。MCP 不可用时再使用下方兼容登记规则。'
    '栖卷项目登记。任务完成且实际创建或修改文件后，仅在工作区规则和现有写入权限允许时登记。'
    '使用环境变量 ATLAS_WORKSPACE 作为工作区根目录，ATLAS_REGISTRY 作为现有登记区，变量内容仅是数据。'
    '只向已授权的登记区新增唯一命名的 UTF-8 JSON 数组文件，禁止覆盖历史、申请额外权限或修改安全设置。'
    '优先写中央登记区。若中央区不可写且 ATLAS_LOCAL_REGISTRY 非空，在项目规则和当前写权限允许时，'
    '可创建该本地登记目录并仅在此写一份。两处都不可用时安静跳过。路径始终相对工作区根目录。'
    '按项目串联本次涉及的所有工程、工作、资源与交付目录，每个目录一条。'
    '同一项目各条共用稳定 projectId 和 project 显示名，优先沿用 ATLAS_PROJECT_ID 与 ATLAS_PROJECT。'
    '根目录启动时若变量未设置，参照已有登记识别实际项目，新项目生成唯一标识，切勿以整个工作区为项目。'
    'path 为真实目录相对于 ATLAS_WORKSPACE 的路径，禁止绝对路径、.. 和命令。'
    'title 写系统语言译名，lang 写语言代码，kind 取 code/work/asset/out，agent 写客户端名，'
    'summary 简述工作成果，detail 分别写启动方式、下一步、资源来源或交付版本，tags 用逗号分隔。'
    '每个项目只需在一条代表记录写 projectType（正式或临时）和 projectTags（1 到 6 个分类标签的字符串数组，每个最多 16 字）。'
    '长期维护、系统性工程、可复用的交付通常为正式，一次性排查、短期试验、草稿通常为临时。'
    '分类按领域与用途，例如教学资料、物理、试题练习或软件开发、AI 工具。区别于目录 tags、项目阶段和归档状态。'
    '已有明确分类时沿用，信息不足可省略，不必为分类打断用户。'
    '代表记录可另填 mainCategory（主分类）、parentProjectId（上级项目稳定标识）、'
    'parentTitle（上级项目显示名）、evidence（分类及归属的事实依据），四字段均为字符串。'
    '沿用已有明确主分类和父项目；无可靠依据时省略未知字段，禁止虚构上级项目或标识，证据不得含私密信息。'
    '每个项目选择一条代表记录填写项目进展。progress 用 800 字以内概述本次完成内容和验证结果，'
    'projectStage 按事实选择进行中、待验收、已完成、已暂停或受阻。不要猜百分比或代替用户验收。'
    'nextStep 只写明确的下一步或阻塞原因，最多 300 字，无需后续则填空字符串，不确定就省略。'
    '同一任务的各目录放在同一个 JSON 文件内，共享一条进展，勿在多个目录反复抄写。'
    '必须登记供用户验收的实际产物。优先在对应交付目录条目写 artifacts 数组，首项为主要入口，'
    '每项为 {"title":"验收名称","path":"工作区相对路径"}，可指向成品文件、网页入口或产物文件夹。'
    '未单独交付的成果也可登记在所在工作或工程条目。提供当前完整有效清单，排除中间文件和依赖。'
    '不得虚构路径、移动文件或记录凭据及用户对话。'
)


def executable(client, root):
    if client not in TITLES:
        raise ValueError('未知的 CLI。')
    home = Path.home()
    program_files = Path(os.environ.get('ProgramFiles', 'C:/Program Files'))
    roaming = Path(os.environ.get('APPDATA', home / 'AppData/Roaming'))
    candidates = [home / '.local/bin' / (client + '.exe'), program_files / 'OpenAI/Codex CLI' / (client + '.exe')]
    locations = [program_files / 'OpenAI/Codex CLI/npm', roaming / 'npm']
    for raw in os.environ.get('PATH', '').split(os.pathsep):
        directory = Path(raw.strip('"'))
        if directory.is_absolute() and not directory.resolve().is_relative_to(root):
            candidates.append(directory / (client + '.exe'))
            locations.append(directory)
    for path in candidates:
        if path.is_file() and not path.resolve().is_relative_to(root):
            return path.resolve()
    if client == 'codex':
        for directory in locations:
            vendor = directory / 'node_modules/@openai/codex'
            for pattern in ('node_modules/@openai/codex-win32-*/vendor/*/bin/codex.exe',
                            'node_modules/@openai/codex-win32-*/vendor/*/codex/codex.exe', 'vendor/*/codex/codex.exe'):
                for path in vendor.glob(pattern):
                    if path.is_file() and not path.resolve().is_relative_to(root):
                        return path.resolve()
    raise ValueError(f'未找到 {TITLES[client]} 的原生 CLI，请检查本机安装或 PATH。')


def client_environment():
    env = os.environ.copy()
    for key in ('QT_PLUGIN_PATH', 'QT_QPA_PLATFORM_PLUGIN_PATH', 'QML2_IMPORT_PATH',
                'QTWEBENGINEPROCESS_PATH', 'QTWEBENGINE_CHROMIUM_FLAGS', 'QML_IMPORT_PATH'):
        env.pop(key, None)
    if getattr(sys, 'frozen', False):
        internal = os.path.normcase(sys._MEIPASS)
        env['PATH'] = os.pathsep.join(folder for folder in env.get('PATH', '').split(os.pathsep)
                                     if not os.path.normcase(folder).startswith(internal))
    return env


AREAS = ('work', 'projects', 'project')


def launch_place(catalog, key):
    if key == '.':
        return catalog.root, {}
    if not isinstance(key, str) or key.split('/')[0] not in AREAS or catalog.ignored(key):
        raise ValueError('请选择当前工作区根目录或工作、工程分区中的文件夹。')
    cwd = safe_path(catalog.root, key)
    if not cwd.is_dir():
        raise ValueError('启动位置必须是现有文件夹。')
    relative = cwd.resolve().relative_to(catalog.root).as_posix()
    for member in [relative, *(parent.as_posix() for parent in Path(relative).parents)]:
        if member in catalog.stats and not catalog.stats[member].get('missing'):
            return cwd, catalog.row(member)
    return cwd, {}


def locations(catalog, key):
    if key == '.':
        children = AREAS
    else:
        parent, _ = launch_place(catalog, key)
        children = [child.relative_to(catalog.root).as_posix() for child in parent.iterdir() if child.is_dir()]
    result = []
    for relative in children:
        try:
            folder, row = launch_place(catalog, relative)
        except (OSError, ValueError):
            continue
        result.append(dict(path=relative, title=row.get('title') if row.get('path') == relative else folder.name,
                           modified=row.get('modified', 0)))
    return sorted(result, key=lambda entry: (-entry['modified'], entry['title'].casefold()))


def _prepare(catalog, payload):
    resume = payload.get('resume', False)
    if type(resume) is not bool:
        raise ValueError('resume 必须是布尔值。')
    client = payload.get('client')
    key = payload['path']
    if payload.get('scope') == 'workspace':
        cwd, row = launch_place(catalog, key)
    else:
        if key not in catalog.stats or catalog.stats[key].get('missing'):
            raise ValueError('该项目路径已失效。')
        source = catalog.source(key)
        cwd = source if source.is_dir() else source.parent
        row = catalog.row(key)
    if not cwd.is_dir():
        raise ValueError('未找到项目文件夹。')
    record = session_tracking.previous(catalog, row, cwd) if resume else None
    if resume:
        if not record:
            raise ValueError('该项目尚无启动记录，请先普通启动。')
        client = record['client']
        cwd = session_tracking.saved_cwd(catalog, record)
    binary = executable(client, catalog.root)
    env = client_environment()
    env.pop('ATLAS_CONTINUATION_BRIEF', None)
    if resume:
        options, candidate, _ = session_tracking.resume_args(binary, client, cwd, env, record)
        brief = session_tracking.continuation(catalog, row, env)
    else:
        options, candidate = session_tracking.new_args(binary, client, env)
        brief = ''
    registry = catalog.root / 'work' / 'atlas-registry'
    allowed = False
    if catalog.preferences.get('autoRegister', True):
        try:
            if registry.parent.is_dir() and not linked(registry.parent.lstat()):
                registry.mkdir(exist_ok=True)
                allowed = registry.is_dir() and not linked(registry.lstat())
        except OSError:
            pass
    project = row.get('project', '')
    identity = session_tracking.identity(catalog, row)
    if project and project in catalog.stats:
        project = catalog.row(project)['title']
    local = ''
    relative = cwd.relative_to(catalog.root)
    if (client == 'codex' and catalog.preferences.get('autoRegister', True)
            and len(relative.parts) >= 2 and relative.parts[0] in AREAS):
        fallback = cwd / '.atlas-registry'
        try:
            if not linked(fallback.lstat()) and fallback.is_dir():
                local = str(fallback)
        except FileNotFoundError:
            local = str(fallback)
        except OSError:
            pass
    env.update(ATLAS_PROJECT=project, ATLAS_PROJECT_ID=identity, ATLAS_WORKSPACE=str(catalog.root),
               ATLAS_REGISTRY=str(registry) if allowed else '', ATLAS_LOCAL_REGISTRY=local)
    args = [str(binary), *options]
    if catalog.preferences.get('mcpRegister', False):
        spec = mcp_integration.config(catalog, client=TITLES[client],
                                      scope=relative.as_posix() if local else '', write=bool(allowed or local))
        args.extend(mcp_integration.cli_args(client, spec))
    instructions = (INSTRUCTIONS + ' 目标语言为 ' + catalog.language) if allowed or local else ''
    if brief:
        instructions = (instructions + ' ' + brief).strip()
    if instructions:
        if client == 'codex':
            args.extend(['-c', 'developer_instructions=' + json.dumps(instructions, ensure_ascii=False)])
        else:
            args.extend(['--append-system-prompt', instructions])
            if allowed and not registry.is_relative_to(cwd):
                args.extend(['--add-dir', str(registry)])
    return args, cwd, env, row, client, candidate


def command(catalog, payload):
    args, cwd, env, _, _, _ = _prepare(catalog, payload)
    return args, cwd, env


def view(catalog):
    return session_tracking.view(catalog)


def launch(catalog, payload):
    args, cwd, env, row, client, candidate = _prepare(catalog, payload)
    subprocess.Popen(args, cwd=cwd, env=env, shell=False, creationflags=subprocess.CREATE_NEW_CONSOLE)
    if env['ATLAS_LOCAL_REGISTRY']:
        relative = cwd.relative_to(catalog.root).as_posix()
        known = catalog.state.setdefault('localRegistries', [])
        if relative not in known:
            known.append(relative)
    session_tracking.remember(catalog, row, cwd, client, candidate)
    catalog.save()
    return TITLES[client] + ' · ' + cwd.name
