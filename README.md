# Van Rysel D500 & Zwift Click Training Companion App

A standalone Python desktop app for structured indoor training on the **Van Rysel Home Trainer D500**.
It runs ERG workouts, shows live telemetry on a large, glanceable dashboard, lets you design your own
workouts, records every ride, and uploads it to Strava. There is no 3D world: it is a focused training
companion.

---

## Features

- **ERG mode on the D500:** sets the trainer's target power every second from the current workout block
  and your FTP, over Bluetooth FTMS. Intensity can be nudged ±5% during the ride.
- **Workout screen:**
  - Large tiles for power, target power, the current interval with countdown and progress, cadence,
    heart rate, speed and average power.
  - Power and target are coloured by training zone (Z1–Z6, as % of FTP).
  - Target cadence per block: the cadence tile shows the target and turns green when you're within
    ±5 rpm, amber otherwise, with ↑/↓ telling you which way to go.
  - Zone-coloured workout profile with your live power trace, your heart rate (red line, bpm scale on the
    right) and a progress marker.
  - Start/pause, skip interval, end ride.
  - Speed is virtual: the speed your power would give you on a flat road with no wind, worked out from
    your power and weight. The trainer's own wheel speed is not used, because in ERG mode it follows your
    gear and cadence, not your effort.
- **Workout library:** 15 premade workouts, an easy, a moderate and a hard one for each of 20, 30, 40,
  50 and 60 minutes (recovery and endurance rides, tempo, sweet spot, threshold, over-unders, VO2 max).
  Each shows its profile, IF, estimated TSS and time in each zone; targets scale with your FTP.
- **Workout designer:**
  - Build a workout from warmup, steady, ramp, interval-set and cooldown blocks.
  - Edit duration, power (% FTP, with watts and zone shown), target cadence and an on-screen message per block.
  - Reorder, duplicate and delete blocks; click the profile to select one.
  - Live totals: duration, average intensity and estimated TSS.
  - Save as `.zwo` or ride it straight away.
- **Workout files:** import and export Zwift `.zwo` files (`Warmup`, `SteadyState`, `Ramp`, `Cooldown`).
- **Ride recording:** every ride is recorded at 1 Hz and saved automatically as a `.tcx` file with one lap
  per workout block. A summary screen shows duration, distance, average and normalized power, IF, TSS,
  energy, heart rate, cadence and a chart like the workout screen's: the target blocks in zone colours
  with your actual power on top. The same chart, with the key numbers, is saved as a `.png` image next to
  the ride, ready to add as a photo to the Strava activity.
- **Strava upload:** upload the ride as an indoor activity from the summary screen (see below).
- **Bluetooth pairing:** scan for and connect the trainer, the Zwift Click and a heart rate monitor.
- **Zwift Click controls:** control the whole app from the handlebars (see
  [Zwift Click controls](#zwift-click-controls)). Works with the Zwift Click v1 and v2.
- **Phone remote:** control the app and see your numbers from your phone's browser over Wi-Fi, no app to
  install (see [Phone remote](#phone-remote)).
- **Screen stays on:** the computer won't blank the screen, start the screensaver or sleep while the app is
  open, even though you never touch the keyboard or mouse during a ride.
- **Heart rate monitor:** any chest strap using the standard Bluetooth Heart Rate profile (Garmin HRM-Dual,
  HRM-Pro, HRM-Fit, Polar H9/H10, Wahoo TICKR, ...). Its heart rate is shown on the workout screen and saved
  with the ride; without a strap the app uses the heart rate the trainer reports, if any. The reading shows
  `--` when the strap loses skin contact or stops sending.
- **Simulation mode:** generates realistic power, cadence, heart rate and speed so you can use the whole
  app without hardware. Simulated rides are clearly marked as such. A connected heart rate strap keeps
  working in simulation mode, so you can test with your real heart rate.

### Limitations

- **`.zwo` import:** repeated interval sets (`<IntervalsT>`) are not supported yet. The designer saves
  interval sets as separate blocks instead.

---

## Project Structure

```
zwift/
├── main.py                 # Application entry point
├── requirements.txt        # Python (pip) dependencies
├── CLAUDE.md               # Instructions for Claude Code
├── README.md
├── src/
│   ├── ble/
│   │   ├── loop.py         # Shared background asyncio loop for all Bluetooth work
│   │   ├── scanner.py      # BLE device discovery
│   │   ├── trainer.py      # D500 control: FTMS ERG + power/cadence/speed telemetry, simulation
│   │   ├── click.py        # Zwift Click connection and button presses
│   │   └── heart_rate.py   # Bluetooth heart rate strap (Heart Rate Service)
│   ├── workout/
│   │   ├── model.py        # Workout and block data classes
│   │   ├── engine.py       # Workout timer, target power and cadence
│   │   ├── parser.py       # .zwo import and export
│   │   ├── designer.py     # Designer helpers: block presets, interval sets, TSS estimate
│   │   ├── library.py      # Premade workouts (20–60 min), with IF and TSS estimates
│   │   ├── physics.py      # Virtual flat-road speed from power and rider weight
│   │   └── recorder.py     # Ride recording, stats and .tcx export
│   ├── strava/
│   │   └── client.py       # Strava login (OAuth), token refresh and upload
│   ├── remote/
│   │   ├── server.py       # Phone remote web server (home network, secret link)
│   │   └── page.html       # The page the phone shows
│   ├── system/
│   │   ├── keep_awake.py   # Stop screen blanking / sleep while the app runs
│   │   └── settings.py     # FTP and weight saved between runs
│   └── ui/
│       ├── app.py          # Main window, home screen and navigation
│       ├── theme.py        # Colours, fonts, power zones and shared widgets
│       ├── dashboard.py    # Workout screen
│       ├── designer.py     # Workout designer screen
│       ├── library.py      # Workout library screen
│       ├── summary.py      # Ride summary and Strava upload screen
│       ├── connection.py   # Bluetooth pairing screen
│       ├── remote.py       # Phone remote screen (QR code and link)
│       ├── profile.py      # Zone-coloured workout profile widget
│       ├── ride_chart.py   # Ride chart (target zones + actual power) and its .png image
│       ├── focus.py        # Click navigation: arrows move a highlight between buttons, A presses
│       ├── files.py        # Show a file in the system file manager or open it
│       └── background.py   # Runs blocking work (network) off the UI thread
└── tests/                  # pytest suite
```

---

## Installation & Setup

You need [Conda](https://docs.conda.io/) and, for real rides, a Bluetooth adapter (on Linux, BlueZ).

1. **Create and activate the conda environment:**
   ```bash
   conda create -n zwift-env python=3.10 -y
   conda activate zwift-env
   ```

2. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

3. **Linux only: install a Tk build with smooth font support.** The default conda `tk` is built without
   Xft, so the UI falls back to blocky bitmap fonts:
   ```bash
   conda install -n zwift-env -c conda-forge "tk=8.6.13=xft*" "python=3.10.*=*cpython"
   ```
   Keep the `python=...cpython` pin: without it the solver may replace CPython with GraalPy.

---

## Running the Application

```bash
conda run -n zwift-env python main.py
```

1. **Pair devices:** on the home screen press **Pair devices**, turn off simulation mode, press **Scan**,
   and connect the trainer (and optionally the Zwift Click and a heart rate strap). Leave simulation mode
   on to try the app without hardware.

   **Zwift Click v2:** the two pucks are separate Bluetooth devices. Connect both: they show up as two
   controllers in the list. Press a button on a puck to wake it if it doesn't appear.

   **Heart rate strap tips:** a Garmin strap only starts broadcasting once it detects a heartbeat, so put it
   on and moisten the electrodes before scanning. It shows up as e.g. `HRM-Dual:123456`. If it is already
   connected over Bluetooth to a watch, phone or other app, it may not appear; an ANT+ connection to a
   watch is fine.
2. **Set your FTP and weight** on the home screen and press **Save**. All targets and zones scale with
   FTP; weight is used for the virtual speed and distance. Both are remembered for next time.
3. **Pick a workout:** choose one from the **Library** (pick a length, then **Ride this workout**), use the
   built-in one, **Import .zwo**, or **Design** your own.
4. **Start workout.** When the planned workout finishes you can keep riding (the target holds at the
   workout's final power, and the extra time is its own lap). Press **End ride** to stop and open the ride summary.

### Zwift Click controls

The Click works like a console controller on every screen:

| Button | What it does |
| --- | --- |
| Arrows | Move the highlight between the buttons on screen |
| A | Press the highlighted button |
| B | Go back (pairing, library, designer, ride summary). During a ride, press B twice within 3 seconds to end the ride |
| Plus / Minus | During a ride, raise or lower the intensity by 5% |
| Y | During a ride, skip to the next interval |

On the Click v1, which only has plus and minus, those two buttons change the intensity.

### Phone remote

Use your phone as a remote and a second screen. On the home screen press **Phone remote**, then scan the
QR code with the phone's camera. The phone must be on the same Wi-Fi as the computer.

- **During a ride:** live power, target, interval, cadence and heart rate, with big buttons for
  Start/Pause, intensity −5% / +5%, Skip interval and End ride (tap End ride twice, so a stray tap can't end
  the ride).
- **On every other screen:** arrows and OK, which work like the Zwift Click's arrows and A.

The link has a secret part, so only phones that scanned the code can use it, and it stays the same between
runs: add the page to your phone's home screen to open it like an app. **New link** on the Phone remote
screen replaces the secret and locks out phones that had the old link. The remote uses port 8765 (or the
next free one). If the phone can't connect, check that the computer's firewall allows that port on your
home network, e.g. `sudo ufw allow from 192.168.0.0/16 to any port 8765 proto tcp`.

---

## Recording Rides & Strava

Every ride is recorded once per second (power, cadence, heart rate, speed), including any riding after
the workout finishes. When you press **End ride** or leave mid-ride, the ride is saved automatically as a `.tcx` file in
`~/.local/share/d500-trainer/rides/` and the summary screen opens. A chart image of the ride (`.png`, same
name) is saved next to it. From there you can **Open folder** (shows the file in your file manager, e.g. to
upload it to Strava or another service by hand), **Open image**, save a copy elsewhere, or delete the ride
(which also deletes the image).

To upload to Strava from the summary screen, do this once:

1. Go to <https://www.strava.com/settings/api> and create an API application (any name and website).
2. Set **Authorization Callback Domain** to `localhost`.
3. In the app, press **Set up Strava** and paste the **Client ID** and **Client Secret**.
4. Approve access in the browser window that opens.

After that, **Upload to Strava** sends the ride as an indoor activity with the title and description you
enter. Uploading the same ride twice is detected and refused by Strava.

Strava's API does not let apps add photos, so add the chart image by hand: open the activity on Strava
(the app or the website) and add the `.png` from the rides folder as a photo.

The keys and login tokens are stored in `~/.config/d500-trainer/strava.json`, readable only by you.
Rides recorded in simulation mode are titled "[Simulated]" by default so they aren't mistaken for real
rides.

---

## Running Tests

```bash
conda run -n zwift-env python -m pytest
```

The tests use faked Strava responses and never contact the real Strava API or Bluetooth devices.
