"""
The docking mission! Turns the Crazyflie 2, flies it forward, and then lands it.

Guessing game: the target angle and distance are set ahead of time (below, or
passed in by the dashboard). Someone guesses them, the drone flies the guess,
and we report the percentage error of the guess against the target.
"""

import math
import time
from dataclasses import dataclass

import cflib.crtp
from cflib.crazyflie import Crazyflie
from cflib.crazyflie.syncCrazyflie import SyncCrazyflie
from cflib.positioning.motion_commander import MotionCommander
from cflib.utils import uri_helper


URI = uri_helper.uri_from_env(default="radio://0/80/2M/E7E7E7E7E7")
# In meters
HEIGHT = 0.4
# In m/s
SPEED = 0.3

# The hidden target the guesser is trying to match. The dashboard can override
# these by passing its own values to `play_round`.
# In degrees (left +, right -)
TARGET_ANGLE = 45.0
# In meters
TARGET_DISTANCE = 1.0


@dataclass
class RoundResult:
    target_angle: float
    target_distance: float
    guess_angle: float
    guess_distance: float
    # Percentage error, or None when the target is 0 (percentage is undefined).
    angle_error_pct: float | None
    distance_error_pct: float
    # Absolute errors, always defined.
    angle_error_deg: float
    distance_error_m: float


def percent_error(guess: float, target: float) -> float | None:
    """|guess - target| / |target| * 100, or None if the target is 0."""
    if target == 0:
        return None
    return abs(guess - target) / abs(target) * 100.0


def score_guess(
    guess_angle: float,
    guess_distance: float,
    target_angle: float = TARGET_ANGLE,
    target_distance: float = TARGET_DISTANCE,
) -> RoundResult:
    """Compare a guess with the target without flying."""
    return RoundResult(
        target_angle=target_angle,
        target_distance=target_distance,
        guess_angle=guess_angle,
        guess_distance=guess_distance,
        angle_error_pct=percent_error(guess_angle, target_angle),
        distance_error_pct=percent_error(guess_distance, target_distance),
        angle_error_deg=abs(guess_angle - target_angle),
        distance_error_m=abs(guess_distance - target_distance),
    )


def play_round(
    guess_angle: float,
    guess_distance: float,
    target_angle: float = TARGET_ANGLE,
    target_distance: float = TARGET_DISTANCE,
) -> RoundResult:
    """Fly the guessed angle and distance, then score the guess against the target."""
    if not math.isfinite(target_distance) or target_distance <= 0:
        raise ValueError("Target distance must be a positive, finite number of meters.")
    if not math.isfinite(target_angle):
        raise ValueError("Target angle must be a finite number of degrees.")

    dock(guess_angle, guess_distance)
    return score_guess(guess_angle, guess_distance, target_angle, target_distance)


def dock(angle: float, distance: float) -> None:
    """Turn by `angle` degrees, then fly `distance` meters forwards in the new heading."""
    if not math.isfinite(angle):
        raise ValueError("Angle must be a finite number of degrees.")
    if not math.isfinite(distance) or distance <= 0:
        raise ValueError("Distance must be a positive, finite number of meters.")

    cflib.crtp.init_drivers()
    with SyncCrazyflie(URI, cf=Crazyflie(rw_cache="./cache")) as scf:
        if int(scf.cf.param.get_value("deck.bcFlow2")) != 1:
            raise RuntimeError("Flow deck v2 not detected, flight aborted.")

        scf.cf.supervisor.send_arming_request(True)
        time.sleep(1.0)

        # MotionCommander takes off on entry and lands on exit for safety.
        with MotionCommander(scf, default_height=HEIGHT) as mc:
            time.sleep(1.0)
            if angle > 0:
                mc.turn_left(angle)
            elif angle < 0:
                mc.turn_right(-angle)

            time.sleep(1.0)
            mc.forward(distance, velocity=SPEED)
            time.sleep(1.0)
