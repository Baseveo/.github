"""Offline regression tests for producing and reviewing workflow-only changes."""

import base64
import json
import os
from pathlib import Path
import tempfile
import textwrap
import unittest
from unittest.mock import patch

import propagate_pins as pins

REPO = "baseveo/baseveo-js"
PATH = ".github/workflows/e2e.yml"
OLD = "1" * 40
NEW = "2" * 40
TARGETS = {"reusable-e2e.yml": NEW}
LINE = f"    uses: Baseveo/.github/.github/workflows/reusable-e2e.yml@{OLD} # main\n"
UPDATED = LINE.replace(OLD, NEW)


class Producer(unittest.TestCase):
    def test_only_exact_pins(self):
        for other in (LINE.replace("Baseveo/", "other/", 1), LINE.replace(OLD, "main"),
                      LINE.replace(OLD, OLD + "a"), "# " + LINE, LINE.replace("e2e", "security")):
            self.assertEqual(pins.replace_pins(other, TARGETS), other)
        self.assertEqual(pins.replace_pins(LINE, TARGETS), UPDATED)
        self.assertEqual(pins.replace_pins(UPDATED, TARGETS), UPDATED)

    @patch.object(pins, "api")
    def test_preview_reads_only(self, api):
        api.side_effect = [{"object": {"sha": OLD}}, [{"type": "file", "name": "e2e.yml"}],
                           {"encoding": "base64", "content": base64.b64encode(LINE.encode())}]
        self.assertIn(PATH, pins.reconcile(REPO, TARGETS, False))
        self.assertTrue(all(len(c.args) == 1 for c in api.call_args_list))

    @patch.object(pins, "changes", return_value={PATH: UPDATED})
    @patch.object(pins, "graphql")
    @patch.object(pins, "api")
    def test_create_and_repeat(self, api, graphql, changes):
        base = {"object": {"sha": OLD}}
        pr = {"user": {"login": "baseveo-workflow-pins[bot]"}, "node_id": "id",
              "head": {"repo": {"full_name": REPO}}, "html_url": "url"}
        api.side_effect = [base, [], [], {}, pr, {"allow_auto_merge": True}]
        self.assertEqual(pins.reconcile(REPO, TARGETS, True), "url")
        commit, merge = graphql.call_args_list
        self.assertEqual(commit.kwargs["input"]["expectedHeadOid"], OLD)
        self.assertIn("enablePullRequestAutoMerge", merge.args[0])
        self.assertIn("REBASE", merge.args[0])
        api.side_effect = [base, [dict(pr, auto_merge={"enabled": True})], {"allow_auto_merge": True}]
        self.assertEqual(pins.reconcile(REPO, TARGETS, True), "url")
        self.assertEqual(graphql.call_count, 2)

    @patch.object(pins, "changes", return_value={})
    @patch.object(pins, "api", return_value={"object": {"sha": OLD}})
    def test_noop(self, api, changes):
        self.assertEqual(pins.reconcile(REPO, TARGETS, True), "up to date")
        api.assert_called_once()


class Dco(unittest.TestCase):
    def verify(self, text=UPDATED, bot_id="42", verified=True, path=PATH):
        # Run the actual inline verifier with synthetic Git and API responses.
        workflow = (Path(__file__).parents[1] / ".github/workflows/dco.yml").read_text()
        source = textwrap.dedent(workflow.split("shell: python\n        run: |\n")[1]
                                 .split("      - name:")[0])
        event = {"pull_request": {"user": {"type": "Bot", "id": 42},
                                 "head": {"sha": NEW, "repo": {"full_name": REPO}},
                                 "base": {"sha": OLD, "ref": "main"}}}
        commit = {"author": {"id": 42}, "parents": [{"sha": OLD}],
                  "commit": {"verification": {"verified": verified}}}
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "event"
            file.write_text(json.dumps(event))
            outputs = [json.dumps(commit), b"", path.encode() + b"\0",
                       b"100644 blob a", b"100644 blob b", LINE.encode(), text.encode(),
                       json.dumps([{"sha": NEW}])]
            with patch.dict(os.environ, GITHUB_EVENT_PATH=str(file), GITHUB_REPOSITORY=REPO,
                            BOT_ID=bot_id), patch("subprocess.check_output", side_effect=outputs):
                exec(source, {})

    def test_verified_pin(self):
        self.verify()

    def test_reject_other_changes(self):
        for case in ({"text": UPDATED + "    secrets: inherit\n"}, {"text": LINE},
                     {"text": LINE.replace(OLD, "a" * 40)}, {"path": "README.md"},
                     {"bot_id": ""}, {"bot_id": "43"}, {"verified": False}):
            with self.subTest(case=case), self.assertRaises(SystemExit):
                self.verify(**case)
