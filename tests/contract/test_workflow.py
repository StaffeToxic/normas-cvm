"""Workflow orchestration must preserve failures and restrict every data push."""

import importlib.util
import io
import json
import os
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from cvm_archive.sources.catalog import SUPPORTED_CATEGORIES


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("collection_workflow", ROOT / ".github/scripts/collect.py")
WORKFLOW = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(WORKFLOW)


class WorkflowTests(unittest.TestCase):
    def environment(self, root):
        return {"RUNNER_TEMP": str(root), "GITHUB_OUTPUT": str(root / "outputs"), "GITHUB_STEP_SUMMARY": str(root / "summary"),
                "CVM_COLLECT_CATEGORY": "resolucoes", "CVM_COLLECT_BATCH": "3", "CVM_COLLECT_LIMIT": "10", "CVM_COLLECT_MODE": "batch"}

    def call(self, action):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return WORKFLOW.main([action])

    def test_cli_exit_two_and_three_cannot_be_masked_by_output_parsing(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            for code in (2, 3):
                with self.subTest(code=code), patch.dict(os.environ, self.environment(root), clear=True), \
                        patch.object(WORKFLOW, "git", return_value=SimpleNamespace(stdout="data/coleta\n")), \
                        patch.object(WORKFLOW.subprocess, "run", return_value=SimpleNamespace(returncode=code, stdout='{"changed": true}\n', stderr="blocked")):
                    self.assertEqual(self.call("run"), code)
                    self.assertFalse((root / "outputs").exists())
                    self.assertFalse(WORKFLOW.result_path().exists())

    def test_inputs_reach_cli_as_arguments_and_result_is_boolean(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            environment = {**self.environment(root), "CVM_COLLECT_DOCUMENT": "https://conteudo.cvm.gov.br/legislacao/resolucoes/resol249.html"}
            with patch.dict(os.environ, environment, clear=True), patch.object(WORKFLOW, "guard_branch"), \
                    patch.object(WORKFLOW.subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout='{"changed": false}\n', stderr="")) as process:
                self.assertEqual(self.call("run"), 0)
                args = process.call_args.args[0]
                self.assertEqual(args[args.index("--batch") + 1], "3")
                self.assertEqual(args[args.index("--limit") + 1], "10")
                self.assertEqual(args[args.index("--document") + 1], environment["CVM_COLLECT_DOCUMENT"])
                self.assertEqual(args[args.index("--min-interval") + 1], "5")
                self.assertEqual((root / "outputs").read_text(), "changed=false\n")

    def test_only_a_source_without_any_answer_skips_a_batch(self):
        for queue, code, expected in (("true", 4, 0), ("true", 2, 2), ("true", 3, 3), ("false", 4, 4)):
            with self.subTest(queue=queue, code=code), TemporaryDirectory() as temporary, \
                    patch.dict(os.environ, {**self.environment(Path(temporary)), "CVM_COLLECT_QUEUE": queue}, clear=True), \
                    patch.object(WORKFLOW, "guard_branch"), patch.object(WORKFLOW.subprocess, "run", return_value=SimpleNamespace(returncode=code, stdout="", stderr="")):
                self.assertEqual(self.call("run"), expected)
                self.assertFalse((Path(temporary) / "outputs").exists())

    def test_a_queue_stops_at_the_first_failure(self):
        source = (ROOT / ".github/workflows/collect.yml").read_text(encoding="utf-8")
        self.assertIn("fail-fast: ${{ inputs.fila != '' }}", source)
        self.assertIn("CVM_COLLECT_BATCH: ${{ matrix.lote || inputs.lote || 0 }}", source)
        self.assertIn("CVM_COLLECT_QUEUE: ${{ inputs.fila != '' }}", source)

    def test_schedule_uses_incremental_and_zero_limit_remains_unlimited(self):
        with TemporaryDirectory() as temporary, patch.dict(os.environ, {**self.environment(Path(temporary)), "CVM_COLLECT_MODE": "incremental", "CVM_COLLECT_LIMIT": "0"}, clear=True):
            args, label = WORKFLOW.parameters()
            self.assertIn("--incremental", args)
            self.assertNotIn("--limit", args)
            self.assertEqual(label, "resolucoes incremental")

    def test_queue_item_may_ask_only_for_the_pending_acts(self):
        with TemporaryDirectory() as temporary, patch.dict(os.environ, {**self.environment(Path(temporary)), "CVM_COLLECT_MODE": "pending"}, clear=True):
            args, label = WORKFLOW.parameters()
            self.assertIn("--pending", args)
            self.assertEqual((args[args.index("--batch") + 1], label), ("3", "resolucoes pending batch 3"))
        source = (ROOT / ".github/workflows/collect.yml").read_text(encoding="utf-8")
        self.assertIn("CVM_COLLECT_MODE: ${{ github.event_name == 'schedule' && 'incremental' || matrix.pendentes && 'pending' || 'batch' }}", source)

    def test_changed_string_or_missing_json_is_rejected(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            for output in ('{"changed": "false"}', "", "not JSON"):
                with self.subTest(output=output), patch.dict(os.environ, self.environment(root), clear=True), \
                        patch.object(WORKFLOW, "guard_branch"), patch.object(WORKFLOW.subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout=output, stderr="")):
                    self.assertEqual(self.call("run"), 2)

    def test_main_and_detached_head_fail_before_collecting_or_committing(self):
        for branch in ("main", "t/other", ""):
            with self.subTest(branch=branch), patch.object(WORKFLOW, "git", return_value=SimpleNamespace(stdout=branch)) as git:
                self.assertEqual(self.call("run"), 2)
                self.assertEqual(self.call("commit"), 2)
                self.assertTrue(all(call.args == ("branch", "--show-current") for call in git.call_args_list))

    def test_no_change_or_empty_stage_never_commits(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            with patch.dict(os.environ, self.environment(root), clear=True), patch.object(WORKFLOW, "guard_branch"), \
                    patch.object(WORKFLOW, "git", return_value=SimpleNamespace(stdout="")) as git:
                WORKFLOW.result_path().write_text(json.dumps({"summary": {"changed": False}}))
                self.assertEqual(self.call("commit"), 0)
                git.assert_not_called()

    def test_staged_code_is_rejected_without_a_commit_or_push(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            with patch.dict(os.environ, self.environment(root), clear=True), patch.object(WORKFLOW, "guard_branch"), \
                    patch.object(WORKFLOW.Path, "is_dir", return_value=True), patch.object(WORKFLOW, "git", return_value=SimpleNamespace(stdout="src/cvm_archive/cli.py\n")) as git:
                WORKFLOW.result_path().write_text(json.dumps({"summary": {"changed": True}}))
                self.assertEqual(self.call("commit"), 2)
                self.assertFalse(any(call.args[0] in ("commit", "push") for call in git.call_args_list))

    def test_data_commit_uses_bot_exact_target_and_real_collection_label(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            def git(*args, **kwargs):
                return SimpleNamespace(stdout="cobertura/cobertura.json\n" if args[:3] == ("diff", "--cached", "--name-only") else "")
            with patch.dict(os.environ, self.environment(root), clear=True), patch.object(WORKFLOW, "guard_branch"), \
                    patch.object(WORKFLOW.Path, "is_dir", return_value=True), patch.object(WORKFLOW, "git", side_effect=git) as calls:
                WORKFLOW.result_path().write_text(json.dumps({"summary": {"changed": True}, "label": "resolucoes batch 3", "date": "2026-10-30"}))
                self.assertEqual(self.call("commit"), 0)
                commit = next(call for call in calls.call_args_list if call.args[0] == "commit")
                self.assertIn("batch 3", commit.args[2])
                self.assertIn("2026-10-30", commit.args[2])
                self.assertEqual(commit.kwargs["env"]["GIT_AUTHOR_NAME"], "github-actions[bot]")
                self.assertEqual(commit.kwargs["env"]["GIT_COMMITTER_EMAIL"], WORKFLOW.BOT["GIT_COMMITTER_EMAIL"])
                self.assertEqual(calls.call_args_list[-1].args, ("push", "origin", "HEAD:refs/heads/data/coleta"))

    def test_workflow_wiring_does_not_collect_on_push(self):
        source = (ROOT / ".github/workflows/collect.yml").read_text(encoding="utf-8")
        self.assertNotIn("  push:", source)
        self.assertNotIn("  pull_request:", source)
        self.assertIn("cancel-in-progress: false", source)
        self.assertIn("runs-on: ubuntu-24.04", source)
        self.assertIn("ref: main", source)
        self.assertIn("fetch-depth: 0", source)
        self.assertLess(source.index("collect.py prepare"), source.index("python -m pip install"))
        self.assertLess(source.index("collect.py prepare"), source.index("collect.py run"))
        self.assertLess(source.index("collect.py run"), source.index("cvm_archive.cli index --root ."))
        self.assertLess(source.index("cvm_archive.cli index --root ."), source.index("collect.py commit"))
        self.assertIn("CVM_COLLECT_LIMIT:", source)
        self.assertIn("python .github/scripts/collect.py run", source)
        self.assertIn("python .github/scripts/collect.py commit", source)

    def test_every_supported_family_can_be_collected_one_at_a_time(self):
        source = (ROOT / ".github/workflows/collect.yml").read_text(encoding="utf-8")
        self.assertEqual(sorted(WORKFLOW.CATEGORIES), sorted(SUPPORTED_CATEGORIES))
        self.assertIn(f"options: [{', '.join(WORKFLOW.CATEGORIES)}]", source)
        self.assertIn(json.dumps(list(WORKFLOW.CATEGORIES)), source)
        self.assertIn("max-parallel: 1", source)
        self.assertIn("CVM_COLLECT_CATEGORY: ${{ matrix.categoria }}", source)

    def test_main_pushes_run_the_suite(self):
        source = (ROOT / ".github/workflows/test.yml").read_text(encoding="utf-8")
        self.assertIn("branches: [main, 't/**']", source)
        self.assertIn("  pull_request:", source)


class DataBranchTests(unittest.TestCase):
    """Exercise the script against real Git repositories, without the network."""

    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.environment = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
                            "RUNNER_TEMP": str(self.root)}
        for role in ("AUTHOR", "COMMITTER"):
            self.environment[f"GIT_{role}_NAME"] = "Maintainer"
            self.environment[f"GIT_{role}_EMAIL"] = "maintainer@example.invalid"
        self.remote = self.root / "remote.git"
        self.seed = self.root / "seed"
        self.git(self.root, "init", "-q", "--bare", "-b", "main", str(self.remote))
        self.git(self.root, "init", "-q", "-b", "main", str(self.seed))
        self.git(self.seed, "remote", "add", "origin", str(self.remote))
        self.publish("main", {"cobertura/report.json": "base\n", "code.py": "old\n"})

    def git(self, cwd, *arguments):
        return subprocess.run(["git", *arguments], cwd=cwd, env=self.environment, text=True,
                              capture_output=True, check=True).stdout.strip()

    def publish(self, branch, files):
        for name, content in files.items():
            path = self.seed / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8", newline="\n")
        self.git(self.seed, "add", "--all")
        self.git(self.seed, "commit", "-q", "-m", "seed")
        self.git(self.seed, "push", "-q", "origin", branch)

    def pending_data(self):
        self.git(self.seed, "switch", "-q", "-c", "data/coleta")
        self.publish("data/coleta", {"cobertura/report.json": "collected\n"})
        self.git(self.seed, "switch", "-q", "main")

    def checkout(self):
        work = self.root / "work"
        self.git(self.root, "clone", "-q", str(self.remote), str(work))
        return work

    def script(self, work, action):
        return subprocess.run([sys.executable, str(ROOT / ".github/scripts/collect.py"), action], cwd=work,
                              env=self.environment, text=True, capture_output=True)

    def refs(self):
        return self.git(self.remote, "for-each-ref", "--format=%(refname) %(objectname)")

    def test_absent_branch_starts_from_main_without_pushing(self):
        work, before = self.checkout(), self.refs()
        result = self.script(work, "prepare")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.git(work, "branch", "--show-current"), "data/coleta")
        self.assertEqual(self.git(work, "rev-parse", "HEAD"), self.git(work, "rev-parse", "origin/main"))
        self.assertEqual(self.refs(), before)

    def test_pending_data_is_kept_with_new_code_and_push_reaches_only_the_data_branch(self):
        self.pending_data()
        self.publish("main", {"code.py": "new\n"})
        work = self.checkout()
        main, data = (self.git(work, "rev-parse", f"origin/{name}") for name in ("main", "data/coleta"))
        result = self.script(work, "prepare")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((work / "code.py").read_text(encoding="utf-8"), "new\n")
        self.assertEqual((work / "cobertura/report.json").read_text(encoding="utf-8"), "collected\n")
        self.assertEqual(self.git(work, "log", "-1", "--format=%cn"), "github-actions[bot]")

        (work / "cobertura/report.json").write_text("collected again\n", encoding="utf-8", newline="\n")
        (self.root / "cvm-collection-result.json").write_text(
            json.dumps({"summary": {"changed": True}, "label": "resolucoes batch 0", "date": "2026-12-22"}), encoding="utf-8")
        result = self.script(work, "commit")
        self.assertEqual(result.returncode, 0, result.stderr)
        head = self.git(work, "rev-parse", "HEAD")
        self.assertEqual(self.refs().splitlines(), [f"refs/heads/data/coleta {head}", f"refs/heads/main {main}"])
        self.git(work, "merge-base", "--is-ancestor", data, head)
        self.assertEqual(self.git(work, "log", "-1", "--format=%an"), "github-actions[bot]")

    def test_conflict_fails_without_a_merge_in_progress_or_a_push(self):
        self.pending_data()
        self.publish("main", {"cobertura/report.json": "edited on main\n"})
        work, before = self.checkout(), self.refs()
        result = self.script(work, "prepare")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("CONFLICT", result.stderr)
        self.assertFalse((work / ".git/MERGE_HEAD").exists())
        self.assertEqual(self.git(work, "status", "--porcelain"), "")
        self.assertEqual(self.refs(), before)

    def test_unreachable_remote_is_not_an_absent_branch(self):
        work = self.checkout()
        self.git(work, "remote", "set-url", "origin", str(self.root / "missing.git"))
        self.assertNotEqual(self.script(work, "prepare").returncode, 0)
        self.assertEqual(self.git(work, "branch", "--show-current"), "main")

    def test_preparation_requires_main(self):
        work = self.checkout()
        self.git(work, "switch", "-q", "-c", "t/other")
        self.assertEqual(self.script(work, "prepare").returncode, 2)
        self.git(work, "switch", "-q", "--detach", "origin/main")
        self.assertEqual(self.script(work, "prepare").returncode, 2)
        self.assertNotIn("data/coleta", self.git(work, "branch", "--list"))


if __name__ == "__main__":
    unittest.main()
