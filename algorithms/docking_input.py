"""Ask someone to guess the target turn and distance, fly the guess, and score it.

The target is TARGET_ANGLE / TARGET_DISTANCE in docking.py (the dashboard will
pass its own values to `play_round` instead).
"""

import math
from dataclasses import dataclass

from docking import MAX_TURN, play_round

try:
    from algorithms.console import say
except ImportError:  # run as a script from inside algorithms/
    from console import say


INCH = 0.0254  # [m]


@dataclass
class Zone:
    """A zone's center in inches from the drone's takeoff spot, measured like
    Mission 1: +y straight ahead (the way the drone faces), +x to its left."""

    x_in: float
    y_in: float

    @property
    def measured_distance(self) -> float:
        """Straight-line distance from takeoff [m]."""
        return math.hypot(self.x_in, self.y_in) * INCH

    @property
    def measured_angle(self) -> float:
        """Turn to the left from straight ahead [deg]: 0 ahead, 90 straight left."""
        return math.degrees(math.atan2(self.x_in, self.y_in))


def ask_angle() -> float:
    """A turn to the left in degrees: never negative, capped at MAX_TURN."""
    while True:
        try:
            angle = float(input(f"Guess how many degrees to turn left (0-{MAX_TURN:.0f}): "))
        except ValueError:
            say("Not a number, try again.")
            continue
        if angle < 0:
            say("Turns are to the left only: enter a positive number.")
        elif angle > MAX_TURN:
            say(f"Capped at {MAX_TURN:.0f} degrees.")
            return MAX_TURN
        else:
            return angle


# TODO: PLACEHOLDER VALUES, FIND ZONES AND MEASURE ONCE ARENA IS PRINTED
# (x, y) in inches. Every zone must be ahead of the drone or to its left (x >= 0, y >= 0).
ZONES = [Zone(0, 39.4), Zone(20, 36), Zone(36, 20)]
for _zone in ZONES:
    if not 0 <= _zone.measured_angle <= MAX_TURN:
        raise SystemExit(f"{_zone} is not ahead of the drone or to its left; fix ZONES.")

if __name__ == "__main__":
    target_angle = 0
    target_distance = 0

    while True:
        try:
            idx = int(input(f"What zone do you want to aim for (1-{len(ZONES)} inclusive)? ")) - 1
            if idx < 0 or idx >= len(ZONES):
                raise IndexError()
            selected_zone = ZONES[idx]
            target_distance = selected_zone.measured_distance
            target_angle = selected_zone.measured_angle
            break
        except:
            say("Invalid index, try again.")

    guess_angles = []
    guess_distances = []
    for i in range(0, int(input("How many people are guessing? "))):
        say(f"Player {i + 1}:")
        guess_angles.append(ask_angle())
        guess_inches = float(input("Guess the forward distance in inches: "))
        guess_distances.append(guess_inches * INCH)

    results = play_round(guess_angles, guess_distances, target_angle, target_distance)

    for i in range(0, len(results)):
        result = results[i]
        say(f"Player {i + 1} Results:")
        say(f"Target:   {result.target_angle:.1f} deg, {result.target_distance / INCH:.1f} in")
        say(f"Guess:    {result.guess_angle:.1f} deg, {result.guess_distance / INCH:.1f} in")
        if result.angle_error_pct is None:
            say(f"Angle error:    {result.angle_error_deg:.1f} deg (target is 0 deg, no % error)")
        else:
            say(f"Angle error:    {result.angle_error_pct:.1f}% ({result.angle_error_deg:.1f} deg)")
        say(
            f"Distance error: {result.distance_error_pct:.1f}% ({result.distance_error_m / INCH:.1f} in)"
        )
