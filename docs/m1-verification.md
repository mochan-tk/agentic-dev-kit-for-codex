# M1 implementation and verification

Work order: `81-m1-spec.md`, amended by `84-m1-decisions.md`.
Base: `332ae9cac3b71848bb0633269d04b90c16b0e279`.
Branch: `claude/m1-unpin`. Changes are uncommitted; shared Git metadata is read-only.

## Result and scope

The generated release lock contains 60 named digest entries. The two source
checkers now read all 81 duplicated current SHA-256 occurrences and both current
Git blob-ID occurrences from it. The existing six standalone occurrences remain
embedded and are checked against the lock by the mandatory product entrypoint.
No further specification ambiguity was found.

The generator has no Git or network dependency. It derives values from canonical
records and refuses inconsistent current bindings. Its content-derived release
identifier needs no commit reseal. `check-product.py` checks lock freshness,
including a validly structured lock with a recomputed identifier. Existing
component APIs keep their source-checker release binding; installer-only fixtures
remain independent of product-only companion records. Regeneration instructions
are in [release lock maintenance](distribution/release-lock.md).

Reviewed public trust documentation already states post-Step-0 semantics, so no
runtime-trust prose was rewritten. Checker comments now describe lock binding.
Historical and fixture constants remain embedded and unchanged.

## Changed files

| File | Change |
|---|---|
| `.github/distribution/release-lock.v1.json` | Generated current-release digest record. |
| `.github/scripts/release-lock.py` | Generation, strict lock loading, canonical freshness and all six standalone-pin comparisons. |
| `.github/scripts/check-product.py` | Read current seals from lock; require lock validation and register focused regression module. |
| `.github/scripts/check-installer.py` | Read current seals from lock; preserve historical constants and component APIs. |
| `tests/conformance/test_release_lock.py` | Six focused tests, including all standalone occurrences and exact reseal diff. |
| `docs/distribution/release-lock.md` | Objective, ownership, acceptance, risks, format and regeneration procedure. |
| `CONTRIBUTING.md` | Link the maintainer procedure. |
| `docs/m1-verification.md` | This bounded verification record and complete baseline inventory. |

## Preserved boundaries

- All 47 installed payload entries match base in bytes, paths, classes and mode
  0644 on the normalized export. The payload inventory is byte-for-byte unchanged.
- Engine, bootstrap, updater and deployed addon checker bytes are unchanged in
  the implementation. Their edits occur only in disposable negative/drill copies.
- Existing canonical distribution records, historical baselines, and every
  existing conformance module are unchanged. Only a new pinning test module is added.
- No Git metadata writes, commit, push, PR publication or merge was performed.
- Static inventory comparison: SHA-256 literals 115 → 34; Git IDs 163 → 161.
  The new generator contains no digest literal. No historical or fixture value
  was changed or introduced by substitution.

## Verification environment and method

Both base and candidate are clean exports of base `332ae9c`; the candidate
adds only the intended working-tree files. No app-state directories or source
Git metadata enter the exports. Directories are normalized to 0755 and files
to 0644; command processes use umask 022. No Git-wrapper workaround is used.
Python 3.12.3, Bash 5.2.21, Git 2.43.0 and jq 1.7 are available.

The full suite uses the exact CI invocation:

```sh
python3 -I -m unittest discover -s tests/conformance -p 'test_*.py'
```

### Entry points

| Command/checker | Candidate | Base |
|---|---|---|
| `python3 -I .github/scripts/check-product.py` | PASS, exit 0 | PASS, exit 0 |
| `python3 -I .github/scripts/check-installer.py` | PASS, exit 0 | PASS, exit 0 |
| `python3 -I .github/scripts/release-lock.py` | PASS, exit 0 | Not present |
| `bash .github/scripts/tests/test-scaffold-init.sh` | PASS, exit 0 | PASS, exit 0 |
| `bash .github/scripts/check-action-pins.sh` | PASS, exit 0 | PASS, exit 0 |
| `bash .github/scripts/tests/test-action-pins.sh` | PASS, exit 0 | PASS, exit 0 |
| `bash .github/scripts/check-workflow-permissions.sh` | PASS, exit 0 | PASS, exit 0 |
| `bash .github/scripts/tests/test-workflow-permissions.sh` | PASS, exit 0 | PASS, exit 0 |
| `python3 -I -m compileall -q .github/scripts tests/conformance` | PASS, exit 0 | PASS, exit 0 |
| `python3 -I .github/scripts/check-maintainer-map.py` | PASS, exit 0 | PASS, exit 0 |
| `git diff --check` (read-only source diff) | PASS, exit 0 | Not applicable |

### Focused lock tests

`python3 -I -m unittest discover -s tests/conformance -p 'test_release_lock.py' -v`:
6 tests, all PASS.

| Test in `ReleaseLockTests` | Evidence |
|---|---|
| `test_generation_is_deterministic_and_checking_is_read_only` | Two regenerations reproduce exact bytes; checking preserves lock mtime. |
| `test_product_rejects_stale_lock_even_with_valid_identifier` | Engine digest corrupted and release ID recomputed; product exits 1 with `release lock is stale`. |
| `test_canonical_record_change_requires_regeneration` | Record-only whitespace change makes lock stale; regeneration restores product success. |
| `test_missing_malformed_duplicate_and_unsafe_lock_refuse` | Missing, malformed, duplicate-key and symlink locks make all three entrypoints refuse. |
| `test_each_standalone_occurrence_is_checked_against_lock` | Each of six independently mutated constants causes product exit 1 with `embedded release pin differs from lock`. |
| `test_one_byte_engine_reseal_changes_no_repository_checker` | Required reseal drill, detailed below. |

### Reseal drill

On a disposable candidate copy, append exactly one newline byte to the engine.

- Before: `90160d7a22f08b6b01c36ba1f070442947d0c2ea878628e4706291f72c444cc8`.
- After: `b07a6d63e9c2295df4ba587e9fa287a6b74b1d605a20d07e003b59c1982ae01e`.

Update only the two init and two updater occurrences, and reseal current fields
in the existing source-parity and feedback-delivery records. Before lock
regeneration, `check-product.py` exits 1 and reports stale lock. Run
`python3 -I .github/scripts/release-lock.py --write`: exit 0. Then
`release-lock.py`, `check-product.py`, and `check-installer.py` each exit 0.

Exact changed-path set (checked by the regression and a separate drill run):

1. `.github/scripts/scaffold-install.sh` — the deliberate one-byte input edit.
2. `.github/scripts/scaffold-init.sh` — two embedded bootstrap pins.
3. `.github/scripts/scaffold-update.sh` — current FROM/TO embedded pins.
4. `.github/distribution/source-parity.v1.json` — current canonical bindings.
5. `.github/distribution/feedback-delivery.v1.json` — current init binding.
6. `.github/distribution/release-lock.v1.json` — generated lock.

No checker, payload, original export, historical field or fixture changes are
needed. The deployed adopter constants do not change because this engine-only
drill does not change their metadata/ritual dependencies.

### Full conformance comparison

PENDING_FULL_SUITE

### Limits

PowerShell (`pwsh`) is unavailable, so the CI-required real PowerShell host and
native Windows cannot be qualified here. Pinned actionlint/shellcheck binaries
are unavailable; the network tool downloader/repository lint runner was not run.
Their offline conformance coverage runs as part of the full suite. No workflow
or shell source changed in this implementation. Local evidence is not a green
hosted CI result, release acceptance or live adopter qualification.

## Complete baseline classification (verbatim)

The following tables reproduce the completed baseline inventory from
`83-m1-codex-response.md` without changing its locations or classifications.
The amendment changes treatment of the four class-(b) standalone occurrences
(updater ×2, addon ×2) to embedded-but-CI-verified. All other class-(b) occurrences
read the lock; the two class-(a) init occurrences are also CI-verified. Independent
CI-tool acquisition pins retain their separate trust role. The newly added
`release-lock.py` has no 40- or 64-hex literal.

The complete classification follows. Locations refer to unchanged base `332ae9c`; counts include repeated literals.

| Code file | Lines / constants | Occurrences | Class | Classification basis / canonical source |
|---|---|---:|---|---|
| `.github/scripts/scaffold-init.sh` | 70, 172 | 2 | (a) | Embedded current-engine trust anchor for local selection and remotely acquired engine. Preserve embedded pin. |
| `.github/scripts/install-ci-tools.py` | 61, 66, 83, 88 | 4 | (a) | Reviewed remote archive/binary SHA-256 trust anchors for actionlint and shellcheck. Independent CI-tool acquisition pins, not kit-release duplicates. |
| `.github/scripts/scaffold-update.sh` | 155–158 | 4 | (c) | Historical, audit-base, Step 1 and pre-Step-0 engines accepted as FROM data only. |
| `.github/scripts/scaffold-update.sh` | 159, both alternatives | 2 | (b) | Current engine duplicated in FROM/TO alternatives; canonical `source-parity.v1.json` → `explicit_update.engine_sha256` and `bootstrap.target_files`. |
| `.github/scripts/check-installer.py` | 21, 58, 1059, 1156 | 4 | (c) | Immutable frontier, workflow, boundary and final-boundary historical baseline seals. |
| `.github/scripts/check-installer.py` | 208 | 1 | (c) | Frozen source kickoff prompt seal, `context_kickoff.prompt_sha256`. |
| `.github/scripts/check-installer.py` | 611 | 1 | (c) | Historical task-selection ritual digest, retained despite the current ritual having a different digest. |
| `.github/scripts/check-installer.py` | 924 | 1 | (c) | Original exported connector fixture digest. |
| `.github/scripts/check-installer.py` | 1097, 1198–1199 | 3 | (c) | Historical previous/audit engine identities. |
| `.github/scripts/check-installer.py` | 22, both tuple entries | 2 | (b) | Current frontier/ritual bytes; canonical payload inventory and `source-parity.v1.json` current targets. |
| `.github/scripts/check-installer.py` | 872, 913 | 2 | (b) | Current engine; canonical `bootstrap.target_files` / `explicit_update.engine_sha256`. |
| `.github/scripts/check-installer.py` | 927 | 1 | (b) | Current adapted connector fixture; canonical `explicit_update.fixture_adaptation.target_sha256`. |
| `.github/scripts/check-installer.py` | 1072–1088, every `BOUNDARY_DIGESTS` entry | 17 | (b) | Current targets duplicated from `source-parity.v1.json` → `boundary_repair.target_files`. |
| `.github/scripts/check-installer.py` | 1169–1186, every `FINAL_DIGESTS` entry | 18 | (b) | Current targets duplicated from `source-parity.v1.json` → `final_boundary.target_files`. |
| `.github/scripts/check-product.py` | 24–25 | 2 | (c) | Immutable original export record and predecessor history-manifest seals. |
| `.github/scripts/check-product.py` | 31, 41, 48 | 3 | (c) | Original exported README and connector-fixture digests. |
| `.github/scripts/check-product.py` | 33, 51 | 2 | (b) | Current README and adapted connector-fixture digests; canonical source-parity target records. |
| `.github/scripts/check-product.py` | 74–89, every `WORKFLOW_EXPORT_DIGESTS` entry | 16 | (b) | Current adaptations, despite the constant name; canonical `workflow_parity.target_files` / payload inventory. |
| `.github/scripts/check-product.py` | 92, 94–95, 98 | 4 | (b) | Current frontier, bootstrap, engine and tuning-status adaptations; canonical source-parity current targets. |
| `.github/scripts/check-product.py` | 140, 142, 144, 147–153 | 10 | (b) | Current feedback-record file hash, executable-block seal, current export adaptation and target hashes; canonical `feedback-delivery.v1.json`. |
| `.github/scripts/check-product.py` | 174, 176, 178 | 3 | (b) | SHA-256 of current `adopter-ci.v1.json`, `ongoing-improvement.v1.json`, and `pr-monitor.v1.json` records. |
| `.github/scripts/check-product.py` | 183, 212–213 | 3 | (b) | Current monitor script and improvement workflow templates; canonical respective distribution records’ `target_files`. |
| `.github/scripts/check-product.py` | 238–240 | 3 | (b) | Current executable companion-guide block seals. Derivable by extracting the three named blocks from `docs/distribution/companion-checks.md`, whose complete bytes are bound by `source-parity.v1.json` → `final_boundary.target_files`. |
| `.github/distribution/adopter-ci/check-adopter-ci.py` | 440, 447 | 2 | (b) | Current metadata template and installed ritual dependency; canonical `adopter-ci.v1.json.target_files` and payload/source-parity records. |
| `.github/scripts/check-evaluation-result.py` | 16, 18–20, 23 | 5 | (d) | Fixed EC05/EC06 input, report, test and oracle fixture vectors; not current kit-release pins. |
| **Total SHA-256 occurrences** | | **115** | **a: 6 / b: 85 / c: 19 / d: 5** | |

Supplementary inventory of all **163 40-hex Git-ID occurrences**:

| Code file | Locations | Occurrences | Class | Basis |
|---|---|---:|---|---|
| `.github/scripts/check-installer.py` | All 40-hex literals except line 926 | 119 | (c) | Frozen source commits, trees, blobs, predecessor identities and accepted historical ritual anchors. Includes the 47 `EXPECTED` source-blob entries at lines 272–456. |
| `.github/scripts/check-installer.py` | 926 | 1 | (b) | Current connector fixture `target_blob`; duplicate of `source-parity.v1.json.explicit_update.fixture_adaptation.target_blob`. |
| `.github/scripts/check-product.py` | All 40-hex literals except lines 50 and 648 | 33 | (c) | Frozen export/source provenance and fixed companion source revisions. |
| `.github/scripts/check-product.py` | 50 | 1 | (b) | Same current connector-fixture `target_blob`. |
| `.github/scripts/check-product.py` | 648 | 1 | (d) | Actions checkout identifier injected into an invalid-workflow test case. |
| `.github/scripts/check-connectors.sh` | 2–3 | 2 | (c) | Frozen source commit/blob attribution comments. |
| `.github/scripts/feedback-lib.sh` | 3–4 | 2 | (c) | Frozen source commit/blob attribution comments. |
| `.github/scripts/install-ci-tools.py` | 55, 77 | 2 | (c) | Fixed upstream source commit metadata for the reviewed tool versions. |
| `.github/scripts/scaffold-init.sh` | 2 | 1 | (c) | Frozen source attribution comment. |
| `.github/scripts/scaffold-install.sh` | 2 | 1 | (c) | Frozen source attribution comment. |
| **Total 40-hex occurrences** | | **163** | **b: 2 / c: 160 / d: 1** | |

The remaining **13 scoped files contain no 40- or 64-hex digest literals**: `check-action-pins.sh`, `check-maintainer-map.py`, `check-prerequisites.py`, `check-spec-handoff.py`, `check-workflow-permissions.sh`, `feedback-triage.sh`, `governance-status.sh`, `ongoing-improvement.py`, `pr-monitor.py`, `report-installer-failure.sh`, `retro-hygiene.sh`, `setup-adopter-ci.py`, `worktree-preflight.sh`, all under `.github/scripts/`.