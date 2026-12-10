# Van Rysel D500 & Zwift Click Training Application

## Project Overview
A standalone Python desktop application for smart home trainers (Van Rysel D500) and controllers (Zwift Click). It provides a clean, modern GUI (built with CustomTkinter) that acts as a training companion similar to Zwift but without the 3D game environment. 

### Key Features:
- **BLE Integration:** Connects to Van Rysel D500 smart trainer (FTMS / Cycling Power Service) and Zwift Click remote using `bleak`.
- **Workout Engine:** Executes structured interval workouts, calculates target wattage based on rider FTP, controls trainer resistance in ERG mode, and supports manual intensity adjustments (`+/- 5%`) and segment skipping.
- **ZWO Workout Import & Export:** Parses standard Zwift `.zwo` XML workout files and saves custom workouts.
- **Telemetry Dashboard:** Live display of actual power, target power, cadence, heart rate, elapsed time, and real-time power profile charts (`matplotlib`).

---

## Building and Running

### Prerequisites
- Python 3.10+
- Conda package manager

### Environment Setup
Create and activate the custom conda environment:
```bash
conda create -n zwift-env python=3.10 -y
conda activate zwift-env
pip install -r requirements.txt
# Linux: Tk with Xft for smooth fonts (keep the cpython pin, or the solver picks GraalPy)
conda install -n zwift-env -c conda-forge "tk=8.6.13=xft*" "python=3.10.*=*cpython"
```

### Running the Application
```bash
conda run -n zwift-env python main.py
```

### Running Tests
Execute unit tests using `pytest`:
```bash
conda run -n zwift-env python -m pytest
```

---

## Development Conventions
- **Always use the conda env:** run Python, pip and pytest through `conda run -n zwift-env ...`, never the system interpreter.
- **Language & Libraries:** Python 3.10+, CustomTkinter, Bleak, Matplotlib, Pytest.
- **Architecture:** Modular structure (`src/ble/` for Bluetooth, `src/workout/` for engine & parser, `src/ui/` for CustomTkinter views, `src/strava/` for the Strava API client). Rides are recorded by `src/workout/recorder.py` and exported as TCX.
- **Network calls:** Strava requests block, so run them with `src/ui/background.py` (`run_in_background`), never on the Tk thread. Tests must never hit the real Strava API: fake `StravaClient._request`.
- **UI styling:** colours, fonts, power zones and shared widgets live in `src/ui/theme.py`; use them instead of hard-coded styles. All BLE calls go through `src/ble/loop.py` (one shared asyncio loop); never touch Tk widgets from the BLE thread.
- **Testing:** Unit tests for workout logic, parsers, and execution engine under `tests/`.
