# Docking Mission Specification

## Purpose

The docking mission is an interactive guessing game implemented for the Crazyflie 2 drone. A target angle and distance are predetermined, and the user attempts to guess these values. The drone executes the guessed maneuver, lands, and reports the error between the guessed and target values.

The goal is to land the drone as close as possible to the intended target.

## Mission Workflow

1. Define a target angle and distance.
2. Collect the user's guessed angle and distance before flight.
3. Validate the inputs.
4. Rotate drone by the guessed yaw angle.
5. Travel forward by the guessed distance along the resulting heading.
6. Stop and land at the final position.
7. Calculate and report the errors between the guessed and target values.

## Inputs

### Angle

- Type: float
- Unit: degrees
- Relative rotation from the drone's initial heading.
- Positive values indicate left turns.
- Negative values indicate right turns.
- Zero indicates no rotation.
- Must be finite.

### Distance

- Type: float
- Unit: meters
- Forward travel distance after rotation.
- Must be positive and finite.

All inputs are provided before flight begins.

## Default Parameters

| Parameter | Default Value |
|---|---:|
| Target angle | 45 degrees |
| Target distance | 1.0 m |
| Flight height | 0.4 m |
| Forward velocity | 0.3 m/s |

The dashboard can override the default target angle and distance through `play_round()`.

## Hardware and Software

- Crazyflie 2 drone
- Flow deck v2
- Python 3.10 or later
- Bitcraze `cflib` Python library
- `SyncCrazyflie` for establishing the drone connection
- `MotionCommander` for takeoff, rotation, forward movement, and landing

The drone's radio URI is configurable through the environment.

## Implementation

### `dock(angle, distance)`

Executes the physical flight maneuver:

- Validates the angle and distance.
- Initializes the Crazyflie communication drivers.
- Connects to the drone.
- Verifies the presence of the Flow deck v2.
- Arms the drone.
- Takes off using `MotionCommander`.
- Executes the appropriate left or right turn.
- Travels forward at the configured velocity.
- Lands upon exiting the `MotionCommander` context.

### `score_guess(guess_angle, guess_distance, target_angle, target_distance)`

Calculates the absolute and percentage errors between the guessed and target values without initiating flight.

### `play_round(guess_angle, guess_distance, target_angle, target_distance)`

Validates the target parameters, executes the docking maneuver, and returns the scoring results as a `RoundResult` object.

### `RoundResult`

Stores the target values, guessed values, absolute errors, and percentage errors for reporting or dashboard integration.

## Error Calculation

Absolute error:

`absolute_error = abs(guess - target)`

Percentage error:

`percentage_error = abs(guess - target) / abs(target) * 100`

If the target angle is zero, percentage angle error is undefined and only absolute angle error is reported.

The scoring system compares the user's commanded values against the target values. It does not measure the drone's actual landing position or physical flight accuracy.

## User Interface

The mission supports terminal-based input and is designed to support dashboard integration through `play_round()`.

The terminal interface collects the guessed angle and distance, executes the mission, and displays:

- Target angle and distance
- Guessed angle and distance
- Absolute angle error
- Percentage angle error, when defined
- Absolute distance error
- Percentage distance error

## Safety

- Validate all inputs before flight.
- Abort flight if the Flow deck v2 is not detected.
- Use conservative flight parameters in a clear, controlled testing area.
- Review and test hardware-facing changes before physical flight.
- Maintain a team-approved method for safely aborting flight.

## Scope

The mission supports a single yaw rotation followed by straight forward travel and landing.

Obstacle avoidance, multi-command navigation, automatic target detection, path planning, and physical landing-position feedback are outside the current scope.