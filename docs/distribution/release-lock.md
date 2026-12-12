# Maintainer release digest lock

M1 centralizes current release digests in the generated
`.github/distribution/release-lock.v1.json`. The work order is `81-m1-spec.md`,
as amended by `84-m1-decisions.md`; the implementation base is `332ae9c`.
This is a contributor integrity record, not an adopter lock or authentication.

## Scope and acceptance

The objective is to replace duplicate current-release constants in the source
checkers without changing installer behavior, installed bytes, modes, historical
records or fixture vectors. Owned paths are the two source checkers, the release
lock and its generator, the focused lock regression module, this guide, the M1
verification record, and contributor navigation. One writer owns these paths.

Acceptance requires both product checkers on a clean export, the full CI-form
conformance suite with any failures compared against the same unmodified base,
a one-byte engine reseal drill, stale-lock refusal and embedded-pin drift
refusal. Verification exports normalize directories to 0755 and files to 0644
and use umask 022. The repository's Git metadata remains read-only.

Risks are incomplete digest inventory, changing historical bindings, adding a
runtime lock dependency to standalone tools, and hiding fixture regressions.
The complete classified baseline inventory and bounded results belong in the
M1 verification record. Missing evidence does not establish success.

## Regeneration

After an authorized product change, update the existing canonical inventory,
current target hashes and export adaptations first. Preserve historical source
and baseline fields. Then run from the reviewed source root:

```sh
python3 -I .github/scripts/release-lock.py --write
python3 -I .github/scripts/check-product.py
python3 -I .github/scripts/check-installer.py
```

The generator writes only the lock. Never edit its values manually. Running
`release-lock.py` without `--write` checks freshness and the embedded pins
without writes. `--root` selects a disposable export for either operation.
`check-product.py` includes this check in the existing mandatory CI entrypoint.

The lock has only `release` and `digests`. `release` is `sha256:` followed by
the SHA-256 of the sorted, indented digest map with a final newline; it identifies
the record contents, not a Git commit, publisher or accepted release. Digest
entries use source-relative paths for SHA-256 file seals. The installer engine
entry is `.github/scripts/scaffold-install.sh`. `payload-layout` seals sorted
inventory path/class pairs; `connector-fixture-blob` is the current Git blob ID;
the four `*-block` entries seal executable documentation blocks.

Values come from the payload inventory, current source-parity target records,
the four companion distribution records and their file hashes. The companion
guide must match its source-parity seal before its three blocks are extracted.
Conflicting current canonical values refuse generation. The checker retains
its closed path inventories and historical/fixture constants; it reads current
seals from the lock next to its own source, including when checking a fixture
with `--root`. Product validation additionally checks the selected root's lock
against its canonical records. Installer-only component fixtures do not acquire
new dependencies on product-only companion records.

## Standalone exceptions

The two engine pins in `scaffold-init.sh`, both current FROM/TO alternatives in
`scaffold-update.sh`, and the metadata/ritual pins in the deployed
`check-adopter-ci.py` remain embedded. Source-side validation checks all six
occurrences against the lock. Neither standalone script nor the three-file
adopter addon reads or fetches a lock at runtime. Separate actionlint/shellcheck
download pins, historical engines/exports and test vectors remain unchanged.

For an authorized engine reseal, update the init and updater pins to the new
engine digest, then reseal the existing canonical current records and regenerate
the lock. The focused regression performs this drill on a one-byte scratch
change; aside from that deliberate engine edit, only those embedded pins,
canonical records and the generated lock may change. No source checker edit is
needed. Regeneration establishes consistency, not permission to change behavior.

M3 adds the default gate workflow and checker to the embedded pins in the
optional standalone addon. Source validation compares both pins to the
generated lock and the installed engine inventory. The governance download
command pins the published M3 helper. The product checker verifies the
command's expected SHA-256 against `tests/fixtures/published-governance-status.sh`
and checks the local helper separately against the lock. When moving the
pin, refresh the fixture from the published revision before resealing.
