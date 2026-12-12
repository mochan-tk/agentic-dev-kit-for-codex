# Adopter pull request checks

## Default PR gate

A fresh install contains `.github/workflows/kit-gate.yml` and
`.github/scripts/check-kit-gate.py` as engine files. Neither an application
workflow nor addon setup is required. The `kit-gate` job runs on opened,
reopened, synchronized and edited PRs. Its `pull_request_target` launcher
comes from the base repository's default branch. It explicitly checks out
the event's base SHA, fetches missing history, and reads the proposed head
as Git objects. It executes only base controls and uses read-only grants.
It compares against the unique merge base and checks that the event still
describes the current PR. The target base must itself be trusted.

| Result code | What the base checker observes |
|---|---|
| `CONTRACT_LINKAGE` | The first operative local closing or reference link identifies a Task issue. The link must select the same Task as the optional ritual. The checker reads back the issue body and labels before success. |
| `DIFF_OWNS` | Every changed path belongs to the linked Task's requester-owned `File ownership` section. A rename must match at both ends. |
| `PROTECTED_PATHS` | Ordinary PRs cannot change the gate workflow, checker, Bash Task ritual it invokes, adopter lock, applicable CODEOWNERS, or a higher-precedence ownership file that would shadow it. |
| `TEST_RETENTION` | Deletes of test paths and newly added skip markers fail. A rename to another test path retains the test and its content changes are scanned. Reviewers assess other edits, including weakened assertions. |
| `LOCK_INTEGRITY` | When present, the proposed `.agentic/kit.lock.json` must parse as `kit-lock/v1`, and its engine and seed entries must match the proposed regular Git blobs at mode `100644`. An engine must also match its release SHA-256. A preserved seed can differ from its recorded source digest. Absence is visible and nonfailing in M3. Deleting an existing lock triggers the protected-path check. |

Use one repository-relative path or glob per bullet under a single
`## File ownership` or `### File ownership` heading. Enclose a path
containing spaces in backticks. A literal path matches that whole path.
Within a segment, `*` matches zero or more characters, `?` matches one,
and character classes such as `[ab]`, `[a-z]` and `[!0-9]` match one.
A whole `**` segment matches any number of segments, including zero.
For example, `src/*.py` covers `src/app.py`, and `src/**/test_?.py`
also covers nested files. Malformed or unreadable ownership cannot pass.
For an agreement-wording rider the requester adds the path first. The
existing agreement-owner approval still applies. The gate observes the issue text
available during the run. It cannot identify who authorized an earlier edit to
the Task or detect changes to its ownership after the run.

A path is a test if it has a `tests` segment or its basename matches
`test_*`, `*_test.*` or `*.test.*`. The scanner recognizes added
`@unittest.skip`, `@unittest.skipIf`, `@unittest.skipUnless`,
`pytest.mark.skip`, `pytest.mark.skipif`, `xit(`, `xdescribe(` and
`.skip(` markers. The lexical check can also flag a marker in a comment.

The trusted legacy ritual can establish a named dependency-bot, onboarding
or initial-adoption disposition. These skip Task linkage and ownership only.
A kit upgrade has its own disposition: the head belongs to this repository,
its `kit/sha256-<64 lowercase hex>` ref matches the release in the proposed
lock, the lock changes, and the diff is confined to kit-managed paths.
The trusted base lock and this release's known payload names bound the
paths a proposal can introduce. A future release introducing an unfamiliar
name needs a reviewed base update. Fork, mixed and nonmatching proposals
follow ordinary Task checks. A recognized kit proposal skips the Task
checks and retention. It must pass lock integrity and protected-path review
policy checks. The checker reads the base's effective CODEOWNERS, checks
coverage of the controls and the applicable PR review rules, and reports
missing evidence. Eligible independent approval is a merge-time ruleset
requirement. This job observes neither approval nor bypass eligibility. A matching
ref or lock supplies no publisher signature.

## Activation and migration

Review the initial install through the repository's existing process. The
new gate cannot authorize its introducing PR. Once its launcher is on the
default branch and its controls are on the target base, inspect a normal
PR and the exact check source. Actions and event policies must allow the
workflow to run. The owner decides whether to require a trusted workflow
or status check, require code-owner review, and restrict bypasses.
Installation changes files only. [GitHub event policies](https://docs.github.com/en/actions/reference/security/securely-using-pull_request_target)
and [ruleset requirements](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets)
describe the platform controls.

An adopter requiring the pre-M3 metadata addon must arrange an
owner-reviewed transition before landing the default gate. Its old base
intentionally rejects the third workflow and changes to its guarded bytes.
Record the current required check, its replacement, control-file preimages,
and the independent review that will cover the transition. Review the
exact version-matched addon and default gate together, stage activation
under the owner's ruleset process, then verify both producers on a new PR.
Setup never overwrites differing addon preimages. The payload updater
cannot roll back the separate addon files. Upgrades that change a pinned
helper may require another addon transition when that version becomes base.

## Credential tiers

Run the reviewed checkout's `.github/scripts/governance-status.sh` with the
repository, required contexts and existing profile/posture arguments. Add
`--agent-credentials shared` for a shared developer identity. The report
separates declared credential posture from observed enforcement. Shared
credentials yield Tier A, which catches mistakes.

For separate credentials also pass `--agent-login LOGIN` and
`--trusted-workflow REPOSITORY_ID@COMMIT_SHA`. The pin identifies the
owner-reviewed independent workflow at `.github/workflows/kit-gate.yml`
that requires the base controls. The observer checks the effective
organization workflow rule against that pin, strict required checks and
their issuers, current independent owner-review requirements and bypasses.
It requires a passing evaluation of that pinned workflow rule since the last
ruleset update, plus a completed successful run of each named check at the
exact default-branch tip. The agent must be an observed outside collaborator
with a standard non-administrative repository role. Its positive case requires
a regular base `.github/CODEOWNERS` with a single `* @individual` ownership
rule and a distinct owner account with write access. Teams, more complex
ownership policies or unreadable evidence yield **Tier B unverified** with
the missing facts. The owner supplies the credential-custody declaration
and reviews what the pinned workflow executes. A skipped or cancelled gate,
a run recorded only on a PR head, or inaccessible rule-suite history leaves
enforcement unverified. The report describes the sampled ref and rules. Task
edit authorship and subsequent PR or issue edits need separate review.

## Optional Task metadata addon

This separate source-checkout companion connects the installed Task ritual to
adopter pull requests. It also observes verification freshness after a base
retarget and detects detached controls within a deliberately limited workflow
form. It does not install application tests or change GitHub settings.

## Preview and installation

Use a reviewed kit checkout, Python 3.11+, Bash, Git, jq, gh and base64 on
macOS or Linux. Install the kit payload first. The existing
`.github/scripts/check-task-ritual.sh` must match the supported version; tuned
or unknown helper bytes refuse. Work alone in the adopter checkout during
setup. Use a physical directory path without symlink ancestors.
Setup rejects the local installer's inherited Git repository-selection variables,
`GIT_CONFIG_COUNT`, `GIT_CONFIG_PARAMETERS` and indexed `GIT_CONFIG_KEY_*` /
`GIT_CONFIG_VALUE_*` entries (including empty values) before its first Git
observation. Ordinary config-file isolation through `GIT_CONFIG_NOSYSTEM=1`
and `GIT_CONFIG_GLOBAL=/dev/null` remains supported. A supplied `--target`
never cancels repository-selection overrides.
The target, any donor repository and their indexes remain unchanged on refusal.

From the reviewed kit checkout, run the complete product gate and then name
the actual adopter repository, its existing application workflow and the job
names that the owner intends to require:

```sh
python3 -I .github/scripts/check-product.py
python3 -I .github/scripts/setup-adopter-ci.py \
  --target /path/to/adopter \
  --code-workflow .github/workflows/application.yml \
  --check quality --check tests
```

The default is a read-only preview. Repeat with `--apply` to create exactly:

- `.github/workflows/task-ritual.yml`
- `.github/scripts/check-adopter-ci.py`
- `.github/adopter-ci.json`

Setup validates every dependency, workflow and destination before writing.
Existing application CI, unrelated files, tuned configuration and the Git
index remain unchanged. An identical complete installation is a no-op.
Unknown bytes, collisions, symlinks and partially present addons refuse;
there is no force option. A creation failure reports only the finite new paths
already created and retains them for inspection. It never deletes unknown
files, stages, commits, pushes or changes a service. It is not a filesystem
transaction or protection against a malicious concurrent writer.

## Supported application workflow

Version 1 supports exactly one existing application workflow, plus this addon
after installation. With the M3 payload, the exact reviewed Kit gate is also accepted. Extra workflows refuse because this bounded parser cannot
establish their producer and cancellation interactions. Move neither your
existing CI nor its jobs merely to make setup pass; review an explicit future
adaptation if your project requires a broader form.

The application workflow must use the following structural form. Replace the
sample commands with your real commands before opting in. Every `--check`
names a unique static job ID, whose optional `name` is identical to that ID.
Additional static jobs may be optional; their failures do not substitute for
or invalidate successful required jobs during the retarget observation.

```yaml
name: Application checks
on:
  pull_request:
    types: [opened, synchronize, reopened]
permissions:
  contents: read
concurrency:
  group: application-${{ github.event.pull_request.number }}
  cancel-in-progress: true
jobs:
  quality:
    runs-on: ubuntu-latest
    steps:
      - name: Application lint
        run: python3 tools/lint.py
  tests:
    runs-on: ubuntu-latest
    steps:
      - name: Application tests
        run: python3 -m unittest discover
```

These examples show structure, not a complete application checkout/test recipe.
Action steps use a full 40-character commit pin. Supported runner labels are
`ubuntu-latest`, `macos-latest` and `windows-latest`. Steps may contain `name`,
`uses`, `with`, `run`, `env`, `shell` and `working-directory`; each has either
`uses` or `run`. `with` belongs only to action steps; `shell` and
`working-directory` belong only to run steps. `name` and `working-directory`
must be nonempty single-line strings, and `env`/`with` must map keys to string
values. Every job must contain a run command. After surrounding whitespace,
blank lines and full-line comments are ignored, a body with no meaningful
lines or only standalone `true`, `:` and `echo` placeholders refuses. The owner
still reviews command meaning: the sensor is not a shell interpreter or proof
that a command tests software.
Explicit shells are limited to `bash`, `sh`, `pwsh` and `python`.

The parser supports two-space mapping indentation, mapping items in step
sequences, simple scalars, explicit flow lists, full-line comments and literal
`|`/`|-` command bodies. It rejects duplicate keys, anchors, aliases, folded
blocks, inline comments, complex quoted scalars and unsupported structures.
Explicit PR types are required; implicit default event semantics are not
supported. Push, manual and reusable triggers, paths/branch filters, matrices,
job dependencies, conditions, failure tolerance and job concurrency are outside
this version's supported form. Application workflow grants are exactly
`contents: read`. Its concurrency group is a fixed ASCII prefix followed by
`${{ github.event.pull_request.number }}`, with cancellation enabled; prefixes
beginning with `adopter-metadata-` are reserved case-insensitively.

Setup refuses unsupported wiring with a bounded reason. It does not patch
existing CI. Supported command edits in later PRs can pass structural checking;
application workflow bytes are not frozen by addon configuration.

## Activation and observation

Review the three-file installation PR first. Its metadata run deliberately
fails with installation guidance if the trusted base lacks the sensor. Do not
require `task-ritual` before that installation has been accepted and reached
the base branch. After acceptance, evaluate a normal Task PR and separately
review the observed application and metadata checks. The owner then decides
whether and how to require them through an explicit GitHub settings operation.
This companion performs none of those settings writes or initial rollout steps.

The fixed metadata workflow uses `pull_request` with opened, synchronize,
reopened and edited actions. It has a separate cancellation domain, one
`task-ritual` job, an immutable checkout Action pin, no persisted credentials,
and exactly contents/issues/pull-requests/checks/actions read grants. It checks
out the event's base SHA and runs the base's sensor and installed ritual.
PR-controlled strings only enter data/environment fields, not shell commands.
For a canonical same-repository kit proposal, the addon invokes the pinned base gate's classifier. It may fetch Git objects into the disposable checkout and has a 600-second outer bound. A verified upgrade skips the Task ritual while retaining retarget and drift checks. A changed gate wrapper must retain the base producer and cancellation structure. The default gate separately checks the lock and code-owner requirements.
No application code executes in the metadata job and it never emits application
check names, including skipped placeholders.

The sensor validates the base's bounded configuration and control inventory,
then reads the PR head's Git trees and file contents as data. Tree modes must
prove regular files and directory parents; Contents API symlink dereferencing
is not treated as proof. Missing, commented, misplaced, conditional or softened
metadata guards fail the fixed-template binding. The actual installed ritual
retains its claim/plan/dispatch, chronology, exemption, pagination and final
readback semantics. Its existing exemptions remain narrowly scoped; the addon
does not introduce waivers or authenticate comment authors/session IDs.

Retarget freshness observes the exact current PR/head/base and complete bounded
timeline. The latest `base_ref_changed` timestamp wins even after moving away
and back. A base-edit webhook only vetoes success until timeline evidence is
visible; it never supplies positive evidence. With no retarget, `NO_RETARGET`
does not claim application CI success: the owner must still require application
checks independently.

After retargeting, the unique latest attributable original application run must
have been created strictly after the retarget. A rerun cannot refresh an old
original, and an older success cannot replace a newer failure. Every configured
required job must be present in the current attempt and match a direct check ID,
suite, head, name, GitHub Actions App ID/slug, success status and chronology.
Optional-job failure may make a completed overall run fail without invalidating
successful required jobs. The selected run must reference the same base
repository/ref; a later normal advance of that base SHA does not by itself
invalidate the historical run. This is not strict current-base code freshness.
The metadata event itself must nevertheless name the current base SHA, because
its checkout selects the trusted control code. If that base advances after the
event, rerunning the old metadata event refuses even with unchanged base ref
and otherwise fresh code checks. A new supported PR event with the current base
SHA is required; merely rerunning the old metadata execution cannot refresh its
event payload. The sensor never generates that event or changes the binding.

The sensor rereads relevant PR, timeline, workflow, run, attempt, check and
control observations before reporting success. Missing/empty PR association,
malformed or duplicate JSON, partial pagination, failed reads, ambiguity, drift
and resource limits are non-success. It never polls, reopens, reruns, publishes
statuses or repairs controls. Exit 0 means the named observation passed; exit 1
means stale/refused evidence; exit 2 means uncheckable input or observation.
Local `drift --root /path/to/adopter` reads files only and does not check GitHub.

Only GitHub.com and its Actions App issuer are supported. API reads explicitly
use GET and version `2022-11-28`. Existing metadata API and ritual commands have a 30-second bound and combined
2 MiB output bound. The command launches in its own POSIX session; on return,
including refusal or decode failure, the sensor kills that owned process group
even when the direct child has exited. Deliberately detached groups are outside
this cleanup boundary. This does not establish native Windows support or model
worker termination. Guarded files are at most 1 MiB, pages at most 100 items,
listings at most 20 pages/2,000 records, Actions run results below 1,000, each
Git tree at most 2,000 entries, and workflows at most 16 static jobs. Hitting a
bound refuses; no truncated observation becomes success. Hosted API limitations,
including empty run PR associations, may make an otherwise ordinary PR
uncheckable. No fallback infers identity from branch names.

Metadata can finish before new application CI succeeds; an operator may need
to reevaluate metadata after code checks finish. Task/comment edits without a
PR event are not continuously watched. Finite reads are not atomic GitHub
snapshots or permanent merge locks. Workflow definitions are themselves mutable
reviewable PR code, including the outer job that invokes this sensor; trusted
base checkout and hashes do not make them an immutable security boundary.

## Separate update and removal boundary

This addon is outside the payload installer, updater and rollback
inventory. Those operations neither install nor recover its three files.
The boundary repair updates the sensor's supported ritual digest and command
cleanup. Existing installed addon controls require their own owner-reviewed
transition; a payload upgrade does not migrate the addon automatically.
Changing its guarded config, helper or template is intentionally unsupported
by this version's setup and will fail the existing metadata gate. There is no
automatic migration or instruction to bypass that gate. A future change or
removal needs an owner-reviewed transition plan, including any required-check
policy change before guarded files disappear. Retain and review the exact old
files; do not overwrite unknown bytes or assume legacy rollback includes them.
An installed ritual upgrade can likewise require such an addon transition.

Conformance executes the actual setup/sensor and installed ritual with real
local tools and synthetic GitHub. Product CI validates this addon separately
and preserves the payload files. This is not live-adopter Actions rollout,
native Windows qualification, Codex worker E2E, runtime parity or release
acceptance. See [provenance](../provenance.md) for exact source attribution.
