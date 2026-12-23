"""Build deterministic GitHub source and end-user ZIPs from explicit file lists."""
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import zlib
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from install import NAME, RUNTIME, packaged_raw

SCREENSHOTS = tuple(f'docs/screenshots/{name}.png' for name in
                    ('authorize','dispatch','recipient','tasks','receipt'))
PACKAGE = (*RUNTIME, *SCREENSHOTS, 'install.py', 'README.md', 'README.en.md', 'SECURITY.md', 'CHANGELOG.md',
           'docs/guide.zh-CN.md', 'examples/hosts.example.json')
SOURCE = (*PACKAGE, '.gitignore', '.gitattributes', '.github/workflows/check.yml',
          'tools/release.py', 'RELEASING.md', 'panel/.gitignore', 'panel/build.mjs',
          'panel/package.json', 'panel/package-lock.json', 'panel/index.html', 'panel/style.css',
          'panel/main.js', 'panel/conversation-picker.js', 'panel/tasks.js',
          *(f'tests/test_{test}.py' for test in (
              'home_mount','mcp','panel','panel_tasks','remote_agy','selection','release')))
PATTERNS = {
    'user path': r'(?i)(?:[a-z]:[\\/](?:users|documents and settings)[\\/]|/(?:Users|home)/[^/\s]+/)',
    'private key': r'-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----',
    'credential': r'(?i)(?:gh[pousr]_[a-z0-9]{30,}|github_pat_[a-z0-9_]{35,}|'
                  r'ya29\.[\w-]{12,}|AIza[\w-]{30,}|AKIA[A-Z0-9]{16}|sk-[a-z0-9_-]{22,}|'
                  r'(?:csrfToken|password|oauth_token|access_token)["\x27]?\s*[:=]\s*["\x27][\w.-]{12,})',
    'private IP': r'\b(?:10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])|192\.168)\.\d{1,3}\.\d{1,3}\b',
    'literal UUID': r'(?i)\b[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\b',
}


def audit_screenshot(name, data):
    """Allow only reviewed, metadata-free screenshots. Pixel content needs human review."""
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        pos = 8
        types = []
        while pos + 12 <= len(data):
            length = int.from_bytes(data[pos:pos+4], 'big')
            end = pos + 8 + length
            if end + 4 > len(data):
                break
            chunk = data[pos+4:pos+8]
            if chunk not in (b'IHDR', b'IDAT', b'IEND'):
                break
            if zlib.crc32(data[pos+4:end]) != int.from_bytes(data[end:end+4], 'big'):
                break
            types.append(chunk)
            pos = end + 4
            if chunk == b'IEND':
                if (pos == len(data) and not length and types[0] == b'IHDR' and
                        len(types) >= 3 and set(types[1:-1]) == {b'IDAT'}):
                    return
                break
    raise ValueError(f'{name}: invalid PNG or unexpected metadata')


def audit(name, data, private=()):
    if name in SCREENSHOTS:
        return audit_screenshot(name, data)
    text = data.decode('utf-8')
    if name.endswith('.json'):
        json.loads(text)
    if name == 'panel/app.html':
        # Bundled UUID schema accepts these two public sentinel values.
        for char in ('0', 'f'):
            text = text.replace('-'.join(char*n for n in (8,4,4,4,12)), '')
    for category, pattern in PATTERNS.items():
        if re.search(pattern, text):
            raise ValueError(f'{name}: review {category}')
    for term in private:
        if term and term.casefold() in text.casefold():
            raise ValueError(f'{name}: private term detected')


def collect(root):
    # Never read the user's SSH or AGY files. The optional denylist stays out of the archives.
    private = [s.strip() for s in os.getenv('REMOTE_AGY_PRIVATE_TERMS','').splitlines()]
    files = {}
    for name in sorted(SOURCE):
        if name in files or Path(name).is_absolute() or '..' in Path(name).parts:
            raise ValueError('Invalid release path')
        data = packaged_raw(root, name)
        if name not in SCREENSHOTS:
            data = data.replace(b'\r\n', b'\n')
        audit(name, data, private)
        files[name] = data
    version = files['VERSION'].decode().strip()
    if not re.fullmatch(r'\d+\.\d+\.\d+', version):
        raise ValueError('Invalid VERSION')
    for name in ('scripts/mcp_server.py', 'panel/main.js', 'panel/app.html'):
        if version.encode() not in files[name]:
            raise ValueError(f'{name}: version differs from VERSION')
    if json.loads(files['plugin.json'])['name'] != NAME:
        raise ValueError('Unexpected plugin name')
    return version, files


def build(root, out):
    version, files = collect(root)
    out.mkdir(parents=True,exist_ok=True)
    if out.is_symlink() or out.resolve() != out.parent.resolve()/out.name:
        raise ValueError('Unsafe output directory')
    folder = f'{NAME}-{version}'
    hashes = []
    for suffix, members in (('',PACKAGE),('-source',SOURCE)):
        path = out / (folder + suffix + '.zip')
        if path.is_symlink():
            raise ValueError('Unsafe archive destination')
        with ZipFile(path, 'w') as archive:
            for name in sorted(members):
                info = ZipInfo(folder + '/' + name, date_time=(2020,1,1,0,0,0))
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                archive.writestr(info, files[name], compress_type=ZIP_DEFLATED, compresslevel=9)
        with ZipFile(path) as archive:
            if archive.testzip() or len(archive.namelist()) != len(members):
                raise ValueError('Archive verification failed')
        hashes.append(hashlib.sha256(path.read_bytes()).hexdigest() + '  ' + path.name)
    sums = out / 'SHA256SUMS.txt'
    if sums.is_symlink():
        raise ValueError('Unsafe checksum destination')
    sums.write_bytes(('\n'.join(hashes)+'\n').encode('ascii'))
    return hashes


if __name__ == '__main__':
    print('\n'.join(build(ROOT, ROOT / 'dist')))
