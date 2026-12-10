# Van Rysel D500 & Zwift Click Training Companion App

A standalone Python desktop application designed for the **Van Rysel Home Trainer D500** and **Zwift Click** controller. This app provides all the core training features of Zwift (structured ERG workouts, ZWO file import/export, FTP adjustment, and real-time telemetry tracking) without requiring the 3D game virtual environment.

---

## Features

- **Smart Trainer Control (ERG Mode):** Automatically adjusts resistance on the Van Rysel D500 based on the current workout interval and your FTP (Functional Threshold Power).
- **Zwift Click Integration:** Bluetooth BLE controller support for action buttons and gear/intensity adjustments.
- **Workout Management:**
  - Pre-built warmup & interval workouts.
  - Import standard Zwift `.zwo` XML workout files.
  - Export and save custom workouts.
- **Real-Time Dashboard & Telemetry:**
  - Live Power (W), Target Power (W), Cadence (RPM), Speed (km/h), and Heart Rate (BPM).
  - Elapsed and remaining time tracking.
  - Interactive workout profile chart (`matplotlib`).
  - Play/Pause, Skip Segment, and Intensity adjustments (`+/- 5%`).
- **Simulation Mode:** Fully interactive simulation mode generating realistic live power, cadence, and heart rate data so you can test and use the UI without physical trainer hardware connected.

---

## Project Structure

```
zwift-trainer-app/
├── main.py              # Application entry point
├── requirements.txt     # Python dependencies
├── GEMINI.md            # AI instructional context
├── README.md            # User documentation
├── src/
│   ├── ble/
│   │   ├── scanner.py   # BLE device discovery
│   │   ├── trainer.py   # Van Rysel D500 FTMS & Power controller (with simulation mode)
│   │   └── click.py     # Zwift Click controller
│   ├── workout/
│   │   ├── model.py     # Workout and Segment data classes
│   │   ├── parser.py    # ZWO XML parser & exporter
│   │   └── engine.py    # Workout timer & ERG execution engine
│   └── ui/
│       ├── app.py       # Main CustomTkinter window & navigation
│       └── dashboard.py # Training dashboard & matplotlib chart
└── tests/
    └── test_workout.py  # Unit tests
```

---

## Installation & Setup

Make sure you have [Conda](https://docs.conda.io/) installed on your system.

1. **Create and activate the custom conda environment:**
   ```bash
   conda create -n zwift-env python=3.10 -y
   conda activate zwift-env
   ```

2. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

3. **Linux only: install a Tk build with smooth font support.** The default conda `tk`
   is built without Xft, so the UI falls back to blocky bitmap fonts:
   ```bash
   conda install -n zwift-env -c conda-forge "tk=8.6.13=xft*" "python=3.10.*=*cpython"
   ```
   Keep the `python=...cpython` pin: without it the solver may replace CPython with GraalPy.

---

## Running the Application

Launch the desktop GUI application within the conda environment:
```bash
conda run -n zwift-env python main.py
```

---

## Running Tests

Execute the test suite using `pytest`:
```bash
conda run -n zwift-env python -m pytest
```
