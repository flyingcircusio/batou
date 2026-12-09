"""zest.releaser integration for the batou release process.

Registered in the ``[tool.zest-releaser]`` section of ``pyproject.toml``:

- ``prereleaser.before`` checks the release preconditions (main branch,
  clean working copy) and disables zest.releaser's own history file
  handling: the changelog belongs to scriv.

- ``prereleaser.middle`` collects the fragments from ``CHANGES.d`` into
  ``CHANGES.md``, using the release version zest.releaser just asked
  for. The version is passed explicitly, as ``pyproject.toml`` is only
  updated with the release version later on.

- ``prereleaser.after`` updates ``uv.lock`` for the changed version in
  ``pyproject.toml`` and commits it, since zest.releaser has already
  made its own commit at that point. The lock file commit is included
  in the tag created right afterwards.

- ``postreleaser.before`` disables zest.releaser's history file
  handling, so no ``(unreleased)`` section gets inserted: fragments
  simply accumulate until the next release.

- ``postreleaser.after`` updates ``uv.lock`` for the next development
  version and commits and pushes it, since zest.releaser has already
  made its own commit and push at that point.

Run releases with ``uv run --group release fullrelease``: it installs
batou (for these hooks) as well as scriv and zest.releaser into the
same environment and provides ``uv`` on the ``PATH``.
"""

import subprocess
import sys


def check_preconditions(data):
    """Only release from a clean checkout of main."""
    if data["name"] != "batou":
        return
    branch = subprocess.run(
        ["git", "rev-parse", "--abbrev-ref", "HEAD"],
        cwd=data["workingdir"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    if branch != "main":
        raise RuntimeError(
            f"ERROR: can only release from main. We are on {branch}"
        )
    changes = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=data["workingdir"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    if changes:
        raise RuntimeError(f"ERROR: there are changes:\n{changes}")


def disable_history_update(data):
    """Let scriv own CHANGES.md, zest.releaser should not touch it."""
    if data["name"] != "batou":
        return
    data["update_history"] = False


def collect_changelog(data):
    """Collect the changelog fragments with the version to be released."""
    if data["name"] != "batou":
        return
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "scriv",
            "collect",
            "--version",
            data["new_version"],
        ],
        cwd=data["workingdir"],
        check=False,
    )
    if result.returncode == 2:
        # No fragments pending, e.g. a release without user-visible
        # changes.
        return
    if result.returncode:
        raise RuntimeError(
            "scriv collect failed with exit code "
            f"{result.returncode}, is scriv installed?"
        )


def update_uv_lockfile_pre(data):
    """Update uv.lock for the release version and commit it.

    zest.releaser has already committed the release version bump (and
    the collected changelog) when this runs; the commit made here is
    included in the release tag created right afterwards.
    """
    subprocess.check_call(["uv", "lock"], cwd=data["workingdir"])
    subprocess.check_call(
        ["git", "commit", "-a", "-m", "release: update lock file"],
        cwd=data["workingdir"],
    )


def update_uv_lockfile_post(data):
    """Update uv.lock for the next development version, commit and push.

    zest.releaser has already committed and pushed the development
    version bump when this runs.
    """
    update_uv_lockfile_pre(data)
    subprocess.check_call(["git", "push"], cwd=data["workingdir"])
