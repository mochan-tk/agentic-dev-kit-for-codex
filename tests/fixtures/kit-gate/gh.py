"""GET-only GitHub transport for installed gate dogfood tests."""
import json
import os
from pathlib import Path
import subprocess
import sys


args = sys.argv[1:]
if args[:1] != ["api"] or any(a in args for a in ("-f", "-F", "--field", "--raw-field", "--input")):
    sys.exit("only GET requests are supported")
if "--method" in args and args[args.index("--method") + 1] != "GET":
    sys.exit("only GET requests are supported")
endpoint = next(a for a in args if a.startswith("repos/")).replace("{owner}/{repo}", "fixture/adopter")
with Path(os.environ["FIXTURE_CALLS"]).open("a") as calls:
    calls.write(endpoint + "\n")
responses = json.loads(Path(os.environ["FIXTURE_RESPONSES"]).read_text())
if endpoint not in responses:
    sys.exit("unavailable fixture endpoint " + endpoint)
value = responses[endpoint]
if "--include" in args:
    print("HTTP/2 200 OK\ncontent-type: application/json\n")
if "--slurp" in args:
    value = [value]
if "--jq" in args:
    sys.exit(subprocess.run(["jq", "-r", args[args.index("--jq") + 1]],
                            input=json.dumps(value), text=True).returncode)
print(json.dumps(value))
