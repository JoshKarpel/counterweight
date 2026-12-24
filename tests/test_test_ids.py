import json
import subprocess
import sys

COLLECT_TWICE = """
import json, sys
import pytest

class Collected:
    def pytest_collection_modifyitems(self, items):
        self.ids = [item.nodeid for item in items]

def collect():
    collected = Collected()
    assert pytest.main(["--collect-only", "-qqq", *sys.argv[1:]], plugins=[collected]) == 0
    return collected.ids

print(json.dumps([collect(), collect()]))
"""


def test_every_test_keeps_its_id_when_one_process_collects_it_again() -> None:
    """Mutmut names the tests to run by the IDs an earlier collection in its process gave them,
    and pytest runs nothing when it can't find one of them.

    pytest 9.2.0 and earlier escape an ID that `ids=` makes again each time they collect it
    ([#15370](https://github.com/pytest-dev/pytest/issues/15370)),
    so where `ids=` would make one with a backslash or anything but ASCII,
    write a plain ID instead: `pytest.param(..., id="...")`.
    """
    result = subprocess.run(
        [sys.executable, "-c", COLLECT_TWICE, "tests"],
        capture_output=True,
        text=True,
        check=True,
    )
    first, second = json.loads(result.stdout.splitlines()[-1])

    assert len(first) > 1
    assert set(first) - set(second) == set()
