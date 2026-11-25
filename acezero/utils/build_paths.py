# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Which test file a build writes: the module's own name for a new module,
without moving the tests of a feature already built.

Spec: features/build_paths.feature. Pure and stdlib only; acezero/cli/factory.py
calls it for both the build and file_paths_for.
"""

from pathlib import Path


def test_file_for(
    test_dir, feature_path, impl_file=None, *, test_file=None, exists=None, built_before=False
):
    """The test file for a build of feature_path; the first rule wins:

    1. test_file (`ace tdd --test`), without looking at the disk;
    2. test_<feature stem>.py when it exists (a feature built before);
    3. test_<impl stem>.py when impl_file is given and built_before is true,
       or when that file does not exist (a new module);
    4. test_<feature stem>.py.
    """
    if test_file is not None:
        return test_file
    exists = exists or Path.exists
    feature_test = test_dir / f"test_{Path(feature_path).stem}.py"
    if exists(feature_test):
        return feature_test
    if impl_file is not None:
        module_test = test_dir / f"test_{Path(impl_file).stem}.py"
        # Same stems give the same path, already checked by rule 2.
        if module_test != feature_test and (
            built_before or not exists(module_test)
        ):
            return module_test
    return feature_test


# The name starts with "test": without this, pytest collects the imported
# function as a test in every module that imports it.
test_file_for.__test__ = False



def namesakes(impl_file, module_files):
    """The paths in module_files named like impl_file (same file name),
    other than impl_file itself, sorted."""
    return sorted(
        Path(path) for path in module_files
        if Path(path).name == Path(impl_file).name and Path(path) != Path(impl_file)
    )


def _shown(path, project_root):
    """path relative to project_root as POSIX, else its own POSIX form."""
    try:
        return Path(path).relative_to(project_root).as_posix()
    except ValueError:
        return Path(path).as_posix()


def impl_refusal(impl_file, module_files, project_root):
    """The one-line refusal for a new --impl whose file name another module
    already has, or None when none does. The caller checks impl_file does
    not exist (an --impl that exists is never refused)."""
    found = namesakes(impl_file, module_files)
    if not found:
        return None
    shown = ", ".join(_shown(path, project_root) for path in found)
    return (
        f"error: --impl {_shown(impl_file, project_root)} does not exist, but a module "
        f"of that name does: {shown}; pass that path, or add --new-module to create it anyway"
    )
