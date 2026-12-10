#!/usr/bin/env python3
"""Build reviewable kit proposals without writing adopter worktree files."""
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import sys
import tempfile

LOCK = '.agentic/kit.lock.json'
ATTR = '.gitattributes'
INVENTORY = '.github/distribution/payload.v1.tsv'
PAYLOAD = '.github/distribution/payload/'
ORIGIN = 'agentic-dev-kit-for-codex'
ID = r'sha256:[0-9a-f]{64}'


class Refusal(Exception):
    def __init__(self, code, path, reason, recovery='fix_in_scope', exit_code=2):
        self.code, self.path, self.reason = code, str(path), reason
        self.recovery, self.exit_code = recovery, exit_code


def refuse(code, path, reason, recovery='fix_in_scope', exit_code=2):
    raise Refusal(code, path, reason, recovery, exit_code)


def canonical(value):
    return (json.dumps(value, indent=2, sort_keys=True) + '\n').encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def blob(data):
    return hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()


def proposal_ref(release):
    if not isinstance(release, str) or not re.fullmatch(ID, release):
        refuse('KIT-RELEASE-ID', 'release', 'expected canonical sha256:<64 lowercase hex>')
    return 'refs/heads/kit/' + release.replace(':', '-', 1)


def path_name(value):
    if (not isinstance(value, str) or not value or
            str(PurePosixPath(value)) != value or value.startswith('/') or
            any(p in ('..', '.') or p.lower() == '.git' for p in value.split('/')) or
            any(ord(c) < 32 or ord(c) == 127 for c in value) or '\\' in value):
        refuse('KIT-PATH', str(value), 'unsafe repository-relative path')
    return value


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate key: ' + key)
        result[key] = value
    return result


def parse(data, path):
    try:
        return json.loads(data, object_pairs_hook=unique)
    except (ValueError, UnicodeError) as exc:
        refuse('KIT-LOCK-INVALID', path, str(exc))


def read_file(path):
    path = Path(path)
    try:
        if any(p.is_symlink() for p in (path, *path.parents)):
            raise ValueError('symlink in input path')
        before = path.stat()
        if not stat.S_ISREG(before.st_mode) or before.st_size > 1024 * 1024:
            raise ValueError('expected regular file of at most 1 MiB')
        data = path.read_bytes()
        after = path.stat()
        identity = lambda value: (value.st_dev, value.st_ino, value.st_mode,
                                  value.st_size, value.st_mtime_ns, value.st_ctime_ns)
        if identity(before) != identity(after) or len(data) > 1024 * 1024:
            raise ValueError('input changed while reading')
        return data
    except (OSError, ValueError) as exc:
        refuse('KIT-INPUT', path, str(exc))


def release_at(lock_path, directory):
    lock = parse(read_file(lock_path), lock_path)
    if not isinstance(lock, dict) or set(lock) != {'release', 'digests'}:
        refuse('KIT-LOCK-INVALID', lock_path, 'expected M1 release and digests fields')
    digests = lock['digests']
    if not isinstance(digests, dict) or any(
            not isinstance(k, str) or not isinstance(v, str) or
            not re.fullmatch(r'[0-9a-f]{40}' if k == 'connector-fixture-blob' else r'[0-9a-f]{64}', v)
            for k, v in digests.items()):
        refuse('KIT-LOCK-INVALID', lock_path, 'invalid named digests')
    if lock['release'] != 'sha256:' + sha(canonical(digests)):
        refuse('KIT-LOCK-INVALID', lock_path, 'release ID does not bind named digests')
    inventory = read_file(Path(directory) / INVENTORY)
    if sha(inventory) != digests.get(INVENTORY):
        refuse('KIT-RELEASE-DIGEST', INVENTORY, 'inventory differs from release lock')
    entries, contents, layout = {}, {}, []
    try:
        lines = inventory.decode().splitlines()
    except UnicodeError:
        refuse('KIT-INPUT', INVENTORY, 'inventory must be UTF-8')
    for line in lines:
        if not line or line.startswith('#'):
            continue
        fields = line.split('\t')
        if len(fields) != 3:
            refuse('KIT-INPUT', INVENTORY, 'expected path, class, SHA-256')
        name, kind, digest = fields
        path_name(name)
        if name == LOCK or name in entries or kind not in ('engine', 'tuned', 'instance', 'seed'):
            refuse('KIT-INPUT', name, 'duplicate/reserved path or invalid class')
        if not re.fullmatch(r'[0-9a-f]{64}', digest):
            refuse('KIT-INPUT', name, 'invalid payload SHA-256')
        data = read_file(Path(directory) / PAYLOAD / name)
        if sha(data) != digest or digests.get(PAYLOAD + name, digest) != digest:
            refuse('KIT-RELEASE-DIGEST', name, 'payload differs from sealed inventory or named digest')
        entries[name] = {'class': 'engine' if kind == 'engine' else 'seed',
                         'release_sha256': digest, 'blob': blob(data)}
        contents[name] = data
        layout.append(name + '\t' + kind)
    if not entries or sha(('\n'.join(sorted(layout)) + '\n').encode()) != digests.get('payload-layout'):
        refuse('KIT-RELEASE-DIGEST', INVENTORY, 'payload layout differs from release lock')
    return lock['release'], entries, contents


class Repo:
    def __init__(self):
        for key in ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_COMMON_DIR', 'GIT_INDEX_FILE',
                    'GIT_OBJECT_DIRECTORY', 'GIT_ALTERNATE_OBJECT_DIRECTORIES'):
            if key in os.environ:
                refuse('KIT-GIT-CONTEXT', key, 'run inside the adopter without inherited repository overrides')
        self.cache = {}
        self.root = Path.cwd()
        self.root = Path(self.git('rev-parse', '--show-toplevel').decode().strip())
        if self.git('rev-parse', '--show-object-format').strip() != b'sha1':
            refuse('KIT-OBJECT-FORMAT', 'extensions.objectFormat', 'M2 requires SHA-1 Git objects')
        self.gitdir = Path(self.git('rev-parse', '--absolute-git-dir').decode().strip())
        self.objects = Path(self.git('rev-parse', '--git-path', 'objects').decode().strip())
        if not self.objects.is_absolute():
            self.objects = self.root / self.objects

    def git(self, *args, data=None, env=None, check=True):
        settings = dict(os.environ, GIT_OPTIONAL_LOCKS='0', GIT_TERMINAL_PROMPT='0')
        settings.update(env or {})
        try:
            p = subprocess.run(['git', '--literal-pathspecs', '-C', str(self.root), *args],
                               input=data if data is not None else b'', stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, env=settings, timeout=60)
        except (OSError, subprocess.TimeoutExpired) as exc:
            refuse('KIT-GIT', args[0], str(exc), 'escalate_human', 3)
        if not check:
            return p
        if p.returncode:
            refuse('KIT-GIT', args[0], p.stderr.decode(errors='replace').strip(), 'fix_in_scope')
        return p.stdout

    def tree(self, rev, env=None):
        rows = self.git('ls-tree', '-rz', '--full-tree', rev, env=env).split(b'\0')
        result = {}
        for row in filter(None, rows):
            header, name = row.split(b'\t', 1)
            mode, kind, oid = header.decode().split()
            result[name.decode()] = (mode, kind, oid)
        return result

    def preload(self, rows):
        oids = sorted({row[2] for row in rows if row[1] == 'blob'} - self.cache.keys())
        if not oids:
            return
        output = self.git('cat-file', '--batch', data=('\n'.join(oids) + '\n').encode())
        position = 0
        for oid in oids:
            end = output.find(b'\n', position)
            fields = output[position:end].split()
            if (end < 0 or len(fields) != 3 or fields[:2] != [oid.encode(), b'blob']
                    or not fields[2].isdigit()):
                refuse('KIT-GIT-OBJECT', oid, 'missing or malformed Git blob', 'escalate_human', 3)
            size = int(fields[2])
            if end + size + 1 >= len(output) or output[end + size + 1:end + size + 2] != b'\n':
                refuse('KIT-GIT-OBJECT', oid, 'truncated Git blob', 'escalate_human', 3)
            self.cache[oid] = output[end + 1:end + 1 + size]
            position = end + size + 2

    def bytes(self, row):
        self.preload([row])
        return self.cache[row[2]]

    @contextlib.contextmanager
    def private(self, isolated=True):
        with tempfile.TemporaryDirectory(prefix='kit-', dir=self.gitdir) as temporary:
            base = Path(temporary)
            env = {'GIT_INDEX_FILE': str(base / 'index')}
            if isolated:
                (base / 'objects').mkdir()
                env.update(GIT_OBJECT_DIRECTORY=str(base / 'objects'),
                           GIT_ALTERNATE_OBJECT_DIRECTORIES=json.dumps(str(self.objects), ensure_ascii=False))
            yield env

    def put(self, path, data, env):
        oid = self.git('hash-object', '-w', '--no-filters', '--stdin', data=data, env=env).decode().strip()
        self.git('update-index', '--add', '--cacheinfo', '100644,' + oid + ',' + path, env=env)
        return oid

    def attributes(self, names, env, cached=True):
        options = ['--cached'] if cached else []
        output = self.git('check-attr', *options, '-z', 'text', '--', *names, env=env).split(b'\0')
        return {output[i].decode(): output[i + 2].decode() for i in range(0, len(output) - 1, 3)}

    def signing(self):
        enabled = self.git('config', '--bool', '--get', 'commit.gpgsign', check=False)
        if enabled.returncode not in (0, 1):
            refuse('KIT-SIGNING-CONFIG', 'commit.gpgsign', 'expected a Git boolean')
        required = enabled.stdout.strip() == b'true'
        key = self.git('config', '--get', 'user.signingkey', check=False).stdout.decode().strip()
        return {'required': required, 'key_configured': bool(key),
                'mode': 'signed' if required else 'unsigned'}

    def commit(self, tree, head, release, signing, env):
        if signing['required'] and not signing['key_configured']:
            refuse('KIT-SIGNING-UNAVAILABLE', 'user.signingkey',
                   'commit.gpgsign=true requires a configured usable key', 'escalate_human')
        args = ['commit-tree', tree, '-p', head, '-m', 'Kit proposal ' + release]
        if signing['required']:
            args.append('-S')
        try:
            p = self.git(*args, env=env, check=False)
        except Refusal:
            if signing['required']:
                refuse('KIT-SIGNING-UNAVAILABLE', 'commit.gpgsign/user.signingkey',
                       'configured signing failed or timed out', 'escalate_human')
            raise
        if p.returncode:
            if signing['required']:
                refuse('KIT-SIGNING-UNAVAILABLE', 'commit.gpgsign/user.signingkey',
                       'configured signing could not create a signed commit', 'escalate_human')
            refuse('KIT-COMMIT', 'user.name/user.email',
                   p.stderr.decode(errors='replace').strip(), 'escalate_human', 3)
        oid = p.stdout.decode().strip()
        header = self.git('cat-file', 'commit', oid, env=env).split(b'\n\n', 1)[0]
        if (b'\ngpgsig ' in header) != signing['required']:
            refuse('KIT-SIGNING-UNAVAILABLE', 'commit.gpgsign', 'unexpected commit signature state', 'escalate_human')
        return oid


def adopter(repo, tree):
    if LOCK not in tree:
        return None
    if tree[LOCK][:2] != ('100644', 'blob'):
        refuse('KIT-LOCK-INVALID', LOCK, 'expected a regular mode-100644 file')
    lock = parse(repo.bytes(tree[LOCK]), LOCK)
    if (not isinstance(lock, dict) or set(lock) != {'schema', 'release', 'origin', 'paths'} or
            lock['schema'] != 'kit-lock/v1' or lock['origin'] != ORIGIN or not isinstance(lock['paths'], dict)):
        refuse('KIT-LOCK-INVALID', LOCK, 'invalid adopter lock header')
    proposal_ref(lock['release'])
    for name, row in lock['paths'].items():
        path_name(name)
        if (name == LOCK or not isinstance(row, dict) or set(row) != {'blob', 'class', 'release_sha256'} or
                row['class'] not in ('engine', 'seed') or
                not isinstance(row['blob'], str) or not re.fullmatch(r'[0-9a-f]{40}', row['blob']) or
                not isinstance(row['release_sha256'], str) or not re.fullmatch(r'[0-9a-f]{64}', row['release_sha256'])):
            refuse('KIT-LOCK-INVALID', name, 'invalid adopter path record')
    return lock


def attribute_lines(names):
    # Git's C-quoted patterns, rooted and escaped so paths are literal patterns.
    lines = []
    for name in sorted(set(names) | {ATTR, LOCK}):
        pattern = '/' + ''.join('\\' + c if c in '*?[' else c for c in name)
        lines.append(json.dumps(pattern, ensure_ascii=False) + ' -text\n')
    return ''.join(lines).encode()


def extend_attributes(original, names):
    block = attribute_lines(names)
    if original.endswith(block):
        return original
    return original + (b'\n' if original and not original.endswith(b'\n') else b'') + block


def winning_source(repo, tree, name, attributes, env):
    # Ask Git about each layer; do not duplicate its pattern/macro parser.
    repo.git('read-tree', '--empty', env=env)
    repo.put(ATTR, attributes, env)
    if repo.attributes([name], env)[name] != 'unset':
        source = repo.git('rev-parse', '--git-path', 'info/attributes').decode().strip()
        return source
    parents = list(PurePosixPath(name).parents)[:-1]
    for parent in parents:  # nearest first
        candidate = str(parent / ATTR)
        if candidate in tree and tree[candidate][1] == 'blob':
            repo.git('read-tree', '--empty', env=env)
            repo.put(ATTR, attributes, env)
            repo.git('update-index', '--add', '--cacheinfo', ','.join((tree[candidate][0], tree[candidate][2], candidate)), env=env)
            if repo.attributes([name], env)[name] != 'unset':
                return candidate
    return 'effective attributes (info/attributes or nested .gitattributes)'


def compute_plan(repo, args, probe_signing=True):
    head = repo.git('rev-parse', '--verify', 'HEAD').decode().strip()
    tree = repo.tree(head)
    old_lock = adopter(repo, tree)
    release, entries, contents = release_at(args.release_lock, args.release_dir)
    old = old_lock['paths'] if old_lock else entries
    repo.preload([row for name, row in tree.items() if name in entries or name == ATTR])
    if old_lock is None:
        for name, entry in entries.items():
            if tree.get(name) != ('100644', 'blob', entry['blob']):
                refuse('KIT-ADOPTION-REQUIRED', name,
                       'no adopter lock; HEAD must exactly match the supplied known release', 'escalate_human')
    changes, items, updated = {}, [], {}
    for name in sorted(set(old) | set(entries)):
        previous, target, current = old.get(name), entries.get(name), tree.get(name)
        if previous and previous['class'] == 'engine' and current != ('100644', 'blob', previous['blob']):
            refuse('KIT-ENGINE-MODIFIED', name, 'HEAD differs from adopter engine lock', 'escalate_human')
        if current and current[:2] != ('100644', 'blob'):
            refuse('KIT-PATH-TYPE', name, 'expected regular mode-100644 payload')
        if target is None:
            if current and current[2] == previous['blob']:
                changes[name] = None
                action, reason = 'retire', 'absent from target release; locked bytes unchanged'
            else:
                action, reason = 'keep', 'modified retired seed preserved and removed from lock'
        else:
            if (previous and previous['class'] == 'seed' and target['class'] == 'engine'
                    and current and (current[2] != previous['blob'] or
                                     sha(repo.bytes(current)) != previous['release_sha256'])):
                refuse('KIT-ENGINE-MODIFIED', name, 'customized seed cannot become an engine', 'escalate_human')
            if current and target['class'] == 'seed':
                data = repo.bytes(current)
                action, reason = 'keep', 'existing seed belongs to adopter'
            elif current and not previous and current[2] != target['blob']:
                refuse('KIT-PATH-COLLISION', name, 'unowned HEAD path conflicts with target engine', 'escalate_human')
            else:
                data = contents[name]
                action = 'add' if current is None else 'keep' if current[2] == blob(data) else 'upgrade'
                reason = {'add': 'target payload missing from HEAD', 'keep': 'already target bytes',
                          'upgrade': 'known engine bytes replaced by target release'}[action]
            if not current or current[2] != blob(data):
                changes[name] = data
            updated[name] = dict(target, blob=blob(data))
        items.append({'path': name, 'action': action, 'reason': reason})
    if ATTR in tree and tree[ATTR][:2] != ('100644', 'blob'):
        refuse('KIT-PATH-TYPE', ATTR, 'attributes must be a regular mode-100644 file')
    original = repo.bytes(tree[ATTR]) if ATTR in tree else contents.get(ATTR, b'')
    attributes = extend_attributes(original, updated)
    changes[ATTR] = attributes
    if ATTR in updated:
        updated[ATTR]['blob'] = blob(attributes)
    lock = {'schema': 'kit-lock/v1', 'release': release, 'origin': ORIGIN, 'paths': updated}
    changes[LOCK] = canonical(lock)
    for item in items:
        if item['path'] == ATTR:
            item.update(action=('keep' if attributes == original else 'upgrade') if ATTR in tree else 'add',
                        reason='preserve original attributes and ensure per-path -text')
    signing = repo.signing()
    signing_config = repo.git('config', '--null', '--get-regexp',
                              r'^(commit\.gpgsign|user\.signingkey|gpg\..*)$', check=False)
    signing_fingerprint = sha(signing_config.stdout)
    with repo.private() as env:
        repo.git('read-tree', head, env=env)
        repo.attributes(sorted(set(old) | set(updated) | {ATTR, LOCK}), env)
        result_tree = build_tree(repo, head, changes, env)
        effective = repo.attributes(sorted(set(updated) | {ATTR, LOCK}), env)
        for name, value in effective.items():
            if value != 'unset':
                source = winning_source(repo, repo.tree(result_tree, env), name, attributes, env)
                refuse('KIT-ATTRIBUTES-CONFLICT', name,
                       'text=' + value + '; winning source: ' + source, 'escalate_human')
        if probe_signing and signing['required']:
            repo.commit(result_tree, head, release, signing, env)
    controls = {str(parent / ATTR) for name in set(old) | set(updated) | {LOCK}
                for parent in PurePosixPath(name).parents}
    return {'head': head, 'release': release, 'ref': proposal_ref(release), 'items': items,
            'changes': changes, 'tree': result_tree, 'signing': signing,
            'signing_fingerprint': signing_fingerprint,
            'paths': sorted(set(old) | set(updated) | controls | {ATTR, LOCK})}


def build_tree(repo, head, changes, env):
    repo.git('read-tree', head, env=env)
    # Batch object insertion without filters; files live only in private Git admin
    # scratch, never at payload paths or anywhere in the adopter working tree.
    temporary = Path(env['GIT_INDEX_FILE']).parent
    names, inputs = [], []
    for index, (name, data) in enumerate(changes.items()):
        if data is not None:
            source = temporary / ('blob-' + str(index))
            source.write_bytes(data)
            names.append(name)
            inputs.append(json.dumps(str(source), ensure_ascii=False))
    oids = repo.git('hash-object', '-w', '--no-filters', '--stdin-paths',
                    data=('\n'.join(inputs) + '\n').encode(), env=env).decode().splitlines()
    records = [(name, oid, '100644') for name, oid in zip(names, oids)]
    records += [(name, '0' * 40, '0') for name, data in changes.items() if data is None]
    data = b''.join((mode + ' ' + oid + '\t' + name).encode() + b'\0' for name, oid, mode in records)
    repo.git('update-index', '-z', '--index-info', data=data, env=env)
    return repo.git('write-tree', env=env).decode().strip()


def disk_check(repo, plan):
    tree = repo.tree(plan['head'])
    index = {}
    for row in filter(None, repo.git('ls-files', '--stage', '-z').split(b'\0')):
        header, name = row.split(b'\t', 1)
        mode, oid, stage = header.decode().split()
        index.setdefault(name.decode(), []).append((mode, 'blob', oid, stage))
    for name in plan['paths']:
        expected = tree.get(name)
        staged = index.get(name, [])
        if staged != ([(*expected, '0')] if expected else []):
            refuse('KIT-DISK-DIVERGED', name, 'index differs from planned HEAD', 'replan')
        path = repo.root / name
        if any(p.is_symlink() for p in (path, *path.parents)):
            refuse('KIT-DISK-DIVERGED', name, 'symlink in affected worktree path', 'replan')
        if expected is None:
            if path.exists() or any(p.is_file() for p in path.parents if p != repo.root):
                refuse('KIT-DISK-DIVERGED', name, 'untracked path obstructs planned addition', 'replan')
        else:
            if (not path.is_file() or path.stat().st_mode & 0o111 or blob(read_file(path)) != expected[2]):
                refuse('KIT-DISK-DIVERGED', name, 'worktree differs from planned HEAD', 'replan')


def envelope(command, code='KIT-OK', items=None, **extra):
    return dict(schema='kit-result/v1', command=command, status='ok', code=code,
                items=items or [], recovery_action='fix_in_scope', next=[], **extra)


def run(args):
    repo = Repo()
    if args.command in ('plan', 'apply'):
        plan = compute_plan(repo, args)
        result = envelope(args.command, items=plan['items'], release=plan['release'],
                          proposal_ref=plan['ref'], signing=plan['signing'], protection_tier='Tier A')
        if args.command == 'plan':
            return result, 0
        if repo.git('show-ref', '--verify', '--quiet', plan['ref'], check=False).returncode == 0:
            refuse('KIT-PROPOSAL-EXISTS', plan['ref'], 'proposal ref already exists', 'replan')
        disk_check(repo, plan)
        with repo.private(isolated=False) as env:
            tree = build_tree(repo, plan['head'], plan['changes'], env)
            commit = repo.commit(tree, plan['head'], plan['release'], plan['signing'], env)
        fresh = compute_plan(repo, args, probe_signing=False)
        if fresh != plan:
            refuse('KIT-PLAN-DIVERGED', 'HEAD/release/attributes/signing', 'inputs changed during apply', 'replan')
        disk_check(repo, fresh)
        p = repo.git('update-ref', plan['ref'], commit, '0' * 40, check=False)
        if p.returncode:
            refuse('KIT-PROPOSAL-PUBLISH', plan['ref'], 'create-only ref publication failed', 'replan')
        result.update(commit=commit, next=['Review ' + plan['ref'], 'Land with ordinary Git merge or PR'])
        return result, 0
    head = repo.git('rev-parse', '--verify', 'HEAD').decode().strip()
    tree = repo.tree(head)
    lock = adopter(repo, tree)
    if args.command == 'verify':
        if lock is None:
            refuse('KIT-LOCK-MISSING', LOCK, 'HEAD has no adopter lock', 'escalate_human', 1)
        items = []
        with repo.private() as env:
            repo.git('read-tree', head, env=env)
            effective = repo.attributes(sorted(set(lock['paths']) | {ATTR, LOCK}), env)
            working = repo.attributes(sorted(set(lock['paths']) | {ATTR, LOCK}), {}, cached=False)
            for name in sorted(set(lock['paths']) | {ATTR, LOCK}):
                matches = name not in lock['paths'] or tree.get(name) == ('100644', 'blob', lock['paths'][name]['blob'])
                protected = effective[name] == 'unset' and working[name] == 'unset'
                items.append({'path': name, 'action': 'keep' if matches and protected else 'fail',
                              'reason': ('HEAD blob matches and text is unset' if name in lock['paths']
                                         else 'metadata text is unset') if matches and protected else
                              'HEAD/lock mismatch' if not matches else 'effective text protection missing'})
        ok = all(item['action'] == 'keep' for item in items)
        result = envelope('verify', 'KIT-VERIFIED' if ok else 'KIT-VERIFY-FAILED', items)
        if not ok:
            result.update(status='error', recovery_action='replan')
        return result, 0 if ok else 1
    if args.command == 'status':
        refs = repo.git('for-each-ref', '--format=%(refname)', 'refs/heads/kit/').decode().splitlines()
        return envelope('status', release=lock['release'] if lock else None, proposal_refs=refs,
                        signing=repo.signing(), protection_tier='Tier A',
                        protection_note='M2 provides no independent gate or Tier B qualification'), 0
    ref = proposal_ref(args.release)
    p = repo.git('rev-parse', '--verify', ref, check=False)
    if p.returncode:
        refuse('KIT-PROPOSAL-MISSING', ref, 'proposal ref does not exist', 'replan')
    oid = p.stdout.decode().strip()
    if repo.git('merge-base', '--is-ancestor', oid, head, check=False).returncode == 0:
        refuse('KIT-PROPOSAL-LANDED', ref, 'already reachable from HEAD; use ordinary git revert', 'escalate_human')
    if any(line == 'branch ' + ref for line in repo.git('worktree', 'list', '--porcelain').decode().splitlines()):
        refuse('KIT-PROPOSAL-CHECKED-OUT', ref, 'proposal is checked out in a worktree', 'replan')
    repo.git('update-ref', '-d', ref, oid)
    return envelope('abort', items=[{'path': ref, 'action': 'retire', 'reason': 'unlanded proposal ref deleted'}]), 0


class Parser(argparse.ArgumentParser):
    def error(self, message):
        refuse('KIT-ARGUMENTS', 'arguments', message)


def main():
    parser = Parser(description=__doc__)
    parser.add_argument('--json', action='store_true')
    sub = parser.add_subparsers(dest='command', required=True)
    for name in ('plan', 'apply', 'verify', 'status', 'abort'):
        p = sub.add_parser(name)
        p.add_argument('--json', action='store_true', default=argparse.SUPPRESS)
        if name in ('plan', 'apply'):
            p.add_argument('--release-lock', required=True)
            p.add_argument('--release-dir', required=True)
        if name == 'abort':
            p.add_argument('--release', required=True)
    try:
        args = parser.parse_args()
        result, code = run(args)
    except Refusal as exc:
        command = getattr(locals().get('args'), 'command', next((s for s in sys.argv[1:]
                          if s in ('plan', 'apply', 'verify', 'status', 'abort')), 'unknown'))
        if command == 'verify' and exc.code != 'KIT-ARGUMENTS':
            exc.exit_code = 1
        result = envelope(command, exc.code,
                          [{'path': exc.path, 'action': 'refuse', 'reason': exc.reason}])
        result.update(status='error' if exc.exit_code in (1, 3) else 'refused',
                      recovery_action=exc.recovery, next=[exc.reason])
        code = exc.exit_code
    except (OSError, ValueError, UnicodeError) as exc:
        command = getattr(locals().get('args'), 'command', 'unknown')
        result = envelope(command, 'KIT-INPUT-ERROR',
                          [{'path': 'repository/input', 'action': 'refuse', 'reason': str(exc)}])
        result.update(status='error')
        code = 1 if command == 'verify' else 3
    if '--json' in sys.argv:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print(result['code'] + ': ' + result['status'])
        for item in result['items']:
            print(item['action'] + ' ' + item['path'] + ': ' + item['reason'])
        for key in ('release', 'proposal_ref', 'signing', 'protection_tier', 'proposal_refs'):
            if key in result:
                print(key + ': ' + str(result[key]))
    return code


if __name__ == '__main__':
    sys.exit(main())
