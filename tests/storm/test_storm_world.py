"""An episode meets a reader: when its store is off the monitor's list on its day, it is
played on a store the monitor still reads (``World._place``)."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from tests.storm.machine import Machine
from tests.storm.world import FIRST_DAY, Episode, World


def _world(episodes: list[Episode], days: int = 3) -> World:
    return World(seed=1223, scale=40, episodes=episodes, stores=12, pool=2, days=days)


def test_an_episode_stays_on_its_store_while_the_monitor_reads_it() -> None:
    world = _world([Episode(1, "storm-005", ("sale_start", "x100"))])
    world.begin_day(FIRST_DAY)
    world.begin_day(FIRST_DAY + timedelta(days=1), readable=set(world.shops))
    assert set(world.shops["storm-005"].active) == {"sale_start", "x100"}
    assert world.moved_episodes == []


def test_an_episode_of_a_store_off_the_list_is_played_on_a_store_that_is_read() -> None:
    episodes = [
        Episode(1, "storm-005", ("sale_start", "x100")),
        Episode(1, "storm-006", ("halves",)),
        Episode(3, "storm-007", ("doubles",)),  # within three days: not a stand-in
    ]
    world = _world(episodes, days=4)
    world.begin_day(FIRST_DAY)
    readable = set(world.shops) - {"storm-005", "storm-001"}
    world.begin_day(FIRST_DAY + timedelta(days=1), readable=readable)
    assert not world.shops["storm-005"].active
    (moved,) = world.moved_episodes
    assert moved["planned"] == "storm-005"
    other = world.shops[moved["played_on"]]
    assert set(other.active) == {"sale_start", "x100"}
    assert other.sid in readable
    assert other.sid not in {"storm-006", "storm-007"}
    assert set(world.shops["storm-006"].active) == {"halves"}
    # The same storm gives the same stand-in.
    again = _world(episodes, days=4)
    again.begin_day(FIRST_DAY)
    again.begin_day(FIRST_DAY + timedelta(days=1), readable=readable)
    assert again.moved_episodes == world.moved_episodes


def test_with_no_store_to_play_on_an_episode_waits_and_is_written_down_at_the_end() -> None:
    world = _world([Episode(1, "storm-005", ("sale_start",))], days=3)
    world.begin_day(FIRST_DAY)
    world.begin_day(FIRST_DAY + timedelta(days=1), readable=set())
    assert world.moved_episodes == []
    assert world.unplayed == []
    world.begin_day(FIRST_DAY + timedelta(days=2), readable=set())
    assert world.unplayed == [{"day": 2, "planned": "storm-005", "troubles": ["sale_start"]}]


def test_a_step_of_the_storm_runs_in_the_runners_checkout(tmp_path: Path) -> None:
    """The workflow's shard step names no ``--data``: it reads the price, pace and
    currency memories from ``data`` of the directory it runs in. In the storm that is the
    runner's checkout, never this repository."""
    machine = Machine(tmp_path / "storm", _world([]), say=lambda _line: None)
    machine.runner.mkdir(parents=True)
    here = Path.cwd()

    def step(_argv: list[str]) -> int:
        print(Path.cwd())
        return 0

    code, out = machine._call(step, [])
    assert (code, Path(out.strip())) == (0, machine.runner.resolve())
    assert Path.cwd() == here
