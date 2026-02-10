from governor.diff import DiffResult
from governor.scope import filter_diff


def test_scope_filter_excludes():
    """Test case."""
    diff = DiffResult(
        changed_files=["README.md", "lib/governor/run.py"],
        total_added=3,
        total_removed=1,
        changed_lines={"README.md": {1}, "lib/governor/run.py": {1}},
        file_stats={"README.md": (2, 0), "lib/governor/run.py": (1, 1)},
    )
    scoped = filter_diff(diff, include=["governor/**"], exclude=[])
    assert scoped.changed_files == ["lib/governor/run.py"]
    assert scoped.total_added == 1
    assert scoped.total_removed == 1
