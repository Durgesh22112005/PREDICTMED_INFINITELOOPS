"""Build a source-only submission from the working tree, including new source files."""
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[2]
OMIT = {'.git', '.venv', 'node_modules', '__pycache__', '.pytest_cache', '.pytest_temp',
        'dist', 'tmp', 'output', 'data', 'htmlcov', '.agents', '.codex', '.aws'}
EXTENSIONS = {'.py', '.js', '.jsx', '.css', '.html', '.json', '.toml', '.ini', '.txt',
              '.md', '.csv', '.yaml', '.yml', '.cmd', '.ps1', '.svg', '.png', '.jpg', '.ico'}


def source_files():
    for directory in ('backend', 'frontend', 'demo-data', 'docs'):
        for path in (ROOT / directory).rglob('*'):
            relative = path.relative_to(ROOT)
            if not path.is_file() or path.is_symlink() or any(part in OMIT for part in relative.parts):
                continue
            if path.name.startswith('.env') and path.name != '.env.example':
                continue
            if path.suffix not in EXTENSIONS and path.name not in {'.env.example', '.gitignore', 'Dockerfile'}:
                continue
            if path.suffix in {'.db', '.sqlite', '.log'} or path.name.startswith('.coverage'):
                continue
            yield path
    for name in ('README.md', '.gitignore'):
        if (ROOT / name).is_file():
            yield ROOT / name


def main():
    target = ROOT / 'dist'
    target.mkdir(exist_ok=True)
    manifest = {}
    archive = target / 'predictmed-submission.zip'
    with ZipFile(archive, 'w', compression=ZIP_DEFLATED, compresslevel=9) as bundle:
        for path in sorted(source_files()):
            name = path.relative_to(ROOT).as_posix()
            content = path.read_bytes()
            manifest[name] = sha256(content).hexdigest()
            info = ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = ZIP_DEFLATED
            bundle.writestr(info, content)
        bundle.writestr('SOURCE-MANIFEST.json', json.dumps(manifest, indent=2) + '\n')
    (target / 'SOURCE-MANIFEST.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    (target / 'predictmed-submission.sha256').write_text(sha256(archive.read_bytes()).hexdigest() + '  predictmed-submission.zip\n', encoding='utf-8')
    print(f'Packaged {len(manifest)} source files into {archive}')


if __name__ == '__main__':
    main()
