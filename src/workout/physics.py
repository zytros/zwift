"""Virtual speed: how fast a given power would carry the rider along a flat road.

Steady state on a flat road with no wind, the rider's power balances rolling
resistance and air drag:

    P = (Crr * m * g + 0.5 * rho * CdA * v**2) * v

Power from the trainer is measured at the wheel, so no drivetrain loss is applied.
"""
import math

G = 9.81            # m/s^2
AIR_DENSITY = 1.225  # kg/m^3, sea level at 15 °C
CDA = 0.32          # m^2, road bike on the hoods
CRR = 0.004         # good tyres on smooth tarmac
BIKE_KG = 8.0       # added to the rider's weight

DEFAULT_RIDER_KG = 75.0


def _cbrt(x: float) -> float:
    # math.cbrt needs Python 3.11; this keeps the sign for negative x.
    return math.copysign(abs(x) ** (1 / 3), x)


def flat_road_speed(power_w: float, rider_kg: float = DEFAULT_RIDER_KG) -> float:
    """Return the steady flat-road speed in km/h for a power in watts."""
    if power_w <= 0:
        return 0.0
    rolling = CRR * (rider_kg + BIKE_KG) * G  # N, independent of speed
    drag = 0.5 * AIR_DENSITY * CDA            # N per (m/s)^2
    # Solve drag*v^3 + rolling*v - P = 0 (Cardano; the cubic has one real root
    # because it is strictly increasing).
    p = rolling / drag
    q = -power_w / drag
    disc = math.sqrt((q / 2) ** 2 + (p / 3) ** 3)
    v = _cbrt(-q / 2 + disc) + _cbrt(-q / 2 - disc)
    return v * 3.6
