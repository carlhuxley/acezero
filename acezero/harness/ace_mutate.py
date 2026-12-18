# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Run every mutant of one module in a single sandbox session.

Used by PodmanRunner.run_mutants (features/mutation_advice.feature, glue),
which copies this file into the workspace as _ace_mutate.py, with each
mutant's source as _ace_mutants/<n>.txt, and runs it once:

    python -B -P _ace_mutate.py <module> <test timeout> <mutant timeout> <test id>...

It runs the tests first against the module as it stands (the baseline),
then once per mutant, each in its own `python -m pytest -x` process with
this file loaded as a plugin (-p _ace_mutate). The plugin puts an import
hook first on sys.meta_path that compiles the mutant's source in place of
<module>, under the module's own file name, so the read-only workspace is
written only once. It prints one line per run:

    ACE-MUTANT baseline passed|failed
    ACE-MUTANT <n> survived|killed|error

A mutant survives when its run passes, and is killed when it fails (exit
1), cannot be collected (exit 2) or runs out of time. Any other exit is an
error. When the baseline fails no mutant is run: every mutant would be
killed by a test that fails anyway.

Hand-written: it uses os, sys and subprocess, which ACE's import filter
blocks in generated code (as ace_calltrace.py). Standard library only: it
runs inside the sandbox image.
"""

import importlib.machinery
import importlib.util
import os
import subprocess
import sys

_MUTANT_DIR = "_ace_mutants"


class _MutantFinder:
    """Find `module` as usual, then load the mutant's source instead."""

    def __init__(self, module: str, source: str):
        self._module = module
        self._source = source

    def find_spec(self, name, path=None, target=None):
        if name != self._module:
            return None
        sys.meta_path.remove(self)
        try:
            spec = importlib.util.find_spec(name)
        finally:
            sys.meta_path.insert(0, self)
        if spec is None or not spec.origin or not spec.origin.endswith(".py"):
            return None
        spec.loader = _MutantLoader(name, spec.origin, self._source)
        return spec


class _MutantLoader(importlib.machinery.SourceFileLoader):
    def __init__(self, fullname, path, source):
        super().__init__(fullname, path)
        self._source = source

    def get_code(self, fullname):
        return compile(self._source, self.path, "exec", dont_inherit=True)


def _install_from_environment() -> None:
    module = os.environ.get("ACE_MUTANT_MODULE")
    path = os.environ.get("ACE_MUTANT_FILE")
    if not module or not path:
        return
    with open(path, encoding="utf-8") as handle:
        sys.meta_path.insert(0, _MutantFinder(module, handle.read()))


def _pytest(test_ids, test_timeout, run_timeout, env):
    # pytest-timeout is in the sandbox image; elsewhere the run's own limit
    # still applies.
    per_test = [f"--timeout={test_timeout}"] if importlib.util.find_spec("pytest_timeout") else []
    command = [
        sys.executable, "-B", "-P", "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider",
        *per_test, *test_ids,
    ]
    try:
        return subprocess.run(
            command, env=env, timeout=run_timeout, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, check=False,
        ).returncode
    except subprocess.TimeoutExpired:
        return None


def main(argv: list[str]) -> int:
    module, test_timeout, run_timeout, *test_ids = argv
    test_timeout, run_timeout = int(test_timeout), int(run_timeout)
    base_env = dict(os.environ)
    base_env.pop("ACE_MUTANT_MODULE", None)
    base_env.pop("ACE_MUTANT_FILE", None)
    if _pytest(test_ids, test_timeout, run_timeout, base_env) != 0:
        print("ACE-MUTANT baseline failed", flush=True)
        return 0
    print("ACE-MUTANT baseline passed", flush=True)
    here = os.path.dirname(os.path.abspath(__file__))
    names = sorted(
        (name for name in os.listdir(os.path.join(here, _MUTANT_DIR)) if name.endswith(".txt")),
        key=lambda name: int(name[:-4]),
    )
    for name in names:
        env = dict(base_env)
        env["ACE_MUTANT_MODULE"] = module
        env["ACE_MUTANT_FILE"] = os.path.join(here, _MUTANT_DIR, name)
        env["PYTHONPATH"] = os.pathsep.join(filter(None, [here, env.get("PYTHONPATH", "")]))
        code = _pytest([*test_ids, "-p", "_ace_mutate"], test_timeout, run_timeout, env)
        outcome = "survived" if code == 0 else "killed" if code in (1, 2, None) else "error"
        print(f"ACE-MUTANT {name[:-4]} {outcome}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
else:
    _install_from_environment()
