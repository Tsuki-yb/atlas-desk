"""Roundtrip checks for either the bundled or standalone Atlas Desk MCP server."""
import asyncio
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def check(root, executable, write):
    args = ['--workspace', str(root), '--index-dir', str(root.parent / 'index')]
    if write:
        args.append('--write')
    env = {'PYTHONPATH':'', 'PYTHONHOME':'', 'USERPROFILE':str(root.parent / 'profile'),
           'LOCALAPPDATA':str(root.parent / 'local'), 'APPDATA':str(root.parent / 'roaming')}
    if os.name == 'nt':
        env['PATH'] = str(Path(os.environ['SystemRoot']) / 'System32')
    params = StdioServerParameters(command=str(executable), args=args, env=env, cwd=str(root))
    async with stdio_client(params) as (read, send), ClientSession(read, send) as session:
        await session.initialize()
        tools = {tool.name for tool in (await session.list_tools()).tools}
        assert {'workspace_info','find_projects','get_project','find_artifacts','preview_registration',
                'register_work','register_progress','get_receipt'} <= tools

        async def call(name, **kwargs):
            result = await session.call_tool(name, kwargs)
            assert not result.isError, result.content
            return result.structuredContent or json.loads(result.content[0].text)

        info = await call('workspace_info')
        assert info['workspace'] == str(root) and info['writeEnabled'] == write
        payload = dict(project='便携验证', project_id='portable-demo', progress='交付验收',
                       task_key='roundtrip', locations=[
                           {'path':'work/demo', 'kind':'work'},
                           {'path':'deliverables/demo', 'kind':'out',
                            'artifacts':[{'path':'deliverables/demo/output.md', 'title':'示例报告'}]}])
        await call('preview_registration', request=payload)
        registry = root / 'work/atlas-registry'
        assert not list(registry.glob('*.json'))
        if not write:
            result = await session.call_tool('register_work', {'request':payload})
            assert result.isError and not list(registry.glob('*.json'))
            return
        first = await call('register_work', request=payload)
        repeat = await call('register_work', request=payload)
        assert first['batchId'] == repeat['batchId'] and repeat['duplicate']
        assert len(list(registry.glob('*.json'))) == 1
        assert (await call('get_receipt', batch_id=first['batchId']))['batchId'] == first['batchId']
        project = await call('get_project', project='portable-demo')
        assert len(project['locations']) == 2 and '示例报告' in str(project)


async def main():
    for arg in sys.argv[1:]:
        executable = Path(arg).resolve(strict=True)
        with TemporaryDirectory(prefix='Atlas 验收 ') as temp:
            root = Path(temp).resolve() / '示例 工作区'
            (root/'work/demo').mkdir(parents=True)
            (root/'deliverables/demo').mkdir(parents=True)
            (root/'deliverables/demo/output.md').write_text('# 示例', encoding='utf-8')
            for write in (False, True):
                await asyncio.wait_for(check(root, executable, write), timeout=80)
        print('PASS', executable.name, 'read-only, preview, write, retry and receipt', flush=True)


if __name__ == '__main__':
    if len(sys.argv) < 2:
        raise SystemExit('Provide one or more MCP executables.')
    asyncio.run(main())
