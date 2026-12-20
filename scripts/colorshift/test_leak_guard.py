"""Keep the open-source tree free of private code, data, personal paths and secrets.

Scans every file git tracks, and the text inside every 3MF/zip, before anything is published:
  - PLAIN: substrings that must never appear (personal paths, email domains, token prefixes, risky CI triggers);
  - PRIVATE: words that must never appear, stored only as SHA-256 prefixes so this file doesn't name them. Words
    are matched case-insensitively, also when split by camelCase, underscores, hyphens or spaces (up to three
    parts joined), and hex tokens are matched on their first 7 and 8 characters too;
  - image metadata: photos carry no camera, GPS or date tags, and PNGs no text chunks; 3MFs name no designer.
Colours in this repo come from the open hex + TD model (research/colorshift/view/optics.py). Any other colour
model plugs in from outside through --optics-cmd (OPTICS.md) and never lives in this tree."""
import hashlib
import re
import subprocess
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SELF = Path(__file__).resolve()
PLAIN = ['/users/', '/home/', 'c:\\users\\', '@icloud.com', '@gmail.com', 'ghp_', 'github_pat_', 'sk-ant-',
         'private key-----', 'pull_request_target', '${{ secrets.']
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


def tracked():
    out = subprocess.run(['git', 'ls-files', '-z'], cwd=ROOT, capture_output=True, check=True).stdout
    return [ROOT / p for p in out.decode().split('\0') if p]


def texts(path):
    """(label, text) of a file and of each member when it is a zip (3MF). G-code keeps only its comment lines:
    the moves carry no text."""
    data = path.read_bytes()
    if data[:4] == b'PK\x03\x04':
        with zipfile.ZipFile(path) as z:
            for name in z.namelist():
                text = z.read(name).decode('utf-8', 'ignore')
                if name.endswith('.gcode'):
                    text = '\n'.join(line for line in text.splitlines() if line.startswith(';'))
                yield f'{path.relative_to(ROOT)}:{name}', text
    else:
        yield str(path.relative_to(ROOT)), data.decode('utf-8', 'ignore')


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


class LeakGuardTests(unittest.TestCase):
    def test_the_matcher_finds_split_and_cased_forms(self):
        made_up = {digest('zorbquux'), digest('c0ffee1')}
        for text in ('a zorb_quux b', 'ZorbQuux', 'zorb quux', 'ZORBQUUX', 'sha c0ffee12345 here'):
            self.assertTrue(private_hits(text, made_up), text)
        self.assertEqual(private_hits('zorb and quux apart, c0ffe', made_up), [])

    def test_no_private_words_paths_or_secrets(self):
        hits = []
        for path in tracked():
            if not path.is_file():
                continue
            for label, text in texts(path):
                hits += [f'{label}: private word' for _ in private_hits(text)]
                if path.resolve() != SELF:
                    low = text.lower().replace(ALLOWED.get(label.replace('\\', '/'), '\0').lower(), '', 1)
                    hits += [f'{label}: {w}' for w in PLAIN if w in low]
        self.assertEqual(hits, [])

    def test_a_secret_is_allowed_on_one_line_of_one_file_only(self):
        self.assertEqual(list(ALLOWED), ['.github/workflows/claude-review.yml'])
        text = (ROOT / '.github/workflows/claude-review.yml').read_text(encoding='utf-8')
        self.assertEqual(text.count('${{ secrets.'), 1)
        self.assertEqual(text.count(ALLOWED['.github/workflows/claude-review.yml']), 1)

    def test_images_carry_no_personal_metadata(self):
        from PIL import Image
        for path in tracked():
            suffix = path.suffix.lower()
            if suffix in ('.jpg', '.jpeg'):
                im = Image.open(path)
                exif = im.getexif()
                self.assertLessEqual(set(exif) | set(exif.get_ifd(0x8769)), SAFE_EXIF, path)
                self.assertEqual(dict(exif.get_ifd(0x8825)), {}, path)          # GPS
                self.assertNotIn('xmp', im.info, path)
            elif suffix == '.png':
                im = Image.open(path)
                self.assertEqual(getattr(im, 'text', {}), {}, path)
                self.assertFalse({'exif', 'xmp', 'XML:com.adobe.xmp'} & set(im.info), path)

    def test_3mf_files_name_no_designer(self):
        for path in tracked():
            if path.suffix.lower() != '.3mf':
                continue
            with zipfile.ZipFile(path) as z:
                model = z.read('3D/3dmodel.model').decode('utf-8', 'ignore')
            for key in ('Designer', 'DesignerUserId', 'DesignerCover', 'Copyright', 'LicenseTerms'):
                m = re.search(rf'<metadata name="{key}">([^<]*)</metadata>', model)
                self.assertTrue(m is None or not m.group(1).strip(), f'{path.name}: {key}')


if __name__ == '__main__':
    unittest.main()
