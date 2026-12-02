"""e_infra.infra.proxy: lazy singletons — nothing built at construction, exactly one build on first access."""

from earbiter.infra.proxy import LazyProxy


async def test_proxy_defers_the_build() -> None:
    calls: list[int] = []

    def build() -> list[int]:
        calls.append(1)
        return calls

    proxy: LazyProxy[list[int]] = LazyProxy(build)
    ### Constructing the proxy at module level runs nothing.
    assert calls == []
    assert proxy.count(7) == 0
    ### The build fires exactly on the first attribute access.
    assert calls == [1]


async def test_proxy_builds_exactly_once() -> None:
    builds: list[int] = []

    def build() -> list[int]:
        builds.append(1)
        return []

    proxy: LazyProxy[list[int]] = LazyProxy(build)
    proxy.append(7)
    proxy.append(8)
    ### The build ran once, both touches hit the same instance.
    assert builds == [1]
    assert proxy.count(8) == 1
