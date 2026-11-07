"""本地项目辅助工具；Markdown 到 LaTeX 的语义整理由 Codex 完成。"""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp-' + uuid.uuid4().hex)
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    tmp.replace(path)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inside(root, value):
    p = (root / value).resolve()
    if not p.is_relative_to(root.resolve()):
        raise ValueError('Project path escapes root: ' + str(value))
    return p


def stamp():
    return datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S') + '-' + uuid.uuid4().hex[:8]


def tex(s):
    replacements = {'\\': r'\textbackslash{}', '&': r'\&', '%': r'\%', '$': r'\$',
                    '#': r'\#', '_': r'\_', '{': r'\{', '}': r'\}', '~': r'\textasciitilde{}', '^': r'\textasciicircum{}'}
    return ''.join(replacements.get(c, c) for c in str(s))


def init(root, title):
    if root.exists() and any(root.iterdir()):
        raise ValueError('Refusing to initialize a nonempty project.')
    origin = read(SKILL / 'assets/elegantbook/template-origin.json')
    if digest(SKILL / 'assets/elegantbook/elegantbook.cls') != origin['class_sha256']:
        raise ValueError('Bundled template hash does not match its origin record.')
    for d in ['notes', 'chapters', 'assets/images', 'templates', 'output/versions', 'build']:
        (root / d).mkdir(parents=True, exist_ok=True)
    write(root / 'book.json', {'schema': 1, 'title': title, 'author': '', 'template': 'elegantbook',
          'template_file': 'templates/elegantbook.tex', 'engine': 'xelatex', 'bibliography': 'none',
          'sources': [], 'vault_root': ''})
    write(root / 'structure.json', [])
    write(root / 'state.json', {'inputs': {}, 'published': None})
    write(root / 'assets/index.json', [])
    (root / 'editorial.md').write_text('# 编辑记录\n\n记录输入来源、补充内容、数学校核、未决事项和视觉检查结果。\n', encoding='utf-8')
    shutil.copy2(SKILL / 'assets/elegantbook.tex', root / 'templates/elegantbook.tex')
    for name in ['elegantbook.cls', 'template-origin.json', 'UPSTREAM-README.md']:
        shutil.copy2(SKILL / 'assets/elegantbook' / name, root / name)
    print('Initialized: ' + str(root))


def source_files(root, config):
    found = {p.resolve() for p in (root / 'notes').rglob('*.md')}
    for value in config.get('sources', []):
        p = (root / value).resolve()
        if not p.is_file() or p.suffix.lower() != '.md':
            raise ValueError('Source must be an existing Markdown file: ' + str(p))
        found.add(p)
    return sorted(found)


def input_hashes(root, config):
    files = set(source_files(root, config))
    files.update(p for p in (root / 'notes').rglob('*') if p.is_file() and p.suffix.lower() in {'.png', '.jpg', '.jpeg', '.webp', '.svg', '.pdf'})
    index = root / 'assets/index.json'
    if index.is_file():
        files.update(Path(a['source']) for a in read(index) if Path(a['source']).is_file())
    for pattern in ['*.json', '*.cls', '*.sty', '*.bib', '*.bst']:
        files.update(root.glob(pattern))
    for folder in ['chapters', 'templates', 'assets']:
        files.update(p for p in (root / folder).rglob('*') if p.is_file())
    excluded = {'state.json', 'scan.json', 'candidate.json'}
    return {str(p.resolve()): digest(p) for p in sorted(files) if p.name not in excluded}


def scan(root):
    config = read(root / 'book.json')
    current = input_hashes(root, config)
    previous = read(root / 'state.json').get('inputs', {})
    notes = []
    for p in source_files(root, config):
        body = p.read_text(encoding='utf-8-sig')
        notes.append({'path': str(p), 'sha256': digest(p),
                      'headings': re.findall(r'^#{1,6}\s+(.+)$', body, re.M),
                      'wiki_mentions': re.findall(r'!?\[\[([^\]]+)\]\]', body),
                      'markdown_images': re.findall(r'!\[[^\]]*\]\(([^\n]+?)\)', body)})
    result = {'notes': notes, 'added': [p for p in current if p not in previous],
              'changed': [p for p in current if p in previous and current[p] != previous[p]],
              'removed': [p for p in previous if p not in current]}
    write(root / 'scan.json', result)
    print(json.dumps(result, ensure_ascii=False, indent=2))


def asset(root, source):
    source = source.resolve()
    if not source.is_file() or source.suffix.lower() not in {'.png', '.jpg', '.jpeg', '.pdf', '.svg', '.webp'}:
        raise ValueError('Expected a local PNG/JPEG/PDF/SVG/WebP image.')
    sha = digest(source)
    target = root / 'assets/images' / (sha + source.suffix.lower())
    if not target.exists():
        shutil.copy2(source, target)
    idx = read(root / 'assets/index.json')
    entry = {'source': str(source), 'sha256': sha, 'file': target.relative_to(root).as_posix()}
    if entry not in idx:
        idx.append(entry)
        write(root / 'assets/index.json', idx)
    print(json.dumps(entry, ensure_ascii=False))


def run(command, root, log):
    with log.open('wb') as output:
        result = subprocess.run(command, cwd=root, stdout=output, stderr=subprocess.STDOUT, timeout=180)
    if result.returncode:
        raise RuntimeError('Build failed; inspect ' + str(log))


def build(root):
    config = read(root / 'book.json')
    chapters = read(root / 'structure.json')
    if not chapters:
        raise ValueError('No chapters registered in structure.json.')
    ids, paths, inputs = set(), set(), []
    for ch in chapters:
        if not re.fullmatch(r'[a-z][a-z0-9-]*', ch['id']) or ch['id'] in ids:
            raise ValueError('Invalid or duplicate chapter ID: ' + ch['id'])
        ids.add(ch['id'])
        p = inside(root, ch['file'])
        rel = p.relative_to(root).as_posix()
        if not p.is_file() or p.suffix != '.tex' or rel in paths or re.search(r'[%#{}\\\n\r]', rel):
            raise ValueError('Invalid, duplicate, or missing chapter path: ' + rel)
        paths.add(rel)
        inputs.append(r'\input{\detokenize{' + rel + '}}')
    engine = config.get('engine', 'xelatex')
    if engine not in {'xelatex', 'lualatex'} or not shutil.which(engine):
        raise ValueError('Install/configure the requested XeLaTeX or LuaLaTeX executable: ' + engine)
    bibliography = config.get('bibliography', 'none')
    if bibliography not in {'none', 'biber'}:
        raise ValueError('Supported bibliography values: none, biber.')
    template = inside(root, config['template_file']).read_text(encoding='utf-8')
    values = {'TITLE': tex(config['title']), 'AUTHOR': tex(config.get('author', '')),
              'DATE': tex(config.get('date') or datetime.now().strftime('%Y-%m-%d')), 'CHAPTERS': '\n'.join(inputs)}
    for key, value in values.items():
        token = '@@' + key + '@@'
        if token not in template:
            raise ValueError('Missing template token: ' + token)
        template = template.replace(token, value)
    before = input_hashes(root, config)
    build_id = stamp()
    job = root / 'build' / build_id
    job.mkdir(parents=True)
    main = job / 'main.tex'
    main.write_text(template, encoding='utf-8')
    command = [engine, '-no-shell-escape', '-interaction=nonstopmode', '-halt-on-error', '-file-line-error',
               '-output-directory=' + job.relative_to(root).as_posix(), main.relative_to(root).as_posix()]
    for i in range(3):
        run(command, root, job / f'engine-{i+1}.txt')
        if i == 0 and bibliography == 'biber':
            if not shutil.which('biber'):
                raise ValueError('biber executable is missing.')
            run(['biber', (job / 'main').relative_to(root).as_posix()], root, job / 'biber.txt')
    pdf = job / 'main.pdf'
    if not pdf.is_file() or not pdf.read_bytes().startswith(b'%PDF-'):
        raise RuntimeError('Engine did not produce a PDF.')
    if before != input_hashes(root, read(root / 'book.json')):
        raise RuntimeError('Inputs changed during compilation; rebuild.')
    log = (job / 'main.log').read_text(encoding='utf-8', errors='replace')
    issues = [line for line in log.splitlines() if re.search(r'Overfull|Missing character|undefined|Rerun to get|Please \(re\)run', line)]
    record = {'id': build_id, 'pdf': pdf.relative_to(root).as_posix(), 'sha256': digest(pdf),
              'inputs': before, 'engine': engine, 'issues': issues, 'reviewed': False}
    write(job / 'record.json', record)
    write(root / 'candidate.json', record)
    print(json.dumps({'candidate': str(pdf), 'issues': issues, 'next': 'Render and inspect before publish --reviewed'}, ensure_ascii=False, indent=2))


def publish(root, reviewed):
    if not reviewed:
        raise ValueError('Render and inspect the candidate, then explicitly pass --reviewed.')
    config = read(root / 'book.json')
    candidate = read(root / 'candidate.json')
    pdf = inside(root, candidate['pdf'])
    if digest(pdf) != candidate['sha256'] or input_hashes(root, config) != candidate['inputs']:
        raise ValueError('Candidate or inputs changed; rebuild and review again.')
    blocking = [s for s in candidate['issues'] if re.search(r'Missing character|undefined|Rerun to get|Please \(re\)run', s)]
    if blocking:
        raise ValueError('Resolve references/glyph warnings before publishing: ' + '\n'.join(blocking))
    out = root / 'output'
    versions = out / 'versions'
    versions.mkdir(parents=True, exist_ok=True)
    version = versions / candidate['id']
    if version.with_suffix('.pdf').exists():
        raise ValueError('This candidate was already published.')
    with zipfile.ZipFile(version.with_suffix('.zip'), 'w', compression=zipfile.ZIP_DEFLATED) as z:
        mapping = {}
        for name in candidate['inputs']:
            p = Path(name)
            rel = p.relative_to(root).as_posix() if p.is_relative_to(root) else 'source-notes/' + digest(p) + p.suffix.lower()
            mapping[name] = rel
            if rel not in z.namelist():
                z.write(p, rel)
        z.write(pdf.parent / 'main.tex', 'compiled-main.tex')
        z.write(pdf.parent / 'record.json', 'build-record.json')
        if (root / 'editorial.md').exists():
            z.write(root / 'editorial.md', 'editorial.md')
        z.writestr('source-paths.json', json.dumps(mapping, ensure_ascii=False, indent=2))
    shutil.copy2(pdf, version.with_suffix('.pdf'))
    candidate['reviewed'] = True
    candidate['published_at'] = datetime.now(timezone.utc).isoformat()
    write(version.with_suffix('.json'), candidate)
    temporary = out / ('book-' + uuid.uuid4().hex + '.tmp')
    shutil.copy2(pdf, temporary)
    temporary.replace(out / 'book.pdf')
    write(root / 'state.json', {'inputs': candidate['inputs'], 'published': candidate['id']})
    print('Published locally: ' + str(out / 'book.pdf'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['init', 'scan', 'asset', 'build', 'publish'])
    parser.add_argument('project', type=Path)
    parser.add_argument('image', nargs='?', type=Path)
    parser.add_argument('--title', default='数学重点讲义')
    parser.add_argument('--reviewed', action='store_true')
    args = parser.parse_args()
    root = args.project.resolve()
    if args.command == 'init':
        init(root, args.title)
        return
    if not (root / 'book.json').is_file():
        raise ValueError('Not a book project: ' + str(root))
    # 辅助工具使用独占锁，避免扫描、构建、发布和图片导入同时修改项目。
    lock = root / '.book-operation.lock'
    handle = lock.open('x')
    try:
        if args.command == 'scan': scan(root)
        elif args.command == 'build': build(root)
        elif args.command == 'publish': publish(root, args.reviewed)
        elif args.command == 'asset':
            if args.image is None: raise ValueError('asset requires an image path.')
            asset(root, args.image)
    finally:
        handle.close()
        lock.unlink()


if __name__ == '__main__':
    try:
        main()
    except (ValueError, RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
        print('ERROR: ' + str(exc), file=sys.stderr)
        sys.exit(1)
