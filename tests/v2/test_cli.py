"""CLI behavior and real v1 fixture equivalence; no simulated Git plumbing."""
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
CLI = ROOT / 'v2/kit.py'
LOCK = '.agentic/kit.lock.json'
ATTR = '.gitattributes'
INVENTORY = '.github/distribution/payload.v1.tsv'
PAYLOAD = '.github/distribution/payload'
RELEASE_LOCK = '.github/distribution/release-lock.v1.json'
GIT = shutil.which('git')


def canonical(value):
    return (json.dumps(value, indent=2, sort_keys=True) + '\n').encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def blob(data):
    return hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()


class CLITests(unittest.TestCase):
    def setUp(self):
        scratch = Path(os.environ.get('TMPDIR', ROOT / '.m2-build-scratch' / 'v2-tmp')).resolve()
        scratch.mkdir(parents=True, exist_ok=True)
        self.temporary = tempfile.TemporaryDirectory(prefix='v2-', dir=scratch)
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(('GIT_', 'SCAFFOLD_'))}
        self.env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull,
                        GIT_AUTHOR_NAME='M2 Test', GIT_AUTHOR_EMAIL='m2@example.invalid',
                        GIT_COMMITTER_NAME='M2 Test', GIT_COMMITTER_EMAIL='m2@example.invalid',
                        GIT_AUTHOR_DATE='2026-12-09T00:00:00+0000',
                        GIT_COMMITTER_DATE='2026-12-09T00:00:00+0000', TMPDIR=str(scratch))
        self.repo = self.base / 'adopter'
        self.repo.mkdir()
        self.git('init', '--template=', '-q', '-b', 'main')
        self.old = self.release('old')
        self.install_bytes(self.old)
        self.write('app.txt', b'application\n')
        self.write('other.txt', b'other\n')
        self.commit()

    def git(self, *args, env=None, check=True, data=None, cwd=None):
        p = subprocess.run(['git', '-C', str(cwd or self.repo), *args], input=data,
                           env=env or self.env, capture_output=True, timeout=60)
        if check:
            self.assertEqual(p.returncode, 0, p.stderr.decode(errors='replace'))
        return p.stdout if check else p

    def write(self, path, data):
        dest = self.repo / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        dest.chmod(0o644)

    def commit(self):
        self.git('add', '--', '.')
        self.git('-c', 'commit.gpgsign=false', 'commit', '-qm', 'fixture')

    def release(self, name, files=None):
        directory = self.base / name
        directory.mkdir()
        files = files or {ATTR: ('seed', b'# adopter attributes\n*.txt text eol=lf\n'),
                          'engine/a.txt': ('engine', b'engine v1\n'),
                          'README.md': ('seed', b'seed v1\n')}
        rows, digests = [], {}
        for path, (kind, data) in files.items():
            file = directory / PAYLOAD / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(data)
            file.chmod(0o644)
            rows.append((path, kind, sha(data)))
            digests[PAYLOAD + '/' + path] = sha(data)
        rows.sort()
        inventory = ''.join('\t'.join(row) + '\n' for row in rows).encode()
        (directory / INVENTORY).write_bytes(inventory)
        digests[INVENTORY] = sha(inventory)
        digests['payload-layout'] = sha(''.join(path + '\t' + kind + '\n' for path, kind, _ in rows).encode())
        (directory / RELEASE_LOCK).write_bytes(canonical({'release': 'sha256:' + sha(canonical(digests)), 'digests': digests}))
        return directory

    def target(self, **extra):
        files = {ATTR: ('seed', b'# new release seed\n'),
                 'engine/a.txt': ('engine', b'engine v2\n'),
                 'README.md': ('seed', b'seed v2\n'),
                 'engine/new.txt': ('engine', b'new\r\nbytes\r\n')}
        files.update(extra)
        return self.release('new', files)

    def install_bytes(self, release):
        for file in (release / PAYLOAD).rglob('*'):
            if file.is_file():
                self.write(str(file.relative_to(release / PAYLOAD)), file.read_bytes())

    def cli(self, command, release=None, code=0, env=None, extra=()):
        args = [sys.executable, '-I', str(CLI), command, '--json']
        if release:
            args += ['--release-lock', str(release / RELEASE_LOCK), '--release-dir', str(release)]
        p = subprocess.run(args + list(extra), cwd=self.repo, env=env or self.env,
                           capture_output=True, timeout=120)
        self.assertEqual(code, p.returncode, p.stdout.decode() + p.stderr.decode())
        try:
            result = json.loads(p.stdout)
        except ValueError:
            self.fail('CLI did not emit one JSON object: ' + repr(p.stdout) + repr(p.stderr))
        self.assertEqual('kit-result/v1', result['schema'])
        self.assertEqual(command, result['command'])
        for key in ('status', 'code', 'items', 'recovery_action', 'next'):
            self.assertIn(key, result)
        return result

    def bootstrap(self, env=None):
        result = self.cli('apply', self.old, env=env)
        self.git('merge', '--ff-only', result['proposal_ref'], env=env)
        return result

    def snapshot(self):
        files = {str(p.relative_to(self.repo)): (p.lstat().st_mode, p.read_bytes())
                 for p in self.repo.rglob('*') if p.is_file() and '.git' not in p.relative_to(self.repo).parts}
        return (self.git('rev-parse', 'HEAD'), (self.repo / '.git/index').read_bytes(), files)

    def listing(self, revision):
        result = {}
        for row in self.git('ls-tree', '-rz', revision).split(b'\0'):
            if row:
                header, name = row.split(b'\t', 1)
                result[name.decode()] = header.split()[2].decode()
        return result

    def live(self, settings):
        folder = self.base / ('git-config-' + str(len(list(self.base.glob('git-config-*')))))
        folder.mkdir()
        script = folder / 'git'
        args = ' '.join('-c ' + shlex.quote(k + '=' + v) for k, v in settings.items())
        script.write_text('#!/bin/sh\nexec ' + shlex.quote(GIT) + ' ' + args + ' "$@"\n')
        script.chmod(0o755)
        return dict(self.env, PATH=str(folder) + os.pathsep + self.env['PATH'])

    def test_plan_is_observational_and_lockless_unknown_refuses(self):
        before = self.snapshot()
        objects = sorted(str(p.relative_to(self.repo)) for p in (self.repo / '.git/objects').rglob('*'))
        self.cli('plan', self.old)
        self.assertEqual(before, self.snapshot())
        self.assertEqual(objects, sorted(str(p.relative_to(self.repo)) for p in (self.repo / '.git/objects').rglob('*')))
        result = self.cli('plan', self.target(), code=2)
        self.assertEqual('KIT-ADOPTION-REQUIRED', result['code'])

    def test_dirty_unrelated_state_survives_apply_and_merge(self):
        self.bootstrap()
        new = self.target()
        self.write('app.txt', b'staged application\n')
        self.git('add', '--', 'app.txt')
        self.write('app.txt', b'dirty on top of staged\n')
        self.write('other.txt', b'unstaged other\n')
        self.write('untracked.txt', b'untracked\n')
        before = self.snapshot()
        original_attrs = (self.repo / ATTR).read_bytes()
        result = self.cli('apply', new)
        self.assertEqual(before, self.snapshot())
        self.assertEqual('unsigned', result['signing']['mode'])
        self.assertNotIn(b'\ngpgsig ', self.git('cat-file', 'commit', result['commit']))
        self.git('merge', '--ff-only', result['proposal_ref'])
        self.assertEqual(b'staged application\n', self.git('show', ':app.txt'))
        for path in ('app.txt', 'other.txt', 'untracked.txt'):
            self.assertEqual(before[2][path][1], (self.repo / path).read_bytes())
        self.assertTrue((self.repo / ATTR).read_bytes().startswith(original_attrs))
        self.assertEqual(b'new\r\nbytes\r\n', (self.repo / 'engine/new.txt').read_bytes())
        self.cli('verify')
        status = self.cli('status')
        self.assertEqual(result['release'], status['release'])
        self.assertEqual('Tier A', status['protection_tier'])
        self.assertIn(result['proposal_ref'], status['proposal_refs'])

    def test_create_only_abort_and_canonical_id(self):
        self.bootstrap()
        new = self.target()
        result = self.cli('apply', new)
        self.assertEqual('refs/heads/kit/' + result['release'].replace(':', '-'), result['proposal_ref'])
        again = self.cli('apply', new, code=2)
        self.assertEqual('KIT-PROPOSAL-EXISTS', again['code'])
        self.cli('abort', code=2, extra=('--release', result['release'].replace(':', '-')))
        self.cli('abort', extra=('--release', result['release']))
        self.assertNotIn(result['proposal_ref'], self.cli('status')['proposal_refs'])
        recreated = self.cli('apply', new)
        self.git('merge', '--ff-only', recreated['proposal_ref'])
        refused = self.cli('abort', code=2, extra=('--release', result['release']))
        self.assertEqual('KIT-PROPOSAL-LANDED', refused['code'])

    def test_modified_engine_and_dirty_affected_refuse(self):
        self.bootstrap()
        new = self.target()
        self.write('engine/a.txt', b'local edit\n')
        before = self.snapshot()
        result = self.cli('apply', new, code=2)
        self.assertEqual('KIT-DISK-DIVERGED', result['code'])
        self.assertEqual(before, self.snapshot())
        self.commit()
        result = self.cli('plan', new, code=2)
        self.assertEqual('KIT-ENGINE-MODIFIED', result['code'])
        self.assertEqual('engine/a.txt', result['items'][0]['path'])
        self.cli('verify', code=1)

    def test_index_divergence_and_untracked_collision_refuse(self):
        self.bootstrap()
        new = self.target()
        self.write('engine/a.txt', b'staged engine\n')
        self.git('add', '--', 'engine/a.txt')
        before = self.snapshot()
        self.assertEqual('KIT-DISK-DIVERGED', self.cli('apply', new, code=2)['code'])
        self.assertEqual(before, self.snapshot())
        self.git('reset', '--hard', 'HEAD')
        self.write('engine/new.txt', b'untracked collision\n')
        before = self.snapshot()
        self.assertEqual('KIT-DISK-DIVERGED', self.cli('apply', new, code=2)['code'])
        self.assertEqual(before, self.snapshot())

    def test_attributes_protection_and_live_autocrlf(self):
        env = self.live({'core.autocrlf': 'true'})
        self.write('probe.txt', b'probe\r\n')
        self.git('add', '--', 'probe.txt', env=env)
        self.assertEqual(b'probe\n', self.git('show', ':probe.txt'))  # behavioral control
        self.git('reset', '--', 'probe.txt')
        (self.repo / 'probe.txt').unlink()
        self.bootstrap(env=env)
        self.assertEqual(self.git('show', 'HEAD:' + LOCK), (self.repo / LOCK).read_bytes())
        result = self.cli('apply', self.target(), env=env)
        self.git('merge', '--ff-only', result['proposal_ref'], env=env)
        self.assertEqual(self.git('show', 'HEAD:' + LOCK), (self.repo / LOCK).read_bytes())
        (self.repo / LOCK).unlink()
        self.git('checkout', 'HEAD', '--', LOCK, env=env)
        self.assertEqual(self.git('show', 'HEAD:' + LOCK), (self.repo / LOCK).read_bytes())
        self.assertEqual(b'new\r\nbytes\r\n', (self.repo / 'engine/new.txt').read_bytes())
        (self.repo / 'engine/new.txt').unlink()
        self.git('checkout', 'HEAD', '--', 'engine/new.txt', env=env)
        self.assertEqual(b'new\r\nbytes\r\n', (self.repo / 'engine/new.txt').read_bytes())
        self.cli('verify', env=env)

    def test_lock_attribute_overrides_refuse(self):
        self.bootstrap()
        new = self.target()
        control = '.agentic/.gitattributes'
        self.write(control, b'* text\n')
        self.cli('verify', code=1)
        before = self.snapshot()
        dirty = self.cli('apply', new, code=2)
        self.assertEqual('KIT-DISK-DIVERGED', dirty['code'])
        self.assertEqual(control, dirty['items'][0]['path'])
        self.assertEqual(before, self.snapshot())
        self.commit()
        result = self.cli('plan', new, code=2)
        self.assertEqual('KIT-ATTRIBUTES-CONFLICT', result['code'])
        self.assertEqual(LOCK, result['items'][0]['path'])
        self.assertIn(control, result['items'][0]['reason'])

    def test_info_and_nested_attributes_refuse_with_winning_source(self):
        self.bootstrap()
        new = self.target()
        info = self.repo / '.git/info/attributes'
        info.parent.mkdir(exist_ok=True)  # init --template= does not create info/.
        for rule in (b'engine/a.txt text\n', b'engine/a.txt !text\n'):
            info.write_bytes(rule)
            before = self.snapshot()
            result = self.cli('plan', new, code=2)
            self.assertEqual('KIT-ATTRIBUTES-CONFLICT', result['code'])
            self.assertIn('info/attributes', result['items'][0]['reason'])
            self.assertEqual(before, self.snapshot())
            self.cli('verify', code=1)
        info.unlink()
        self.write('engine/.gitattributes', b'*.txt text eol=crlf\n')
        self.commit()
        result = self.cli('plan', new, code=2)
        self.assertIn('engine/.gitattributes', result['items'][0]['reason'])

    def test_global_attributes_are_overridden_by_proposal(self):
        source = self.base / 'global-attributes'
        source.write_bytes(b'* text eol=crlf\n')
        env = self.live({'core.attributesFile': str(source)})
        # Global config is live on a path without a repository-level rule.
        self.assertIn(b'set', self.git('check-attr', 'text', '--', 'uncovered.py', env=env))
        result = self.cli('apply', self.old, env=env)
        self.git('merge', '--ff-only', result['proposal_ref'], env=env)
        self.cli('verify', env=env)

    def test_signing_required_without_usable_key_refuses_live_config(self):
        keyring = self.base / 'empty-keyring'
        keyring.mkdir(mode=0o700)
        env = self.live({'commit.gpgsign': 'true', 'user.signingkey': 'NO-SUCH-KIT-KEY'})
        env['GNUPGHOME'] = str(keyring)
        control = self.git('commit', '--allow-empty', '-m', 'signing control', env=env, check=False)
        self.assertNotEqual(0, control.returncode)
        unsigned = self.git('commit-tree', self.git('rev-parse', 'HEAD^{tree}').decode().strip(),
                            '-p', 'HEAD', '-m', 'plumbing control', env=env).decode().strip()
        self.assertNotIn(b'\ngpgsig ', self.git('cat-file', 'commit', unsigned))
        for command in ('plan', 'apply'):
            before = self.snapshot()
            result = self.cli(command, self.old, code=2, env=env)
            self.assertEqual('KIT-SIGNING-UNAVAILABLE', result['code'])
            self.assertEqual('escalate_human', result['recovery_action'])
            self.assertEqual(before, self.snapshot())
        status = self.cli('status', env=env)
        self.assertTrue(status['signing']['required'])
        self.assertEqual([], status['proposal_refs'])

    def test_signing_with_real_key_when_agent_available(self):
        if not shutil.which('gpg'):
            self.skipTest('GnuPG executable unavailable')
        # Keep Unix-domain socket names below sockaddr_un limits; a deep fixture
        # path must not manufacture an unavailable-agent skip.
        keyring_dir = tempfile.TemporaryDirectory(prefix='.m2-gpg-', dir=ROOT)
        self.addCleanup(keyring_dir.cleanup)
        keyring = Path(keyring_dir.name)
        keyring.chmod(0o700)
        env = dict(self.env, GNUPGHOME=str(keyring))
        p = subprocess.run(['gpg', '--batch', '--pinentry-mode', 'loopback', '--passphrase', '',
                            '--quick-generate-key', 'M2 Test <m2@example.invalid>', 'ed25519', 'sign', '0'],
                           env=env, capture_output=True, timeout=45)
        if p.returncode:
            reason = p.stderr.decode(errors='replace').replace(str(keyring), '<test-keyring>').strip()
            self.skipTest('real GnuPG agent/key generation unavailable: ' + reason)
        self.addCleanup(lambda: subprocess.run(['gpgconf', '--kill', 'gpg-agent'], env=env, capture_output=True))
        keys = subprocess.check_output(['gpg', '--batch', '--with-colons', '--list-secret-keys'], env=env)
        key = next(line.split(b':')[9].decode() for line in keys.splitlines() if line.startswith(b'fpr:'))
        env = dict(self.live({'commit.gpgsign': 'true', 'user.signingkey': key}), GNUPGHOME=str(keyring))
        self.git('commit', '--allow-empty', '-m', 'signed control', env=env)
        self.git('verify-commit', 'HEAD', env=env)
        result = self.cli('apply', self.old, env=env)
        self.assertEqual('signed', result['signing']['mode'])
        self.git('verify-commit', result['commit'], env=env)
        self.assertIn(b'\ngpgsig ', self.git('cat-file', 'commit', result['commit']))

    def test_seed_preservation_retirement_and_revert(self):
        self.bootstrap()
        self.write('README.md', b'adopter seed\n')
        self.commit()
        new = self.release('retired', {ATTR: ('seed', b'release attrs\n'),
                                       'README.md': ('seed', b'replacement seed\n'),
                                       'new.txt': ('engine', b'new\n')})
        before = self.git('rev-parse', 'HEAD^{tree}')
        result = self.cli('apply', new)
        self.assertIn({'path': 'engine/a.txt', 'action': 'retire',
                       'reason': 'absent from target release; locked bytes unchanged'}, result['items'])
        self.git('merge', '--ff-only', result['proposal_ref'])
        self.assertEqual(b'adopter seed\n', (self.repo / 'README.md').read_bytes())
        self.assertFalse((self.repo / 'engine/a.txt').exists())
        self.cli('verify')
        self.git('-c', 'commit.gpgsign=false', 'revert', '--no-edit', result['commit'])
        self.assertEqual(before, self.git('rev-parse', 'HEAD^{tree}'))

    def test_tampered_release_and_adopter_lock_refuse(self):
        self.bootstrap()
        new = self.target()
        (new / PAYLOAD / 'engine/a.txt').write_bytes(b'tamper\n')
        self.assertEqual('KIT-RELEASE-DIGEST', self.cli('apply', new, code=2)['code'])
        self.write(LOCK, b'{"paths":{},"paths":{}}')
        self.commit()
        self.assertEqual('KIT-LOCK-INVALID', self.cli('status', code=2)['code'])

    def test_earlier_protection_can_be_repaired_by_appending(self):
        self.write(ATTR, b'# preserved\n"/engine/a.txt" -text\n*.txt text\n')
        self.commit()
        # No lock yet, so establish the exact known fixture before modifying seeds.
        self.git('reset', '--hard', 'HEAD~1')
        self.bootstrap()
        self.write(ATTR, b'# preserved\n"/engine/a.txt" -text\n*.txt text\n')
        self.commit()
        original = (self.repo / ATTR).read_bytes()
        result = self.cli('apply', self.target())
        attrs = self.git('show', result['commit'] + ':' + ATTR)
        self.assertTrue(attrs.startswith(original))
        self.assertEqual(2, attrs.count(b'"/engine/a.txt" -text\n'))
        self.git('merge', '--ff-only', result['proposal_ref'])
        self.cli('verify')

    def test_dirty_nested_attributes_and_verify_worktree(self):
        self.bootstrap()
        new = self.target()
        self.write('engine/.gitattributes', b'*.txt text\n')
        self.cli('verify', code=1)
        before = self.snapshot()
        result = self.cli('apply', new, code=2)
        self.assertEqual('KIT-DISK-DIVERGED', result['code'])
        self.assertEqual('engine/.gitattributes', result['items'][0]['path'])
        self.assertEqual(before, self.snapshot())

    def test_new_nested_attributes_report_proposal_source(self):
        self.bootstrap()
        new = self.target(**{'engine/.gitattributes': ('seed', b'*.txt text\n')})
        result = self.cli('plan', new, code=2)
        self.assertEqual('KIT-ATTRIBUTES-CONFLICT', result['code'])
        self.assertIn('engine/.gitattributes', result['items'][0]['reason'])

    def test_customized_seed_cannot_be_reclassified_engine(self):
        self.bootstrap()
        self.write('README.md', b'owned content\n')
        self.commit()
        new = self.target(**{'README.md': ('engine', b'replacement\n')})
        before = self.snapshot()
        self.assertEqual('KIT-ENGINE-MODIFIED', self.cli('apply', new, code=2)['code'])
        self.assertEqual(before, self.snapshot())

        new = new.rename(self.base / 'reclassified')
        preserved = self.cli('apply', self.target())
        self.git('merge', '--ff-only', preserved['proposal_ref'])
        self.assertEqual(b'owned content\n', (self.repo / 'README.md').read_bytes())
        before = self.snapshot()
        self.assertEqual('KIT-ENGINE-MODIFIED', self.cli('apply', new, code=2)['code'])
        self.assertEqual(before, self.snapshot())

    def test_json_argument_errors_and_invalid_lock_verify_exit(self):
        self.assertEqual('KIT-ARGUMENTS', self.cli('apply', code=2)['code'])
        self.bootstrap()
        self.write(LOCK, b'not json')
        self.commit()
        self.assertEqual('KIT-LOCK-INVALID', self.cli('verify', code=1)['code'])

    def test_literal_option_and_glob_paths(self):
        self.bootstrap()
        names = ('--stdin', '-x/file.txt', 'strange [one]*?.txt')
        new = self.target(**{name: ('engine', b'literal\r\n') for name in names})
        result = self.cli('apply', new)
        self.git('merge', '--ff-only', result['proposal_ref'])
        for name in names:
            self.assertEqual(b'literal\r\n', (self.repo / name).read_bytes())
        self.cli('verify')

    def test_unicode_adopter_directory(self):
        self.bootstrap()
        renamed = self.base / '採用: repo'
        self.repo.rename(renamed)
        self.repo = renamed
        result = self.cli('apply', self.target())
        self.git('merge', '--ff-only', result['proposal_ref'])
        self.cli('verify')

    def test_missing_git_blob_is_a_json_error(self):
        self.bootstrap()
        oid = self.git('rev-parse', 'HEAD:' + LOCK).decode().strip()
        (self.repo / '.git/objects' / oid[:2] / oid[2:]).unlink()
        self.assertEqual('KIT-GIT-OBJECT', self.cli('status', code=3)['code'])
        self.assertEqual('KIT-GIT-OBJECT', self.cli('verify', code=1)['code'])

    @unittest.skipUnless(os.name == 'posix', 'byte-path regression requires POSIX filenames')
    def test_non_utf8_tree_path_is_a_json_verification_error(self):
        self.bootstrap()
        with open(os.fsencode(self.repo) + b'/invalid-\xff.txt', 'wb') as stream:
            stream.write(b'application\n')
        self.commit()
        self.assertEqual('KIT-INPUT-ERROR', self.cli('status', code=3)['code'])
        self.assertEqual('KIT-INPUT-ERROR', self.cli('verify', code=1)['code'])

    def test_release_divergence_during_application_refuses_publication(self):
        self.bootstrap()
        new = self.target()
        folder = self.base / 'divergence-bin'
        folder.mkdir()
        target = new / PAYLOAD / 'engine/a.txt'
        script = folder / 'git'
        script.write_text('#!/bin/sh\n' +
                          'for arg in "$@"; do\n' +
                          '  if [ "$arg" = commit-tree ]; then printf changed > ' + shlex.quote(str(target)) + '; fi\n' +
                          'done\nexec ' + shlex.quote(GIT) + ' "$@"\n')
        script.chmod(0o755)
        env = dict(self.env, PATH=str(folder) + os.pathsep + self.env['PATH'])
        before = self.snapshot()
        result = self.cli('apply', new, code=2, env=env)
        self.assertEqual('KIT-RELEASE-DIGEST', result['code'])
        self.assertEqual(before, self.snapshot())
        target_release = json.loads((new / RELEASE_LOCK).read_bytes())['release']
        self.assertNotIn('refs/heads/kit/' + target_release.replace(':', '-'), self.cli('status')['proposal_refs'])

    def fixture_source(self, name):
        dest = self.base / name
        dest.mkdir()
        if (ROOT / '.git').exists():
            data = subprocess.check_output(['git', '-C', str(ROOT), 'archive', 'HEAD'], env=self.env)
            with tarfile.open(fileobj=io.BytesIO(data)) as archive:
                archive.extractall(dest, filter='data')
        else:
            shutil.copytree(ROOT, dest, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns('.git', '.m2*', '__pycache__'))
        for path in dest.rglob('*'):
            if path.is_file():
                path.chmod(0o644)
        return dest

    def equivalence(self, permutation):
        # Actual v1 helper, including M1 fixture resealing, not a mirror.
        spec = importlib.util.spec_from_file_location('sets_fixture', ROOT / 'tests/conformance/test_installer_sets.py')
        helper = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(helper)
        old, new = self.fixture_source('v1-old'), self.fixture_source('v1-new')
        if permutation:
            old_added = {'.000-fixture/old.txt': 'engine', '.github/aaa-fixture/old.txt': 'engine'}
            added = {'.001-fixture/new.txt': 'engine', '.github/aab-fixture/new.txt': 'engine'}
            helper.change_payload(old, old_added, permute=lambda rows: list(reversed(rows)))
            helper.change_payload(new, {**old_added, **added}, permute=lambda rows: rows[17:] + rows[:17])
        else:
            helper.change_payload(new, {'zz-fixture/nested/engine.txt': 'engine'})
        self.assertEqual((49, 51) if permutation else (47, 48), (len(helper.rows_at(old)), len(helper.rows_at(new))))
        # Separate real v1 adopter/control. CLI adopter starts with the same v1 bytes.
        control = self.base / 'v1-control'
        control.mkdir()
        self.git('init', '--template=', '-q', '-b', 'main', cwd=control)
        cli_repo = self.base / 'v2-control'
        cli_repo.mkdir()
        self.git('init', '--template=', '-q', '-b', 'main', cwd=cli_repo)
        def engine(source, *args, target):
            p = subprocess.run(['bash', str(source / '.github/scripts/scaffold-install.sh'), *args, str(target)],
                               env=dict(self.env, SCAFFOLD_SOURCE_DIR=str(source)), capture_output=True, timeout=120)
            self.assertEqual(0, p.returncode, p.stdout.decode() + p.stderr.decode())
        engine(old, '--apply', target=control)
        engine(old, '--apply', target=cli_repo)
        self.repo, self.old = cli_repo, old
        self.commit()
        self.bootstrap()
        original_attrs = (self.repo / ATTR).read_bytes()
        result = self.cli('apply', new)
        if not permutation:
            (old / '.github/distribution/source-parity.v1.json').unlink()
        engine(new, '--upgrade', '--old-source', str(old), '--transaction', str(self.base / 'v1-record'), '--apply', target=control)
        actual = {str(p.relative_to(control)): blob(p.read_bytes()) for p in control.rglob('*')
                  if p.is_file() and '.git' not in p.relative_to(control).parts}
        proposed = self.listing(result['commit'])
        excluded = {LOCK, ATTR}
        self.assertEqual({k: v for k, v in actual.items() if k not in excluded},
                         {k: v for k, v in proposed.items() if k not in excluded})
        lock = json.loads(self.git('show', result['commit'] + ':' + LOCK))
        release = json.loads((new / RELEASE_LOCK).read_bytes())
        self.assertEqual(release['release'], lock['release'])
        self.assertEqual({row[0] for row in helper.rows_at(new)}, set(lock['paths']))
        for name, kind, digest in helper.rows_at(new):
            self.assertEqual(digest, lock['paths'][name]['release_sha256'])
            self.assertEqual(proposed[name], lock['paths'][name]['blob'])
            self.assertEqual('engine' if kind == 'engine' else 'seed', lock['paths'][name]['class'])
        attrs = self.git('show', result['commit'] + ':' + ATTR)
        self.assertTrue(attrs.startswith(original_attrs), 'all original attribute bytes preserved')
        for name in lock['paths']:
            self.assertIn(('"/' + name + '" -text\n').encode(), attrs)
        self.git('merge', '--ff-only', result['proposal_ref'])
        self.cli('verify')

    def test_added_file_47_to_48_matches_v1(self):
        self.equivalence(False)

    def test_head_middle_49_to_51_matches_v1(self):
        self.equivalence(True)


if __name__ == '__main__':
    unittest.main()
