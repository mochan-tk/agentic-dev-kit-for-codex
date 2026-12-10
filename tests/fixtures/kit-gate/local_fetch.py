"""Pass Git through, substituting an owned file transport only for the CI HTTPS fetch."""
import os
from pathlib import Path
import sys


args = sys.argv[1:]
if "fetch" in args:
    if "origin" not in args or "fixture-token" in repr(args):
        sys.exit("fixture expected credential-free fetch arguments and the verified origin")
    if os.environ.pop("GIT_CONFIG_KEY_0", "") != "http.https://github.com/.extraheader":
        sys.exit("fixture expected a process-scoped HTTPS credential")
    if not os.environ.pop("GIT_CONFIG_VALUE_0", "").startswith("AUTHORIZATION: basic "):
        sys.exit("fixture expected an Authorization header")
    os.environ.pop("GIT_CONFIG_COUNT", None)
    args[args.index("origin")] = Path(os.environ["FIXTURE_GIT_ORIGIN"]).as_uri()
    Path(os.environ["FIXTURE_FETCHED"]).write_text("served PR ref\n")
os.execv(os.environ["FIXTURE_REAL_GIT"], ["git", *args])
