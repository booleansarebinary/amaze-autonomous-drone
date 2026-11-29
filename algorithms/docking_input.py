"""Ask someone to guess the target turn and distance, fly the guess, and score it.

The target is TARGET_ANGLE / TARGET_DISTANCE in docking.py (the dashboard will
pass its own values to `play_round` instead).
"""

from docking import TARGET_ANGLE, TARGET_DISTANCE, play_round


if __name__ == "__main__":
    guess_angle = float(input("Guess the turn angle in degrees (left +, right -): "))
    guess_distance = float(input("Guess the forward distance in meters: "))

    result = play_round(guess_angle, guess_distance, TARGET_ANGLE, TARGET_DISTANCE)

    print()
    print(f"Target:   {result.target_angle:.1f} deg, {result.target_distance:.2f} m")
    print(f"Guess:    {result.guess_angle:.1f} deg, {result.guess_distance:.2f} m")
    if result.angle_error_pct is None:
        print(f"Angle error:    {result.angle_error_deg:.1f} deg (target is 0, no % error)")
    else:
        print(f"Angle error:    {result.angle_error_pct:.1f}% ({result.angle_error_deg:.1f} deg)")
    print(f"Distance error: {result.distance_error_pct:.1f}% ({result.distance_error_m:.2f} m)")
