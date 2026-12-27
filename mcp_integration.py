"""Session-scoped Atlas Desk MCP configuration. Does not edit global client settings."""
import json
import sys
from pathlib import Path
from workspaces import portable_home

NAME = 'atlas-desk'


def installation():
    app = portable_home()
    if app:
        helper = app / '_internal' / 'AtlasDeskMCP.exe'
        return (helper, helper) if helper.is_file() else (None, None)
    server = Path(__file__).with_name('mcp_server.py')
    if server.is_file() and not getattr(sys, 'frozen', False):
        return Path(sys.executable), server
    return None, None


def config(catalog, *, client='AI', scope='', write=False):
    python, server = installation()
    if not python or not server:
        return None
    arguments = [] if python == server else ['-B', server.as_posix()]
    arguments.extend(['--workspace', catalog.root.as_posix(), '--language', catalog.language, '--agent', client])
    index = getattr(catalog, 'file', None)
    if index is not None:
        arguments.extend(['--index-dir', index.parent.as_posix()])
    if scope:
        arguments.extend(['--scope', scope])
    if write:
        arguments.append('--write')
    return {'command': python.as_posix(), 'args': arguments}


def cli_args(client, spec):
    if not spec:
        return []
    if client == 'codex':
        prefix = 'mcp_servers.' + NAME + '.'
        return ['-c', prefix + 'command=' + json.dumps(spec['command'], ensure_ascii=False),
                '-c', prefix + 'args=' + json.dumps(spec['args'], ensure_ascii=False),
                '-c', prefix + 'startup_timeout_sec=30']
    if client == 'claude':
        return ['--mcp-config', json.dumps({'mcpServers': {NAME: spec}}, ensure_ascii=False, separators=(',', ':'))]
    raise ValueError('未知的 CLI。')


def status(catalog):
    enabled = catalog.preferences.get('mcpRegister', True)
    spec = config(catalog, write=catalog.preferences.get('autoRegister', True))
    return {'available': spec is not None, 'enabled': enabled,
            'writeEnabled': catalog.preferences.get('autoRegister', True),
            'server': (spec['args'][1] if spec['args'][0] == '-B' else spec['command']) if spec else '', 'spec': spec}
