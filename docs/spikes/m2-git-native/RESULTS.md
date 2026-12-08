# M2 Git-native portability spike

## Work record

- Objective: independently reproduce P1 and evaluate the five questions in
  `92-m2-spike-spec.md`, against product base `5fa9a7b` on `claude/m2-spike`.
- Owned paths: only this document and `docs/spikes/m2-git-native/spike.sh`.
  One implementation writer; independent read-only fixture and script review.
- Acceptance: Q1 snapshots and refusal/revert evidence; Q2 raw blob and
  checkout hashes with behavioral config controls; Q3 signature controls and
  observed commit-tree behavior; Q4 recursive equivalence on the two actual
  fixture transitions; explicit Q5 and GitHub verification limits.
- Verification: rerun the spike, shell syntax check, product and installer
  checkers, the two named conformance tests, scope and whitespace checks.
- Risks: the VM quarantines repository config; false-positive config results
  are invalid. Git landing is not a power-loss-atomic transaction. Addition
  equivalence does not authorize v1 deletion or prove all preservation rules.
- Scope: no product changes, network operations, product Git writes, commits,
  or acceptance claims. Scratch uses the containing workspace by default; this
  restricted VM required the delegation's branch-local scratch exception.
  Signing keys, if generated, are disposable test data only.

## Verdicts

Recorded 2026-12-08, Linux, Git 2.43.0 through the host's `hatch-git` wrapper.
Base commit: `5fa9a7b16fc8ee21be6ab649a31c310b88a6afdd`.

| Question | Verdict | Finding |
|---|---|---|
| Q1 — core mechanics | **PASS** | Proposal leaves HEAD, index bytes and worktree files unchanged; create-only and dirty-merge refusals work; merge preserves unrelated staged/dirty work; revert restores the base tree. |
| Q2 — line endings | **PASS with required attributes, using behaviorally live command-scoped settings** | Raw plumbing preserves both LF and CRLF blobs. With live `core.autocrlf=true`, unprotected LF worktree bytes change. Per-path `-text` restores exact bytes. The repository-local config arm is **VOID-HERE**. |
| Q3 — signing | **PASS (bounded local observations)** | With a live command-scoped signing setting and no key, porcelain fails signing but `commit-tree` succeeds unsigned. With a configured throwaway key (measured in the independent verification runs — the implementer's agent sandbox prohibited GnuPG agent sockets and left this arm UNVERIFIED there): porcelain signs and verifies, default `commit-tree` still produces an **unsigned** commit, and explicit `commit-tree -S` signs and verifies. Repository-local signing config is **VOID-HERE**. GitHub enforcement is **UNVERIFIED**. |
| Q4 — existing fixtures | **PASS** | Exact recursive file path/blob listings agree for both 47→48 and 49→51 upgrades. Rollback and the existing v1 deletion refusal also hold. |
| Q5 — native platforms | **UNVERIFIED-HERE** | Neither macOS nor native Windows/Git Bash was available. See the per-question expectations below. |

This is not an all-green portability result. The script exits **1** when a
question is unsettled in the environment running it: in the implementer's
agent sandbox the Q3 with-key arm was unsettled (exit 1); in the independent
verification runs under a normal shell every local question settled (exit 0).
Q5 and GitHub limits are always printed explicitly; exit 0 on another machine
would still not certify those remote/platform checks by itself.

## Reproduction and environment

From a checkout with a writable parent workspace:

```sh
sh docs/spikes/m2-git-native/spike.sh
```

The script creates a fresh `m2-git-native.XXXXXX` directory for every run and
prints its location. On this VM the parent workspace is read-only and the
additional `/workspace` mount is unavailable. The delegation explicitly
allows scratch inside the branch, so the actual invocation was:

```sh
mkdir -p .m2-spike-scratch
M2_SPIKE_WORKSPACE="$PWD/.m2-spike-scratch" \
  sh docs/spikes/m2-git-native/spike.sh
```

Only that named branch-local directory is accepted as an in-tree override.
It is excluded from fixture copies and was removed after verification. No
scratch repository or retained test file was placed in `/tmp`. `TMPDIR` is
redirected into each run. Raw logs, recovery records, keys and host paths are
not part of the deliverables.

The shell entrypoint and Git proposal operations use POSIX shell syntax.
Common GNU/BSD utilities (`mktemp`, `tar`, `find`, `sort`, `awk`, `cmp`) are
required. Q3 additionally requires GnuPG 2 with a functioning agent. Q4 uses
the existing product prerequisites: Python 3.11+, Bash and jq. Python only
constructs the original fixtures through their existing helper; the proposal
is built with Git plumbing. Observed versions were Python 3.12.3, Bash 5.2.21,
jq 1.7 and GnuPG 2.4.4. No dependencies are downloaded.

Q4 exports the committed product with `git archive HEAD`; it intentionally
does not turn uncommitted product edits into fixture inputs. This run had no
such edits. A first development run copied host-injected contributor surfaces
and was correctly rejected by the product checker. Using the committed clean
export removes those non-release inputs without weakening any checker.

### Config liveness controls

The wrapper quarantines non-allowlisted repository config in
`config.untrusted.*` and injects `gc.auto=0`. It is used normally throughout;
no direct underlying Git binary or shim bypass is used. Explicit `git -c`
settings are a supported caller-controlled interface. They are independently
tested, rather than assuming that `git config --get` proves effectiveness.
System/global config is isolated; identities and dates are synthetic.

| Setting and delivery | Behavioral control | Observed result and validity |
|---|---|---|
| Local `core.autocrlf=true` | `git config core.autocrlf true`, then porcelain `git add` of CRLF text | Blob remains CRLF (`139889…`); config quarantined. **VOID-HERE**. |
| Local `core.autocrlf=input` | Same CRLF-add control with `input` | Same unnormalized CRLF blob; config quarantined. **VOID-HERE**. |
| `git -c core.autocrlf=true` | Porcelain `add` of the identical CRLF text | Blob becomes LF (`16b0b8…`). **LIVE**, before plumbing and checkout measurement. |
| `git -c core.autocrlf=input` | Same differential CRLF-add control | Blob becomes LF (`16b0b8…`). **LIVE**. |
| Local `commit.gpgsign=true` | Porcelain commit in an isolated empty keyring | Commit succeeds unsigned; setting quarantined. **VOID-HERE**. |
| `git -c commit.gpgsign=true`, no key | Porcelain commit with the same empty keyring | Attempts signing and fails with `No secret key`; command exits nonzero. **LIVE**. |
| `git -c user.signingkey=…` with a real key | Script first requests a nonexistent key (must fail), then the generated key (must verify with that exact fingerprint) | **UNVERIFIED in the implementer's sandbox** (key generation blocked by agent socket denial); **measured in the independent verification runs**: negative control fails, correct key signs and verifies. |

The script also checks the attribute rules behaviorally: identical payload
blobs change on checkout without the rules and retain their exact bytes with
the rules, including the attributes file itself. No `gpg.program` or
`gpg.format` override is used. Identity/config isolation and Git's injected
GC setting are not used as experimental evidence about byte conversion or
signing. A normal local Git installation with working GnuPG settles the void
repository-local arms and the missing with-key arm.

## Q1 — core mechanics

The fixture contains changed and retired engine files, an unrelated tracked
application file with unstaged changes, and a newly staged user file. The
changed engine path is also dirty during proposal and the refusal test.
Commands in the proposal are:

```sh
GIT_INDEX_FILE="$idx" git read-tree HEAD
git hash-object -w --no-filters -- "$replacement"
GIT_INDEX_FILE="$idx" git update-index --add --cacheinfo "100644,$blob,$path"
GIT_INDEX_FILE="$idx" git update-index --force-remove -- engine/retire.txt
GIT_INDEX_FILE="$idx" git write-tree
git commit-tree "$tree" -p HEAD -m 'M2 proposal'
git update-ref refs/heads/kit/upgrade "$commit" "$zero_oid"
```

The script also checks the committed preimage of the changed engine file.
This is a bounded mechanics experiment, not a full implementation of the
design's ownership/lock validator. It uses an initially nonexistent private
index path; an empty pre-created index file is not passed to `read-tree`.

All following IDs use Git SHA-1 object hashing. For index bytes and listings,
the ID is `git hash-object --no-filters` of that entire file, not a bare SHA-1.

| Evidence | Value |
|---|---|
| HEAD before/after proposal | `4f9556e841819f67659fde28d2f1eedb251cacb7` |
| Proposal commit | `0983a003a85c7415aca31f819bf0ad3c2fb9e4e1` |
| HEAD file, byte-equal before/after | `b870d82622c1a9ca6bcaf5df639680424a1904b0` |
| Index file, byte-equal before/after, final run | `fa28b99d1eabc700af9ec745dadd2d5114b636d8` |
| Complete worktree file listing, equal before/after | `5dccec0820242cb2c1d84369ed79da956ffa0d69` |
| Original tree and tree after revert | `fcf5877c3d98336ca0fa6113aa3d0faddec94ba2` |
| Staged user blob before/after merge and stash restoration | `a48e4ea0fb8f349dfafbdc97dbc34525f74219b0` |
| Dirty application bytes after merge and stash restoration | `c288b737731f41c5d8c7ac68307354939442a4e6` |

Index hashes differ between runs because the index contains filesystem stat
data; the assertion is byte equality within each proposal operation. All
worktree files, including untracked files, are included; `.git` administration
is excluded from that file listing and HEAD/index are checked separately.

Exact refusal diagnostics:

```text
fatal: update_ref failed for ref 'refs/heads/kit/upgrade': cannot lock ref 'refs/heads/kit/upgrade': reference already exists
error: Your local changes to the following files would be overwritten by merge:
        engine/change.txt
Please commit your changes or stash them before you merge.
Aborting
```

Git indents the path with a tab. The failed merge leaves HEAD and worktree
file bytes unchanged. After restoring only the affected engine file to its
known-old bytes, `git merge --ff-only kit/upgrade` succeeds. The retired file
is absent and the added/replaced files equal their proposal inputs; the
unrelated application edit remains and `user.txt` is still the only staged
path. As in P1, the user work is stashed before `git revert --no-edit`, then
restored with `git stash pop --index`. Revert returns the committed tree
exactly to baseline, restoring the retired file and removing the added file.

## Q2 — byte fidelity

Payload controls contain the same two lines, once with LF and once with CRLF:

| Input | Raw blob ID |
|---|---|
| LF | `16b0b8b03d072af63dce1346bce5eef68ef78c5e` |
| CRLF | `13988904e181ab8fab35d26fe564e6ab59e1da58` |
| Protected `.gitattributes` | `bb0513ca01f5a8955dbac0c2f36aad895521f0b7` |

For both live `-c core.autocrlf=true` and `-c core.autocrlf=input`, the script
inserts blobs with `hash-object -w --no-filters` and `update-index --cacheinfo`
in a private index. Both proposed blob IDs equal the raw input IDs. All
measured plumbing, merge and checkout commands receive the same `-c` setting.

| Live setting | Attributes | LF after merge / fresh checkout | CRLF after merge / fresh checkout |
|---|---|---|---|
| `true` | None | **CRLF blob ID: differs from LF input** | CRLF blob ID: exact |
| `true` | Per-path `-text` | LF blob ID: exact | CRLF blob ID: exact |
| `input` | None | LF blob ID: exact | CRLF blob ID: exact |
| `input` | Per-path `-text` | LF blob ID: exact | CRLF blob ID: exact |

The fresh-checkout test removes the two worktree payload files and checks
them out from HEAD. The protected attributes file is separately removed,
checked out and compared. It also retains its raw ID after both operations.
The exact shipped control file is:

```gitattributes
.gitattributes -text
lf.txt -text
crlf.txt -text
```

Unprotected proposal tree: `847cb3a9158816d7cdaa99653a1e1d05cf1bd898`.
Protected proposal tree: `6e59090652f5a497fb940edd8cfddd227b0020c8`.
Both are the same under `true` and `input`; the difference is worktree
materialization, not stored objects. The live `input` add control emitted:

```text
warning: in the working copy of 'probe.txt', CRLF will be replaced by LF the next time Git touches it
```

**Attributes are required for this design's exact-byte promise when landing
with `core.autocrlf=true`.** `--no-filters` protects object construction only.
Per-payload `-text`, including the attributes file, is the demonstrated
mitigation. Blanket `* -text` was not tested and would affect adopter files.
Effective rules must be present at landing and later checkout; an existing
or overriding adopter attributes file cannot simply be presumed compatible.
Other filters/encodings and attribute-precedence conflicts are outside this
spike's measurements.

The current payload already seeds `.gitattributes`, but it uses selected
`text eol=lf` rules and does not cover every installed path (for example
`.agents/**` and `.codex/**`). That existing seed is not proof of the proposed
all-path, arbitrary-byte contract. No current payload or seed was changed.

## Q3 — signed commits

The live no-key porcelain control was:

```sh
git -c commit.gpgsign=true commit --allow-empty -m 'command config probe'
```

It failed. These are the exact relevant diagnostic lines; the informational
keybox-creation line containing a private scratch path is omitted:

```text
error: gpg failed to sign the data:
gpg: skipped "M2 Spike <m2-spike@example.invalid>": No secret key
[GNUPG:] INV_SGNR 9 M2 Spike <m2-spike@example.invalid>
[GNUPG:] FAILURE sign 17
gpg: signing failed: No secret key

fatal: failed to write commit object
```

Using that same live setting and keyring, the measured command was:

```sh
git -c commit.gpgsign=true commit-tree "$tree" -m 'no-key plumbing'
```

It exited 0 and produced `24db39ade3e7bfb961a0d34ecfa8422081e4926d`.
`git cat-file commit` showed **no `gpgsig` header**. Thus, in this observed
case, `commit-tree` ignores the automatic signing setting rather than failing
like porcelain or creating a signature. Merely finding the setting enabled
would have given the wrong conclusion.

The script attempts an isolated RSA signing key with:

```sh
gpg --batch --pinentry-mode loopback --passphrase '' --quick-generate-key \
  'M2 Throwaway <m2-spike@example.invalid>' rsa2048 sign 0
```

This failed, with exact diagnostics:

```text
gpg: error running '/usr/bin/gpg-agent': exit status 2
gpg: failed to start gpg-agent '/usr/bin/gpg-agent': General error
gpg: can't connect to the gpg-agent: General error
gpg: agent_genkey failed: No agent running
gpg: key generation failed: No agent running
```

A separate `gpg-agent --daemon --verbose` diagnostic confirmed a socket bind
failure with the exact suffix **`Operation not permitted`**. Its path-bearing
line is not reproduced. An earlier long socket-path issue was corrected by
using a shorter workspace-local keyring; the final blocker is socket
permission, not path length. No sandbox restriction was bypassed.

In the implementer's agent sandbox those with-key tests were **UNVERIFIED**
(socket denial above; no sandbox restriction was bypassed). The independent
verification runs under a normal shell executed the same unmodified script
twice and measured them: correct `user.signingkey` selection is honored (the
nonexistent-key negative control fails; the generated key verifies), a
porcelain commit with `commit.gpgsign=true` and the key signs and verifies,
default `commit-tree` with the key configured still produces an **unsigned**
commit (identical commit `38af5614…` in both runs), and explicit
`commit-tree -S` produces a signature that `verify-commit` accepts. The
design consequence is settled: plumbing ignores automatic signing
configuration, so a Git-native implementation must pass `-S` explicitly
whenever signing is configured or required, and refuse when signing is
required but unavailable.

**GitHub ruleset expectation — UNVERIFIED:** an unsigned proposal commit
should not satisfy a matching required-signed-commits rule. A rule covering
only the destination branch need not prevent creating an unsigned proposal
branch, but landing must satisfy the destination rule. The exact outcome
depends on rule scope, permitted merge strategy, resulting commits and any
authorized bypass. No remote repository, push, ruleset or merge was exercised.
Do not treat an unsigned local proposal as proof it can land on a protected
branch. Explicit signing and verification must be designed and tested; this
spike does not authorize bypassing a signing requirement.

## Q4 — equivalence on the original fixture scenarios

The fixture module is `tests/conformance/test_installer_sets.py` at the base
commit. The spike imports its actual `change_payload()` helper, including
inventory/parity updates and release-lock regeneration. Copied input files
are mode 0644, as in the original fixture. The transitions are:

| Scenario | FROM | TO | New paths |
|---|---|---|---|
| Added file | Canonical 47-file release | 48 files | `zz-fixture/nested/engine.txt` |
| Head/middle | 49 files; sorted inventory reversed | 51 files; sorted inventory rotated left 17 rows | `.001-fixture/new.txt`, `.github/aab-fixture/new.txt` |

The 49-file FROM additionally contains `.000-fixture/old.txt` and
`.github/aaa-fixture/old.txt`; TO preserves both. Every added fixture file has
class `engine` and exact bytes `Synthetic manifest fixture: <path>\n`.
For the added-file upgrade, FROM parity is removed after install and before
upgrade, exactly as in the original scenario.

For each transition, the script installs FROM with the real existing Bash
engine, commits the resulting baseline, and independently builds a proposal
from that HEAD using the TO payload blobs. It asserts all existing blobs are
unchanged for these bounded addition-only scenarios. The real engine then
upgrades the same baseline using its original `--upgrade --old-source
--transaction --apply` path. `GIT_INDEX_FILE` is scoped only to plumbing
commands and never leaks into the installer.

`find` plus `hash-object --no-filters` enumerates **all actual post-upgrade
files** recursively, excluding `.git`. `ls-tree -r` enumerates the proposed
tree. Both are sorted to exact `path<TAB>blob-ID<LF>` records. `diff -u` has
exit status 0 for both pairs; the script prints their entire listings.

| Evidence | Added file | Head/middle |
|---|---|---|
| Compared files | 48 | 51 |
| Proposal tree | `574df72d6896061153015df25613c7bc82119a0d` | `40b2624546bc27a85072e2cba4f656d35fd1bd9e` |
| Actual engine listing, Git blob ID | `e5d1b4550b8507527b5e21bf1bff2aafdb0c8695` | `8235b72d7e4733590659fbbda4324c42ee2f7ab6` |
| Proposed listing, Git blob ID | `e5d1b4550b8507527b5e21bf1bff2aafdb0c8695` | `8235b72d7e4733590659fbbda4324c42ee2f7ab6` |
| Old-engine rollback | Original file listing restored | Original file listing restored |

The added-file test also constructs 48→47 by removing the added file. The
spike repeats both dry-run and apply refusal, checks that file bytes remain
unchanged, and checks that no transaction is created. Exact diagnostic:

```text
error: deletions are not supported in v1; the source's manifest retires a path:
zz-fixture/nested/engine.txt
```

All five relevant fixture source checker invocations pass. The original two
named conformance tests also pass independently, including their snapshot and
transaction assertions. Q1 demonstrates Git deletion; Q4 does **not** claim
deletion equivalence with v1, whose intended behavior is refusal. Nor do these
two addition-only transitions establish general replacement, preservation-class,
conflict, empty-directory or recovery equivalence. Git trees do not represent
empty directories, and the required Q4 comparison is file-level.

## Q5 — expected native outcomes and failure interpretation

These are explicit expectations to be tested, not native qualification.
Run the same script from a normal Git checkout on each OS with its stated
dependencies and a writable workspace.

| Question | macOS expectation | Windows / Git Bash expectation | Meaning of an unexpected failure |
|---|---|---|---|
| Q1 | Same snapshot/ref/merge/revert assertions pass | Same assertions pass on the target filesystem | A failed byte-preservation or refusal assertion blocks Git-native acceptance on that platform; record the actual Git/filesystem versions. |
| Q2 | Local and command settings are behaviorally live; LF checkout changes under `true`; effective `-text` preserves bytes | Same explicit-setting behavior; do not rely on the machine's default autocrlf setting | Dead controls make that arm VOID. A live protected-byte mismatch blocks the byte-fidelity mitigation. |
| Q3 | With installed GnuPG and working agent: no-key porcelain fails, default plumbing expected unsigned; explicit `-S` verifies | Same expectation using a compatible GnuPG executable and working agent | Missing agent/key means UNVERIFIED. Default automatic signing differences require revising the policy; failed explicit signing blocks the signed-repository route. |
| Q4 | Both file listings match and old-engine rollback/refusal assertions pass | Same only if the existing Bash engine's mode/path prerequisites work natively | An engine prerequisite failure is not evidence of Git mismatch, but still leaves equivalence UNVERIFIED. A genuine listing difference blocks M2 equivalence on that platform. |
| Q5 | Record native host and tool versions plus all subcase results | Record native Git Bash, filesystem and tool versions plus all subcase results | A Linux run or syntactic portability review cannot replace either native run. |

The original product explicitly does not promise native Windows qualification.
This spike does not expand that promise. A POSIX shell entrypoint does not
prove filesystem modes, path conversion, GnuPG integration or installer behavior
on either unavailable platform.

## Verification and remaining limits

- Final script syntax: `sh -n docs/spikes/m2-git-native/spike.sh` passes.
- End-to-end final script (implementer's sandbox): Q1 PASS; Q2 valid `-c` arm
  PASS with required attributes, local arm VOID-HERE; Q3 with-key arm
  UNVERIFIED (agent socket denied); Q4 PASS; Q5 UNVERIFIED-HERE; exit 1.
  Independent verification re-ran the unmodified script twice under a normal
  shell: identical verdicts except Q3 **PASS** (with-key arms measured; see
  the Q3 section), exit 0.
- On a clean export of the exact base with the two spike documents overlaid:
  `check-product.py`, `check-installer.py`, and `check-maintainer-map.py` pass.
  The maintainer map reports 47 entries and 261 checked references.
- Independent `test_installer_sets.py` execution of
  `ManifestSetTests.test_added_file_install_upgrade_delete_and_rollback` and
  `ManifestSetTests.test_head_middle_permutations_install_upgrade_and_rollback`:
  **2 tests, OK**. Fixture temporary directories were workspace-local.
- Whitespace and final scope checks: no tracked product changes; only the two
  requested new files. Product HEAD/branch remain unchanged; no staging or
  commits. Product payload hashes/classes/modes and runtime behavior are untouched.
- The full conformance suite, unrelated bootstrap/workflow tests, PowerShell,
  native platforms, and live GitHub were not run by the implementer. The
  pinned ShellCheck 0.11.0 repository scan was run during independent
  verification: after three lint fixes to `spike.sh` (`CDPATH=''`, two
  justified `shellcheck disable` directives for the indirect dispatch and a
  positional field), the scan passes and the script's verdicts are unchanged.
  This docs/spike change does not claim those broader validations.

## Recommendation

**Git-native viable with required mitigations** — provisional, with the
following conditions before implementation acceptance:

1. Use raw object construction and enforce effective per-payload byte-preserving
   attributes, including the attributes file itself. Handle existing adopter
   attributes deliberately; do not assume the current seed guarantees coverage.
2. Make signing policy explicit. Automatic porcelain signing configuration is
   ignored by the `commit-tree` path (measured, with and without a key), so the
   implementation must pass `-S` explicitly when signing is configured or
   required and refuse when it is required but unavailable. A matching GitHub
   ruleset test is still required before claiming support for repositories
   requiring signed commits.
3. Complete native macOS and Windows/Git Bash runs and retain their per-question
   evidence before treating the portability decision as settled.

Q1 and the required Q4 fixture comparison support continuing this design.
Missing signing/platform evidence prevents unconditional acceptance. Git merge
checkout is still not power-loss-atomic; proposal safety and ordinary revert
do not establish that stronger guarantee or authorize a v1 deletion change.
