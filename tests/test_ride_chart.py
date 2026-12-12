from datetime import datetime, timedelta, timezone
from matplotlib.figure import Figure
from src.ui import theme as t
from src.ui.ride_chart import save_ride_image, smooth, time_tick_step, zone_runs, draw_ride_chart
from src.workout.recorder import RideRecording

T0 = datetime(2026, 12, 12, 9, 0, tzinfo=timezone.utc)
Z1, Z2, Z4 = (t.ZONES[i][2] for i in (0, 1, 3))


def ride(targets, ftp=200):
    rec = RideRecording("Test ride", ftp)
    for i, target in enumerate(targets):
        rec.add_sample(target + 5, 90, 140, 30.0, 0, now=T0 + timedelta(seconds=i), target=target)
    return rec


def test_samples_keep_their_target():
    rec = ride([100, 180])
    assert [s.target for s in rec.samples] == [100, 180]


def test_zone_runs_group_seconds_by_zone():
    # 100 W and 110 W are both Z1 at FTP 200; 140 W is Z2; 200 W is Z4.
    assert zone_runs([100, 110, 140, 140, 200], 200) == [(0, 2, Z1), (2, 4, Z2), (4, 5, Z4)]


def test_zone_runs_skip_seconds_without_target():
    assert zone_runs([0, 100, 0, 0, 100], 200) == [(1, 2, Z1), (4, 5, Z1)]
    assert zone_runs([], 200) == []


def test_smooth_is_a_centred_average():
    assert smooth([0, 10, 20, 30, 40], window=3) == [5, 10, 20, 30, 35]


def test_time_ticks_are_round_and_few():
    assert time_tick_step(300) == 60
    assert time_tick_step(3600) == 600
    assert time_tick_step(4 * 3600) == 1800
    assert 10 * 3600 / time_tick_step(10 * 3600) <= 8


def test_chart_draws_target_blocks_and_power_line():
    ax = Figure().add_subplot()
    draw_ride_chart(ax, ride([100] * 60 + [200] * 60))
    assert len(ax.collections) == 2  # one fill per zone block
    assert len(ax.lines[0].get_xdata()) == 120


def test_chart_handles_empty_ride():
    ax = Figure().add_subplot()
    draw_ride_chart(ax, RideRecording("Empty", 200))
    assert ax.get_xlim() == (0, 1)


def test_save_ride_image_writes_png(tmp_path):
    path = save_ride_image(ride([100] * 60 + [200] * 60), tmp_path / "rides" / "ride.png")
    assert path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
