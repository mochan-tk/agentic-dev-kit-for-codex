"""Current release lock generation, standalone pins and bounded reseal drill."""
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


class ReleaseLockTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("release_lock_test", ROOT / ".github/scripts/release-lock.py")
        cls.helper = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.helper)

    def fixture(self):
        temporary = tempfile.TemporaryDirectory(prefix="release-lock-")
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name) / "kit"
        shutil.copytree(ROOT, root, ignore=shutil.ignore_patterns(".git", "__pycache__"))
        return root

    def cli(self, root, script, *args):
        return subprocess.run([sys.executable, "-I", str(root / ".github/scripts" / script), *args],
                              cwd=root, capture_output=True, text=True, timeout=30, umask=0o022)

    def test_generation_is_deterministic_and_checking_is_read_only(self):
        root = self.fixture()
        path = root / self.helper.LOCK
        before = path.read_bytes()
        for _ in range(2):
            result = self.cli(root, "release-lock.py", "--write")
            self.assertEqual(0, result.returncode, result.stdout + result.stderr)
            self.assertEqual(before, path.read_bytes())
        mtime = path.stat().st_mtime_ns
        result = self.cli(root, "release-lock.py")
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual(mtime, path.stat().st_mtime_ns)

    def test_product_rejects_stale_lock_even_with_valid_identifier(self):
        root = self.fixture()
        path = root / self.helper.LOCK
        record = json.loads(path.read_bytes())
        record["digests"][self.helper.ENGINE] = "0" * 64
        record["release"] = self.helper.release(record["digests"])
        path.write_bytes(self.helper.canonical(record))
        result = self.cli(root, "check-product.py")
        self.assertNotEqual(0, result.returncode)
        self.assertIn("release lock is stale", result.stdout)

    def test_canonical_record_change_requires_regeneration(self):
        root = self.fixture()
        record = root / self.helper.RECORDS[0]
        record.write_bytes(record.read_bytes() + b"\n")
        result = self.cli(root, "check-product.py")
        self.assertNotEqual(0, result.returncode)
        self.assertIn("release lock is stale", result.stdout)
        self.assertEqual(0, self.cli(root, "release-lock.py", "--write").returncode)
        result = self.cli(root, "check-product.py")
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)

    def test_missing_malformed_duplicate_and_unsafe_lock_refuse(self):
        for mutation in ("missing", "malformed", "duplicate", "symlink"):
            with self.subTest(mutation=mutation):
                root = self.fixture()
                path = root / self.helper.LOCK
                if mutation == "missing":
                    path.unlink()
                elif mutation == "malformed":
                    path.write_text("{}\n")
                elif mutation == "duplicate":
                    path.write_text(path.read_text().replace('"digests": {', '"digests": {}, "digests": {', 1))
                else:
                    saved = path.with_suffix(".saved")
                    path.rename(saved)
                    path.symlink_to(saved.name)
                for script in ("release-lock.py", "check-product.py", "check-installer.py"):
                    self.assertNotEqual(0, self.cli(root, script).returncode, script)

    def test_each_standalone_occurrence_is_checked_against_lock(self):
        digests = self.helper.load(ROOT)
        engine = digests[self.helper.ENGINE]
        ritual = digests[self.helper.PAYLOAD + ".github/scripts/check-task-ritual.sh"]
        metadata = digests[".github/distribution/adopter-ci/task-ritual.yml"]
        for path, value, occurrence in (
            (".github/scripts/scaffold-init.sh", engine, 0),
            (".github/scripts/scaffold-init.sh", engine, 1),
            (".github/scripts/scaffold-update.sh", engine, 0),
            (".github/scripts/scaffold-update.sh", engine, 1),
            (".github/distribution/adopter-ci/check-adopter-ci.py", metadata, 0),
            (".github/distribution/adopter-ci/check-adopter-ci.py", ritual, 0),
            (".github/distribution/adopter-ci/check-adopter-ci.py", digests[self.helper.PAYLOAD + ".github/workflows/kit-gate.yml"], 0),
            (".github/distribution/adopter-ci/check-adopter-ci.py", digests[self.helper.PAYLOAD + ".github/scripts/check-kit-gate.py"], 0),
        ):
            with self.subTest(path=path, occurrence=occurrence, value=value):
                root = self.fixture()
                target = root / path
                text = target.read_text()
                start = -len(value)
                for _ in range(occurrence + 1):
                    start = text.index(value, start + len(value))
                target.write_text(text[:start] + "0" * 64 + text[start + len(value):])
                result = self.cli(root, "check-product.py")
                self.assertNotEqual(0, result.returncode)
                self.assertIn("embedded release pin differs from lock", result.stdout)

    @staticmethod
    def reseal_engine_records(root, changed):
        """Drill-only reseal of current fields; never touch historical exports."""
        def blob(data):
            return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()

        def visit(value):
            if isinstance(value, dict):
                for key, child in value.items():
                    if key == "target_files":
                        for row in child:
                            if row["path"] in changed:
                                row["sha256"] = hashlib.sha256((root / row["path"]).read_bytes()).hexdigest()
                    elif key in ("export_adaptations", "export_adaptation"):
                        for row in child if isinstance(child, list) else [child]:
                            if row["path"] in changed:
                                data = (root / row["path"]).read_bytes()
                                row["target_sha256"] = hashlib.sha256(data).hexdigest()
                                row["target_blob"] = blob(data)
                    else:
                        visit(child)
            elif isinstance(value, list):
                for child in value:
                    visit(child)

        for name in ("source-parity", "feedback-delivery"):
            path = root / (".github/distribution/" + name + ".v1.json")
            record = json.loads(path.read_bytes())
            visit(record)
            if name == "source-parity":
                record["explicit_update"]["engine_sha256"] = hashlib.sha256(
                    (root / ".github/scripts/scaffold-install.sh").read_bytes()).hexdigest()
            path.write_text(json.dumps(record, indent=2) + "\n")

    def test_one_byte_engine_reseal_changes_no_repository_checker(self):
        root = self.fixture()
        before = {str(path.relative_to(root)): path.read_bytes() for path in root.rglob("*") if path.is_file()}
        engine = root / self.helper.ENGINE
        old = hashlib.sha256(engine.read_bytes()).hexdigest()
        engine.write_bytes(engine.read_bytes() + b"\n")
        new = hashlib.sha256(engine.read_bytes()).hexdigest()
        changed = {self.helper.ENGINE, ".github/scripts/scaffold-init.sh", ".github/scripts/scaffold-update.sh"}
        for name in changed - {self.helper.ENGINE}:
            path = root / name
            text = path.read_text()
            self.assertEqual(2, text.count(old))
            path.write_text(text.replace(old, new))
        self.reseal_engine_records(root, changed)
        result = self.cli(root, "check-product.py")
        self.assertNotEqual(0, result.returncode)
        self.assertIn("release lock is stale", result.stdout)
        result = self.cli(root, "release-lock.py", "--write")
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        for script in ("release-lock.py", "check-product.py", "check-installer.py"):
            result = self.cli(root, script)
            self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        changed |= {self.helper.LOCK, self.helper.PARITY, ".github/distribution/feedback-delivery.v1.json"}
        actual = {name for name, data in before.items() if (root / name).read_bytes() != data}
        self.assertEqual(changed, actual)
        # Imports may leave only disposable bytecode, never another product file.
        added = {str(path.relative_to(root)) for path in root.rglob("*") if path.is_file()} - set(before)
        self.assertTrue(all("__pycache__" in Path(path).parts for path in added))


if __name__ == "__main__":
    unittest.main()
