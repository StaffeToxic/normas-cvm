"""Workflow orchestration; source collection remains in the tested CLI."""

from __future__ import annotations

import errno
import json
import os
import socket
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


CATEGORIES = ("resolucoes", "instrucoes", "deliberacoes", "pareceres-orientacao", "oficios-circulares",
              "notas-explicativas", "decisoes-conjuntas", "portarias", "audiencias-publicas",
              "perguntas-e-respostas", "manuais")
BRANCH = "data/coleta"
DATA_PATHS = ("reguladores", "cobertura", "catalogo")
BOT = {"GIT_AUTHOR_NAME": "github-actions[bot]", "GIT_COMMITTER_NAME": "github-actions[bot]",
       "GIT_AUTHOR_EMAIL": "41898282+github-actions[bot]@users.noreply.github.com",
       "GIT_COMMITTER_EMAIL": "41898282+github-actions[bot]@users.noreply.github.com"}


def git(*arguments, **kwargs):
    return subprocess.run(["git", *arguments], text=True, capture_output=True, check=True, **kwargs)


def guard_branch():
    if git("branch", "--show-current").stdout.strip() != BRANCH:
        raise ValueError("unexpected branch; refusing collection or push")


def prepare():
    """Check out the data branch with the code from main; collected data awaits a reviewed merge."""
    if git("branch", "--show-current").stdout.strip() != "main":
        raise ValueError("preparation must start from main")
    # An unreachable remote raises here; only an empty answer means the branch is absent.
    if not git("ls-remote", "origin", f"refs/heads/{BRANCH}").stdout.strip():
        git("switch", "--no-track", "-c", BRANCH, "origin/main")
        return 0
    git("switch", "--no-track", "-c", BRANCH, f"origin/{BRANCH}")
    try:
        git("merge", "--no-edit", "origin/main", env={**os.environ, **BOT})
    except subprocess.CalledProcessError as exc:
        print(exc.stdout, file=sys.stderr)
        subprocess.run(["git", "merge", "--abort"], capture_output=True)
        raise
    return 0


def parameters():
    category = os.environ.get("CVM_COLLECT_CATEGORY", "resolucoes")
    document = os.environ.get("CVM_COLLECT_DOCUMENT", "")
    batch = int(os.environ.get("CVM_COLLECT_BATCH", "0"))
    limit = int(os.environ.get("CVM_COLLECT_LIMIT", "10"))
    mode = os.environ.get("CVM_COLLECT_MODE", "batch")
    if category not in CATEGORIES or batch < 0 or limit < 0 or mode not in ("batch", "incremental", "pending"):
        raise ValueError("invalid collection parameters")
    args = ["collect", "--category", category, "--output", ".", "--batch", str(batch),
            "--cache-dir", str(Path(os.environ["RUNNER_TEMP"]) / "cvm-cache"), "--min-interval", "5",
            "--user-agent", "NormasCVMResearch/0.5 (+https://github.com/StaffeToxic/normas-cvm; scheduled collection)"]
    if document:
        args.extend(("--document", document))
        label = "document"
    elif mode == "incremental":
        args.append("--incremental")
        label = "incremental"
    elif mode == "pending":
        args.append("--pending")
        label = f"pending batch {batch}"
    else:
        label = f"batch {batch}"
    if limit:
        args.extend(("--limit", str(limit)))
    return args, f"{category} {label}"


def route():
    """Report a machine without a route to the source; any other problem is left for the collector to report."""
    reachable = True
    try:
        socket.create_connection(("conteudo.cvm.gov.br", 443), timeout=20).close()
    except OSError as exc:
        reachable = exc.errno not in (errno.ENETUNREACH, errno.EHOSTUNREACH)
    if not reachable:
        print(f"::warning::no route to the source; {parameters()[1]} was not collected")
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
        output.write("route=" + str(reachable).lower() + "\n")
    return 0


def result_path():
    return Path(os.environ["RUNNER_TEMP"]) / "cvm-collection-result.json"


def collect():
    guard_branch()
    args, label = parameters()
    result = subprocess.run([sys.executable, "-m", "cvm_archive.cli", *args], text=True, capture_output=True)
    log = Path(os.environ["RUNNER_TEMP"]) / "cvm-collect.log"
    log.write_text(result.stdout + result.stderr, encoding="utf-8")
    print(result.stdout, end="")
    print(result.stderr, end="", file=sys.stderr)
    if result.returncode:
        return result.returncode
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    summary = json.loads(lines[-1]) if lines else {}
    if type(summary.get("changed")) is not bool:
        raise ValueError("CLI did not emit a boolean changed result")
    stamp = datetime.now(timezone.utc).date().isoformat()
    result_path().write_text(json.dumps({"summary": summary, "label": label, "date": stamp}), encoding="utf-8")
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
        output.write("changed=" + str(summary["changed"]).lower() + "\n")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as output:
            output.write("```json\n" + json.dumps(summary) + "\n```\n")
    return 0


def commit():
    guard_branch()
    result = json.loads(result_path().read_text(encoding="utf-8"))
    if result["summary"]["changed"] is not True:
        return 0
    paths = [name for name in DATA_PATHS if Path(name).is_dir()]
    if not paths:
        raise ValueError("no data directory exists")
    git("add", "--", *paths)
    staged = git("diff", "--cached", "--name-only").stdout.splitlines()
    if any(not name.startswith(tuple(prefix + "/" for prefix in DATA_PATHS)) for name in staged):
        raise ValueError("non-data changes are staged; refusing commit")
    if not staged:
        return 0
    environment = {**os.environ, **BOT}
    git("commit", "-m", f'data: collect {result["label"]} {result["date"]}', env=environment)
    git("push", "origin", f"HEAD:refs/heads/{BRANCH}")
    return 0


def main(arguments=None):
    try:
        arguments = sys.argv[1:] if arguments is None else arguments
        if arguments == ["prepare"]:
            return prepare()
        if arguments == ["route"]:
            return route()
        if arguments == ["run"]:
            return collect()
        if arguments == ["commit"]:
            return commit()
        raise ValueError("expected route, prepare, run or commit")
    except subprocess.CalledProcessError as exc:
        print(exc.stderr, file=sys.stderr)
        return exc.returncode
    except (OSError, ValueError, KeyError) as exc:
        print(f"workflow error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
