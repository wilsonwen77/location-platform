import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


PLATFORM_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PLATFORM_ROOT))

from scripts.evidence_output import EvidencePublishError, publish_evidence_text  # noqa: E402


class EvidenceOutputTests(unittest.TestCase):
    MIGRATED_SCRIPTS = (
        "tests/integration/geometry/verify_geometry_db.py",
        "tests/integration/observations/verify_observations_db.py",
        "tests/integration/positioning/verify_positioning_db.py",
        "tests/integration/safety/verify_safety_db.py",
        "tests/integration/safety/verify_safety_http_db.py",
        "tests/integration/assets/verify_assets_db.py",
        "tests/integration/assets/verify_assets_http.py",
        "tests/integration/auth/verify_auth_db.py",
        "tests/integration/auth/verify_auth_http.py",
        "tests/integration/auth/verify_auth_session.py",
        "tests/integration/bindings/verify_bindings_db.py",
        "tests/integration/bindings/verify_bindings_http_db.py",
        "tests/integration/devices/verify_devices_db.py",
        "tests/integration/errcode/verify_errcode_http_db.py",
        "tests/integration/ingestion/verify_ingestion_http_db.py",
        "tests/integration/positioning/verify_positioning_http_db.py",
        "tests/integration/worker/verify_worker_positioning_db.py",
        "scripts/verify-auth.py",
        "scripts/verify-database.py",
    )

    def test_default_run_does_not_create_evidence(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "qf" / "evidence"
            target = root / "TASK" / "commands" / "summary.txt"

            published = publish_evidence_text(target, "new result", evidence_root=root, argv=[])

            self.assertFalse(published)
            self.assertFalse(target.exists())

    def test_default_run_does_not_overwrite_existing_evidence(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "qf" / "evidence"
            target = root / "TASK" / "commands" / "summary.txt"
            target.parent.mkdir(parents=True)
            target.write_text("accepted result", encoding="utf-8")

            published = publish_evidence_text(target, "new result", evidence_root=root, argv=[])

            self.assertFalse(published)
            self.assertEqual(target.read_text(encoding="utf-8"), "accepted result")

    def test_explicit_publish_writes_atomically_inside_evidence_root(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "qf" / "evidence"
            target = root / "TASK" / "commands" / "summary.txt"

            published = publish_evidence_text(
                target,
                "verified result",
                evidence_root=root,
                argv=["--publish-evidence"],
            )

            self.assertTrue(published)
            self.assertEqual(target.read_text(encoding="utf-8"), "verified result")
            self.assertEqual(list(target.parent.glob(".summary.txt.*.tmp")), [])

    def test_existing_evidence_needs_a_second_explicit_replace_flag(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "qf" / "evidence"
            target = root / "TASK" / "commands" / "summary.txt"
            target.parent.mkdir(parents=True)
            target.write_text("accepted result", encoding="utf-8")

            with self.assertRaises(EvidencePublishError):
                publish_evidence_text(
                    target,
                    "replacement",
                    evidence_root=root,
                    argv=["--publish-evidence"],
                )

            self.assertEqual(target.read_text(encoding="utf-8"), "accepted result")

    def test_concurrent_new_evidence_is_not_overwritten_without_replace_flag(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "qf" / "evidence"
            target = root / "TASK" / "commands" / "summary.txt"

            def simulate_competing_publisher(_temporary, destination):
                Path(destination).write_text("concurrent accepted result", encoding="utf-8")
                raise FileExistsError("simulated publication race")

            with patch.object(os, "link", side_effect=simulate_competing_publisher):
                with self.assertRaises(EvidencePublishError):
                    publish_evidence_text(
                        target,
                        "must not overwrite",
                        evidence_root=root,
                        argv=["--publish-evidence"],
                    )

            self.assertEqual(target.read_text(encoding="utf-8"), "concurrent accepted result")
            self.assertEqual(list(target.parent.glob(".summary.txt.*.tmp")), [])

    def test_existing_evidence_can_be_replaced_only_with_both_flags(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "qf" / "evidence"
            target = root / "TASK" / "commands" / "summary.txt"
            target.parent.mkdir(parents=True)
            target.write_text("accepted result", encoding="utf-8")

            published = publish_evidence_text(
                target,
                "reviewed replacement",
                evidence_root=root,
                argv=["--publish-evidence", "--replace-evidence"],
            )

            self.assertTrue(published)
            self.assertEqual(target.read_text(encoding="utf-8"), "reviewed replacement")

    def test_legacy_no_summary_write_wins_over_publish(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "qf" / "evidence"
            target = root / "TASK" / "commands" / "summary.txt"

            published = publish_evidence_text(
                target,
                "must not write",
                evidence_root=root,
                argv=["--publish-evidence", "--no-summary-write"],
            )

            self.assertFalse(published)
            self.assertFalse(target.exists())

    def test_target_outside_evidence_root_is_blocked(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            root = base / "qf" / "evidence"
            target = base / "escaped.txt"

            with self.assertRaises(EvidencePublishError):
                publish_evidence_text(
                    target,
                    "blocked",
                    evidence_root=root,
                    argv=["--publish-evidence"],
                )

            self.assertFalse(target.exists())

    def test_invalid_evidence_root_dependency_fails_closed(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "evidence-as-file"
            root.write_text("not a directory", encoding="utf-8")
            target = root / "TASK" / "summary.txt"

            with self.assertRaises(EvidencePublishError):
                publish_evidence_text(
                    target,
                    "blocked",
                    evidence_root=root,
                    argv=["--publish-evidence"],
                )

            self.assertEqual(root.read_text(encoding="utf-8"), "not a directory")

    def test_replace_failure_keeps_previous_evidence_and_cleans_temp(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "qf" / "evidence"
            target = root / "TASK" / "commands" / "summary.txt"
            target.parent.mkdir(parents=True)
            target.write_text("accepted result", encoding="utf-8")

            with patch.object(os, "replace", side_effect=OSError("simulated replace failure")):
                with self.assertRaises(EvidencePublishError):
                    publish_evidence_text(
                        target,
                        "partial result",
                        evidence_root=root,
                        argv=["--publish-evidence", "--replace-evidence"],
                    )

            self.assertEqual(target.read_text(encoding="utf-8"), "accepted result")
            self.assertEqual(list(target.parent.glob(".summary.txt.*.tmp")), [])

    def test_migrated_integration_scripts_use_only_the_shared_writer(self):
        for relative_path in self.MIGRATED_SCRIPTS:
            with self.subTest(script=relative_path):
                source = (PLATFORM_ROOT / relative_path).read_text(encoding="utf-8")
                self.assertIn("from scripts.evidence_output import", source)
                self.assertIn("publish_evidence_text(", source)
                self.assertNotIn("out_f.write_text(", source)

    def test_repository_has_no_direct_summary_writer_bypass(self):
        direct_write = re.compile(r"(?:out_f|summary_path)\.write_text\(")
        violations = []
        search_roots = (PLATFORM_ROOT / "tests" / "integration", PLATFORM_ROOT / "scripts")

        for search_root in search_roots:
            for script in search_root.rglob("*.py"):
                source = script.read_text(encoding="utf-8")
                if direct_write.search(source):
                    violations.append(str(script.relative_to(PLATFORM_ROOT)))

        self.assertEqual(violations, [], "direct evidence writers bypass shared protection")


if __name__ == "__main__":
    unittest.main()
