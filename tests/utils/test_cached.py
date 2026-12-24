from __future__ import annotations

from counterweight._utils import CACHES
from counterweight._utils import cached


def test_cached_calls_the_function_once_for_each_argument_until_its_cache_is_full() -> None:
    called: list[int] = []

    @cached(maxsize=2)
    def doubled(x: int) -> int:
        called.append(x)
        return 2 * x

    assert [doubled(x) for x in (3, 3, 4, 5, 3)] == [6, 6, 8, 10, 6]
    assert called == [3, 4, 5, 3]


def test_cached_registers_the_cache_it_makes() -> None:
    @cached(maxsize=2)
    def doubled(x: int) -> int:  # pragma: never runs
        return 2 * x

    assert doubled in CACHES
