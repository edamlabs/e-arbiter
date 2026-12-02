"""tests/unit/earbiter/providers/drivers/compute/container/docker/test_driver: the Docker driver over a fake daemon."""

from typing import TYPE_CHECKING, Final

import aiodocker
import pytest

from earbiter.infra.errors import ContainerError
from earbiter.models.providers.compute import Container, ContainerEvent
from earbiter.providers.drivers.compute.container.docker.driver import DockerDriver

if TYPE_CHECKING:
    from pathlib import Path

    from tests.unit.earbiter.providers.drivers.compute.container.docker.conftest import FakeDocker

ID: Final[str] = "ab" * 32
FAILURE: Final[aiodocker.DockerError] = aiodocker.DockerError(500, "boom")


async def test_docker_exit_closes_client(daemon: FakeDocker) -> None:
    async with DockerDriver():
        pass
    assert daemon.closed is True


async def test_docker_use_before_open_raises() -> None:
    with pytest.raises(ContainerError):
        await DockerDriver().health()


async def test_docker_health_true_when_daemon_answers(driver: DockerDriver) -> None:
    assert await driver.health() is True


async def test_docker_health_false_when_daemon_fails(driver: DockerDriver, daemon: FakeDocker) -> None:
    daemon.error = FAILURE
    assert await driver.health() is False


async def test_docker_containers_maps_listing(driver: DockerDriver, daemon: FakeDocker) -> None:
    daemon.containers.listed = [
        {"Names": ["/vllm"], "Id": "i1", "State": "running", "Labels": {"a": "b"}},
        {"Names": ["/idle"], "Id": "i2", "State": "exited", "Labels": None},
    ]
    assert await driver.containers() == (Container("vllm", "i1", True, {"a": "b"}), Container("idle", "i2", False, {}))


async def test_docker_containers_translates_error(driver: DockerDriver, daemon: FakeDocker) -> None:
    daemon.error = FAILURE
    with pytest.raises(ContainerError):
        await driver.containers()


async def test_docker_owners_finds_id_and_drops_the_rest(driver: DockerDriver, cgroups: Path) -> None:
    (cgroups / "1").write_text(f"0::/system.slice/docker-{ID}.scope\n")
    (cgroups / "2").write_text("0::/user.slice\n")
    ### pid 3 has no file: OSError means gone, so absent.
    assert await driver.owners([1, 2, 3]) == {1: ID}


async def test_docker_events_yields_only_start_and_die(driver: DockerDriver, daemon: FakeDocker) -> None:
    daemon.events.queue = [
        {"Action": "start", "Actor": {"Attributes": {"name": "vllm"}}},
        {"Action": "exec_create", "Actor": {"Attributes": {"name": "vllm"}}},
        {"Action": "die", "Actor": {"Attributes": {"name": "vllm"}}},
    ]
    assert [e async for e in driver.events()] == [ContainerEvent("vllm", "start"), ContainerEvent("vllm", "die")]


@pytest.mark.parametrize("action", ["start", "stop"])
async def test_docker_lifecycle_acts_on_container(driver: DockerDriver, daemon: FakeDocker, action: str) -> None:
    await getattr(driver, action)("vllm")
    assert daemon.calls == [action]


@pytest.mark.parametrize("action", ["start", "stop"])
async def test_docker_lifecycle_translates_error(driver: DockerDriver, daemon: FakeDocker, action: str) -> None:
    daemon.error = FAILURE
    with pytest.raises(ContainerError):
        await getattr(driver, action)("vllm")
