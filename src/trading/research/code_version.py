"""Which code produced a result."""

import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class CodeVersion:
    commits: Mapping[str, str]  # repository name -> commit
    is_committed: bool  # False if any repository has changed or untracked files


def code_version(repositories: Mapping[str, Path]) -> CodeVersion:
    """Look up several repositories, because strategies live outside this one."""
    return CodeVersion(
        commits={name: _git(path, "rev-parse", "HEAD") for name, path in repositories.items()},
        is_committed=not any(_git(path, "status", "--porcelain") for path in repositories.values()),
    )


def _git(repository: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repository), *arguments], capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        raise OSError(f"git {arguments[0]} failed in {repository}: {result.stderr.strip()}")
    return result.stdout.strip()
