import re


LABELS = {}

WORDS = dict(pair.split(':') for pair in '''
ai:AI desktop:桌面端 app:应用 web:网页 website:网站 mobile:移动端 data:数据 analysis:分析
manager:管理器 dashboard:看板 demo:演示 test:测试 tests:测试 project:项目 new:新版
design:设计 ui:界面 ux:用户体验 report:报告 research:调研 results:结果 release:发布版
output:输出 outputs:输出 final:终稿 files:文件 sample:示例 notes:笔记 assets:素材 resources:资源
docs:文档 document:文档 source:源文件 sources:资料 code:代码 build:构建 draft:草稿 review:复习
agent:智能体 assistant:助手 model:模型 models:模型 export:导出 backup:备份 tools:工具 lab:实验
image:图像 images:图片 video:视频 audio:音频 generator:生成器 pdf:PDF ppt:演示文稿 slides:幻灯片
training:训练 summary:总结 package:打包 archive:归档 workflow:工作流 daily:每日练习 weekly:每周
chem:化学 bio:生物 biology:生物 biochem:生化 microbio:微生物 experiment:实验 methods:方法
industrial:工业流程 process:流程 organic:有机化学 junior:初中 questions:题集 q:试题
gaokao:高考 culture:培养 exam6:第六次考试 joint:联考 main:主卷 phys:物理 physics:物理
force:受力 diagram:示意图 basics:基础 circular:圆周运动 electric:电学 electricity:电学
momentum:动量 mechanics:力学 lesson:讲义 lessons:讲义 foundations:基础 multiscenario:多场景
electromagnetism:电磁学 round1:一轮 must1:必修一 unit3:第三单元 unit4:第四单元 advanced:进阶
newton:牛顿运动定律 examples:例题 handouts:讲义 hs:高中 labor:劳动 diary:日志 modules:模块
graded:分层 tape:纸带 timer:计时器 exam:考试 dec:十二月 detail:详解 school:学校
harness:启动器 refactor:重构 qa:验收 rehearsal:演练 form:表单
quality:质量 growth:成长 independent:独立 sync:同步 usage:使用情况 community:社区 lead:汇报
privacy:隐私 matter:事项 pingyou:评优 rewear:穿搭 xmas:圣诞节
'''.split())


def translate(name, language):
    if language != 'zh' or not name.isascii():
        return name
    slug = name.lower().replace('_', '-')
    if slug in LABELS:
        return LABELS[slug]
    stem = re.sub(r'-(?=v?\d)[\dv.\-]+$', '', slug)
    if stem in LABELS:
        return (LABELS[stem] + ' ' + name[len(stem):].lstrip('-_')).strip()
    tokens = re.findall(r'[a-zA-Z]+\d*|\d+(?:\.\d+)*', name)
    if not any(word.lower() in WORDS for word in tokens):
        return name
    return re.sub(r'(?<=[\u4e00-\u9fff]) (?=[\u4e00-\u9fff])', '',
                  ' '.join(WORDS.get(word.lower(), word) for word in tokens))
