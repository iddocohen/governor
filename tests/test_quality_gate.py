import subprocess

from governor.quality_gate import run_gate


def test_run_gate_no_changed_files(monkeypatch, tmp_path):
    """Gate should skip when no Python files changed between identical SHAs."""
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run("git init", cwd=repo, shell=True, check=True, stdout=subprocess.DEVNULL)
    (repo / "stub.py").write_text("x=1\n")
    subprocess.run("git add stub.py", cwd=repo, shell=True, check=True)
    subprocess.run(
        "git commit -m init",
        cwd=repo,
        shell=True,
        check=True,
        stdout=subprocess.DEVNULL,
    )

    monkeypatch.setenv("GOV_BASE_SHA", "HEAD")
    monkeypatch.setenv("GOV_HEAD_SHA", "HEAD")
    # With no changed files between identical SHAs, gate should skip and succeed
    assert run_gate("ruff_strict", "HEAD", "HEAD", str(repo)) == 0
