"""Local integration suite. No network, release credentials or shared Git repositories."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

import qualification as policy
import prepare_qualification
from test_qualification import manifest

SCRIPT = Path(__file__).with_name("qualification.py").resolve()


class Release(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        cls.root = Path(temporary.name)
        cls.env = {"PATH": f"{cls.root}:/usr/bin:/bin", "HOME": str(cls.root),
                   "GITHUB_OUTPUT": str(cls.root / "output"),
                   "GITHUB_EVENT_PATH": str(cls.root / "event"), "GITHUB_REF_PROTECTED": "true"}
        (cls.root / "event").write_text(json.dumps({"created": True, "deleted": False, "forced": False}))
        for role in ("qualification", "review"):
            key = cls.root / role
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", key], check=True)
            cls.env[f"BASEVEO_{role.upper()}_KEY"] = " ".join(key.with_suffix(".pub").read_text().split()[:2])
        fake = cls.root / "gh"
        fake.write_text("""#!/bin/bash
set -eu
case "$*" in
  *cloud*) exit 42 ;;
  *'repos/Baseveo/.github/contents/'*) cat "$HOME/envelope" ;;
  *'/compare/main...'*) echo '{"status":"identical"}' ;;
  *'/pulls') echo '[{"merged_at":"2026-12-23T10:00:00Z","base":{"ref":"main"}}]' ;;
  *'/actions/runs?'*) printf '{"total_count":2,"workflow_runs":[{"path":".github/workflows/check.yml","conclusion":"%s"},{"path":".github/workflows/security.yml","conclusion":"success"}]}' "${CI_RESULT:-success}" ;;
  *'/check-runs?'*) printf 'check\\tcompleted\\t%s\\n' "${CI_RESULT:-success}" ;;
  *) exit 43 ;;
esac
""")
        fake.chmod(0o700)

    def setUp(self):
        self.record = manifest()
        self.environment = dict(self.env)

    def sign(self):
        now = int(time.time())
        self.record.update(issued=now, expires=now + 600)
        for check in self.record["checks"].values():
            check["completed"] = now
        payload = json.dumps(self.record)
        envelope = {"payload": payload}
        for role in ("qualification", "review"):
            envelope[role] = subprocess.run(
                ["ssh-keygen", "-Y", "sign", "-n", policy.NAMESPACE, "-f", self.root / role],
                text=True, input=payload, capture_output=True, check=True).stdout
        (self.root / "envelope").write_text(json.dumps(envelope))

    def verify(self, *args):
        channel = self.record["channel"]
        version = self.record["version"]
        repo = sorted(self.record["commits"])[0]
        ref = "refs/heads/main" if channel in ("go", "postgres") else "refs/tags/" + version
        env = dict(self.environment, GITHUB_REF=ref, GITHUB_SHA="a" * 40, GITHUB_REPOSITORY="Baseveo/" + repo)
        return subprocess.run([sys.executable, "-I", SCRIPT, *args, "--", channel, version],
                              capture_output=True, text=True, env=env)

    def test_all_channels_independent_of_cloud(self):
        for channel in policy.REPOSITORIES:
            with self.subTest(channel=channel):
                self.record = manifest(channel)
                self.sign()
                result = self.verify()
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_prepare_binds_each_report_to_the_same_build(self):
        subject = {name: self.record[name] for name in
                   ("channel", "version", "candidate", "commits", "artifacts")}
        reports = self.root / "reports"
        reports.mkdir()
        for name, check in self.record["checks"].items():
            report = dict(name=name, subject=subject, result="success",
                          metrics=check["metrics"], completed=check["completed"])
            (reports / (name + ".json")).write_text(json.dumps(report))
        record = prepare_qualification.prepare(subject, reports, self.record["issued"])
        self.assertEqual(record["checks"]["ssr"]["sha256"], policy.sha256(reports / "ssr.json"))
        path = reports / "ssr.json"
        report = json.loads(path.read_text())
        report["subject"]["artifacts"]["sdk"] = "9" * 64
        path.write_text(json.dumps(report))
        with self.assertRaisesRegex(ValueError, "different control or build"):
            prepare_qualification.prepare(subject, reports, self.record["issued"])

    def test_wrap_accepts_two_detached_signatures(self):
        self.sign()
        envelope = json.loads((self.root / "envelope").read_text())
        with unittest.mock.patch.dict("os.environ", self.environment):
            payload = envelope.pop("payload")
            wrapped = prepare_qualification.wrap(payload, envelope, int(time.time()))
        self.assertEqual(wrapped["payload"], payload)

    def test_changed_signed_payload(self):
        self.sign()
        path = self.root / "envelope"
        path.write_text(path.read_text().replace("v1.2.3", "v1.2.4"))
        self.assertIn("invalid qualification signature", self.verify().stderr)

    def test_same_key_cannot_supply_both_approvals(self):
        self.sign()
        self.environment["BASEVEO_REVIEW_KEY"] = self.env["BASEVEO_QUALIFICATION_KEY"]
        self.assertIn("different keys", self.verify().stderr)

    def test_unprotected_tag(self):
        self.sign()
        self.environment["GITHUB_REF_PROTECTED"] = "false"
        self.assertIn("unprotected", self.verify().stderr)

    def test_changed_authorization_after_initial_job(self):
        self.sign()
        self.assertIn("authorization changed", self.verify("--expected", "9" * 64).stderr)

    def test_live_revocation(self):
        self.sign()
        self.assertEqual(self.verify().returncode, 0)
        (self.root / "envelope").unlink()
        self.assertNotEqual(self.verify().returncode, 0)

    def test_changed_package_is_refused(self):
        self.record = manifest("sdk")
        archive = self.root / "sdk.tgz"
        archive.write_bytes(b"approved")
        self.record["artifacts"]["sdk"] = policy.sha256(archive)
        self.sign()
        self.assertEqual(self.verify("--files", archive).returncode, 0)
        archive.write_bytes(b"changed")
        self.assertIn("unqualified package", self.verify("--files", archive).stderr)

    def test_sdk_integration_target_must_match(self):
        self.record = manifest("sdk")
        self.sign()
        self.assertIn("integration target", self.verify("--integration", "v0.0.1").stderr)

    def test_cli_checks_every_binary(self):
        directory = self.root / "dist"
        directory.mkdir()
        lines = []
        for suffix in policy.PLATFORMS:
            name = "baseveo_v1.2.3_" + suffix
            (directory / name).write_bytes(b"binary")
            lines.append(f"{hashlib.sha256(b'binary').hexdigest()}  {name}\n")
        checksums = directory / "SHA256SUMS"
        checksums.write_text("".join(lines))
        self.record["artifacts"]["cli"] = policy.sha256(checksums)
        self.sign()
        self.assertEqual(self.verify("--files", directory).returncode, 0)
        (directory / "baseveo_v1.2.3_linux_amd64").write_bytes(b"changed")
        self.assertIn("CLI binary mismatch", self.verify("--files", directory).stderr)

    def early(self, *args, channel="sdk", version="v0.1.0", owner="baseveo", **environment):
        repo = "baseveo-js" if channel == "sdk" else "baseveo-cli"
        env = dict(self.environment, GITHUB_REF="refs/tags/" + version, GITHUB_SHA="a" * 40,
                   GITHUB_REPOSITORY=f"{owner}/{repo}", **environment)
        return subprocess.run([sys.executable, "-I", SCRIPT, *args, "--", channel, version],
                              capture_output=True, text=True, env=env)

    def test_owner_in_any_case_but_no_other(self):
        for owner in ("baseveo", "Baseveo"):
            with self.subTest(owner=owner):
                result = self.early(owner=owner)
                self.assertEqual(result.returncode, 0, result.stderr)
        for owner in ("baseveo-fork", "someone", ""):
            with self.subTest(owner=owner):
                self.assertIn("unexpected repository owner", self.early(owner=owner).stderr)

    def test_early_release_needs_no_authorization(self):
        (self.root / "envelope").unlink(missing_ok=True)
        (self.root / "output").unlink(missing_ok=True)
        result = self.early()
        self.assertEqual(result.returncode, 0, result.stderr)
        output = dict(line.split("=") for line in (self.root / "output").read_text().splitlines())
        self.assertEqual((output["candidate"], output["digest"]), ("", ""))
        archive = self.root / "early.tgz"
        archive.write_bytes(b"sdk")
        approval = output["approval"]
        self.assertEqual(self.early("--expected", approval, "--integration", "v0.11.0", "--files", archive).returncode, 0)
        self.assertIn("authorization changed", self.early("--expected", approval, version="v0.1.1").stderr)
        self.assertIn("integration target", self.early("--expected", approval, "--integration", "").stderr)

    def test_early_release_is_refused_after_failed_checks_or_on_an_unprotected_tag(self):
        self.assertIn("did not pass on main", self.early(CI_RESULT="failure").stderr)
        self.environment["GITHUB_REF_PROTECTED"] = "false"
        self.assertIn("unprotected", self.early().stderr)

    def test_early_cli_still_checks_every_binary(self):
        directory = self.root / "early"
        directory.mkdir()
        names = ["baseveo_v0.11.0_" + suffix for suffix in policy.PLATFORMS]
        for name in names:
            (directory / name).write_bytes(b"binary")
        (directory / "SHA256SUMS").write_text(
            "".join(f"{hashlib.sha256(b'binary').hexdigest()}  {name}\n" for name in names))
        self.assertEqual(self.early("--files", directory, channel="platform", version="v0.11.0").returncode, 0)
        (directory / names[0]).write_bytes(b"changed")
        self.assertIn("CLI binary mismatch",
                      self.early("--files", directory, channel="platform", version="v0.11.0").stderr)

    def coordinator(self, *options, conclusion="success", revoke=False, version="v1.2.3"):
        self.sign()
        checkout = self.root / self._testMethodName
        for repo in policy.PLATFORM:
            (checkout / repo / ".git").mkdir(parents=True)
            workflows = checkout / repo / ".github/workflows"
            workflows.mkdir(parents=True)
            (workflows / "release.yml").write_text(policy.sha256(SCRIPT))
        git = self.root / "git"
        git.write_text("""#!/bin/bash
set -eu
case "$*" in
  *'rev-parse --verify'*) exit 1 ;;
  *rev-parse*) printf '%040d\\n' 0 | tr 0 a ;;
  *branch*) echo main ;;
  *' tag '*|*' push '*) touch "$HOME/write"; exit 1 ;;
esac
""")
        git.chmod(0o700)
        scripts = checkout / "scripts"
        scripts.mkdir()
        notes = checkout / "actions/release-notes"
        notes.mkdir(parents=True)
        (scripts / "qualification.py").symlink_to(SCRIPT)
        (scripts / "release.sh").write_bytes(SCRIPT.with_name("release.sh").read_bytes())
        stub = notes / "release-notes.sh"
        stub.write_text('#!/bin/bash\ntrue > "$HOME/envelope"\n' if revoke else '#!/bin/bash\nexit 0\n')
        stub.chmod(0o700)
        return subprocess.run(["bash", scripts / "release.sh", "--root", checkout, *options, version],
                              env=dict(self.environment, TMPDIR=str(self.root), CI_RESULT=conclusion),
                              input=version + "\n", text=True, capture_output=True)

    def test_dry_run_checks_nine_repositories_without_tagging(self):
        result = self.coordinator("--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Dry run: nothing was tagged.", result.stdout)
        self.assertFalse((self.root / "write").exists())

    def test_dry_run_of_an_early_version(self):
        result = self.coordinator("--dry-run", version="v0.11.0")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Verified release qualification", result.stdout)
        self.assertFalse((self.root / "write").exists())

    def test_skipped_ci_stops_the_coordinator(self):
        result = self.coordinator(conclusion="skipped")
        self.assertIn("ended in skipped", result.stdout)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root / "write").exists())

    def test_release_script_stops_before_first_tag_when_revoked(self):
        result = self.coordinator(revoke=True)
        self.assertIn("Verified release qualification", result.stdout)
        self.assertIn("Release refused", result.stderr)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root / "write").exists())


if __name__ == "__main__":
    unittest.main()
