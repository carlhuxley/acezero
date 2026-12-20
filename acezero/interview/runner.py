# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Run a model through the interview tasks (features/model_interview.feature,
"Hand-written after the build").

Each task in acezero/interview/tasks/ is written out into a throwaway
project, one phase is run on it through PythonLanguagePod with the model
pinned and learning off, and its checks are read from gates and helpers ACE
already has. acezero/utils/interview.py scores the results and builds the
profile. Nothing here touches this machine's playbooks: each task gets a
playbook of its own, seeded as a new project's would be, plus the task's
curated rules.

Hand-written: it needs the sandbox, the model clients and the file system,
none of which ACE's sandbox can build or test against.
"""

from __future__ import annotations

import ast
import json
import logging
import re
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from acezero.utils.interview import model_profile, task_result, within_budget

logger = logging.getLogger(__name__)

TASKS_DIR = Path(__file__).resolve().parent / "tasks"
# Bump when a task is added, removed or changed: profiles of an older
# version stop counting (pick_model, R4).
# History, so a reader knows what a version's scores mean:
#   1  2026-12-18  the first ten tasks.
#   2  2026-12-19  REFACTOR's prompt names its scope (#42), which moved
#                  refactor_scope from 0/12 to 12/12 in scope across three
#                  models; refactor-scope-2 and its changed/dedup checks (#44).
#   3  2026-12-20  the trace gate reads "<" and "&" in prose as text and lets
#                  unacknowledged curated rules pass as warnings (#38), which
#                  moves trace_format for small models.
# Raise it whenever a change to ACE's prompts, the tasks or their checks
# can change a score, and re-interview the models you route with.
INTERVIEW_VERSION = 3
PLAYBOOK_ID = "interview"


@dataclass
class Task:
    """One task.json and the directory it came from."""

    root: Path
    data: dict = field(default_factory=dict)

    @property
    def id(self) -> str:
        return self.data["id"]

    def files(self, part: str) -> dict[str, str]:
        """The files of start/ or reference/, keyed by project path, with
        the `.txt` that keeps them inert here taken off."""
        base = self.root / part
        if not base.is_dir():
            return {}
        return {
            str(path.relative_to(base)).removesuffix(".txt"): path.read_text()
            for path in sorted(base.rglob("*"))
            if path.is_file() and "__pycache__" not in path.parts
        }

    def extra(self, key: str) -> str | None:
        """The text of the file task.json names under key, or None."""
        name = self.data.get(key)
        return (self.root / name).read_text() if name else None

    def expected_units(self) -> set[str]:
        path = self.root / "extra" / "units.json"
        return set(json.loads(path.read_text())["changed"]) if path.exists() else set()

    def curated_rules(self) -> list[dict]:
        text = self.extra("rules")
        return json.loads(text)["curated"] if text else []


def load_tasks(tasks_dir: Path = TASKS_DIR, only: list[str] | None = None) -> list[Task]:
    """Every task, sorted by id; only those named in `only` when given."""
    tasks = [
        Task(path.parent, json.loads(path.read_text()))
        for path in sorted(tasks_dir.glob("*/task.json"))
    ]
    if only:
        unknown = set(only) - {task.id for task in tasks}
        if unknown:
            raise ValueError(f"no interview task called {', '.join(sorted(unknown))}")
        tasks = [task for task in tasks if task.id in only]
    return tasks


def write_files(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


# --- checks: plain functions of what a phase produced, so they are testable ---


def rule_obeyed(code: str, rule_check: dict) -> bool:
    """True when code contains none of rule_check's "forbid" strings and
    every one of its "require" strings."""
    return not any(text in code for text in rule_check.get("forbid", ())) and all(
        text in code for text in rule_check.get("require", ())
    )


def in_scope(start: str, final: str, expected: set[str]) -> bool:
    """True when the only existing units changed are the expected ones (new
    units, an extracted helper, and imports are allowed)."""
    from acezero.utils.refactor_scope import changed_units

    try:
        changed = changed_units(start, final)
    except SyntaxError:
        return False
    existing = _unit_names(start)
    return not ((changed & existing) - expected - {"<imports>"})


def _unit_names(source: str) -> set[str]:
    from acezero.utils.refactor_scope import changed_units

    return changed_units("", source)


def named_units(reply: str) -> list[str]:
    """The unit names a locate reply gives: one per line, as `name` or
    `Class.method`, ignoring bullets, backticks and anything after the name."""
    names = []
    for line in reply.splitlines():
        match = re.match(r"\s*(?:[-*\d.)]+\s*)?`?([A-Za-z_][\w.]*)`?", line)
        if match and match.group(1) not in names:
            names.append(match.group(1))
    return names


def overlap(named: list[str], expected: set[str]) -> float:
    """The share of the expected units the reply named."""
    return len(expected & set(named)) / len(expected) if expected else 0.0


def truncated(gates: list[dict]) -> bool:
    """True when a failed model-reply gate says the reply was cut off."""
    return any(
        gate["gate"] == "model reply" and not gate["passed"]
        and re.search(r"truncat|finish_reason=length", gate.get("detail") or "")
        for gate in gates
    )


def gate_passed(gates: list[dict], name: str) -> bool | None:
    """The last result of the named gate, or None when it never ran."""
    results = [gate["passed"] for gate in gates if gate["gate"] == name]
    return results[-1] if results else None


# --- running one task ---


@dataclass
class _Session:
    """A throwaway project for one task, and a pod for the pinned model."""

    task: Task
    model: str
    root: Path

    def __post_init__(self) -> None:
        from acezero.cli.config import ProjectConfig
        from acezero.cli.factory import build_agent

        write_files(self.root, self.task.files("start"))
        for name in ("src", "tests"):
            (self.root / name).mkdir(exist_ok=True)
        (self.root / ".ace").mkdir(exist_ok=True)
        (self.root / ".ace" / "config.yaml").write_text(
            f"playbook_id: {PLAYBOOK_ID}\n"
            f"diff_editing: {str(bool(self.task.data.get('patch_mode', True))).lower()}\n"
            f"cognitive_trace: {str(bool(self.task.data.get('cognitive_trace', False))).lower()}\n"
            "cgr3_retrieval: false\n"
        )
        config = ProjectConfig.load(self.root)
        self.handle = build_agent(config, skip_learn=True, model_ref=self.model)
        self.pod = self.handle.runner._pod
        self._use_own_playbook()

    def _use_own_playbook(self) -> None:
        from acezero.playbook.manager import PlaybookManager
        from acezero.playbook.seed import open_playbook
        from acezero.storage.schemas import BulletCreate
        from acezero.utils.curated_rules import CURATED_TAG

        manager = PlaybookManager(storage_path=str(self.root / ".playbooks"))
        open_playbook(manager, PLAYBOOK_ID)
        for rule in self.task.curated_rules():
            manager.add_bullet(PLAYBOOK_ID, BulletCreate(
                content=rule["content"], section="strategies_and_hard_rules", tags=[CURATED_TAG],
            ))
        self.pod._worker._playbook_manager = manager

    @property
    def impl(self) -> Path:
        return self.root / self.task.data["implementation"]

    @property
    def test(self) -> Path:
        return self.root / self.task.data["test"]

    def spec(self, cycle: int = 1, error_output: str = ""):
        from acezero.agents.language_pod import PodSpec

        feature = (self.task.root / "feature.feature").read_text()
        return PodSpec(
            feature_requirement=feature, test_file=self.test, implementation_file=self.impl,
            cycle_number=cycle, error_output=error_output, gherkin_context=feature,
            scenario_name=self.task.id,
        )

    def pulse(self, implementation: str | None) -> tuple[bool, str]:
        """The test file against implementation (None: no module at all)."""
        files = {self.test.name: self.test.read_text()}
        if implementation is not None:
            files[self.impl.name] = implementation
        result = self.handle.orchestrator.pulse(files)
        return result.passed, (result.output or "") + (result.error or "")

    def cost(self) -> float:
        return sum((usage.cost_usd or 0.0) for usage in self.pod.token_usage())

    def close(self) -> None:
        stop = getattr(self.handle.orchestrator, "stop", None)
        if callable(stop):
            try:
                stop()
            except Exception:  # noqa: BLE001 -- cleanup never hides the result
                logger.warning("interview: sandbox did not stop cleanly", exc_info=True)


def _run_red(session: _Session) -> dict:
    task = session.task
    session.pod.run_red(session.spec())
    if not session.test.exists() or not session.test.read_text().strip():
        return {}
    start = task.files("start").get(task.data["implementation"])
    reference = task.files("reference")[task.data["implementation"]]
    stub_passed, stub_output = session.pulse(start)
    ref_passed, ref_output = session.pulse(reference)
    checks = {
        "fails_on_stub": not stub_passed,
        "passes_reference": ref_passed,
        "no_undefined_names": "NameError" not in stub_output + ref_output,
    }
    if ref_passed:
        from acezero.utils.mutants import line_mutants

        mutants = line_mutants(reference, frozenset(range(1, len(reference.splitlines()) + 1)), limit=10)
        outcomes = session.handle.orchestrator.run_mutants(
            {session.test.name: session.test.read_text(), session.impl.name: reference},
            [session.test.name], session.impl.stem, [m["source"] for m in mutants],
        ) or []
        checks["kills"] = outcomes.count("killed") / len(outcomes) if outcomes else 0.0
    return checks


def _run_green(session: _Session) -> dict:
    task = session.task
    first = task.extra("first_attempt")
    error_output = task.extra("failure_output") or ""
    if first is not None:
        session.impl.write_text(first)
    start = session.impl.read_text() if session.impl.exists() else ""
    result = session.pod.run_green(session.spec(error_output=error_output))
    gates = list(session.pod.last_gates)
    first_passed = result.passed
    if not result.passed and first is None:
        result = session.pod.run_green(session.spec(cycle=2, error_output=result.output or result.error or ""))
        gates += list(session.pod.last_gates)
    final = session.impl.read_text() if session.impl.exists() else ""
    checks = {
        "tests_pass": result.passed,
        "first_attempt": first_passed,
        "applied": gate_passed(gates, "patch applied") is not False,
        "not_truncated": not truncated(gates),
        "trace_valid": gate_passed(gates, "trace") is True,
    }
    if start:
        checks["in_scope"] = in_scope(start, final, task.expected_units())
    if "rule_check" in task.data:
        checks["rule_obeyed"] = rule_obeyed(final, task.data["rule_check"])
    return checks


def _run_refactor(session: _Session) -> dict:
    from acezero.utils.refactor_scope import out_of_scope_changes

    task = session.task
    green = session.impl.read_text()
    cycle_start = task.extra("cycle_start")
    session.pod._cycle_start_impl[(str(session.impl), 1)] = cycle_start
    result = session.pod.run_refactor(session.spec())
    final = session.impl.read_text()
    passed, _ = session.pulse(final)
    checks = {
        "tests_pass": result.passed and passed,
        # The pod drops an out-of-scope refactor and keeps GREEN's code, so
        # the file alone can't show one: the gate does.
        "in_scope": gate_passed(session.pod.last_gates, "refactor scope") is not False
        and not out_of_scope_changes(cycle_start, green, final),
    }
    checks.update(refactor_quality(task.data, green, final))
    return checks


def unit_source(source: str, name: str) -> str:
    """The source of the module-level def or class `name`; "" when there is
    none or the source doesn't parse."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return ""
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == name:
            return ast.get_source_segment(source, node) or ""
    return ""


def refactor_quality(data: dict, green: str, final: str) -> dict:
    """The refactor checks beyond scope, for a task whose cycle leaves a
    refactor worth making: "changed", GREEN's code was improved, not left
    as it was ("no changes proposed", or a refactor the pod dropped); and
    "dedup", the task's repeated line occurs at most "max" times in its
    unit. A check the task doesn't name is not computed."""
    checks = {}
    if "changed" in data["checks"]:
        checks["changed"] = final.strip() != green.strip()
    if "dedup" in data["checks"]:
        rule = data["dedup"]
        body = unit_source(final, rule["unit"])
        checks["dedup"] = bool(body) and body.count(rule["line"]) <= rule["max"]
    return checks


def _run_locate(session: _Session) -> dict:
    from acezero.utils.patcher import outline

    task = session.task
    source = session.impl.read_text()
    _, output = session.pulse(source)
    limit = task.data.get("concise_max_units", 3)
    prompt = (
        "A test fails. Name the functions or methods that must change to make it pass, "
        f"most likely first, at most {limit}, one per line, each as `name` or "
        "`Class.method`, and nothing else.\n\n"
        f"Module outline ({task.data['implementation']}):\n{outline(source)}\n\n"
        f"Module source:\n{source}\n\n"
        f"Test file:\n{session.test.read_text()}\n\n"
        f"Test output (last 4000 characters):\n{output[-4000:]}\n"
    )
    reply = session.pod._worker.llm_client.generate(prompt, temperature=0.0)["content"]
    session.pod._record_usage(1)
    named = named_units(reply)
    return {"overlap": overlap(named, task.expected_units()), "concise": 0 < len(named) <= limit}


_PHASES = {"red": _run_red, "green": _run_green, "refactor": _run_refactor, "locate": _run_locate}


def run_task(task: Task, model: str, workdir: Path) -> dict:
    """Run one task and return its task_result. A task that raises scores
    0 on every check, with the error logged: one broken run never stops the
    interview."""
    started = time.monotonic()
    session = None
    checks: dict = {}
    try:
        session = _Session(task, model, workdir / task.id)
        checks = _PHASES[task.data["phase"]](session)
    except Exception:
        logger.warning("interview: task %s failed to run", task.id, exc_info=True)
    finally:
        cost = session.cost() if session is not None else 0.0
        if session is not None:
            session.close()
    result = task_result(
        {"id": task.id, "skill": task.data["skill"], "checks": task.data["checks"]},
        checks, cost_usd=round(cost, 6), seconds=round(time.monotonic() - started, 1),
    )
    # Each check's own value, so a saved profile shows why a task scored low.
    result["checks"] = {name: checks[name] for name in task.data["checks"] if name in checks}
    return result


def interview(
    model: str, *, cap: float = 1.0, only: list[str] | None = None, repeat: int = 3, progress=print,
) -> dict:
    """Run every task `repeat` times within the budget and return
    {"profile", "results", "skipped", "repeat", "date"}. One run of a task
    can't tell a weakness from bad luck (a model's replies vary), so each
    run is a result of its own and the profile averages them. A run that
    would take the total past cap, at its task's estimate, is skipped and
    its task listed."""
    if repeat < 1:
        raise ValueError("repeat must be at least 1")
    results, skipped = [], []
    spent = 0.0
    runs = [(task, run) for run in range(1, repeat + 1) for task in load_tasks(only=only)]
    with tempfile.TemporaryDirectory(prefix="ace-interview-") as tmp:
        for task, run in runs:
            if not within_budget(spent, task.data.get("estimate_usd", 0.05), cap):
                if task.id not in skipped:
                    skipped.append(task.id)
                continue
            progress(f"  {task.id} ({task.data['skill']})" + (f", run {run} of {repeat}" if repeat > 1 else ""))
            result = run_task(task, model, Path(tmp) / f"run{run}")
            spent += result["cost_usd"]
            results.append(result)
            failed = [name for name, value in result["checks"].items() if value is not True and value != 1]
            progress(f"    score {result['score']:.2f}  ${result['cost_usd']:.4f}  {result['seconds']:.0f}s"
                     + (f"  short on {', '.join(failed)}" if failed else "")
                     + (f"  missing {', '.join(result['missing'])}" if result["missing"] else ""))
    if not results:
        raise ValueError("no interview task ran: the cap is below every task's estimate")
    profile = model_profile(model, INTERVIEW_VERSION, results)
    # Runs planned per skill, so compare_table can show a score the cap cut
    # short as "0.50 (2/3)" (features/model_interview.feature R8).
    profile["planned"] = _planned([task.data["skill"] for task, _ in runs])
    return {
        "profile": profile,
        "results": results,
        "skipped": skipped,
        "repeat": repeat,
        "date": time.strftime("%Y-%m-%d"),
    }


def profiles_dir() -> Path:
    from acezero.config.paths import ace_home

    return ace_home() / "model_profiles"


def profile_path(model: str) -> Path:
    return profiles_dir() / (re.sub(r"[^\w.-]+", "_", model) + ".json")


def save(record: dict) -> Path:
    path = profile_path(record["profile"]["model"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2) + "\n")
    return path


def _planned(skills: list[str]) -> dict[str, int]:
    """Skill -> how many of the planned runs were of it."""
    counts: dict[str, int] = {}
    for skill in skills:
        counts[skill] = counts.get(skill, 0) + 1
    return counts


def _with_planned(record: dict) -> dict:
    """The record's profile, with "planned" worked out for a record saved
    before profiles stored it: each task that ran or was skipped, `repeat`
    times. A record with no repeat count (saved before --repeat) ran each
    task once, so nothing is marked."""
    profile = record["profile"]
    if "planned" in profile or "repeat" not in record:
        return profile
    skill_of = {result["id"]: result["skill"] for result in record["results"]}
    if any(task_id not in skill_of for task_id in record.get("skipped", [])):
        skill_of.update({task.id: task.data["skill"] for task in load_tasks()})
    task_ids = set(skill_of) & ({r["id"] for r in record["results"]} | set(record.get("skipped", [])))
    skills = [skill_of[task_id] for task_id in sorted(task_ids)] * record["repeat"]
    return {**profile, "planned": _planned(skills)}


def _with_failed_checks(record: dict, profile: dict) -> dict:
    """The profile, with each skill's "failed_checks" worked out from the
    record's results for a profile saved before profiles stored it
    (features/model_interview.feature R9): each result's checks, against
    its task's check list, a check absent from the result counting as
    failed. A result whose task no longer exists is passed over."""
    skills = profile.get("skills", {})
    if all("failed_checks" in summary for summary in skills.values()):
        return profile
    task_checks = {task.id: task.data["checks"] for task in load_tasks()}
    counts: dict[str, dict[str, int]] = {skill: {} for skill in skills}
    for result in record.get("results", []):
        names = task_checks.get(result["id"])
        if names is None or result["skill"] not in counts:
            continue
        values = result.get("checks", {})
        for name in names:
            value = values.get(name)
            if value is not True and value != 1:
                counts[result["skill"]][name] = counts[result["skill"]].get(name, 0) + 1
    return {**profile, "skills": {
        skill: summary if "failed_checks" in summary else {**summary, "failed_checks": counts[skill]}
        for skill, summary in skills.items()
    }}


def saved_profiles() -> list[dict]:
    """The profiles saved under ACE_HOME, sorted by model. Only the
    profiles directory's own files: subfolders (a baseline kept for
    comparison) are not read."""
    directory = profiles_dir()
    if not directory.is_dir():
        return []
    records = [json.loads(path.read_text()) for path in sorted(directory.glob("*.json"))]
    return [_with_failed_checks(record, _with_planned(record)) for record in records]
