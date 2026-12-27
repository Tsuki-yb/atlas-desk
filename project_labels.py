"""Project-level classification, independent of directory roles and progress."""
import json
import re
from collections import defaultdict
from pathlib import Path

TYPES = ('正式', '临时')
RULES = [
    ('教学资料', r'讲义|例题|复习|专题|教材|教案|课件|教授|练习|试卷|教学|题解|lesson|handout|worksheet|physics.solutions'),
    ('科研分析', r'论文|科研|文献|课题|研究|数据分析|可视化|research|survey'),
    ('影音制作', r'视频|剪辑|动画|字幕|音频|video|animation|blender'),
    ('视觉设计', r'海报|图标|视觉设计|插画|品牌设计|poster|illustrat'),
    ('电商运营', r'电商|网店|店铺|客服|供应链|订单|竞品|商品'),
    ('系统维护', r'环境配置|安装|排障|排查|故障|运维|备份|修复|监控|cleanup|diagnos'),
    ('软件开发', r'应用程序|软件|插件|客户端|开发|源码|代码|接口|网站|小程序|网页|desktop|frontend|backend|plugin'),
    ('硬件工程', r'电机|单片机|硬件|电路板|嵌入式|arduino|stm32'),
    ('校园活动', r'班会|社团|竞赛|讲师团|评优|报名'),
    ('文档整理', r'整理|清单|文档|手册|汇总|表格|归类|台账|invoice'),
    ('物理', r'物理|牛顿|电学|力学|physics'),
    ('化学', r'化学|化合物|离子|chemistry'),
    ('生物', r'生物|细胞|遗传|biology'),
    ('试题练习', r'真题|考题|习题|题库|试卷|试题|刷题|练习|题解|physics.solutions'),
    ('演示文稿', r'幻灯片|演示文稿|汇报稿|pptx?|slides'),
    ('数据处理', r'数据整理|数据处理|数据清洗|数据分析|统计|报表|数据集|dataset|excel'),
    ('AI 工具', r'智能体|大模型工具|codex|claude|(?:^|[^a-z])mcp(?:$|[^a-z])'),
]
ONE_OFF = re.compile(r'临时|一次性|随手|试作|草稿|样稿|排查|排障|冒烟测试|调试|性能测试|延迟测试|'
                     r'(?:^|[^a-z0-9])(?:tmp|temp|scratch|test|demo|probe|poc|one.off|quick.check|draft|debug)(?:$|[^a-z0-9])', re.I)


def seeds(root):
    return {}


def parse_field(key, value):
    if key == 'projectType':
        if value not in TYPES:
            raise ValueError('项目性质请选正式或临时。')
        return value
    if isinstance(value, str):
        value = re.split('[,，、;；\\n]', value)
    if not isinstance(value, list):
        raise ValueError('分类标签应为文字列表。')
    tags, seen = [], set()
    for raw in value:
        if not isinstance(raw, str) or re.search(r'[\x00-\x1f,，、;；]', raw):
            raise ValueError('每个分类标签应为单行文字。')
        tag = ' '.join(raw.split()).lstrip('#').strip()
        if not tag or tag.casefold() in seen:
            continue
        if len(tag) > 16:
            raise ValueError('每个标签最多 16 个字。')
        tags.append(tag)
        seen.add(tag.casefold())
    if not 1 <= len(tags) <= 6:
        raise ValueError('请设置 1 到 6 个项目分类标签。')
    return tags


def read_labels(record, warnings, filename):
    result = {}
    for key in ('projectType', 'projectTags'):
        if key in record:
            try:
                result[key] = parse_field(key, record[key])
            except ValueError as error:
                warnings.append(f'{filename} 的 {key} 已忽略。{error}')
    return result


def infer(name, items):
    titles = ' '.join([name, *(item['title'] for item in items)])
    evidence = ' '.join([titles, *(item.get('path', '') for item in items),
                         *(item.get('tags', '') for item in items)])
    kinds = {item.get('kind') for item in items}
    tags = [label for label, rule in RULES if re.search(rule, evidence, re.I)]
    if 'code' in kinds and '软件开发' not in tags and '硬件工程' not in tags:
        tags.insert(0, '软件开发')
    if not tags:
        tags = ['文档整理' if 'out' in kinds else '资源素材' if kinds == {'asset'} else '综合事务']
    lasting = bool(kinds & {'code', 'out'} or any(item.get('artifacts') or item.get('final') or
                   item.get('base') for item in items))
    temporary = ONE_OFF.search(name) or (not lasting and (ONE_OFF.search(titles) or kinds <= {'work', 'asset'}))
    return {'projectType': '临时' if temporary else '正式', 'projectTags': tags[:4]}


def classify(catalog, rows, shelf):
    groups = defaultdict(list)
    names = {}
    for entry in rows:
        if not entry.get('missing'):
            groups[entry['project']].append(entry)
            if entry.get('projectId'):
                names[entry['projectId']] = entry['project']
    for entry in shelf:
        groups[names.get(entry['projectId'], entry['project'])].append(entry)
    manual = catalog.state.get('projectLabelEdits', {})
    answers = {}
    for project, items in groups.items():
        ids = {x['projectId'] for x in items if x.get('projectId')}
        ident = next(iter(ids)) if len(ids) == 1 else ''
        key = 'id:' + ident if ident else 'name:' + project
        seed = catalog.label_seeds.get(ident, {})
        local = manual.get(key, {})
        suggestion = None
        answer = {'key': key, 'sources': {}}
        for field in ('projectType', 'projectTags'):
            explicit = [x for x in items if field in x and x.get('labelOrder', {}).get(field)]
            if field in local:
                value, source = local[field], '手动设置'
            elif explicit:
                value = max(explicit, key=lambda item: item['labelOrder'][field])[field]
                source = 'AI 登记'
            elif field in seed:
                value, source = seed[field], '项目盘点'
            else:
                suggestion = suggestion or infer(project, items)
                value, source = suggestion[field], '自动识别'
            answer[field] = value
            answer['sources'][field] = source
        answers[project] = answer
    return answers


def adopt_identity(catalog):
    """Carry provisional settings into a newly registered project only for an unambiguous match."""
    edits = catalog.state.get('projectLabelEdits', {})
    for key, fields in list(edits.items()):
        if not key.startswith('name:'):
            continue
        rows = [catalog.row(path) for path in fields.get('members', [])
                if path in catalog.stats and not catalog.stats[path].get('missing')]
        targets = {row.get('projectId') for row in rows}
        if len(targets) != 1 or not all(targets):
            continue
        destination = 'id:' + targets.pop()
        local = {k: v for k, v in fields.items() if k != 'members'}
        edits[destination] = {**local, **edits.get(destination, {})}
        del edits[key]


def change(catalog, payload):
    from shelf import load_shelf
    entries = [catalog.row(path) for path in catalog.stats]
    item = classify(catalog, entries, load_shelf(catalog)).get(payload.get('project'))
    if not item or payload.get('key') != item['key']:
        raise ValueError('项目归属已变化，请重新选择项目。')
    key = item['key']
    edits = dict(catalog.state.get('projectLabelEdits', {}))
    override = dict(edits.get(key, {}))
    for field in ('projectType', 'projectTags'):
        if field in payload:
            if payload[field] is None:
                override.pop(field, None)
            else:
                override[field] = parse_field(field, payload[field])
    override.pop('members', None)
    if override:
        if key.startswith('name:'):
            override['members'] = [x['path'] for x in entries if x['project'] == payload['project']]
        edits[key] = override
    else:
        edits.pop(key, None)
    previous = catalog.state.get('projectLabelEdits', {})
    catalog.state['projectLabelEdits'] = edits
    try:
        catalog.save()
    except OSError:
        catalog.state['projectLabelEdits'] = previous
        raise
    return catalog.view()
