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

try:
    from algorithms.console import say
except ImportError:  # run as a script from inside algorithms/
    from console import say
try:
    from algorithms.preflight import URI, preflight
except ImportError:  # run as a script from inside algorithms/
    from preflight import URI, preflight


DECKS = ("bcFlow2",)  # checked before takeoff
# In meters
HEIGHT = 0.4
# In m/s
SPEED = 0.3

# The hidden target the guesser is trying to match. The dashboard can override
# these by passing its own values to `play_round`.
# In degrees (left +, right -)
DEFAULT_TARGET_ANGLE = 45.0
# In meters
DEFAULT_TARGET_DISTANCE = 1.0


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


def score_guesses(
    guess_angles: list[float],
    guess_distances: list[float],
    target_angle: float = DEFAULT_TARGET_ANGLE,
    target_distance: float = DEFAULT_TARGET_DISTANCE,
) -> list[RoundResult]:
    """Compare a guess with the target without flying."""
    if len(guess_angles) != len(guess_distances):
        raise ValueError("Angles list length does not match distances list length.")
    results = []
    for i in range(0, len(guess_angles)):
        guess_angle = guess_angles[i]
        guess_distance = guess_distances[i]
        results.append(
            score_guess(
                target_angle=target_angle,
                target_distance=target_distance,
                guess_angle=guess_angle,
                guess_distance=guess_distance,
            )
        )
    return results


def score_guess(
    guess_angle: float,
    guess_distance: float,
    target_angle: float = DEFAULT_TARGET_ANGLE,
    target_distance: float = DEFAULT_TARGET_DISTANCE,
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
    guess_angles: list[float],
    guess_distances: list[float],
    target_angle: float = DEFAULT_TARGET_ANGLE,
    target_distance: float = DEFAULT_TARGET_DISTANCE,
) -> list[RoundResult]:
    """Fly the guessed angle and distance, then score the guess against the target."""
    if not math.isfinite(target_distance) or target_distance <= 0:
        raise ValueError("Target distance must be a positive, finite number of meters.")
    if not math.isfinite(target_angle):
        raise ValueError("Target angle must be a finite number of degrees.")

    dock(guess_angles, guess_distances)
    return score_guesses(guess_angles, guess_distances, target_angle, target_distance)


def dock(angles: list[float], distances: list[float]) -> None:
    """Turn by `angle` degrees, then fly `distance` meters forwards in the new heading."""
    if len(angles) != len(distances):
        raise ValueError("Angles list length does not match distances list length.")
    for i in range(0, len(angles)):
        if not math.isfinite(angles[i]):
            raise ValueError("Angles must all be a finite number of degrees.")
        if not math.isfinite(distances[i]) or distances[i] <= 0:
            raise ValueError("Distances must all be a positive, finite number of meters.")

    cflib.crtp.init_drivers()
    say(f"Connecting to {URI} ...")
    with SyncCrazyflie(URI, cf=Crazyflie(rw_cache="./cache")) as scf:
        preflight(scf, DECKS)

        scf.cf.supervisor.send_arming_request(True)
        time.sleep(1.0)

        # MotionCommander takes off on entry and lands on exit for safety.
        for i in range(0, len(angles)):
            # TODO: Check if sleeps in motioncommander script are necessary
            with MotionCommander(scf, default_height=HEIGHT) as mc:
                if angles[i] > 0:
                    mc.turn_left(angles[i])
                elif angles[i] < 0:
                    mc.turn_right(-angles[i])

                time.sleep(0.2)

                mc.forward(distances[i], velocity=SPEED)
            time.sleep(1)
            with MotionCommander(scf, default_height=HEIGHT) as mc:
                mc.back(distances[i], velocity=SPEED)

                time.sleep(0.2)

                if angles[i] > 0:
                    mc.turn_right(angles[i])
                elif angles[i] < 0:
                    mc.turn_left(-angles[i])
            time.sleep(0.5)
    say("Done.")
