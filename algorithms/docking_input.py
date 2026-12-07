"""Ask someone to guess the target turn and distance, fly the guess, and score it.

The target is TARGET_ANGLE / TARGET_DISTANCE in docking.py (the dashboard will
pass its own values to `play_round` instead).
"""

from dataclasses import dataclass

from docking import play_round

try:
    from algorithms.console import say
except ImportError:  # run as a script from inside algorithms/
    from console import say


@dataclass
class Zone:
    measured_distance: float
    measured_angle: float


# TODO: PLACEHOLDER VALUES, FIND ZONES AND MEASURE ONCE ARENA IS PRINTED
ZONES = [Zone(1, 0), Zone(5, -20), Zone(2.6, 137.5)]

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
        guess_angles.append(float(input("Guess the turn angle in degrees (left +, right -): ")))
        guess_distances.append(float(input("Guess the forward distance in meters: ")))

    results = play_round(guess_angles, guess_distances, target_angle, target_distance)

    for i in range(0, len(results)):
        result = results[i]
        say(f"Player {i + 1} Results:")
        say(f"Target:   {result.target_angle:.1f} deg, {result.target_distance:.2f} m")
        say(f"Guess:    {result.guess_angle:.1f} deg, {result.guess_distance:.2f} m")
        if result.angle_error_pct is None:
            say(f"Angle error:    {result.angle_error_deg:.1f} deg (target is 0 deg, no % error)")
        else:
            say(f"Angle error:    {result.angle_error_pct:.1f}% ({result.angle_error_deg:.1f} deg)")
        say(f"Distance error: {result.distance_error_pct:.1f}% ({result.distance_error_m:.2f} m)")
