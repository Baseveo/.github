"""Policy tests with synthetic, deterministic inputs."""

import unittest
from unittest.mock import patch
import subprocess

import qualification as policy


def manifest(channel="platform", version="v1.2.3"):
    checks, artifacts = policy.required(channel, version)
    return {
        "schema": policy.NAMESPACE, "channel": channel, "version": version,
        "issued": 2000000, "expires": 2003600,
        "candidate": version + "-rc.1" if channel == "platform" and "-" not in version else version,
        "commits": {repo: "a" * 40 for repo in policy.REPOSITORIES[channel]},
        "artifacts": {name: "b" * 64 for name in artifacts},
        "checks": {name: {"result": "success", "sha256": "c" * 64, "completed": 1999999,
                          "metrics": policy.measurements(name)} for name in checks},
    }


class Authorization(unittest.TestCase):
    def setUp(self):
        self.record = manifest()

    def validate(self):
        policy.validate(self.record, "platform", "v1.2.3", {"baseveo-auth": "a" * 40}, 2000001)

    def test_platform_is_independent_of_hosted_operations(self):
        self.validate()
        self.assertNotIn("baseveo-cloud", policy.PLATFORM)

    def test_candidate_can_generate_its_own_final_evidence(self):
        preview = manifest("platform", "v1.2.3-rc.1")
        policy.validate(preview, "platform", preview["version"], preview["commits"], 2000001)
        self.assertNotIn("ssr", preview["checks"])

    def test_candidate_requires_security_review(self):
        preview = manifest("platform", "v1.2.3-rc.1")
        del preview["checks"]["functions-review"]
        with self.assertRaisesRegex(ValueError, "functions-review"):
            policy.validate(preview, "platform", preview["version"], preview["commits"], 2000001)

    def test_missing_ssr_fails_with_functions_passing(self):
        del self.record["checks"]["ssr"]
        with self.assertRaisesRegex(ValueError, "missing check: ssr"):
            self.validate()

    def test_skipped_functions_fail_with_ssr_passing(self):
        self.record["checks"]["functions"]["result"] = "skipped"
        with self.assertRaisesRegex(ValueError, "functions"):
            self.validate()

    def test_reject_stale_report_even_with_fresh_approval(self):
        self.record["checks"]["restore"]["completed"] = 1
        with self.assertRaisesRegex(ValueError, "evidence date"):
            self.validate()

    def test_reject_expired_approval(self):
        self.record["expires"] = 2000001
        with self.assertRaisesRegex(ValueError, "expired"):
            self.validate()

    def test_reject_excessive_validity(self):
        self.record["expires"] = 2100000
        with self.assertRaisesRegex(ValueError, "overlong"):
            self.validate()

    def test_reject_replayed_version(self):
        self.record["version"] = "v1.2.2"
        with self.assertRaisesRegex(ValueError, "version"):
            self.validate()

    def test_reject_different_source(self):
        self.record["commits"]["baseveo-auth"] = "d" * 40
        with self.assertRaisesRegex(ValueError, "revision"):
            self.validate()

    def test_reject_missing_infra(self):
        del self.record["commits"]["baseveo-infra"]
        with self.assertRaisesRegex(ValueError, "baseveo-infra"):
            self.validate()

    def test_reject_swapped_candidate(self):
        self.record["candidate"] = "v1.2.2-rc.1"
        with self.assertRaisesRegex(ValueError, "candidate"):
            self.validate()

    def test_reject_incomplete_artifact_set(self):
        del self.record["artifacts"]["ssr"]
        with self.assertRaisesRegex(ValueError, "missing artifact"):
            self.validate()

    def test_reject_passing_report_above_security_limit(self):
        self.record["checks"]["security"]["metrics"]["high"] = 1
        with self.assertRaisesRegex(ValueError, "security.high"):
            self.validate()

    def test_reject_short_endurance(self):
        self.record["checks"]["endurance-24h"]["metrics"]["seconds"] = 86399
        with self.assertRaisesRegex(ValueError, "below minimum"):
            self.validate()

    def test_reject_missing_threshold_measurement(self):
        del self.record["checks"]["ssr"]["metrics"]["p99_us"]
        with self.assertRaisesRegex(ValueError, "p99_us"):
            self.validate()

    def test_reject_error_rate_at_one_per_thousand(self):
        self.record["checks"]["functions"]["metrics"]["internal_errors_ppm"] = 1000
        with self.assertRaisesRegex(ValueError, "internal_errors_ppm"):
            self.validate()

    def test_reject_json_key_shadowing(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            policy.unique([("ssr", "failed"), ("ssr", "success")])

    def test_reject_path_as_version(self):
        with self.assertRaisesRegex(ValueError, "unsupported"):
            policy.required("sdk", "v1.2.3/../v1.2.2")

    @patch("qualification.subprocess.run", return_value=subprocess.CompletedProcess([], 1))
    def test_refuse_unavailable_approval_api(self, request):
        with self.assertRaisesRegex(ValueError, "unavailable"):
            policy.fetch("platform", "v1.2.3")
        request.assert_called_once()


class EarlyRelease(unittest.TestCase):
    """Versions before 1.0: evidence read from GitHub instead of a signed authorization."""

    def setUp(self):
        self.status = "behind"
        self.pulls = [{"merged_at": "2026-12-23T10:00:00Z", "base": {"ref": "main"}}]
        self.runs = [{"path": path, "conclusion": "success"} for path in sorted(policy.EARLY_WORKFLOWS)]

    def verify(self):
        def read(path):
            if "/compare/" in path:
                return {"status": self.status}
            if path.endswith("/pulls"):
                return self.pulls
            self.assertIn("event=push&branch=main", path)
            return {"total_count": len(self.runs), "workflow_runs": self.runs}
        with patch("qualification.read", read):
            policy.verify_early("baseveo-auth", "a" * 40)

    def test_only_platform_and_sdk_before_1_0(self):
        for channel, version, expected in (
                ("platform", "v0.11.0", True), ("platform", "v0.11.0-rc.1", True), ("sdk", "v0.1.0", True),
                ("platform", "v1.0.0", False), ("platform", "v1.0.0-rc.1", False), ("sdk", "v1.0.0", False),
                ("platform", "v10.0.0", False), ("postgres", "v0.1.0", False)):
            with self.subTest(channel=channel, version=version):
                self.assertEqual(policy.is_early(channel, version), expected)

    def test_accepts_a_merged_commit_with_passing_checks(self):
        self.verify()

    def test_rejects_a_commit_outside_main(self):
        for self.status in ("ahead", "diverged"):
            with self.subTest(status=self.status), self.assertRaisesRegex(ValueError, "not on main"):
                self.verify()

    def test_rejects_a_direct_push(self):
        for self.pulls in ([], [{"merged_at": None, "base": {"ref": "main"}}],
                           [{"merged_at": "2026-12-23T10:00:00Z", "base": {"ref": "other"}}]):
            with self.subTest(pulls=self.pulls), self.assertRaisesRegex(ValueError, "merged pull request"):
                self.verify()

    def test_rejects_a_missing_workflow(self):
        self.runs.pop()
        with self.assertRaisesRegex(ValueError, "no run on main of .*security.yml"):
            self.verify()

    def test_rejects_an_unfinished_or_failed_run(self):
        for conclusion in (None, "failure", "cancelled", "skipped"):
            self.runs.append({"path": ".github/workflows/e2e.yml", "conclusion": conclusion})
            with self.subTest(conclusion=conclusion), self.assertRaisesRegex(ValueError, "e2e.yml did not pass"):
                self.verify()
            self.runs.pop()
