# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""The sandbox images ACE runs generated code in, and how to build them.

Their definitions ship inside the package (acezero/harness/), so an
installed ACE can build them with `ace setup`, no clone needed. Each build
gets a small temporary context: a copy of acezero/harness/ (without
node_modules or caches) plus exactly the acezero/ sources the Containerfile
COPYs, read from its COPY lines. That keeps the context the same from a
source checkout or from site-packages, and never sends either whole.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

HARNESS_DIR = Path(__file__).resolve().parents[1] / "harness"
# The directory holding the acezero package: the repository root in a
# checkout, site-packages when installed.
PACKAGE_ROOT = Path(__file__).resolve().parents[2]

_SKIP = shutil.ignore_patterns("node_modules", "__pycache__", "*.pyc")
_COPY_PACKAGE_SOURCE = re.compile(r"^\s*COPY\s+(acezero/\S*)\s", re.MULTILINE)


@dataclass(frozen=True)
class HarnessImage:
    name: str
    tag: str
    containerfile: Path
    purpose: str


IMAGES = {
    image.name: image
    for image in (
        HarnessImage("python", "localhost/ace-harness:latest",
                     HARNESS_DIR / "Containerfile", "Python projects"),
        HarnessImage("typescript", "localhost/ace-ts-harness:latest",
                     HARNESS_DIR / "Containerfile.ts", "TypeScript projects"),
        HarnessImage("go", "localhost/ace-go-harness:latest",
                     HARNESS_DIR / "Containerfile.go", "Go projects"),
        HarnessImage("rust", "localhost/ace-rust-harness:latest",
                     HARNESS_DIR / "Containerfile.rust", "Rust projects"),
        HarnessImage("simulation", "localhost/ace-sim-harness:latest",
                     HARNESS_DIR / "Containerfile.simulation",
                     "the PyBullet simulation pod"),
    )
}


def package_sources(containerfile: Path) -> list[str]:
    """The acezero/ paths a Containerfile COPYs, in order."""
    return _COPY_PACKAGE_SOURCE.findall(containerfile.read_text(encoding="utf-8"))


def prepare_context(image: HarnessImage, dest: Path) -> None:
    """Fill `dest` with the build context for `image`."""
    shutil.copytree(HARNESS_DIR, dest, ignore=_SKIP, dirs_exist_ok=True)
    for source in package_sources(image.containerfile):
        src = PACKAGE_ROOT / source
        target = dest / source
        if src.is_dir():
            shutil.copytree(src, target, ignore=_SKIP, dirs_exist_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, target)


def build_command(image: HarnessImage, context: Path) -> list[str]:
    return [
        "podman", "build",
        "-f", str(context / image.containerfile.name),
        "-t", image.tag,
        str(context),
    ]


def build(name: str, *, tag: str | None = None, run=None) -> None:
    """Build one image (podman caches, so a rebuild with nothing changed is
    quick). Raises KeyError for an unknown name and CalledProcessError if
    podman fails."""
    image = IMAGES[name]
    if tag is not None:
        image = HarnessImage(image.name, tag, image.containerfile, image.purpose)
    run = run or subprocess.run
    with tempfile.TemporaryDirectory(prefix="ace-harness-") as tmp:
        context = Path(tmp)
        prepare_context(image, context)
        run(build_command(image, context), check=True)


def _podman_available() -> bool:
    return shutil.which("podman") is not None
