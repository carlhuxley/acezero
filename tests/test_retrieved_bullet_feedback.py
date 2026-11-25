# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""#95: helpful/harmful counts for the bullets a cycle's GREEN actually used.

Only meaningful when retrieval is selective (CGR3): the default worker shows
GREEN the whole strategies section, so tagging "the bullets used" would move
every bullet in lockstep -- one success would mark them all proven, nothing
could be evicted (#92), and new lessons would be dropped again.
"""
from acezero.agents.language_pod import PhaseResult, PodSpec
from acezero.agents.tdd_cycle_runner import TDDCycleRunner
from acezero.agents.worker_agent import WorkerAgent
from acezero.playbook.manager import PlaybookManager
from acezero.storage.schemas import BulletCreate, CuratorOutput, ReflectorOutput

SECTION = "strategies_and_hard_rules"


class _Pod:
    def __init__(self, green):
        self._green = green

    def run_red(self, spec):
        return PhaseResult(passed=False, output="1 failed")

    def run_green(self, spec, **_):
        return self._green

    def run_refactor(self, spec):
        return PhaseResult(passed=True, output="1 passed")

    def token_usage(self):
        return []


class _Reflector:
    def reflect(self, task, generator_output, environment_feedback):
        return ReflectorOutput.model_construct()


class _Curator:
    def __init__(self, playbook_manager):
        self.playbook_manager = playbook_manager

    def curate(self, *args, **kwargs):
        return CuratorOutput(delta_bullets=[], reasoning="nothing new")

    def apply_updates(self, playbook_id, curator_output):
        return []


def _setup(tmp_path):
    pm = PlaybookManager(storage_path=str(tmp_path / "playbooks"))
    pm.get_or_create_playbook("pb")
    used, unused = (
        pm.add_bullet("pb", BulletCreate(section=SECTION, content=c)) for c in ("used", "unused")
    )
    return pm, used.id, unused.id


def _run(tmp_path, pm, green, *, tag):
    runner = TDDCycleRunner(
        _Pod(green), max_green_attempts=1, playbook_id="pb",
        reflector=_Reflector(), curator=_Curator(pm), tag_retrieved_bullets=tag,
    )
    runner.run(PodSpec(
        feature_requirement="do the thing",
        test_file=tmp_path / "test_x.py",
        implementation_file=tmp_path / "x.py",
        cycle_number=1,
    ))


def _counts(pm, bullet_id):
    bullet = next(b for b in pm.get_section_bullets("pb", SECTION) if b.id == bullet_id)
    return bullet.helpful_count, bullet.harmful_count


def test_green_pass_marks_only_the_retrieved_bullets_helpful(tmp_path):
    pm, used, unused = _setup(tmp_path)
    _run(tmp_path, pm, PhaseResult(passed=True, output="1 passed", retrieved_bullet_ids=[used]), tag=True)
    assert _counts(pm, used) == (1, 0)
    assert _counts(pm, unused) == (0, 0)


def test_green_whose_tests_ran_and_failed_marks_them_harmful(tmp_path):
    pm, used, _ = _setup(tmp_path)
    green = PhaseResult(passed=False, output="1 failed: assert 1 == 2", retrieved_bullet_ids=[used])
    _run(tmp_path, pm, green, tag=True)
    assert _counts(pm, used) == (0, 1)


def test_green_that_never_ran_the_tests_records_nothing(tmp_path):
    # Prose reply / patch that didn't apply / quota: the model's failure,
    # not the guidance's.
    pm, used, _ = _setup(tmp_path)
    green = PhaseResult(passed=False, output="", error="PATCH_APPLY_FAILED: x", retrieved_bullet_ids=[used])
    _run(tmp_path, pm, green, tag=True)
    assert _counts(pm, used) == (0, 0)


def test_nothing_is_recorded_unless_retrieval_is_selective(tmp_path):
    pm, used, _ = _setup(tmp_path)
    _run(tmp_path, pm, PhaseResult(passed=True, output="1 passed", retrieved_bullet_ids=[used]), tag=False)
    assert _counts(pm, used) == (0, 0)


def test_worker_records_no_ids_when_cgr3_breaks_and_it_falls_back_to_the_whole_section(tmp_path):
    pm, used, unused = _setup(tmp_path)

    class _BrokenRetrieval:
        def get_guidance_for_implementation(self, *args, **kwargs):
            raise RuntimeError("index unavailable")

    class _LLM:
        provider, model = "fake", "fake"

    worker = WorkerAgent(_LLM(), playbook_manager=pm, retrieval_service=_BrokenRetrieval())
    bullets = worker._get_bullets("do the thing")
    assert sorted(bullets) == ["unused", "used"]  # guidance is still given...
    assert worker.last_retrieved_bullet_ids == []  # ...but not attributed
