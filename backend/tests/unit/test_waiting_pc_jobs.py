"""The jobs ``deploy/home-setup.ps1`` queues must be ones the runner accepts."""

from pathlib import Path

import pytest

from ontheclock.jobs.spec import parse_job, plan

FOLDER = Path(__file__).parents[3] / "deploy" / "pc-jobs"
FILES = sorted(FOLDER.glob("*.json"))


def test_there_are_files_or_the_folder_says_why() -> None:
    assert (FOLDER / "README.md").is_file()


@pytest.mark.parametrize("path", FILES, ids=lambda path: path.stem)
def test_the_runner_accepts_the_job(path: Path, tmp_path: Path) -> None:
    (tmp_path / "sleeper-big").mkdir()
    job = parse_job(path.read_text(encoding="utf-8"))
    assert job.id == path.stem
    assert plan(job, tmp_path).job.command == "predict train"


def test_no_two_jobs_write_the_same_folder() -> None:
    outs = [parse_job(path.read_text(encoding="utf-8")).args["out"] for path in FILES]
    assert len(outs) == len(set(outs))
