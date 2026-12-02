"""tests/unit/earbiter/logic/arbiters/arbiter/test_arbiter: the house's own scenarios, then the invariants under any world."""

from dataclasses import replace
from typing import Final

from hypothesis import given, settings
from hypothesis import strategies as st

from earbiter.logic.arbiters.arbiter.arbiter import MemoryArbiter
from earbiter.logic.arbiters.arbiter.models import (
    Action,
    Device,
    Hold,
    Phase,
    SetLimit,
    Sleep,
    Start,
    State,
    Tenant,
    TenantClass,
    Wake,
    Yield,
)

GIB: Final = 2**30
MIB: Final = 2**20
RESIDUE: Final = 1 * GIB
CARD: Final = Device(index=0, total=24 * GIB, margin=1 * GIB)
ARBITER: Final = MemoryArbiter(tolerance=64 * MIB)
VLLM: Final = Tenant(
    "vllm",
    TenantClass.ELASTIC,
    0,
    Phase.AWAKE,
    request=19 * GIB,
    yields=Yield.KVCACHED,
    measured=18 * GIB,
    kv_charged=0,
)
EMBED: Final = Tenant("embed", TenantClass.RESIDENT, 0, Phase.AWAKE, measured=1600 * MIB)
RERANK: Final = Tenant("reranker", TenantClass.RESIDENT, 0, Phase.AWAKE, measured=1000 * MIB)
DOCLING: Final = Tenant("docling", TenantClass.BURST, 0, Phase.AWAKE, request=10 * GIB)
MOSS: Final = Tenant("moss", TenantClass.EXCLUSIVE, 0, Phase.PENDING, request=14 * GIB)


def _apply(state: State, actions: tuple[Action, ...]) -> State:
    """The world after the actions land as the runner carries them."""
    phases = {
        **{a.tenant: Phase.ASLEEP for a in actions if isinstance(a, Sleep)},
        **{a.tenant: Phase.AWAKE for a in actions if isinstance(a, Wake | Start)},
    }
    limits = {a.tenant: a.limit for a in actions if isinstance(a, SetLimit)}
    slept = {a.tenant for a in actions if isinstance(a, Sleep)}
    return replace(
        state,
        tenants=tuple(
            replace(
                t,
                phase=phases.get(t.name, t.phase),
                kv_limit=limits.get(t.name, t.kv_limit),
                measured=min(t.measured, RESIDUE) if t.name in slept else t.measured,
            )
            for t in state.tenants
        ),
    )


##### SCENARIOS #####


async def test_house_idle_sets_the_kv_limit_to_what_the_card_leaves() -> None:
    actions = ARBITER.run(State((CARD,), (VLLM, EMBED, RERANK)))
    budget = CARD.total - CARD.margin - EMBED.measured - RERANK.measured
    assert actions == (SetLimit("vllm", budget - VLLM.measured),)


async def test_house_limit_unchanged_within_tolerance_asks_nothing() -> None:
    budget = CARD.total - CARD.margin - EMBED.measured - RERANK.measured
    settled = replace(VLLM, kv_limit=budget - VLLM.measured + 32 * MIB)
    assert ARBITER.run(State((CARD,), (settled, EMBED, RERANK))) == ()


async def test_burst_that_outranks_and_leaves_no_room_sleeps_the_elastic() -> None:
    ranked = replace(DOCLING, priority=1)
    assert ARBITER.run(State((CARD,), (VLLM, EMBED, RERANK, ranked))) == (Sleep("vllm"),)


async def test_burst_it_outranks_leaves_the_elastic_awake_at_its_floor() -> None:
    actions = ARBITER.run(State((CARD,), (VLLM, EMBED, RERANK, DOCLING)))
    assert actions == (
        Hold("vllm", "the card is over-committed by tenants it outranks: kept awake at its floor"),
        SetLimit("vllm", VLLM.request - VLLM.measured),
    )


async def test_burst_that_needs_the_elastic_holds_instead_of_sleeping_it() -> None:
    needy = replace(DOCLING, needs=frozenset({"vllm"}), priority=1)
    (action,) = ARBITER.run(State((CARD,), (VLLM, EMBED, RERANK, needy)))
    assert isinstance(action, Hold)
    assert action.tenant == "vllm"
    assert "docling" in action.reason


async def test_burst_gone_wakes_the_elastic() -> None:
    asleep = replace(VLLM, phase=Phase.ASLEEP, measured=1 * GIB)
    assert ARBITER.run(State((CARD,), (asleep, EMBED, RERANK))) == (Wake("vllm"),)


async def test_exclusive_asked_sleeps_the_elastic_first_and_starts_after() -> None:
    first = State((CARD,), (VLLM, EMBED, RERANK, MOSS))
    assert ARBITER.run(first) == (Sleep("vllm"), Hold("moss", "elastic tenants are still awake"))
    second = _apply(first, (Sleep("vllm"),))
    assert ARBITER.run(second) == (Start("moss"),)


async def test_exclusive_running_keeps_the_elastic_asleep() -> None:
    asleep = replace(VLLM, phase=Phase.ASLEEP)
    running = replace(MOSS, phase=Phase.AWAKE)
    assert ARBITER.run(State((CARD,), (asleep, EMBED, RERANK, running))) == ()


async def test_second_exclusive_waits_for_the_first() -> None:
    running = replace(MOSS, phase=Phase.AWAKE)
    other = Tenant("h2o", TenantClass.EXCLUSIVE, 0, Phase.PENDING, request=8 * GIB)
    assert ARBITER.run(State((CARD,), (running, other))) == (Hold("h2o", "moss holds the card"),)


async def test_exclusive_that_does_not_fit_holds() -> None:
    huge = replace(MOSS, request=40 * GIB)
    (action,) = ARBITER.run(State((CARD,), (huge,)))
    assert isinstance(action, Hold)
    assert action.tenant == "moss"


async def test_pending_exclusives_queue_by_priority() -> None:
    low = replace(MOSS, name="low", priority=0)
    high = replace(MOSS, name="high", priority=5)
    assert ARBITER.run(State((CARD,), (low, high))) == (Start("high"), Hold("low", "waits behind high"))


async def test_elastics_by_priority_the_lower_one_sleeps() -> None:
    small = Tenant("small", TenantClass.ELASTIC, 0, Phase.AWAKE, request=8 * GIB, priority=0, measured=8 * GIB)
    big = replace(VLLM, priority=1)
    actions = ARBITER.run(State((CARD,), (big, small)))
    assert Sleep("small") in actions
    assert not any(isinstance(a, Sleep) and a.tenant == "vllm" for a in actions)


async def test_a_needed_elastic_that_does_not_fit_still_counts() -> None:
    needy = Tenant("e", TenantClass.ELASTIC, 0, Phase.AWAKE, needs=frozenset({"a"}), yields=Yield.KVCACHED)
    first = replace(VLLM, name="f", priority=1, request=12 * GIB, measured=0)
    held = replace(VLLM, name="a", request=12 * GIB, measured=0)
    actions = ARBITER.run(State((CARD,), (first, held, needy)))
    assert Hold("a", "it does not fit, but e needs it") in actions
    assert Sleep("e") in actions


async def test_footprint_past_request_holds_the_limit() -> None:
    swollen = replace(VLLM, measured=30 * GIB, request=19 * GIB)
    (action,) = ARBITER.run(State((Device(0, 64 * GIB, GIB),), (swollen,)))
    assert isinstance(action, Hold)


async def test_burst_asked_never_sleeps_an_elastic_of_its_priority() -> None:
    asked = replace(DOCLING, phase=Phase.PENDING)
    actions = ARBITER.run(State((CARD,), (VLLM, EMBED, RERANK, asked)))
    assert Hold("docling", "it would put to sleep an elastic tenant of its priority or higher") in actions
    assert not any(isinstance(a, Sleep) for a in actions)


async def test_burst_of_higher_priority_sleeps_the_elastic_first_and_starts_after() -> None:
    asked = replace(DOCLING, phase=Phase.PENDING, priority=1)
    first = State((CARD,), (VLLM, EMBED, RERANK, asked))
    assert ARBITER.run(first) == (Sleep("vllm"), Hold("docling", "its card is not ready for it"))
    assert ARBITER.run(_apply(first, (Sleep("vllm"),))) == (Start("docling"),)


async def test_burst_asked_that_fits_starts_at_once() -> None:
    small = replace(DOCLING, phase=Phase.PENDING, request=1 * GIB)
    actions = ARBITER.run(State((CARD,), (VLLM, EMBED, RERANK, small)))
    assert Start("docling") in actions
    assert not any(isinstance(a, Sleep) for a in actions)


async def test_foreign_memory_is_never_given_away() -> None:
    busy = replace(CARD, foreign=4 * GIB)
    hold, limit = ARBITER.run(State((busy,), (VLLM, EMBED, RERANK)))
    assert isinstance(hold, Hold)
    assert limit == SetLimit("vllm", VLLM.request - VLLM.measured)


async def test_a_sleeping_engine_still_holds_its_context() -> None:
    asleep = replace(VLLM, phase=Phase.ASLEEP, measured=RESIDUE)
    big = replace(MOSS, request=CARD.total - CARD.margin - RESIDUE // 2)
    (action,) = ARBITER.run(State((CARD,), (asleep, big)))
    assert isinstance(action, Hold)
    assert ARBITER.run(State((CARD,), (asleep, replace(big, request=big.request - RESIDUE)))) == (Start("moss"),)


async def test_devices_are_arbitrated_apart() -> None:
    other = Device(index=1, total=24 * GIB, margin=GIB)
    on_one = replace(DOCLING, gpu=1)
    actions = ARBITER.run(State((CARD, other), (VLLM, EMBED, RERANK, on_one)))
    assert not any(isinstance(a, Sleep) for a in actions)


##### INVARIANTS #####

_BYTES = st.integers(min_value=0, max_value=30).map(lambda g: g * GIB)


@st.composite
def _worlds(draw: st.DrawFn) -> State:
    names = draw(st.lists(st.sampled_from("abcdefgh"), min_size=1, max_size=8, unique=True))
    tenants = tuple(
        Tenant(
            name=name,
            kind=(kind := draw(st.sampled_from(TenantClass))),
            gpu=draw(st.integers(0, 1)),
            phase=draw(st.sampled_from(Phase))
            if kind is TenantClass.EXCLUSIVE
            else draw(st.sampled_from([Phase.AWAKE, Phase.ASLEEP, Phase.STOPPED])),
            request=draw(_BYTES),
            priority=draw(st.integers(0, 3)),
            yields=draw(st.sampled_from(Yield)),
            needs=frozenset(draw(st.lists(st.sampled_from(names), max_size=2))) - {name},
            measured=(measured := draw(_BYTES)),
            kv_charged=draw(st.integers(0, measured)),
            kv_limit=draw(st.none() | _BYTES),
        )
        for name in names
    )
    foreign = draw(st.integers(0, 4)) * GIB
    return State((Device(0, 24 * GIB, GIB, foreign), Device(1, 48 * GIB, GIB)), tenants)


def _by_name(state: State) -> dict[str, Tenant]:
    return {t.name: t for t in state.tenants}


async def test_invariant_no_limit_under_the_floor() -> None:
    @settings(max_examples=400)
    @given(_worlds())
    def check(state: State) -> None:
        tenants = _by_name(state)
        for action in ARBITER.run(state):
            match action:
                case SetLimit(tenant=name, limit=limit):
                    t = tenants[name]
                    assert t.request - (t.measured - t.kv_charged) >= 0
                    assert limit >= t.request - (t.measured - t.kv_charged)
                case _:
                    pass

    check()


async def test_invariant_exclusive_starts_alone() -> None:
    @settings(max_examples=400)
    @given(_worlds())
    def check(state: State) -> None:
        tenants = _by_name(state)
        started = [tenants[a.tenant] for a in ARBITER.run(state) if isinstance(a, Start)]
        for t in started:
            peers = [p for p in state.tenants if p.gpu == t.gpu and p.name != t.name]
            assert not any(p.kind is TenantClass.EXCLUSIVE and p.phase is Phase.AWAKE for p in peers)
            assert not any(p.kind is TenantClass.ELASTIC and p.phase is Phase.AWAKE for p in peers)
        assert len({t.gpu for t in started}) == len(started)

    check()


async def test_invariant_a_needed_tenant_never_sleeps() -> None:
    @settings(max_examples=400)
    @given(_worlds())
    def check(state: State) -> None:
        needed = {n for t in state.tenants if t.phase in {Phase.AWAKE, Phase.PENDING} for n in t.needs}
        assert not any(isinstance(a, Sleep) and a.tenant in needed for a in ARBITER.run(state))

    check()


async def test_invariant_awake_elastics_fit_after_the_actions() -> None:
    @settings(max_examples=400)
    @given(_worlds())
    def check(state: State) -> None:
        actions = ARBITER.run(state)
        after = _apply(state, actions)
        held = {a.tenant for a in actions if isinstance(a, Hold)}
        for device in state.devices:
            here = [t for t in after.tenants if t.gpu == device.index]
            others = sum(
                t.measured if t.kind is TenantClass.RESIDENT else max(t.request, t.measured)
                for t in here
                if t.kind is not TenantClass.ELASTIC and t.phase is Phase.AWAKE
            )
            elastic = sum(
                t.request
                for t in here
                if t.kind is TenantClass.ELASTIC and t.phase is Phase.AWAKE and t.name not in held
            )
            assert elastic <= max(device.total - device.margin - device.foreign - others, 0) or elastic == 0

    check()


async def test_invariant_converges_without_flapping() -> None:
    """Every pass carried out, the world settles: a wake re-splits KV limits, a slept elastic lets an exclusive start,
    a slept dependant frees what it needed — each a pass, at most one per tenant — and nothing slept is woken again."""

    @settings(max_examples=400)
    @given(_worlds())
    def check(state: State) -> None:
        moves = (Sleep, Wake, SetLimit, Start)
        slept: set[str] = set()
        woken: set[str] = set()
        passes = [ARBITER.run(state)]
        world = state
        while [a for a in passes[-1] if isinstance(a, moves)] and len(passes) <= len(state.tenants) + 2:
            slept |= {a.tenant for a in passes[-1] if isinstance(a, Sleep)}
            woken |= {a.tenant for a in passes[-1] if isinstance(a, Wake)}
            world = _apply(world, passes[-1])
            passes.append(ARBITER.run(world))
        assert [a for a in passes[-1] if isinstance(a, moves)] == []
        assert not slept & woken

    check()
