"""Package an unused PyInstaller dist directory. No existing user data or cached builds."""
import argparse
import hashlib
import json
import sys
from importlib import metadata
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
DENY = {'reviewed_names.json','project_groups.json','project_labels.json','settings.json','running.lock',
        'archives.atlas','.env','.atlas-registry','atlas-registry','auth.json','secrets','Data'}


def notices(z, prefix):
    z.write(ROOT/'LICENSE', prefix+'LICENSE.txt')
    z.write(ROOT/'THIRD_PARTY_NOTICES.md', prefix+'THIRD_PARTY_NOTICES.md')
    z.write(ROOT/'MCP.md', prefix+'MCP.md')
    prefix += 'licenses/'
    z.write(Path(sys.base_prefix)/'LICENSE.txt', prefix+'Python-LICENSE.txt')
    for path in (ROOT/'licenses').glob('*.txt'):
        z.write(path, prefix+path.name)
    packages = {}
    for line in (ROOT/'requirements-win-build.txt').read_text(encoding='utf-8').splitlines():
        if '==' not in line:
            continue
        name = line.split('==')[0]
        dist = metadata.distribution(name)
        packages[name] = dist.version
        for entry in dist.files or []:
            if ('..' in entry.parts or entry.is_absolute() or '__pycache__' in entry.parts
                    or entry.suffix in {'.py','.pyc','.pyd'}):
                continue
            if entry.name.lower().startswith(('licen','copying','notice','authors')) or 'licenses' in entry.parts:
                z.write(dist.locate_file(entry),prefix+name+'/'+entry.as_posix())
    z.writestr(prefix+'build-versions.json',json.dumps(packages,indent=2))


def build(dist, out):
    app = dist/'AtlasDesk'
    if {p.name for p in app.iterdir()} != {'_internal','AtlasDesk.exe'}:
        raise RuntimeError('Use an unused, clean build directory')
    internal = app/'_internal'
    for name in ('AtlasDeskMCP.exe','portable.flag','ui/index.html','python313.dll'):
        assert (internal/name).is_file(),name
    seed = json.loads((internal/'project_portfolio.json').read_text(encoding='utf-8'))
    assert seed['projects'] == {}
    for item in (ROOT/'ui').iterdir():
        if item.is_file():
            assert item.read_bytes() == (internal/'ui'/item.name).read_bytes(),item.name
    out.mkdir(parents=True,exist_ok=True)
    windows = out/'AtlasDesk-4.8-Windows-x64.zip'
    service = out/'AtlasDesk-MCP-4.8-Windows-x64.zip'
    with ZipFile(windows,'x',ZIP_DEFLATED,compresslevel=6) as z:
        for item in sorted(app.rglob('*')):
            rel = item.relative_to(app)
            if rel.as_posix().lower().startswith('_internal/pyside6/plugins/position/'):
                continue  # Desktop and MCP do not use GPS or serial positioning.
            if (set(rel.parts)&DENY or item.is_symlink() or item.is_junction()
                    or item.suffix in {'.sqlite','.db','.layout'}):
                raise RuntimeError(f'Unexpected build file {rel}')
            if item.is_file():
                z.write(item,'AtlasDesk/'+rel.as_posix())
        guide=(ROOT/'portable-guide.txt').read_text(encoding='utf-8')
        z.writestr('AtlasDesk/使用说明.txt', guide.replace('\n','\r\n').encode('utf-8-sig'))
        notices(z,'AtlasDesk/')
    with ZipFile(service,'x',ZIP_DEFLATED,compresslevel=5) as z:
        z.write(dist/'AtlasDesk-MCP.exe','AtlasDesk-MCP/AtlasDesk-MCP.exe')
        notices(z,'AtlasDesk-MCP/')
    digest=[]
    for path in (windows,service):
        with ZipFile(path) as z:
            assert z.testzip() is None
            print(path.name, len(z.infolist()), 'entries', path.stat().st_size,'bytes',flush=True)
        with path.open('rb') as file:
            digest.append(f"{hashlib.file_digest(file, 'sha256').hexdigest()}  {path.name}\n")
    (out/'SHA256SUMS.txt').write_text(''.join(digest),encoding='ascii',newline='\n')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--dist',type=Path,default=ROOT/'dist')
    parser.add_argument('--out',type=Path,default=ROOT/'release')
    options=parser.parse_args()
    build(options.dist.resolve(),options.out.resolve())
