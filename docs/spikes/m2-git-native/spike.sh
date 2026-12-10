#!/bin/sh
# shellcheck disable=SC2329 # Functions are extracted into functions.sh and invoked by name through the sh -c dispatch in the main body.
# M2 experiment, not an installer. Run with sh; no network or product writes.
# Prerequisites: Git, POSIX tools; Q3: GnuPG 2; Q4: existing Python 3/Bash/jq.
# M2_SPIKE_WORKSPACE selects an existing writable workspace outside this repo.
# The default is the product's parent directory. The delegation also permits
# branch-local scratch: only .m2-spike-scratch is allowed for a restricted VM.
# That directory is excluded from fixture copies. Never selects /tmp.
set -eu
umask 022
LC_ALL=C
export LC_ALL
product=$(CDPATH='' cd -- "$(dirname -- "$0")/../../.." && pwd -P)
workspace=$(CDPATH='' cd -- "${M2_SPIKE_WORKSPACE:-$product/..}" && pwd -P)
case "$workspace/" in
    "$product/.m2-spike-scratch/") : ;; # explicit branch-local exception
    /tmp/|/tmp/*|/private/tmp/|/private/tmp/*|"$product/"|"$product/"*)
        printf '%s\n' 'Select a workspace outside the product tree and outside /tmp.' >&2
        exit 2 ;;
esac
run=$(mktemp -d "$workspace/m2-git-native.XXXXXX")
# Do not inherit repository selection, filters, object stores or config injection.
unset GIT_DIR GIT_WORK_TREE GIT_COMMON_DIR GIT_INDEX_FILE GIT_OBJECT_DIRECTORY
unset GIT_ALTERNATE_OBJECT_DIRECTORIES GIT_CONFIG GIT_CONFIG_PARAMETERS GIT_CONFIG_COUNT
unset GIT_DEFAULT_HASH GIT_DEFAULT_REF_FORMAT GIT_TEMPLATE_DIR
unset SCAFFOLD_SOURCE_DIR
GIT_CONFIG_NOSYSTEM=1
GIT_CONFIG_GLOBAL=/dev/null
GIT_AUTHOR_NAME='M2 Spike'
GIT_AUTHOR_EMAIL='m2-spike@example.invalid'
GIT_COMMITTER_NAME=$GIT_AUTHOR_NAME
GIT_COMMITTER_EMAIL=$GIT_AUTHOR_EMAIL
GIT_AUTHOR_DATE='2026-12-08T00:00:00+0000'
GIT_COMMITTER_DATE=$GIT_AUTHOR_DATE
GIT_TERMINAL_PROMPT=0
export GIT_CONFIG_NOSYSTEM GIT_CONFIG_GLOBAL GIT_AUTHOR_NAME GIT_AUTHOR_EMAIL
export GIT_COMMITTER_NAME GIT_COMMITTER_EMAIL GIT_AUTHOR_DATE GIT_COMMITTER_DATE
export GIT_TERMINAL_PROMPT
TMPDIR=$run/tmp
export TMPDIR
mkdir "$TMPDIR"
printf 'Scratch retained: %s\n' "$run"
git --version
uname -s

fail() { printf 'ASSERTION FAILED: %s\n' "$*" >&2; exit 1; }
same() { cmp -s "$1" "$2" || fail "$1 differs from $2"; }
equal() { [ "$1" = "$2" ] || fail "$1 != $2"; }
raw() { git hash-object --no-filters -- "$1"; }
init() { mkdir "$1"; git init -q --template= -b main "$1"; }
zero() { printf '%s' "$1" | tr '0123456789abcdef' '0'; }
# Fixed synthetic filenames contain no tabs/newlines. This lists all worktree
# files, including untracked files, with only Git administration excluded.
listing() (
    cd "$1"
    find . -name .git -prune -o -type f -print | LC_ALL=C sort |
    while IFS= read -r name; do
        printf '%s\t%s\n' "${name#./}" "$(raw "$name")"
    done
)
tree_listing() {
    git -C "$1" ls-tree -r "$2" | awk '{print $4 "\t" $3}' | LC_ALL=C sort
}
base_commit() {
    git -C "$1" add -- .
    git -C "$1" commit -q -m baseline
}
put() { # repo, private-index, source file, destination
    blob=$(git -C "$1" hash-object -w --no-filters -- "$3")
    GIT_INDEX_FILE=$2 git -C "$1" update-index --add --cacheinfo "100644,$blob,$4"
}
publish() { # repo, private-index; prints the proposal commit
    tree=$(GIT_INDEX_FILE=$2 git -C "$1" write-tree)
    git -C "$1" commit-tree "$tree" -p HEAD -m 'M2 proposal'
}

q1() (
    d=$run/q1
    mkdir "$d"
    r=$d/adopter
    init "$r"
    mkdir "$r/engine"
    printf 'engine v1\n' > "$r/engine/change.txt"
    printf 'retired v1\n' > "$r/engine/retire.txt"
    printf 'application v1\n' > "$r/application.txt"
    base_commit "$r"
    base=$(git -C "$r" rev-parse HEAD)
    base_tree=$(git -C "$r" rev-parse 'HEAD^{tree}')
    cp "$r/engine/change.txt" "$d/known-old"
    printf 'user staged\n' > "$r/user.txt"
    git -C "$r" add -- user.txt
    printf 'user dirty\n' >> "$r/application.txt"
    printf 'affected dirty\n' >> "$r/engine/change.txt"
    cp "$r/.git/HEAD" "$d/head.before"
    cp "$r/.git/index" "$d/index.before"
    listing "$r" > "$d/worktree.before"
    printf 'engine v2\n' > "$d/change"
    printf 'added v2\n' > "$d/add"
    idx=$d/private-index
    GIT_INDEX_FILE=$idx git -C "$r" read-tree HEAD
    equal "$(git -C "$r" rev-parse HEAD:engine/change.txt)" "$(raw "$d/known-old")"
    put "$r" "$idx" "$d/change" engine/change.txt
    put "$r" "$idx" "$d/add" engine/add.txt
    GIT_INDEX_FILE=$idx git -C "$r" update-index --force-remove -- engine/retire.txt
    commit=$(publish "$r" "$idx")
    git -C "$r" update-ref refs/heads/kit/upgrade "$commit" "$(zero "$commit")"
    equal "$base" "$(git -C "$r" rev-parse HEAD)"
    same "$d/head.before" "$r/.git/HEAD"
    same "$d/index.before" "$r/.git/index"
    listing "$r" > "$d/worktree.after"
    same "$d/worktree.before" "$d/worktree.after"
    printf 'Q1 base=%s proposal=%s\n' "$base" "$commit"
    printf 'Q1 unchanged HEAD-file=%s index=%s worktree-list=%s\n' \
        "$(raw "$d/head.before")" "$(raw "$d/index.before")" "$(raw "$d/worktree.before")"
    if git -C "$r" update-ref refs/heads/kit/upgrade "$commit" "$(zero "$commit")" > "$d/duplicate.log" 2>&1; then
        fail 'second create-only update succeeded'
    fi
    cat "$d/duplicate.log"
    if git -C "$r" merge --ff-only kit/upgrade > "$d/dirty-merge.log" 2>&1; then
        fail 'merge overwrote affected dirty path'
    fi
    cat "$d/dirty-merge.log"
    equal "$base" "$(git -C "$r" rev-parse HEAD)"
    listing "$r" > "$d/worktree.refused"
    same "$d/worktree.before" "$d/worktree.refused"
    cp "$d/known-old" "$r/engine/change.txt"
    cp "$r/application.txt" "$d/user-dirty"
    cp "$r/user.txt" "$d/user-staged"
    staged=$(git -C "$r" rev-parse :user.txt)
    git -C "$r" merge --ff-only kit/upgrade
    [ ! -e "$r/engine/retire.txt" ] || fail 'retired file survived'
    same "$d/change" "$r/engine/change.txt"
    same "$d/add" "$r/engine/add.txt"
    same "$d/user-dirty" "$r/application.txt"
    same "$d/user-staged" "$r/user.txt"
    equal "$staged" "$(git -C "$r" rev-parse :user.txt)"
    git -C "$r" diff --cached --name-only > "$d/staged-paths"
    equal user.txt "$(cat "$d/staged-paths")"
    git -C "$r" stash push -u -m 'M2 user work'
    git -C "$r" revert --no-edit "$commit"
    equal "$base_tree" "$(git -C "$r" rev-parse 'HEAD^{tree}')"
    [ -f "$r/engine/retire.txt" ] || fail 'revert did not restore retired path'
    [ ! -e "$r/engine/add.txt" ] || fail 'revert did not remove added path'
    git -C "$r" stash pop --index
    same "$d/user-dirty" "$r/application.txt"
    same "$d/user-staged" "$r/user.txt"
    equal "$staged" "$(git -C "$r" rev-parse :user.txt)"
    printf 'Q1 restored-tree=%s staged-user=%s dirty-user=%s\n' "$base_tree" "$staged" "$(raw "$r/application.txt")"
)

q2() (
    d=$run/q2
    mkdir "$d"
    printf 'payload line one\npayload line two\n' > "$d/lf"
    printf 'payload line one\r\npayload line two\r\n' > "$d/crlf"
    lf=$(raw "$d/lf")
    crlf=$(raw "$d/crlf")
    printf 'Q2 payload LF=%s CRLF=%s\n' "$lf" "$crlf"
    for mode in true input; do
        r=$d/local-$mode
        init "$r"
        cp "$d/crlf" "$r/probe.txt"
        git -C "$r" config core.autocrlf "$mode"
        git -C "$r" add -- probe.txt > "$d/local-$mode.log" 2>&1
        b=$(git -C "$r" rev-parse :probe.txt)
        cat "$d/local-$mode.log"
        if [ "$b" = "$lf" ]; then
            printf 'Q2 local core.autocrlf=%s LIVE blob=%s\n' "$mode" "$b"
        else
            printf 'Q2 local core.autocrlf=%s VOID-HERE blob=%s (CRLF add not normalized)\n' "$mode" "$b"
        fi
        r=$d/command-$mode
        init "$r"
        cp "$d/crlf" "$r/probe.txt"
        git -C "$r" -c core.autocrlf="$mode" add -- probe.txt
        b=$(git -C "$r" rev-parse :probe.txt)
        printf 'Q2 command core.autocrlf=%s probe blob=%s expected=%s\n' "$mode" "$b" "$lf"
        [ "$b" = "$lf" ] || exit 3
        # Each arm carries the same live -c setting on every measured command.
        for attrs in none protected; do
            r=$d/$mode-$attrs
            init "$r"
            printf 'baseline\n' > "$r/readme.txt"
            base_commit "$r"
            idx=$d/$mode-$attrs.index
            GIT_INDEX_FILE=$idx git -C "$r" -c core.autocrlf="$mode" read-tree HEAD
            for name in lf crlf; do
                b=$(git -C "$r" -c core.autocrlf="$mode" hash-object -w --no-filters -- "$d/$name")
                equal "$b" "$(raw "$d/$name")"
                GIT_INDEX_FILE=$idx git -C "$r" -c core.autocrlf="$mode" update-index --add --cacheinfo "100644,$b,$name.txt"
            done
            if [ "$attrs" = protected ]; then
                printf '.gitattributes -text\nlf.txt -text\ncrlf.txt -text\n' > "$d/attributes"
                b=$(git -C "$r" -c core.autocrlf="$mode" hash-object -w --no-filters -- "$d/attributes")
                GIT_INDEX_FILE=$idx git -C "$r" -c core.autocrlf="$mode" update-index --add --cacheinfo "100644,$b,.gitattributes"
            fi
            tree=$(GIT_INDEX_FILE=$idx git -C "$r" -c core.autocrlf="$mode" write-tree)
            c=$(git -C "$r" -c core.autocrlf="$mode" commit-tree "$tree" -p HEAD -m 'line-ending proposal')
            equal "$lf" "$(git -C "$r" rev-parse "$c:lf.txt")"
            equal "$crlf" "$(git -C "$r" rev-parse "$c:crlf.txt")"
            git -C "$r" update-ref refs/heads/kit/eol "$c" "$(zero "$c")"
            git -C "$r" -c core.autocrlf="$mode" merge --ff-only kit/eol
            printf 'Q2 %s/%s tree=%s merged LF=%s CRLF=%s\n' "$mode" "$attrs" "$tree" "$(raw "$r/lf.txt")" "$(raw "$r/crlf.txt")"
            if [ "$attrs" = protected ]; then
                same "$d/lf" "$r/lf.txt"
                same "$d/crlf" "$r/crlf.txt"
                same "$d/attributes" "$r/.gitattributes"
                printf 'Q2 %s attributes merged=%s\n' "$mode" "$(raw "$r/.gitattributes")"
            fi
            rm "$r/lf.txt" "$r/crlf.txt"
            git -C "$r" -c core.autocrlf="$mode" checkout HEAD -- lf.txt crlf.txt
            printf 'Q2 %s/%s checkout LF=%s CRLF=%s\n' "$mode" "$attrs" "$(raw "$r/lf.txt")" "$(raw "$r/crlf.txt")"
            if [ "$attrs" = protected ]; then
                rm "$r/.gitattributes"
                git -C "$r" -c core.autocrlf="$mode" checkout HEAD -- .gitattributes
                same "$d/lf" "$r/lf.txt"
                same "$d/crlf" "$r/crlf.txt"
                same "$d/attributes" "$r/.gitattributes"
                printf 'Q2 %s attributes checkout=%s\n' "$mode" "$(raw "$r/.gitattributes")"
            elif [ "$mode" = true ]; then
                if cmp -s "$d/lf" "$r/lf.txt"; then
                    fail 'live autocrlf=true did not produce expected LF checkout conversion'
                fi
                printf '%s\n' 'Q2 required mitigation: effective per-payload -text attributes at landing/checkout'
            fi
        done
    done
)

q3() (
    command -v gpg >/dev/null 2>&1 || exit 4
    d=$run/q3
    mkdir "$d"
    # Short workspace-local name avoids the Unix-domain socket length limit
    # in deep fixture paths. It is still outside /tmp and uses no real keys.
    GNUPGHOME=$(mktemp -d "$workspace/gXXXXXX")
    export GNUPGHOME
    # Only this disposable keyring is used; never the user's keys or agent.
    trap 'if command -v gpgconf >/dev/null 2>&1; then gpgconf --kill gpg-agent >/dev/null 2>&1 || :; fi; rm -rf "$GNUPGHOME"' 0
    r=$d/no-key
    init "$r"
    printf 'signing probe\n' > "$r/file.txt"
    git -C "$r" add -- file.txt
    tree=$(git -C "$r" write-tree)
    git -C "$r" config commit.gpgsign true
    if git -C "$r" commit -m 'local config probe' > "$d/local.log" 2>&1; then
        printf '%s\n' 'Q3 local commit.gpgsign=true VOID-HERE (unsigned porcelain commit succeeded without key)'
    else
        printf '%s\n' 'Q3 local commit.gpgsign=true refusal (see signing diagnostic below)'
    fi
    cat "$d/local.log"
    # No configured key + empty keyring: a live setting must attempt signing.
    if git -C "$r" -c commit.gpgsign=true commit --allow-empty -m 'command config probe' > "$d/no-key-porcelain.log" 2>&1; then
        cat "$d/no-key-porcelain.log"
        exit 3
    fi
    cat "$d/no-key-porcelain.log"
    grep -E 'gpg failed to sign|failed to sign the data' "$d/no-key-porcelain.log" >/dev/null || exit 3
    if git -C "$r" -c commit.gpgsign=true commit-tree "$tree" -m 'no-key plumbing' > "$d/no-key.oid" 2> "$d/no-key-plumbing.log"; then
        c=$(cat "$d/no-key.oid")
        git -C "$r" cat-file commit "$c" > "$d/no-key.commit"
        if grep '^gpgsig ' "$d/no-key.commit" >/dev/null; then
            printf 'Q3 no-key commit-tree SIGNED commit=%s\n' "$c"
        else
            printf 'Q3 no-key commit-tree UNSIGNED commit=%s\n' "$c"
        fi
    else
        printf '%s\n' 'Q3 no-key commit-tree FAILED'
        cat "$d/no-key-plumbing.log"
    fi
    if ! gpg --batch --pinentry-mode loopback --passphrase '' --quick-generate-key \
        'M2 Throwaway <m2-spike@example.invalid>' rsa2048 sign 0 > "$d/keygen.log" 2>&1; then
        cat "$d/keygen.log"
        exit 4
    fi
    key=$(gpg --batch --with-colons --list-secret-keys 2> "$d/keylist.log" | awk -F: '$1 == "fpr" {print $10; exit}')
    [ -n "$key" ] || exit 4
    if git -C "$r" -c commit.gpgsign=true -c user.signingkey=M2-SPIKE-NONEXISTENT-KEY \
        commit --allow-empty -m 'invalid key control' > "$d/bad-key.log" 2>&1; then
        cat "$d/bad-key.log"
        exit 3
    fi
    cat "$d/bad-key.log"
    grep -F 'M2-SPIKE-NONEXISTENT-KEY' "$d/bad-key.log" >/dev/null || exit 3
    grep -E 'gpg failed to sign|failed to sign the data' "$d/bad-key.log" >/dev/null || exit 3
    # Fingerprint need not be published: equality with the selected disposable
    # key is checked against VALIDSIG, demonstrating user.signingkey is live.
    git -C "$r" -c commit.gpgsign=true -c user.signingkey="$key" commit --allow-empty -m 'signed porcelain control' > "$d/key-porcelain.log" 2>&1
    signed=$(git -C "$r" rev-parse HEAD)
    git -C "$r" verify-commit --raw "$signed" > "$d/key-verify.log" 2>&1
    grep -F "[GNUPG:] VALIDSIG $key " "$d/key-verify.log" >/dev/null || exit 3
    printf 'Q3 command commit.gpgsign=true and user.signingkey LIVE; porcelain signature verified commit=%s\n' "$signed"
    if git -C "$r" -c commit.gpgsign=true -c user.signingkey="$key" commit-tree "$tree" -m 'key plumbing' > "$d/key.oid" 2> "$d/key-plumbing.log"; then
        c=$(cat "$d/key.oid")
        git -C "$r" cat-file commit "$c" > "$d/key.commit"
        if grep '^gpgsig ' "$d/key.commit" >/dev/null; then
            git -C "$r" verify-commit "$c"
            printf 'Q3 with-key commit-tree SIGNED commit=%s\n' "$c"
        else
            printf 'Q3 with-key commit-tree UNSIGNED commit=%s\n' "$c"
        fi
    else
        printf '%s\n' 'Q3 with-key commit-tree FAILED'
        cat "$d/key-plumbing.log"
    fi
    # Explicit signing is the mitigation control, not the measured default.
    c=$(git -C "$r" -c commit.gpgsign=true -c user.signingkey="$key" commit-tree -S "$tree" -m 'explicit signed plumbing')
    git -C "$r" verify-commit --raw "$c" > "$d/explicit-verify.log" 2>&1
    grep -F "[GNUPG:] VALIDSIG $key " "$d/explicit-verify.log" >/dev/null || exit 3
    printf 'Q3 explicit commit-tree -S signature VERIFIED commit=%s\n' "$c"
    printf '%s\n' 'Q3 GitHub signed-commit ruleset: UNVERIFIED (offline local spike)'
)

q4() (
    command -v python3 >/dev/null 2>&1 || exit 4
    command -v bash >/dev/null 2>&1 || exit 4
    command -v jq >/dev/null 2>&1 || exit 4
    d=$run/q4
    mkdir "$d"
    # Start from the committed product, as in clean-export conformance runs.
    # Host-injected contributor surfaces and other scratch data are not release
    # inputs. No product Git metadata is written by archive/rev-parse.
    mkdir "$d/source-export"
    git -C "$product" archive --format=tar HEAD > "$d/source.tar"
    tar -xf "$d/source.tar" -C "$d/source-export"
    printf 'Q4 source-commit=%s\n' "$(git -C "$product" rev-parse HEAD)"
    # Reuse the fixture's actual reseal mechanism. Python only constructs the
    # existing test data; all proposal construction below is POSIX sh + Git.
    python3 -I - "$d/source-export" "$d" <<'PY'
import importlib.util
from pathlib import Path
import shutil
import sys
sys.dont_write_bytecode = True
root, scratch = map(Path, sys.argv[1:])
spec = importlib.util.spec_from_file_location("sets", root / "tests/conformance/test_installer_sets.py")
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)
def source(name):
    out = scratch / name
    shutil.copytree(root, out, ignore=shutil.ignore_patterns(".git", "__pycache__", ".m2-spike-scratch"))
    for path in out.rglob("*"):
        if path.is_file():
            path.chmod(0o644)
    return out
old, added = source("added-old"), source("added-new")
fixture.change_payload(added, {fixture.EXTRA: "engine"})
removed = source("removed")
shutil.copytree(added, removed, dirs_exist_ok=True)
fixture.change_payload(removed, removals=(fixture.EXTRA,))
old, new = source("permuted-old"), source("permuted-new")
old_added = {".000-fixture/old.txt": "engine", ".github/aaa-fixture/old.txt": "engine"}
new_added = {".001-fixture/new.txt": "engine", ".github/aab-fixture/new.txt": "engine"}
fixture.change_payload(old, old_added, permute=lambda rows: list(reversed(rows)))
fixture.change_payload(new, {**old_added, **new_added}, permute=lambda rows: rows[17:] + rows[:17])
PY
    for scenario in added permuted; do
        old=$d/$scenario-old
        new=$d/$scenario-new
        for src in "$old" "$new"; do
            python3 -I "$src/.github/scripts/check-product.py"
        done
        r=$d/$scenario-adopter
        init "$r"
        SCAFFOLD_SOURCE_DIR=$old bash "$old/.github/scripts/scaffold-install.sh" --apply "$r" > "$d/$scenario-install.log" 2>&1
        base_commit "$r"
        listing "$r" > "$d/$scenario.before"
        # Actual original scenario drops FROM parity after installation.
        if [ "$scenario" = added ]; then
            rm "$old/.github/distribution/source-parity.v1.json"
        fi
        idx=$d/$scenario.index
        GIT_INDEX_FILE=$idx git -C "$r" read-tree HEAD
        tab=$(printf '\t')
        # shellcheck disable=SC2034 # digest is consumed positionally from the manifest record format; this subcase compares names and kinds only.
        while IFS="$tab" read -r name kind digest; do
            case "$name" in ''|'#'*) continue ;; esac
            if ! git -C "$r" cat-file -e "HEAD:$name" 2>/dev/null; then
                equal engine "$kind"
                put "$r" "$idx" "$new/.github/distribution/payload/$name" "$name"
            else
                # These scenarios must contain additions only. Never claim
                # this bounded loop implements general preservation semantics.
                equal "$(git -C "$r" rev-parse "HEAD:$name")" "$(raw "$new/.github/distribution/payload/$name")"
            fi
        done < "$new/.github/distribution/payload.v1.tsv"
        c=$(publish "$r" "$idx")
        tree_listing "$r" "$c" > "$d/$scenario.proposal"
        tx=$d/$scenario-transaction
        SCAFFOLD_SOURCE_DIR=$new bash "$new/.github/scripts/scaffold-install.sh" --upgrade --old-source "$old" --transaction "$tx" --apply "$r" > "$d/$scenario-upgrade.log" 2>&1
        listing "$r" > "$d/$scenario.engine"
        diff -u "$d/$scenario.engine" "$d/$scenario.proposal"
        printf 'Q4 %s files=%s proposal-tree=%s engine-list=%s proposal-list=%s\n' "$scenario" \
            "$(wc -l < "$d/$scenario.engine" | tr -d ' ')" "$(git -C "$r" rev-parse "$c^{tree}")" \
            "$(raw "$d/$scenario.engine")" "$(raw "$d/$scenario.proposal")"
        cat "$d/$scenario.engine"
        SCAFFOLD_SOURCE_DIR=$new bash "$new/.github/scripts/scaffold-install.sh" --rollback --transaction "$tx" --apply "$r" > "$d/$scenario-rollback.log" 2>&1
        listing "$r" > "$d/$scenario.rollback"
        same "$d/$scenario.before" "$d/$scenario.rollback"
    done
    # The first fixture also asserts v1 deletion REFUSAL, not successful delete.
    old=$d/added-new
    new=$d/removed
    python3 -I "$new/.github/scripts/check-product.py"
    r=$d/deletion-adopter
    init "$r"
    SCAFFOLD_SOURCE_DIR=$old bash "$old/.github/scripts/scaffold-init.sh" --apply "$r" > "$d/deletion-install.log" 2>&1
    listing "$r" > "$d/deletion.before"
    rm "$old/.github/distribution/source-parity.v1.json"
    for mode in --dry-run --apply; do
        tx=$d/deletion-transaction
        if SCAFFOLD_SOURCE_DIR=$new bash "$new/.github/scripts/scaffold-install.sh" --upgrade --old-source "$old" --transaction "$tx" "$mode" "$r" > "$d/deletion-$mode.log" 2>&1; then
            fail 'v1 deletion unexpectedly succeeded'
        fi
        grep -F "deletions are not supported in v1; the source's manifest retires a path" "$d/deletion-$mode.log"
        grep -F 'zz-fixture/nested/engine.txt' "$d/deletion-$mode.log"
        listing "$r" > "$d/deletion.after"
        same "$d/deletion.before" "$d/deletion.after"
        [ ! -e "$tx" ] || fail 'refused deletion created transaction'
    done
)

# Execute each question as a new shell process so errexit is not disabled by
# an enclosing `if function`/`function || ...` (a POSIX shell testing pitfall).
# Reuse only these script-owned function definitions in each fresh shell.
# No eval of environment, logs, Git content or product files is performed.
sed -n '/^fail()/,/^# Execute each question/{ /^# Execute each question/!p; }' \
    "$product/docs/spikes/m2-git-native/spike.sh" > "$run/functions.sh"
overall=0
for question in q1 q2 q3 q4; do
    if (export product run workspace; sh -eu -c '. "$run/functions.sh"; "$1"' sh "$question") > "$run/$question.log" 2>&1; then
        code=0
    else
        code=$?
    fi
    cat "$run/$question.log"
    label=$(printf '%s' "$question" | tr '[:lower:]' '[:upper:]')
    case "$code" in
        0)
            if [ "$question" = q2 ]; then
                printf '%s\n' 'Q2 PASS with required attributes (live -c controls; repository-local arm may be VOID-HERE)'
            else
                printf '%s PASS (bounded local observations; see subcase limits)\n' "$label"
            fi ;;
        3) printf '%s VOID-HERE (behavioral configuration control failed)\n' "$label"; overall=1 ;;
        4) printf '%s UNVERIFIED (required dependency or signing key unavailable)\n' "$label"; overall=1 ;;
        *) printf '%s FAIL (exit %s; inspect retained question log)\n' "$label" "$code"; overall=1 ;;
    esac
done
printf '%s\n' 'Q5 UNVERIFIED-HERE (run unchanged on macOS and Windows Git Bash)'
printf '%s\n' 'GitHub signed-commit ruleset UNVERIFIED (no network or remote writes)'
printf 'Private logs and synthetic repos retained in: %s\n' "$run"
exit "$overall"
