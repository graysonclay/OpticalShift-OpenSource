"""Keep the open-source tree free of private code, data, personal paths and secrets.

Scans every file git tracks, every new file it does not ignore, and the staged copy of a file when that differs from
the one on disk (a commit takes the staged copy). In each it reads the path, the text, and the names and text of
everything inside it when it is an archive (zip and 3MF, gzip, bzip2, xz and tar, nested up to MAX_DEPTH deep),
before anything is published. Text is read as UTF-8 and, when it has a byte-order mark or looks like UTF-16 (many NUL
bytes), as UTF-16 too.
  - PLAIN: substrings that must never appear (personal paths, email domains, token prefixes, risky CI triggers);
  - PATTERNS: the same for things a substring cannot catch: Windows user paths (also JSON-escaped), any
    ${{ ... secrets ... }} expression, and the shapes of common access tokens;
  - PRIVATE: words that must never appear, stored only as SHA-256 prefixes so this file doesn't name them. Words
    are matched case-insensitively, also when split by camelCase, underscores, hyphens or spaces (up to three
    parts joined), and hex tokens are matched on their first 7 and 8 characters too. A hit names the file, the
    line and a masked word (its first letter and its length), never the word;
  - images: only JPEG and PNG are allowed; photos carry no camera, GPS or date tags, no comment and no IPTC block,
    and PNGs no text chunks; 3MFs name no designer.
Archives the guard cannot open (7z, RAR, zstd), nested too deep or too large to unpack count as hits.

It scans the tree it sits in, or the one OPTICALSHIFT_LEAK_ROOT names: CI runs the base branch's copy of this file
against a pull request's tree, so a pull request cannot switch the guard off by editing it.

Colours in this repo come from the open hex + TD model (research/colorshift/view/optics.py). Any other colour
model plugs in from outside through --optics-cmd (OPTICS.md) and never lives in this tree."""
import bz2
import hashlib
import io
import lzma
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path
from unittest import mock

ROOT = Path(os.environ.get('OPTICALSHIFT_LEAK_ROOT') or Path(__file__).resolve().parents[2]).resolve()
GUARD = 'scripts/colorshift/test_leak_guard.py'     # this file names what it bans, so PLAIN and PATTERNS skip it
PLAIN = ['/users/', '/home/', '@icloud.com', '@gmail.com', 'ghp_', 'github_pat_', 'sk-ant-',
         'private key-----', 'pull_request_target', 'secrets: inherit']
# Matched on lower-cased text.
PATTERNS = {
    'a Windows user path': r'[a-z]:\\{1,2}users\\{1,2}',
    'the workflow_run trigger': r'(?<![a-z0-9_])workflow_run(?![a-z0-9_])',
    'a secret in a workflow expression': r'\$\{\{[^}]*\bsecrets\b',
    'a GitHub token': r'(?<![a-z0-9])(?:gh[opsur]_[a-z0-9]{20,}|github_pat_[a-z0-9_]{20,})',
    'an AWS access key': r'(?<![a-z0-9])(?:akia|asia)[0-9a-z]{16}(?![0-9a-z])',
    'an sk- API key': r'(?<![a-z0-9])sk-[a-z0-9_-]{20,}',
    'a Slack token': r'(?<![a-z0-9])xox[abprs]-[a-z0-9-]{10,}',
    'a Google API key': r'(?<![a-z0-9])aiza[0-9a-z_-]{35}',
    'a GitLab token': r'(?<![a-z0-9])glpat-[a-z0-9_-]{20,}',
}
# The one place a secret may be named: the scheduled Claude review job. It runs from main and never on a pull
# request event, which scripts/colorshift/test_claude_review.py holds it to. {file: the one line allowed in it}
ALLOWED = {'.github/workflows/claude-review.yml': 'ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}'}
PRIVATE = {
    '052815e809dc02c0', '128828be9cafce08', '1a5daa1afcbe997c', '1ce4771d398151db', '2d3389c82849e1b6',
    '343bb616510b7728', '35179eafae38b041', '39e146fca3048cf1', '3b3d86dce7cba8f0', '3d6fd6c68f6001f9',
    '401bf85a3924d2f6', '43bb2a02a3c4aca1', '62afa12773ddbd55', '66fda46c0c0e4b8a',
    '693b286515bd1dd0', '6eb9cf8d37f78102', '6f9ca0d33b3932c2', '8dd45639a39fb31b', '9c59faba7382471c',
    'ad356e066e42d36d', 'ae9bc4d34dbbbdf5', 'bc13554b1d8fef24', 'bd6768c952397758', 'c9801216a737808d',
    'cf1aea487a7eaa6e', 'dbe45b9bff36df60', 'e7667b2918bfe9a0', 'f00b76e3105dfc9a', 'f8e6254becfc044d',
    'faa251e5564ad422',
}
# EXIF tags a photo may keep: orientation, resolution, colour space and pixel size (and the pointer to them)
SAFE_EXIF = {274, 282, 283, 296, 34665, 40961, 40962, 40963}
MAX_DEPTH = 4                                       # archives inside archives
MAX_BYTES = 512 * 2 ** 20                           # unpacked size of one file or member


class Refused(Exception):
    """Something the guard cannot read, which therefore counts as a hit."""


def git(root, *args):
    return subprocess.run(['git', *args], cwd=root, capture_output=True, check=True).stdout


def names(out):
    """The entries of a git listing made with -z."""
    return [p for p in out.decode('utf-8').split('\0') if p]


def sources(root):
    """(path, bytes, note) of everything a commit from `root` could hold, paths relative and with '/': the tracked
    files, the new files git does not ignore, and each staged copy that is not what is on disk."""
    for args, note in (((), ''), (('--others', '--exclude-standard'), ' (untracked)')):
        for rel in dict.fromkeys(names(git(root, 'ls-files', '-z', *args))):
            path = Path(root) / rel
            if path.is_file():
                yield rel, path.read_bytes(), note
    staged = {}
    for entry in names(git(root, 'ls-files', '--stage', '-z')):
        about, rel = entry.split('\t', 1)
        mode, blob, stage = about.split()
        if stage == '0' and mode != '160000':               # not half of a merge conflict, not a submodule
            staged[rel] = blob
    for rel in names(git(root, 'diff', '--name-only', '--relative', '--no-renames', '-z')):
        if rel in staged:
            yield rel, git(root, 'cat-file', 'blob', staged[rel]), ' (staged)'


def inflate(data, make):
    """Every stream in `data` unpacked with decompressors from `make()`, at most MAX_BYTES."""
    out = b''
    while data.strip(b'\0'):
        d = make()
        out += d.decompress(data, MAX_BYTES + 1 - len(out))
        if len(out) > MAX_BYTES:
            raise Refused('too large to unpack')
        if not d.eof:
            break
        data = d.unused_data
    return out


def read_member(f):
    data = f.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise Refused('too large to unpack')
    return data


def members(data):
    """[(name, bytes)] inside an archive, or None when `data` is not one."""
    if data[:4] in (b'PK\x03\x04', b'PK\x05\x06'):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            return [(i.filename, b'' if i.is_dir() else read_member(z.open(i))) for i in z.infolist()]
    if data[:2] == b'\x1f\x8b':
        return [('(gzip)', inflate(data, lambda: zlib.decompressobj(16 + zlib.MAX_WBITS)))]
    if data[:3] == b'BZh':
        return [('(bzip2)', inflate(data, bz2.BZ2Decompressor))]
    if data[:6] == b'\xfd7zXZ\x00':
        return [('(xz)', inflate(data, lzma.LZMADecompressor))]
    if data[257:262] == b'ustar':
        with tarfile.open(fileobj=io.BytesIO(data)) as t:
            return [(m.name, read_member(t.extractfile(m)) if m.isfile() else b'') for m in t.getmembers()]
    if data[:6] == b"7z\xbc\xaf'\x1c" or data[:6] == b'Rar!\x1a\x07' or data[:4] == b'\x28\xb5\x2f\xfd':
        raise Refused('an archive the guard cannot open (7z, RAR or zstd)')
    return None


def decodings(data):
    """The text of `data` as UTF-8, and as UTF-16 too when it has a byte-order mark or looks like UTF-16."""
    yield data.decode('utf-8', 'ignore')
    if data[:2] in (b'\xff\xfe', b'\xfe\xff'):
        yield data.decode('utf-16', 'ignore')
        return
    head = data[:65536]
    half = max(len(head) // 2, 1)
    if head[1::2].count(0) > 0.3 * half:
        yield data[:len(data) // 2 * 2].decode('utf-16-le', 'ignore')
    if head[0::2].count(0) > 0.3 * half:
        yield data[:len(data) // 2 * 2].decode('utf-16-be', 'ignore')


def texts(label, data, depth=0):
    """(label, text) of a file and, when it is an archive, of each member's name and contents, recursively. G-code
    keeps only its comment lines: the moves carry no text."""
    inside = members(data)
    if inside is None:
        for text in decodings(data):
            if label.endswith('.gcode'):
                text = '\n'.join(line for line in text.splitlines() if line.startswith(';'))
            yield label, text
        return
    if depth >= MAX_DEPTH:
        raise Refused(f'archives nested more than {MAX_DEPTH} deep')
    for name, blob in inside:
        yield f'{label}:{name} (its name)', name
        yield from texts(f'{label}:{name}', blob, depth + 1)


def candidates(text):
    """Every word, camelCase/separator-split word joined up to three parts, and hex-token prefix in `text`."""
    parts = [p.lower() for p in re.findall(r'[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+', text)]
    out = set(re.findall(r'[a-z0-9]+', text.lower()))
    for n in (2, 3):
        out.update(''.join(parts[i:i + n]) for i in range(len(parts) - n + 1))
    for h in set(re.findall(r'(?<![0-9a-z])[0-9a-f]{6,40}(?![0-9a-z])', text.lower())):
        if re.search('[a-f]', h):
            out.update({h, h[:7], h[:8]})
    return out


def digest(word):
    return hashlib.sha256(word.encode()).hexdigest()[:16]


def private_hits(text, hashes=PRIVATE):
    return sorted(w for w in candidates(text) if digest(w) in hashes)


def mask(word):
    """A private word as a hit shows it: its first letter and its length, never the word."""
    return f'{word[0]}... ({len(word)} characters)'


def located(text, hashes=PRIVATE):
    """[(line number, word)] of the private words in `text`; '?' for a word only found across lines."""
    words = private_hits(text, hashes)
    if not words:
        return []
    out = [(no, w) for no, line in enumerate(text.split('\n'), 1) for w in private_hits(line, hashes)]
    return out + [('?', w) for w in words if w not in {w for _, w in out}]


def check(label, text, hashes=PRIVATE, plain=True):
    """Hits in one text: '{label}:{line}: what'."""
    hits = [f'{label}:{no}: a private word, {mask(w)}' for no, w in located(text, hashes)]
    if plain:
        allowed = ALLOWED.get(label.replace('\\', '/'))
        low = text.lower().replace(allowed.lower(), '', 1) if allowed else text.lower()
        found = [(low.find(w), repr(w)) for w in PLAIN if w in low]
        found += [(m.start(), what) for what, rx in PATTERNS.items() for m in [re.search(rx, low)] if m]
        hits += [f"{label}:{low.count(chr(10), 0, at) + 1}: {what}" for at, what in sorted(found)]
    return hits


def redact(hit, hashes=PRIVATE):
    """A hit with any private word in it masked: a file or member name, or an error message, can hold one too."""
    if not private_hits(hit, hashes):
        return hit
    parts = re.split(r'([/\\:\s()\'",]+)', hit)
    out = ''.join(mask(p) if private_hits(p, hashes) else p for p in parts)
    return out if not private_hits(out, hashes) else f'a hit whose text holds a private word, {mask(hit)}'


def scan(files, hashes=PRIVATE):
    """Every hit in `files`, [(path, bytes, note)] as sources() gives them: their names, their text and what is
    inside them. No hit names a private word, not even in a file name."""
    return [redact(hit, hashes) + note for rel, data, note in files for hit in _scan(rel, data, hashes)]


def _scan(rel, data, hashes):
    plain = rel != GUARD
    hits = check(f'{rel} (its name)', rel, hashes, plain)
    try:
        for label, text in texts(rel, data):
            hits += check(label, text, hashes, plain)
    except (Refused, zipfile.BadZipFile, tarfile.TarError, zlib.error, OSError, EOFError, lzma.LZMAError) as e:
        hits.append(f'{rel}: cannot be checked: {e}')
    return hits + image_problems(rel, data)


def image_kind(data, rel=''):
    """'jpeg', 'png', another image or video type the tree refuses, or None for anything else."""
    if data[:3] == b'\xff\xd8\xff':
        return 'jpeg'
    if data[:8] == b'\x89PNG\r\n\x1a\n':
        return 'png'
    if data[:6] in (b'GIF87a', b'GIF89a'):
        return 'gif'
    if data[:4] in (b'II*\x00', b'MM\x00*'):
        return 'tiff'
    if data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        return 'webp'
    if data[4:8] == b'ftyp':
        return 'heic, avif or video'
    if data[:4] == b'8BPS':
        return 'psd'
    suffix = Path(rel).suffix.lower()
    if suffix in ('.bmp', '.jxl', '.jp2', '.heic', '.heif', '.avif', '.webp', '.gif', '.tif', '.tiff', '.dng', '.cr2',
                  '.cr3', '.nef', '.arw', '.raw', '.psd', '.mov', '.mp4'):
        return suffix[1:]
    return None


def empty_photoshop(resources):
    """True when a JPEG's Photoshop (APP13) block is missing or holds nothing: an empty IPTC record (0x0404) and,
    at most, the MD5 of that empty record (0x0425), which is what stripping tools leave behind."""
    if not resources:
        return True
    iptc = resources.get(0x0404, b'')
    return not iptc and set(resources) <= {0x0404, 0x0425} and resources.get(0x0425, hashlib.md5(b'').digest()) == hashlib.md5(b'').digest()


def image_problems(rel, data):
    """Why an image may not be in the tree: a type other than JPEG or PNG, or personal metadata."""
    from PIL import Image
    kind = image_kind(data, rel)
    if kind is None:
        return []
    if kind not in ('jpeg', 'png'):
        return [f'{rel}: only JPEG and PNG images are allowed, not {kind}']
    out = []
    with Image.open(io.BytesIO(data)) as im:
        if kind == 'jpeg':
            exif = im.getexif()
            if not set(exif) | set(exif.get_ifd(0x8769)) <= SAFE_EXIF:
                out.append(f'{rel}: camera or date EXIF tags')
            if dict(exif.get_ifd(0x8825)):
                out.append(f'{rel}: GPS tags')
            out += [f'{rel}: {key} metadata' for key in ('xmp', 'comment') if key in im.info]
            if not empty_photoshop(im.info.get('photoshop')):
                out.append(f'{rel}: photoshop metadata (IPTC or other resources)')
        else:
            if getattr(im, 'text', {}):
                out.append(f'{rel}: PNG text chunks')
            out += [f'{rel}: {key} metadata' for key in ('exif', 'xmp', 'XML:com.adobe.xmp') if key in im.info]
    return out


class LeakGuardTests(unittest.TestCase):
    def test_the_matcher_finds_split_and_cased_forms(self):
        made_up = {digest('zorbquux'), digest('c0ffee1')}
        for text in ('a zorb_quux b', 'ZorbQuux', 'zorb quux', 'ZORBQUUX', 'sha c0ffee12345 here'):
            self.assertTrue(private_hits(text, made_up), text)
        self.assertEqual(private_hits('zorb and quux apart, c0ffe', made_up), [])

    def test_no_private_words_paths_or_secrets(self):
        self.assertEqual(scan(sources(ROOT)), [])

    def test_a_secret_is_allowed_on_one_line_of_one_file_only(self):
        self.assertEqual(list(ALLOWED), ['.github/workflows/claude-review.yml'])
        text = (ROOT / '.github/workflows/claude-review.yml').read_text(encoding='utf-8')
        self.assertEqual(len(re.findall(PATTERNS['a secret in a workflow expression'], text.lower())), 1)
        self.assertEqual(text.count(ALLOWED['.github/workflows/claude-review.yml']), 1)

    def test_3mf_files_name_no_designer(self):
        for rel, data, note in sources(ROOT):
            if not rel.lower().endswith('.3mf'):
                continue
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                model = z.read('3D/3dmodel.model').decode('utf-8', 'ignore')
            for key in ('Designer', 'DesignerUserId', 'DesignerCover', 'Copyright', 'LicenseTerms'):
                m = re.search(rf'<metadata name="{key}">([^<]*)</metadata>', model)
                self.assertTrue(m is None or not m.group(1).strip(), redact(f'{rel}: {key}') + note)


class TheGuardCanFail(unittest.TestCase):
    """Every way of hiding something that the guard claims to catch, in a made-up tree."""
    WORDS = {digest('zorbquux')}

    def scan(self, files):
        return scan([(rel, data.encode('utf-8') if isinstance(data, str) else data, '') for rel, data in files.items()],
                    self.WORDS)

    def assertCaught(self, files, *expected):
        hits = self.scan(files)
        self.assertTrue(hits, files)
        for part in expected:
            self.assertTrue(any(part in hit for hit in hits), (part, hits))
        return hits

    def test_a_clean_tree_passes(self):
        self.assertEqual(self.scan({'a.txt': 'ribs 0.84 mm wide\n', 'task-list.md': 'disk-space and risk-free\n',
                                    'b.json': '{"path": "D:\\\\prints\\\\a.3mf"}'}), [])

    def test_private_words_are_found_and_masked(self):
        hits = self.assertCaught({'notes.md': 'line one\nmade with ZorbQuux here\n'}, 'notes.md:2: a private word, z... (8 characters)')
        self.assertFalse(any('zorbquux' in h.lower() for h in hits))

    def test_paths_and_member_names_are_read_and_masked(self):
        cases = ((({'docs/zorb_quux/a.txt': 'fine'}), 'docs/z... (9 characters)/a.txt (its name):1: a private word'),
                 (({'a.zip': zipped({'ZorbQuux-notes.txt': b'fine'})}), 'a.zip:Z... (18 characters) (its name)'),
                 (({'zorb/quux.txt': 'fine'}), 'a hit whose text holds a private word'),
                 (({'docs/zorb_quux/b.md': 'see /home/someone'}), "docs/z... (9 characters)/b.md:1: '/home/'"))
        for files, expected in cases:
            with self.subTest(files=list(files)):
                hits = self.assertCaught(files, expected)
                self.assertFalse(any(re.search('zorb|quux', h, re.I) for h in hits), hits)

    def test_workflow_run_is_banned_as_a_word_only(self):
        self.assertCaught({'a.yml': 'on:\n  workflow_run:\n    workflows: [x]\n'}, 'a.yml:2: the workflow_run trigger')
        self.assertEqual(self.scan({'t.py': 'def test_the_workflow_runs_from_main(self):\n    pass\n'}), [])

    def test_plain_words_patterns_and_tokens(self):
        cases = {
            'a.md': 'see /home/someone/x\n', 'b.json': '{"p": "C:\\\\Users\\\\someone\\\\x"}', 'c.txt': 'c:\\users\\x',
            'd.yml': 'key: ${{secrets.X}}', 'e.yml': 'all: ${{ toJSON(secrets) }}', 'f.yml': 'jobs:\n  x:\n    secrets: inherit',
            'g.yml': 'on:\n  workflow_run:\n', 'h.yml': 'on: pull_request_target',
            'i.txt': 'gho_' + 'a1' * 18, 'j.txt': 'ghs_' + 'B2' * 18, 'k.txt': 'AKIA' + 'Q' * 16, 'l.txt': 'key sk-proj-' + 'x' * 30,
            'm.txt': 'xoxb-' + '1' * 12, 'n.txt': 'AIza' + 'S' * 35, 'o.txt': 'glpat-' + 'z' * 20, 'p.txt': 'github_pat_' + '1' * 30,
        }
        for rel, text in cases.items():
            with self.subTest(rel=rel):
                self.assertCaught({rel: text}, f'{rel}:')
        self.assertCaught({'q.md': 'a\nb\nmail me at someone@gmail.com\n'}, "q.md:3: '@gmail.com'")

    def test_utf16_text_is_read(self):
        for encoding in ('utf-16', 'utf-16-le', 'utf-16-be'):
            with self.subTest(encoding=encoding):
                self.assertCaught({'a.txt': 'path /home/someone\n'.encode(encoding)}, "'/home/'")
                self.assertCaught({'b.txt': 'by ZorbQuux'.encode(encoding)}, 'a private word')

    def test_archives_are_opened_however_deep(self):
        secret = b'path /home/someone\n'
        gz = gzip_bytes(secret)
        tar = tarred({'x/notes.txt': secret})
        cases = {'a.gz': gz, 'b.tar': tar, 'c.tar.gz': gzip_bytes(tar), 'd.bz2': bz2.compress(secret), 'e.xz': lzma.compress(secret),
                 'f.zip': zipped({'inner.zip': zipped({'deep.txt.gz': gz})}), 'g.3mf': zipped({'Metadata/x.tar': tar}),
                 'h.gz': gzip_bytes(b'fine\n') + gz}
        for rel, data in cases.items():
            with self.subTest(rel=rel):
                self.assertCaught({rel: data}, "'/home/'")
        self.assertEqual(self.scan({'ok.zip': zipped({'inner.zip': zipped({'a.txt': b'fine'})})}), [])

    def test_what_cannot_be_opened_is_a_hit(self):
        deep = b'fine'
        for _ in range(MAX_DEPTH + 1):
            deep = zipped({'x.zip': deep})
        self.assertCaught({'deep.zip': deep}, 'nested more than')
        self.assertCaught({'a.7z': b"7z\xbc\xaf'\x1c" + b'\0' * 30}, 'cannot open')
        self.assertCaught({'a.zip': b'PK\x03\x04broken'}, 'cannot be checked')

    def test_gcode_keeps_only_its_comments(self):
        self.assertEqual(self.scan({'a.gcode': 'G1 X1 ; /home/someone\n'}), [])
        self.assertCaught({'a.gcode': '; /home/someone\nG1 X1\n'}, "'/home/'")

    def test_the_allowed_line_is_allowed_in_its_file_only(self):
        line = ALLOWED['.github/workflows/claude-review.yml']
        self.assertEqual(self.scan({'.github/workflows/claude-review.yml': f'env:\n  {line}\n'}), [])
        self.assertCaught({'.github/workflows/claude-review.yml': f'env:\n  {line}\n  B: ${{{{ secrets.B }}}}\n'}, ':3: a secret')
        self.assertCaught({'.github/workflows/other.yml': f'env:\n  {line}\n'}, 'other.yml:2: a secret')

    def test_images_other_than_jpeg_and_png_or_with_metadata_are_refused(self):
        from PIL import Image

        def saved(fmt, **kw):
            out = io.BytesIO()
            Image.new('RGB', (4, 4), (10, 20, 30)).save(out, fmt, **kw)
            return out.getvalue()

        self.assertEqual(self.scan({'a.jpg': saved('JPEG'), 'b.png': saved('PNG')}), [])
        self.assertCaught({'c.gif': saved('GIF')}, 'not gif')
        self.assertCaught({'d.webp': saved('WEBP')}, 'not webp')
        self.assertCaught({'e.tif': saved('TIFF')}, 'not tiff')
        self.assertCaught({'renamed.png': saved('GIF')}, 'not gif')
        self.assertCaught({'f.jpg': saved('JPEG', comment=b'shot by someone')}, 'comment metadata')
        exif = Image.Exif()
        exif[0x0110] = 'Camera X'                                   # Model
        self.assertCaught({'g.jpg': saved('JPEG', exif=exif)}, 'camera or date')
        def app13(record):                                         # a Photoshop block with one IPTC record
            block = b'Photoshop 3.0\x008BIM\x04\x04\x00\x00' + len(record).to_bytes(4, 'big') + record + b'\0' * (len(record) % 2)
            return b'\xff\xd8\xff\xed' + (len(block) + 2).to_bytes(2, 'big') + block + saved('JPEG')[2:]

        self.assertEqual(self.scan({'h.jpg': app13(b'')}), [])     # an emptied record, as stripping tools leave it
        self.assertCaught({'i.jpg': app13(b'\x1c\x02\x50\x00\x07someone')}, 'photoshop metadata')
        from PIL import PngImagePlugin
        info = PngImagePlugin.PngInfo()
        info.add_text('Author', 'someone')
        self.assertCaught({'j.png': saved('PNG', pnginfo=info)}, 'PNG text chunks')

    def repo(self):
        """An empty git repository, whatever repository git runs this test for (a hook sets GIT_DIR and the like)."""
        clean = mock.patch.dict(os.environ)
        clean.start()
        self.addCleanup(clean.stop)
        for key in [k for k in os.environ if k.startswith('GIT_')]:
            del os.environ[key]
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        git(d.name, 'init', '-q')
        return Path(d.name)

    def test_a_new_file_is_read_before_it_is_added(self):
        root = self.repo()
        (root / '.gitignore').write_text('OUT/\n', encoding='utf-8')
        for folder in ('new', 'OUT'):
            (root / folder).mkdir()
            (root / folder / 'a.txt').write_text('fine\npath /home/someone\n', encoding='utf-8')
        self.assertEqual(scan(sources(root), self.WORDS), ["new/a.txt:2: '/home/' (untracked)"])
        (root / 'new/a.txt').rename(root / 'new/zorbquux.txt')
        hits = scan(sources(root), self.WORDS)
        self.assertIn('(untracked)', hits[0])
        self.assertFalse(any('zorbquux' in h for h in hits), hits)

    def test_the_staged_copy_is_read_too(self):
        root = self.repo()
        path = root / 'a.txt'
        path.write_text('path /home/someone\n', encoding='utf-8')
        git(root, 'add', 'a.txt')
        self.assertEqual(scan(sources(root), self.WORDS), ["a.txt:1: '/home/'"])              # once, not twice
        path.write_text('fine\n', encoding='utf-8')                # cleaned on disk, but not staged again
        self.assertEqual(scan(sources(root), self.WORDS), ["a.txt:1: '/home/' (staged)"])
        path.unlink()                                             # gone from disk, still staged
        self.assertEqual(scan(sources(root), self.WORDS), ["a.txt:1: '/home/' (staged)"])
        git(root, 'rm', '-q', '--cached', 'a.txt')
        self.assertEqual(scan(sources(root), self.WORDS), [])

    def test_it_scans_the_tree_it_is_pointed_at(self):
        root = self.repo()
        (root / 'a.txt').write_text('path /home/someone\n', encoding='utf-8')
        git(root, 'add', 'a.txt')
        env = {**os.environ, 'OPTICALSHIFT_LEAK_ROOT': str(root)}
        out = subprocess.run([sys.executable, __file__, 'LeakGuardTests.test_no_private_words_paths_or_secrets'],
                             env=env, capture_output=True, text=True)
        self.assertNotEqual(out.returncode, 0)
        self.assertIn("a.txt:1: '/home/'", out.stderr)


def zipped(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as z:
        for name, data in files.items():
            z.writestr(name, data)
    return out.getvalue()


def tarred(files):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode='w') as t:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
    return out.getvalue()


def gzip_bytes(data):
    import gzip
    return gzip.compress(data)


if __name__ == '__main__':
    unittest.main()
