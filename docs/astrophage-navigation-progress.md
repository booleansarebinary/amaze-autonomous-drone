# Astrophage navigation progress

## Current direction and status

Improve the team lead's `algorithms/astrophage_collection_script.py` directly.
It remains the final runnable mission file; new runtime helpers belong there.
Tests stay in `algorithms/test_astrophage_collection_script.py`. Earlier
navigation modules are reference work, not a replacement runtime architecture.

Keep grid-point coordinates: `world = origin + index * spacing`, with no
half-cell offset. Use supplied static obstacles. Ultrasound, frontend work,
and reactive avoidance are outside this phase. No automatic physical flight.
The latest focused run passed 33 tests on Python 3.14.7. The mission script
has since gained telemetry and position-check code in commits `d3bb309` and
`4ace8f9`; physical flight is unverified.

This record summarizes completed work. The
[full record through commit 2603fd6](https://github.com/booleansarebinary/amaze-autonomous-drone/blob/2603fd6/docs/astrophage-navigation-progress.md)
preserves detailed historical commands, failing-test output, worked examples,
mutation assertions, restoration evidence, and earlier review-time Git status.
Results below are historical unless explicitly identified as newly executed.
The older [mission](mission.md), [design plan](design-plan.md), and
[follower design](astrophage-waypoint-follower-design.md) provide context;
their cell-center, separate-component, and reactive proposals do not override
the current single-script, grid-point decisions.

## Earlier offline work: retained as reference

These chunks concern the separate navigation modules. Their test results do
not establish that the team lead's script or a physical drone behaves correctly.
All listed implementation commits were approved and pushed to the mission branch.

| Chunk | What changed, in plain words | Recorded passing result | Commit |
|---|---|---|---|
| 0 | Inspected instructions, Git, Docker, and Ansur's navigation before choosing reusable ideas. | Inspection only | No code commit |
| 1 | Added a square-cell map and legal up/down/left/right neighbors in `grid_navigation.py`. | 9 tests | `72969d3` |
| 2 | Added Manhattan distance: horizontal steps plus vertical steps. | 14 tests | `594bf3f` |
| 3 | Added A* with best costs and predecessor links to return a shortest route. | 21 tests | `340ce02` |
| 4 | Checked difficult routes against an independent breadth-first search. | 28 methods, including 512 map/direction comparisons | `e1b10fa` |
| 5 | Added the earlier cell-center conversion with size and origin in meters. | 38 tests | `b6646f1` |
| 6 | Reserved whole cells around obstacle squares and arena walls for footprint plus margin. | 48 tests | `bb582f5` |
| 7A | Added a text-only supplied-map demonstration in `grid_demo.py`. | 57 tests | `b3f2fe9` |
| 7B | Added optional saved route pictures in `grid_plot.py`. | 64 with plotting; 59 passed/5 skipped without it | `ebb0b2b` |
| 7C | Added strict JSON planned-route export in `grid_export.py`. | 74 with plotting; 68 passed/6 skipped without it | `4811b39` |
| 8A | Added supplied-order candidate selection and explicit visit confirmation in `candidate_visits.py`. | 84 with plotting; 78 passed/6 skipped without it | `42e3915` |
| 8B | Added simulated detection that requests a fresh obstacle-aware route home. | 92 with plotting; 86 passed/6 skipped without it | `37c7934` |
| 9 | Inspected flight interfaces and documented a future measured-position follower. No follower implementation. | Documentation only | `873ea5a` |

The offline model uses cardinal unit-cost movement at an assumed fixed altitude.
Its A* includes both endpoints, distinguishes invalid inputs from no route, and
accepts the goal when selected for expansion. Its cell-center geometry and
whole-square inflation cannot be silently reused as grid-point geometry.
Physical altitude suitability, localization, and first/final route connections
remain unvalidated. Planned JSON and pictures are not measured flight data.

Earlier test-first failures were resolved before the recorded passing runs.
Material fixes included decimal-contact rounding in clearance and rejection of
nested/noninteger obstacle coordinates before CLI set construction. Plotting
dependencies were installed only in a temporary environment. Full failure and
fix details remain in the linked record rather than repeated here.

Remote commit `07d2a57` introduced the team lead's collection script and moved
earlier navigation files into `old/`. With user approval, 8A retained that new
script and restored the navigation modules to `algorithms/`, with documents
under `docs/`. Unrelated archived files remained. No history was rewritten.

### Recorded deliberate-fault checks

Each fault was applied separately to an isolated copy of the actual code,
with hardware excluded and tests unchanged. Correct code was restored and
passing baselines rerun. Temporary faults/drivers were not committed.

| Checkpoint | Injected faults | Recorded outcome |
|---|---|---|
| 2 | Accept upper x boundary; omit vertical distance | Both caught by intended assertions; 14-test baselines restored |
| 4 | Ignore obstacles; omit route start; refuse cheaper routes | All caught; 28-test baselines restored |
| 4, equivalent case | Remove obsolete-queue-entry guard | Survived because returned routes are unchanged under the current model; only extra work results. No artificial assertion added |
| 6 | Remove inflation; assume 1 m cells; ignore arena walls; omit margin | All four caught; final 48-test baselines restored |
| 8A | Revisit confirmed candidates | Three assertion failures; 10-test baseline restored |
| 8B | Ignore return obstacles; forget the return request | Three and four assertion failures respectively; 18-test baselines restored after each |

These results apply to the older modules, not the current script. No relevant
non-equivalent survivor remained in those checks. Syntax/import/infrastructure
failures were not counted as useful mutation detection.

## Current phase: read-only audit, Chunk -1

Baseline: `873ea5a45827acb66aa1e0b1bc2e004285861738`. No files changed, fetch,
installation, or hardware connection occurred. The audit inspected the actual
171-line script, existing tests, documentation, and supporting cflib calls.

Implemented but without focused script tests at that point: `to_cell`,
`to_meters`, `is_blocked`, `astar`, `corners`, `plan`, `fly`, and `main`.
The script plans grid-point routes and sends timed high-level flight commands.
Missing: live snapshots, measured arrival, continuous-segment checks, live
boundaries, explicit cancellation/fault handling, and mission JSONL output.
Home is assumed zero; a sign flip does not establish coordinate alignment.
The single 0.15 m CLEARANCE constant has no measured error-budget breakdown.

Existing README changes and deleted placeholders initially blocked synchronization.
At the user's direction, the placeholders were restored and the README was
committed as `051f30b`. That README contains older setup instructions, not a
verified current operator guide. The first priority was protecting useful
script behavior with separate tests before making small fixes.

## Current phase: Chunk 0 - synchronization and dependencies

**Purpose:** verify the repository baseline and software interfaces without
changing runtime code, installing dependencies, or connecting to hardware.

The clean worktree was `C:/Users/victo/amaze-hula-hoop`, on local branch
`astrophage-collection`, tracking `origin/MAIN_collect_the_astrophage`.
Verified origin: `https://github.com/booleansarebinary/amaze-autonomous-drone.git`.

`git fetch origin` succeeded. Fetched mission tip was
`873ea5a45827acb66aa1e0b1bc2e004285861738`; local HEAD was
`051f30babb777f8c9b94a9027ae29b28a90d0ed0`. The comparison command below returned
`1 0`: one local README commit, no incoming mission commits. No fast-forward
was needed, no divergence existed, and the audited script findings were unchanged.

```powershell
git rev-list --left-right --count HEAD...origin/MAIN_collect_the_astrophage
```

| Dependency or interface | Observed state | Remaining action |
|---|---|---|
| Python | Project selects 3.10, requires >=3.10, and has no local `.venv`; inspected sibling environment runs 3.14.7 | Establish a reproducible project environment separately |
| cflib | Installed and locked at 0.1.33 | Verify against actual firmware later |
| Required packages | PyUSB 1.3.1, libusb-package 1.0.30.0, NumPy 2.5.3, SciPy 1.18.1, packaging 25.0, PyYAML 6.0.3; imports passed | No installation performed |
| USB backend | Default libusb0/libusb1/OpenUSB unavailable; explicitly packaged libusb1 loads | Resolve default radio backend loading in a reviewed change |
| USB hardware | Windows enumeration found no matching Crazyradio `1915:7777` | Driver, firmware, decks and usable localization remain unverified |
| Docker/tools | Client 29.8.0 present; engine unavailable; uv/usbipd not on PATH | Native Windows is the initial proposed path; setup still pending |

Exact successful import check, exit 0:

```powershell
& C:\Users\victo\amaze-test-flight\.venv\Scripts\python.exe -B -c "import sys,cflib,usb,numpy,scipy,packaging,yaml,libusb_package; print('Dependency imports passed'); print('Python:',sys.version.split()[0])"
```

It printed `Dependency imports passed` and `Python: 3.14.7`.
`docker version --format '{{.Client.Version}} {{if .Server}}{{.Server.Version}}{{end}}'`
exited 1 because the Linux-engine pipe was unavailable. Missing optional tool
lookups also returned 1; these were not failed Python imports or mission tests.
No software/backend fix was attempted. Hardware facts remain pending.

Library findings: PositionHlCommander waits estimated travel time and remembers
targets; it does not confirm arrival. Its context takes off/lands automatically,
and controller selection can write a parameter during construction.
MotionCommander resets the estimator on takeoff and repeats hover requests in
a background sender, default 0.2 s. Motor-stop APIs are not hover. Ordinary
Crazyflie.close_link sends a zero-thrust setpoint, which strict telemetry-only
cleanup must address. A reset is not proof of map alignment. The final command
family remains conditional on actual firmware and positioning capability.

**Acceptance:** PASS for directory/branch/remote verification, safe fetched
history comparison, preservation of local work, unchanged audit findings,
dependency/API inspection without connection, and no runtime/test edits.
Implementation tests and mutations: not applicable. Whitespace check passed.

**Git outcome:** `f298b1b` recorded this audit. The existing README push needed
separate approval; after approval, `051f30b` and then `f298b1b` were pushed
separately, one new commit per push. No reset, stash, or history rewrite.

**Plain-language recap:** We checked which code and tools we had before changing
anything. GitHub had no new mission code to bring in. Some software and hardware
requirements are still unresolved, and we did not connect to or fly the drone.

## Milestone 1A - grid-point conversion tests

**Purpose/files:** add seven GridPointConversionTests to
`algorithms/test_astrophage_collection_script.py`, plus this record.
Exercise `to_cell` and `to_meters`; keep the production script unchanged.

**Acceptance results - all PASS:**

- Zero point equals origin, without a half-cell offset.
- X/y remain distinct; configured origin and spacing apply to both axes.
- All 45 points in a rectangular example round-trip correctly.
- Between-point requests select the nearest point; negative meter positions work.
- Binary-exact halfway cases document Python's current ties-to-even rounding.
- Tests remain separate and execute only pure conversion functions.

Test settings are changed temporarily in memory with unittest.mock.patch and
restored after each test. No files are edited by that configuration substitution.
These characterization tests passed existing behavior immediately; no artificial
failing baseline or production fix was needed. They do not endorse every current
input or physical assumption. Mutations were not due for this small test chunk.

Exact test command used for both 1A and 1B, from the worktree root:

```powershell
& C:\Users\victo\amaze-test-flight\.venv\Scripts\python.exe -B -m unittest algorithms.test_astrophage_collection_script -v
```

**Recorded result at 1A:** exit 0, 7 passed, zero failures/errors/skips on Python
3.14.7. Python 3.10 and unrelated navigation suites were not run. Whitespace
checks passed; the new-file no-index diff returned 1 for a file difference,
not a whitespace or test failure. No dependency was installed.

**Executed example:** requested `(0.26,0.34)` meters -> point `(3,3)` -> displayed
snapped meters `(0.30,0.30)`. The display used two decimal places. These are
conversion outputs, not measured movement. Reporting that adjustment in the
mission output remains a later change.

**Limits/Git:** no input-validation, planning, dry-run, or hardware claim.
Committed/pushed as `d31690c` after approval. The next reviewed chunk was 1B.

**Plain-language recap:** We checked that the script converts between grid points
and meters as expected. All seven tests passed, so the script needed no change.
Rounding can move a requested target; the script still needs to tell the user
when that happens.

## Milestone 1B - point clearance and A* tests

**Purpose/files:** add PointClearanceTests and GridPointSearchTests (six new
methods plus a route-assertion helper) to the same separate test file, and update
this record. Existing conversion tests and the production script stay unchanged.

**Acceptance results - all PASS:**

- Detect points inside/on/near a rectangle; permit distant points and no obstacles.
- Check later rectangles even when the first is far away.
- Use straight-line corner distance: 0.25 m on each axis is about 0.354 m,
  blocked at clearance 0.375 m and free at 0.3 m.
- Find four-step horizontal and two-step vertical shortest open routes.
- Find a six-step shortest detour around known blocked point `(2,1)`.
- Return None across a separating wall, from either side.
- Return one point and zero steps for a valid start equal to goal.
- Preserve all seven conversion tests and return valid in-bounds cardinal steps.

The search example uses AREA `(0,4,0,2)`, spacing 1 m and clearance 0.25 m:
five by three inclusive grid points. These are test values, not flight settings.
Expected forbidden points and hand-counted lengths are independent of the
production obstacle checker. Tests accept any equally short valid route.

**Recorded verification:** the exact command in 1A exited 0 with 13 passed and
zero failures/errors/skips on Python 3.14.7. The helper was strengthened to assert
a non-empty route before indexing, then the same 13 tests passed again.
`git diff --exit-code -- algorithms/astrophage_collection_script.py` exited 0;
`git diff --check` passed. No behavior failed and no production fix was needed.
No new run of unrelated suites or Python 3.10 was claimed. Mutation checks
remain due at Milestone 2's planning-validation checkpoint.

**Executed example:** start `(0,1)`, goal `(4,1)`, obstacle rectangle
`(1.75,0.75,2.25,1.25)` produced:

```text
[(0,1), (1,1), (1,0), (2,0), (3,0), (3,1), (4,1)]
steps: 6
```

Replacing the obstacle with wall `(1.75,0,2.25,2)` returned None. The displayed
detour is an observed example, not the only accepted route.

**Limits/Git:** point clearance does not validate the movement between points.
Invalid endpoints/configuration, wall clearance, exact-contact policy, footprint
allowances, measured route adherence and hardware remain unverified. No physical
or mocked-flight success is claimed. Committed/pushed as `2603fd6` after approval.

**Plain-language recap:** We checked whether points are too close to obstacles
and whether A* finds sensible shortest routes. All 13 tests passed. The example
took six steps around an obstacle and reported no route through a wall. We still
need to check the space between points before treating a route as safe to fly.

## Milestone 1C - corner-reduction tests

**Purpose/files:** add five CornerReductionTests in the same separate test file,
plus this record. Exercise `corners()` on valid cardinal paths without changing
the runtime script or its function contract.

**Acceptance results - all PASS:** straight runs in all four directions keep
only the destination; multiple turns and the final point stay in order; a
one-step path omits its start; a one-point path returns an empty command list;
retained points use the configured meter origin/spacing with no half-cell offset.
Temporary in-memory test settings are restored after each test.

**Executed test example:** with zero origin and 1 m spacing,
`[(0,0),(1,0),(2,0),(2,1),(2,2),(1,2),(0,2),(0,1)]` becomes
`[(2,0),(2,2),(0,2),(0,1)]`. Intermediate points along straight runs are removed;
each turn and the destination remain. This is a command-list result, not flight.

**Verification:** the exact unittest command in 1A exited 0: all 18 methods
passed, zero failures/errors/skips on Python 3.14.7. Five methods are new; the
previous 13 still pass. Existing behavior passed immediately, so no artificial
failing baseline or production fix was needed. `git diff --check` passed, and
the runtime-source diff is empty. No dependency changes or hardware access occurred.
Mutations are not due for this small characterization chunk; the planning
checkpoint remains due with Milestone 2. Python 3.10 was not executed.

**Limits/Git:** reduction does not check obstacle clearance between retained
points, actual start position, measured arrival, malformed paths, or flight.
An empty command list for a one-point path is not proof of physical arrival.
Committed and pushed as `e68c5d9` after approval. No runtime code changed.

**Plain-language recap:** We checked that the script removes unnecessary stops
on straight stretches while keeping the turns and destination. All 18 tests
passed, so the script needed no change. We still have to check that the actual
movement between these points is safe.

## Milestone 1D - complete route-planning tests

**Purpose/files:** add five `CompletePlanTests` to the separate test file and
record the results here. Exercise `plan()` with small supplied, grid-aligned
maps. The mission script and its function contracts remain unchanged.

**Acceptance results - all PASS:** two supplied targets stay in order and are
followed by a home leg; each tested leg ends at its intended grid point; no
targets yield only an empty home leg; blocked targets and blocked home report
the stop; a wall separating start and target reports no path. The supplied
target list remains unchanged. Temporary test settings are restored afterward.

**Executed example:** with 1 m spacing, no obstacles, and targets `(1,0)` then
`(1,1)`, the returned stop order was `(1,0)`, `(1,1)`, `(0,0)`; the first two
waypoint lists were `[(1,0)]` and `[(1,1)]`, and the home leg ended at `(0,0)`.
This is a planned route, not a measured flight or verified arrival.

**Verification:**
`& C:\Users\victo\amaze-test-flight\.venv\Scripts\python.exe -B -m unittest algorithms.test_astrophage_collection_script -v`
exited 0 on Python 3.14.7: 23 tests passed, zero failures/errors/skips.
The five new tests passed on the existing code, so there was no missing behavior
to demonstrate or production fix to make. No hardware or flight library was
used. Mutations are due at the Milestone 2 planning-validation checkpoint,
not for this characterization chunk. Python 3.10 was not tested.

**Limits/Git:** `plan()` has no measured position, segment clearance check,
input validation, or report of snapping to a grid point. An empty leg does not
establish arrival. Committed and pushed as `2b681d4` after approval.

**Plain-language recap:** We checked that the script plans the stops in the
given order and adds a route home. It also reports when a stop is blocked or
cut off by a wall. All 23 tests passed, but these checks say nothing about what
a physical drone actually did.

## Milestone 1E - import and dry-run safety tests

**Purpose/files:** add two `CommandLineSafetyTests` to the separate test file
and record results here. Check that loading the mission script does not import
Crazyflie code, and that `--dry-run` prints routes without calling `fly()`.
No runtime code changed.

**Acceptance results - all PASS:** the import probe blocks any `cflib` import
and successfully loads the script; the dry-run prints the supplied test target
and home route, while a mocked `fly()` is not called. The test fixture sets
`HOME=(0.0, 0.0)` explicitly so it does not depend on the current mission
home setting.

**Executed example:** the dry-run test used target `(0.2, 0.0)` on an open map.
It captured route lines for that target and home; no radio connection or flight
command was sent. This verifies the existing CLI path only.

**Failures and fix:** at the start of this chunk, three existing planning tests
failed because newer committed mission code sets `HOME=(1.0, 1.0)`, while those
tests had assumed `(0,0)`. The tests now set their own home value. One follow-up
run exposed an integer-versus-float difference in the expected error text;
setting the fixture to `(0.0, 0.0)` fixed that. The final run passed all tests.

**Verification:**
`& C:\Users\victo\amaze-test-flight\.venv\Scripts\python.exe -B -m unittest algorithms.test_astrophage_collection_script -v`
exited 0 on Python 3.14.7: 25 passed, zero failures/errors/skips.
`git diff --check` passed; the mission script has no local diff. These are
software checks only. No hardware, radio connection or physical flight was
used. Mutation checks are not due for this test-only chunk; the Milestone 2
planning-validation checkpoint remains due. Python 3.10 was not tested.

**Limits/Git:** import safety depends on Crazyflie library imports remaining
inside `fly()` or another explicit runtime call. A successful dry-run does not
prove the actual flight path is safe. Committed and pushed as `f03e8b4` after
approval. No runtime code changed in that chunk.

**Plain-language recap:** We checked that opening the script does not load the
drone library, and that `--dry-run` prints a route without calling the flight
function. All 25 tests passed. These checks did not connect to or move a drone.

## Milestone 2A - reject invalid physical coordinates

**Purpose/files:** update `to_cell()` in the team lead's mission script to
reject coordinates that are not finite numbers. Add four
`CoordinateValidationTests` in the separate test file and record the results
here. `plan()` already calls `to_cell()` for home and each target, so those
inputs now receive the same check before A* search. Valid conversion and
rounding behavior stay unchanged.

**Acceptance results - all PASS:** NaN and positive/negative infinity on
either axis raise `ValueError("Coordinates must be finite numbers")`; missing,
text and boolean coordinates raise the same error; invalid targets or home are
rejected before `astar()` runs; all earlier conversion and route tests pass.

**Executed example:** `to_cell(float("inf"), 0)` now raises the stated
`ValueError`. The same invalid value supplied as a target makes `plan()` raise
before it searches for a path. This is a software result, not flight evidence.

**TDD and verification:** first ran
`& C:\Users\victo\amaze-test-flight\.venv\Scripts\python.exe -B -m unittest algorithms.test_astrophage_collection_script.CoordinateValidationTests -v`
against the old converter: 4 test methods ran and failed, with four failures
and seven errors across their cases. NaN gave an unclear conversion message,
infinity raised `OverflowError`, and boolean `True` was accepted. After the
small check in `to_cell()`, ran
`& C:\Users\victo\amaze-test-flight\.venv\Scripts\python.exe -B -m unittest algorithms.test_astrophage_collection_script -v`:
29 passed, zero failures/errors/skips on Python 3.14.7. `git diff --check`
passed. No hardware or flight library was used. Mutation checks remain due
at the later Milestone 2 planning-validation checkpoint; none ran here.

**Limits/Git:** this validates supplied x/y coordinates only. `AREA`, `CELL`,
obstacle rectangles, map bounds, snapped target reporting and continuous
movement clearance still need review. Python 3.10 and physical flight remain
untested. Committed and pushed as `ae71a23` after approval.

**Plain-language recap:** If a target or home coordinate is missing, infinite
or otherwise unusable, the script now stops with a clear error before planning
a route. All 29 tests pass. We still need to check the map settings and the
space between planned points.

## Milestone 2B - validate grid spacing and map bounds

**Purpose/files:** add `_finite_number()` and `_validate_grid()` inside the
team lead's mission script. The helper checks `CELL` and `AREA` before
`to_cell()` or `to_meters()` converts a point; `plan()` reaches the same check
before searching. Reuse `_finite_number()` for the coordinate check from 2A.
Add four `GridConfigurationTests` in the separate test file and update this
record. Valid grid-point conversion stays unchanged.

**Acceptance results - all PASS:** spacing must be a positive finite number;
`AREA` must contain exactly four finite numeric bounds; x and y minima must
each be less than their maxima; both conversion directions reject bad settings;
`plan()` rejects bad spacing before `astar()` runs; earlier tests still pass.

**Executed example:** with `CELL=0`, `AREA=(0,2,0,2)`, and point `(0,0)`,
`to_cell()` now raises `ValueError("CELL must be a positive finite number")`
before dividing. The same invalid spacing also makes `to_meters()` raise that
error. These are software checks, not drone measurements.

**TDD and verification:** first ran
`& C:\Users\victo\amaze-test-flight\.venv\Scripts\python.exe -B -m unittest algorithms.test_astrophage_collection_script.GridConfigurationTests -v`
against the old code: 4 test methods ran, with 12 failed cases and 3 errors.
Bad settings had reached division by zero, raw type errors, or even returned
indices. After the implementation, ran
`& C:\Users\victo\amaze-test-flight\.venv\Scripts\python.exe -B -m unittest algorithms.test_astrophage_collection_script -v`:
33 passed, zero failures/errors/skips on Python 3.14.7. `git diff --check`
passed. No radio, drone or physical flight was used. Mutation checks remain
due after the later planning safety changes; none ran in this chunk.

**Limits/Git:** this checks configuration shape, numeric values and bound
ordering. It does not yet ensure that rounded grid dimensions stay inside
`AREA`, define whether `AREA` is a drone-center region or physical arena wall,
or validate obstacle rectangles, clearance and measured flight. Python 3.10
was not tested. The script, separate test file and this record are modified
locally; no 2B commit or push has occurred. Stop for review.

**Plain-language recap:** The script now rejects a zero or invalid grid size
and a map whose edges are missing or out of order. All 33 tests pass. We still
need to check how the last grid point relates to a map edge that falls between
grid points.

## Remaining work and next review

**Known map-edge issue (test-only check, unresolved):** When `AREA` ends at
0.26 m and `CELL` is 0.10 m, `astar()` can choose a grid point at about
0.30 m, outside the configured area. The separate tests check both axes and
the waypoints exported by `plan()`. On the unchanged mission script, 2 new
test methods fail in 3 cases; the previous 33 tests still pass. No script fix,
hardware check, commit or push was made for this finding.

**Next test-only check:** malformed obstacle rectangles. The separate test file
now checks reversed, flat and nonfinite bounds. On the unchanged script,
2 new test methods fail in 7 cases because `plan()` does not reject these
rectangles before search. This is a missing validation check, not flight
evidence. The mission script has not been changed; implementation needs a
separate review under the current instruction to leave main working files alone.
The focused command
`& C:\Users\victo\amaze-test-flight\.venv\Scripts\python.exe -B -m unittest algorithms.test_astrophage_collection_script.ObstacleConfigurationTests -v`
ran 2 tests and failed in those 7 cases. The full command with
`algorithms.test_astrophage_collection_script -v` ran 37 tests: the earlier
33 passed, and the 4 new methods failed in 10 cases total. No mutation or
hardware checks ran. Both the test file and this note remain uncommitted.

**Plain-language recap:** A route can leave the map near an edge between grid
points, and badly defined obstacles can pass through planning without a clear
error. Tests now show both problems; neither has been fixed yet.

**Planned-segment finding (documented for later review):** A planned segment
is the straight line between consecutive route waypoints. The current planner
checks the grid points but does not check every point along that line. Separate
tests show that a line can cross a thin obstacle, or pass 0.15 m from one when
the configured `CLEARANCE` is 0.20 m. These tests currently fail; the mission
script is unchanged. This is a finding about the proposed route, not evidence
of where a physical drone flew. The user chose to record it without fixing the
planner in this chunk.

Then make small reviewed changes for input/snapping validation, continuous
segments and a measured clearance budget. Telemetry must establish coherent,
fresh position/velocity/yaw/altitude before feedback movement is added.
Monitoring must separate waypoint distance, finite-segment deviation, operating
bounds and obstacle clearance, including first/final connections and movement
between samples. One command owner must distinguish travel, braking, feedback
hold, controlled landing and motor shutdown, with explicit fault responses.

Firmware, decks, frame alignment, localization drift, sampling timing, braking,
settling and landing need real evidence. A supplied static map cannot detect
unmapped obstacles. No sensor/frontend work or automatic flight is authorized.
Operator instructions/configuration guides will use implemented commands only;
they are not yet available as verified live-testing procedures.

## Documentation cleanup - completed

Only the progress document changed. Repeated historical commands, review-time
Git status and duplicate explanations were condensed; full evidence remains
in the linked committed record. Each post-synchronization chunk now ends with
a plain-language recap. No runtime code, tests, dependencies or hardware changed.

Verification: `git diff --check -- docs/astrophage-navigation-progress.md` passed.
Implementation tests and mutations are not applicable and were not rerun.
The cleanup was committed/pushed as `e12e62d` after approval.

**Plain-language recap:** We shortened the record so the main decisions and
results are easier to find. The older detail is still available in Git history.
The code and its test results have not changed.

## Offline flight-control calculation - velocity toward one waypoint

**Purpose and acceptance:** Add a small pure `waypoint_velocity()` helper to the
team lead's mission script. Given measured x/y and a target in map coordinates,
it must point toward the target, return zero at the target, cap total horizontal
speed, and reject invalid numbers or settings. It must not send radio commands.
All four `WaypointVelocityTests` live in the separate test file.

**How it works:** Subtract measured position from the target, then multiply
each difference by `gain` (per second). `math.hypot` finds the combined x/y
speed; if it exceeds `max_speed` (m/s), both components are reduced by the same
ratio so the direction stays the same. This returns a request in the script's
map frame, not a Crazyflie command or proof of arrival. `fly()` was not changed.
The function now has short comments beside each step: check the input pair,
reject unusable numbers, compute position error, combine both speed components,
and scale them together when the cap is reached.

**Executed example:** position `(0, 0)` m, target `(0.2, 0)` m, gain `0.5`/s
and speed cap `0.3` m/s return `(0.1, 0)` m/s. An equal x/y error with a
`0.3` m/s cap is limited by combined speed, not by each axis separately:
for target `(1, 1)` m from `(0, 0)` m and gain `1`/s, the request is about
`(0.212, 0.212)` m/s. `math.hypot` computes the length of that pair, which is
`0.3` m/s; capping each axis at `0.3` separately would exceed the total limit.

**TDD and results:** Before implementation,
`& C:\Users\victo\amaze-test-flight\.venv\Scripts\python.exe -B -m unittest algorithms.test_astrophage_collection_script.WaypointVelocityTests -v`
ran 4 methods and reported 10 cases with `AttributeError` because the helper
did not exist. After implementation and one added extreme-number case, the same
command ran 4 methods: all passed, zero failures/errors/skips. The full command
`& C:\Users\victo\amaze-test-flight\.venv\Scripts\python.exe -B -m unittest algorithms.test_astrophage_collection_script -q`
ran 47 methods: the earlier 24 planning assertion cases still failed, while
the 4 new methods passed. `git diff --check` passed. No mutation check was due.

**Limits and Git:** No radio, drone or physical flight was used. The request
does not yet limit acceleration, check altitude or route clearance, settle at a
waypoint, or handle stale measurements. It is not connected to `fly()`.
The script, test file and this record are local changes; nothing was committed
or pushed for this chunk. Next proposed chunk: pure acceleration limiting with
elapsed time and focused fake-measurement tests.

**Plain-language recap:** The script can now calculate which way to move toward
one point and keep that request under a chosen speed. It does not fly the drone
or decide that the drone has arrived.

## Offline flight-control calculation - follow the active cardinal segment

**Purpose and acceptance:** Update the team lead's `waypoint_velocity()` to take
`(position, active_segment, obstacles, gain, max_speed)`. Its request must use
only the segment's x or y axis, stay under the speed cap, and reject invalid or
unsafe positions and endpoints. Tests remain in the separate test file; `fly()`
and radio access remain unchanged. The prior point-aiming example above is the
historical behavior, now replaced by this segment-aware calculation.

**How it works:** The segment is a pair of map-frame meter coordinates: its
start and end. The helper checks the measured position and both endpoints with
the script's existing `boundary_checker()` and `obstacle_checker()`. If any
check fails, it raises `ValueError` instead of guessing an escape direction.
For a horizontal segment, only x speed is requested toward its end; for a
vertical segment, only y speed is requested. Diagonal segments are rejected;
a zero-length segment requests zero speed. No new off-course threshold was
added. The helper returns a calculation only; it does not move the drone.
Short comments in the script now explain the measured inputs, the point-only
safety checks, the single-axis choice, and the speed cap beside those steps.

**Executed example:** With segment `((0.5, 1.0), (1.5, 1.0))` meters, measured
position `(0.7, 1.1)` meters, gain `1`/s, and cap `0.3` m/s, the output is
`(0.3, 0.0)` m/s. The 0.1 m y error does not create a diagonal shortcut. If
the measured position is too near an edge or mapped obstacle under existing
`CLEARANCE`, the helper raises `ValueError` and produces no travel request.

**TDD and results:** The six focused methods cover both directions on each
axis, end/zero-length behavior, speed capping, invalid inputs, diagonal
segments, and edge/obstacle rejection. Before implementation, the new tests
failed with 11 `TypeError` cases because the old four-argument function could
not accept a segment and obstacles. After implementation,
`& C:\Users\victo\amaze-test-flight\.venv\Scripts\python.exe -B -m unittest algorithms.test_astrophage_collection_script.WaypointVelocityTests -v`
ran 6 methods: all passed, zero failures/errors/skips. The full command
`& C:\Users\victo\amaze-test-flight\.venv\Scripts\python.exe -B -m unittest algorithms.test_astrophage_collection_script -q`
ran 49 methods and still failed in the previously recorded 24 planning cases;
no new follower tests failed. No mutation checkpoint was due or run. No
hardware or radio check was run.

**Limits and next step:** The existing checkers inspect individual points,
not every point along the connecting segment. The separate known-red planning
tests still show that a segment can cross an obstacle or miss clearance between
its endpoints. This helper also does not measure sideways route deviation or
pull an off-axis pose back onto the segment; travel must be suspended or a
separately reviewed response chosen when safety checks fail. `fly()` still
uses its existing movement method and does not call this helper. Next proposed
small chunk: limit changes in requested speed using elapsed time, in pure tests
with no radio. The script, separate tests, and this progress note remain
uncommitted at review time; no push had occurred before approval. The approved
commit and push are recorded in Git history.

**Plain-language recap:** The speed suggestion now follows the current
horizontal or vertical route leg. If a checked point is too close to an edge
or known obstacle, it refuses to suggest travel. This does not yet keep a
real drone centered on the route or prove that the whole leg is clear.

## Offline flight-control calculation - compare measured and requested speed

**Purpose and acceptance:** Add a small `velocity_error(measured_velocity,
requested_velocity)` helper to the team lead's script. Both inputs are x/y
velocity pairs in the same map frame, in m/s. Return the requested-minus-
measured difference on each axis. Reject missing, nonfinite, or overflowing
values. Keep tests in the separate test file and make no radio calls.
**Acceptance status:** component-by-component signed difference passed;
equal values passed; invalid/overflowing values rejected; no flight API used.

**How it works:** Subtract measured x speed from requested x speed, then do
the same for y. The sign gives the direction of the difference: positive is
more toward the positive axis, negative is more toward the negative axis. It
does not by itself say which overall speed is greater. The function checks both
inputs and the result for finite numbers. It assumes the caller supplies
fresh measured velocity in the same coordinate frame as the request; it does
not establish telemetry freshness or frame alignment itself. Comments beside
the function explain why both x/y components are required, what the signed
difference means, and why oversized results are rejected.

**Executed example:** Measured `(0.1, 0.0)` m/s and requested `(0.3, 0.0)`
m/s produce a difference of `(0.2, 0.0)` m/s. Measured `(0.3, 0.1)` m/s
against requested `(0.3, 0.0)` m/s produces `(0.0, -0.1)` m/s.

**TDD and results:** Before implementation,
`& C:\Users\victo\amaze-test-flight\.venv\Scripts\python.exe -B -m unittest algorithms.test_astrophage_collection_script.VelocityComparisonTests -v`
ran 3 methods and failed in 6 cases with `AttributeError` because the helper
did not yet exist. After implementation the same command ran 3 methods: all
passed, zero failures/errors/skips. The full command
`& C:\Users\victo\amaze-test-flight\.venv\Scripts\python.exe -B -m unittest algorithms.test_astrophage_collection_script -q`
ran 52 methods and retained the same 24 previously documented planning
failures; the new comparison tests passed. No mutation checkpoint was due or
run. No physical hardware, radio, or flight was used.

**Limits, Git, and next step:** The current script does not yet feed measured
velocity into this helper, so these results are offline calculations only.
Velocity difference is not sideways position error relative to a route leg.
The next proposed reviewed chunk will calculate sideways position error from
the measured pose and active segment, then define a safe way to turn that into
a flight request through one command owner. `fly()` was not changed. At review
time, this script, separate test file, and progress note were uncommitted and
unpublished; the approved commit and push are recorded in Git history.

**Plain-language recap:** The script can now compare how fast we asked the
drone to move with how fast a measurement says it moved. It does not yet use
live drone velocity or steer the drone back toward its route.

## Measured velocity from successive position updates

**Purpose and acceptance:** Keep the team lead's script as the runnable file.
Add `measured_velocity()` to estimate x/y/z velocity from two measured map-frame
positions and their device timestamps, and call it from the existing position
callback on every update. The first, repeated, out-of-order, or widely spaced
sample must not be presented as a valid zero velocity. No new flight command.

**Files and behavior:** `algorithms/astrophage_collection_script.py` now has
`measured_velocity(previous_sample, current_sample, max_gap_ms)` and a small
sample-history variable inside `fly()`'s existing `current_position_received()`
callback. Each sample is `(device_timestamp_ms, (x_m, y_m, z_m))`. The callback
uses the map coordinates it already calculates, asks the helper for velocity,
and prints either the three velocity components in m/s or that velocity is
unavailable. It does not call `velocity_error()` or send a new command.
`POSITION_LOG_PERIOD_MS = 100` is the existing requested log interval;
`MAX_VELOCITY_GAP_MS = 5 * POSITION_LOG_PERIOD_MS` is a provisional maximum
gap. Edit these symbols in the mission script and restart the program to
change them. Actual log timing and whether 500 ms is suitable are unverified.

**How it works:** Divide each change in measured position by elapsed device
time in seconds. Installed `cflib` unpacks a 24-bit log timestamp; the helper
accounts for a forward counter wrap. It returns `None` when one sample is
insufficient, time repeats, runs backward, or exceeds the gap limit. Invalid
coordinates/timestamps and unrepresentably large results raise `ValueError`.
The callback keeps forward samples as its baseline, but ignores repeats and
older packets. A long forward gap starts a new baseline without producing
velocity for that gap. A new connection starts with no baseline.

**Executed fake example:** Sample `(1000, (1.00, 1.00, 0.30))` followed by
`(1100, (1.02, 0.99, 0.31))` gives about `(0.20, -0.10, 0.10)` m/s. A repeated
timestamp and an older packet then produce no velocity; the next valid sample
at 1200 ms is compared with the 1100 ms sample. This is average velocity over
the interval, not an instantaneous sensor reading.

**Acceptance status and tests:** First sample unavailable: passed. Horizontal
and vertical components with device elapsed time: passed. Repeat, reverse,
large gap and timestamp wrap: passed. Invalid inputs: passed. Callback calls
the helper on each fake update and prints only valid estimates: passed with
all Crazyflie modules mocked. Before implementation,
`& C:\Users\victo\amaze-test-flight\.venv\Scripts\python.exe -B -m unittest algorithms.test_astrophage_collection_script.MeasuredVelocityTests -v`
ran 5 methods and failed in 13 cases because `measured_velocity` did not
exist. After implementation the class has 6 methods, including the callback
test, and all passed, with zero failures/errors/skips. The full command
`& C:\Users\victo\amaze-test-flight\.venv\Scripts\python.exe -B -m unittest algorithms.test_astrophage_collection_script -q`
ran 58 methods and retained the same 24 previously documented planning
failures; no new velocity test failed. `git diff --check` passed. No mutation
checkpoint was due or run.

**Limits and next step:** A requested 100 ms log period is not measured timing.
Finite position jumps can still yield implausible speeds; there is no host
receipt-time or estimator-health check, JSON record, or usable-velocity gate
for flight control. A timestamp reset during an open session needs explicit
handling before velocity is trusted for control. Printing from the callback
has not been timed on hardware. The mock test invokes `fly()` only with fake
Crazyflie modules; no radio or physical drone was used. Do not run the normal
`fly()` entry point as a telemetry-only test because it arms and takes off.
The next proposed small chunk is sideways position-error calculation against
the active segment, before any command-sending integration. At review time,
the change was uncommitted and unpushed; the approved commit and push are
recorded in Git history.

**Plain-language recap:** Every position update now tries to estimate how fast
the drone moved since the last usable update. If the time evidence is missing
or unsuitable, it says velocity is unavailable. It does not adjust the route
or fly differently yet.

## Signed position error from the active route segment

**Purpose and acceptance:** Build directly on the team lead's mission script.
Given a measured x/y position and one horizontal or vertical route segment,
return the signed x/y distance in meters back to the nearest point on that
finite segment. Handle either travel direction, positions past an endpoint,
and a segment whose endpoints coincide. Reject malformed, nonfinite, diagonal,
or unrepresentably large inputs. Keep tests outside the runtime script. This
chunk makes no flight request and does not change `fly()`.

**Files and functions:** Added `segment_position_error(position,
active_segment)` in `algorithms/astrophage_collection_script.py`, with comments
explaining each decision. Added `SegmentPositionErrorTests` in
`algorithms/test_astrophage_collection_script.py`. This section updates the
existing progress record. Existing planning, velocity helpers, and flight
calls are unchanged.

**How it works:** For a horizontal segment, its y coordinate is the route y.
The nearest route x is the measured x while between the endpoints, or the
nearest endpoint x after an overshoot. For a vertical segment, exchange x and
y. Subtract measured coordinates from that nearest route point. The result
keeps direction: a negative y means the route lies toward decreasing y.
`abs()` of a returned component gives its distance without direction. A
zero-length segment simply points back to its only endpoint. The helper does
not decide whether an error is acceptable, check obstacles/bounds, calculate
velocity, or command the drone. Those decisions remain separate.

**Executed test example:** On a horizontal segment from `(0.5, 1.0)` to
`(1.5, 1.0)` meters, measured position `(0.7, 1.2)` returns approximately
`(0.0, -0.2)` meters: the route is 0.2 m toward decreasing y. At `(1.8, 1.2)`,
the nearest point is the endpoint `(1.5, 1.0)`, so the result is approximately
`(-0.3, -0.2)` rather than treating the line as infinite.

**Acceptance and test results:** Tests first: the five new test methods ran and
failed in nine cases with `AttributeError` because the helper did not exist.
After implementation, the exact command
`& C:\Users\victo\amaze-test-flight\.venv\Scripts\python.exe -B -m unittest algorithms.test_astrophage_collection_script.SegmentPositionErrorTests -v`
ran 5 tests, all passed, zero failures/errors/skips. They cover both sides of
both axes, reverse endpoints, endpoint overshoot, zero length, malformed and
nonfinite data, diagonal legs, and arithmetic overflow. The full command
`& C:\Users\victo\amaze-test-flight\.venv\Scripts\python.exe -B -m unittest algorithms.test_astrophage_collection_script -q`
ran 63 tests and failed in the same 24 previously recorded planning cases;
no new segment-error test failed. Those planning defects remain untouched per
the earlier review decision. `git diff --check` passed (Git printed a line
ending conversion warning only). No mutation checkpoint was due or run.

**Limits and next step:** The output is a position error, not measured
velocity or a safe velocity command. The script still does not check complete
segments for mapped obstacle clearance, and this helper alone cannot establish
route compliance or safe physical correction. A later small chunk can use
this signed error together with existing validators to propose a bounded
sideways velocity, then separately review any connection to `fly()`.
Everything here was tested offline; no radio, drone, or physical positioning
was used. At review time the script, separate tests, and this progress note
are uncommitted and unpushed.

**Plain-language recap:** The script can now say how far, and in which
direction, the drone's reported position is from the current piece of route.
It handles a drone that has gone beyond the piece's end. It does not yet steer.

## Report route error on position updates during flight

**Purpose and acceptance:** Call the reviewed `segment_position_error()` helper
from `fly()`'s existing position callback throughout its logged flight phases.
Use the route leg currently being traversed; while paused at a waypoint, use
that waypoint as a zero-length segment. Ignore duplicate, invalid, or widely
spaced position packets for this report. Keep existing movement calls unchanged
and do not claim that a reported error means arrival or safe correction.

**Files and functions:** `algorithms/astrophage_collection_script.py` now keeps
`active_segment` inside `fly()`. It starts at `(HOME, HOME)`, changes to the
next route leg just before each blocking `pc.go_to()` call, and returns to a
zero-length segment at that waypoint after the call. The existing
`current_position_received()` callback prints the signed route error in meters
for each accepted position update. Comments explain these transitions. A
focused mocked flight test was added to the separate
`algorithms/test_astrophage_collection_script.py`. This progress note is the
only documentation changed for the chunk.

**How it works:** When a position packet arrives, the callback already
translates its x/y coordinates into the script's map frame and checks its
device timestamp for a new usable sample. For each accepted position, it
passes the map x/y and current `active_segment` to the helper. The result is
printed as x/y meters toward the route. The first packet establishes a
position; later packets need a timely forward timestamp. A repeated timestamp
or excessive gap does not create another route-error report. The existing
boundary and obstacle point checks still run separately. This is observation
only: it does not advance a waypoint, correct steering, or send any new command.

**Executed mock example:** During a mocked route from `(1.0, 1.0)` to
`(1.2, 1.0)` meters, a packet for `(1.1, 1.05)` was evaluated against that
leg, giving approximately `(0.0, -0.05)` meters. A repeated packet at the
same device timestamp and a later packet after an excessive gap were ignored.
During the pause at `(1.2, 1.0)`, the active segment was `(1.2, 1.0)` to
itself. The return leg used `(1.2, 1.0)`
to `(1.0, 1.0)`. The test emitted packets at start, travel, pause, return, and
post-return, and verified the segment passed to the helper each time.

**Acceptance and test results:** Before the integration, the new mocked test
failed because `segment_position_error()` was never called by `fly()`.
Afterward,
`& C:\Users\victo\amaze-test-flight\.venv\Scripts\python.exe -B -m unittest algorithms.test_astrophage_collection_script.MeasuredVelocityTests algorithms.test_astrophage_collection_script.SegmentPositionErrorTests -v`
ran 12 tests, all passed, zero failures/errors/skips. The flight test mocks
all Crazyflie modules; it also confirms the existing two `go_to()` calls and
log cleanup. The full command
`& C:\Users\victo\amaze-test-flight\.venv\Scripts\python.exe -B -m unittest algorithms.test_astrophage_collection_script -q`
ran 64 tests and retained the same 24 known planning failures; the new flight
integration test passed. `git diff --check` passed, with only Git's line-ending
conversion warning. Mutation checks were not due or run. No radio or physical
drone was used.

**Limits and next step:** The first segment still assumes configured `HOME`
is the true measured origin; the estimator reset does not verify map
alignment. The log callback uses device timestamp progression, but does not
yet establish host freshness, estimator health, or physical accuracy. A
blocking `go_to()` return is still not proof of measured arrival. The new
error report is not a correction or a fault response; complete route-segment
obstacle checking also remains unresolved. Next, review a small bounded
sideways velocity-request helper that combines this signed error with the
existing safety checks, before any command-sending integration. At review,
the script, tests, and progress note are uncommitted and unpushed.

**Plain-language recap:** Each new usable position report now says how far
the drone appears to be from the route piece it is currently following. The
script changes which piece it checks as the existing flight code moves between
waypoints. It still flies the old way and does not steer from this error.

## Combine route travel with signed position correction

**Purpose and acceptance:** Add one small function in the team lead's script
that accepts the outputs of `waypoint_velocity()` and
`segment_position_error()`, adds a correction toward the finite route segment,
and limits the total horizontal speed. It must preserve direction, handle
both axes and endpoint overshoot, reject invalid values, and send no flight
commands. Tests remain in the separate test file.

**Files and behavior:** Added `corrected_velocity(route_velocity,
position_error, gain, max_speed)` with explanatory comments in
`algorithms/astrophage_collection_script.py`. Added five
`CorrectedVelocityTests` methods in
`algorithms/test_astrophage_collection_script.py`. This section updates the
existing progress document. `fly()` and its command calls are unchanged.

**How it works:** Both inputs are x/y pairs in the map frame. The route
request is meters per second; signed position error is meters. For each axis,
the function adds `gain * position_error` to the route request. `gain` is per
second, so the added correction is meters per second. It then limits the
combined horizontal speed to `max_speed` meters per second, scaling both axes
by the same proportion. This can request a small diagonal correction while
following an otherwise cardinal A* segment. It is a *requested* velocity,
not a measurement or a flight command. No new setting was added to the
script: a future caller must supply a validated gain and speed limit.

**Executed example:** For a horizontal route request `(0.3, 0.0)` m/s and
signed position error `(0.0, -0.2)` m, gain `0.5` per second produces
`(0.3, -0.1)` m/s with a `0.5` m/s limit. The negative y component points
back toward the route. An endpoint overshoot with error `(-0.3, -0.2)` m,
zero route request, and the same gain produces `(-0.15, -0.1)` m/s.

**Acceptance and test results:** Before implementation,
`& C:\Users\victo\amaze-test-flight\.venv\Scripts\python.exe -B -m unittest algorithms.test_astrophage_collection_script.CorrectedVelocityTests -v`
ran five methods and failed in ten cases because the function was missing.
After implementation, the same command ran five tests, all passed, zero
failures/errors/skips. An additional large-input case initially used numbers
that did not actually overflow; after correcting the test input, it verified
that an infinite combined speed is rejected. The full command
`& C:\Users\victo\amaze-test-flight\.venv\Scripts\python.exe -B -m unittest algorithms.test_astrophage_collection_script -q`
ran 69 tests and retained the same 24 known planning failures; no new
correction test failed. `git diff --check` passed with only Git's line-ending
warning. No mutation checkpoint was due or run. No radio, drone, or physical
positioning was used.

**Limits and next step:** This pure calculation does not prove that its
suggested movement keeps obstacle clearance or operating bounds. The current
point checks and planned route do not validate every continuous correction
segment. It also does not use measured velocity for damping, limit
acceleration, or confirm arrival. A later reviewed chunk must validate the
proposed movement and command semantics before `fly()` can use it. At review,
the script, tests, and progress note are uncommitted and unpushed.

**Plain-language recap:** The new function takes the direction the route
already asked for, adds a small push back toward the route when the drone is
off it, and keeps the combined request within a speed limit. It does not
command the drone yet.

## World-velocity command boundary for future measured correction

**Purpose and acceptance:** Establish one tested call from the existing
single-file mission script to Crazyflie's world-frame velocity API. Accept a
corrected map-frame x/y request and an explicit vertical speed, preserve the
current y-axis convention, reject invalid/over-limit values before any flight
API call, and never use motor-stop for correction. Do not connect this to
`fly()` while its high-level commander still owns travel and landing.

**Files and functions:** Added the commented `send_map_velocity(crazyflie,
velocity, vertical_velocity)` in
`algorithms/astrophage_collection_script.py`; added two
`WorldVelocityCommandTests` in the separate
`algorithms/test_astrophage_collection_script.py`; updated this progress note.
The existing `fly()` and `PositionHlCommander` calls are unchanged.

**How it works:** The function checks that the x/y/z velocities are finite and
that horizontal and vertical speeds do not exceed the existing `SPEED`
constant (currently 0.3 m/s). It flips map y once, matching the script's
existing estimator-to-map convention, then calls
`crazyflie.commander.send_velocity_world_setpoint(x, -y, z, 0.0)`. The final
zero is yaw rate in degrees per second. This one call does not sustain a
movement, hold a position, take off, or land. `SPEED` is not a validated
physical setting; changing it requires restarting the script.

**Executed mock example:** Combining route speed `(0.2, 0.0)` m/s with
position error `(0.0, 0.1)` m at gain `0.5` per second yields
`(0.2, 0.05)` m/s in map axes. The mocked library received
`(0.2, -0.05, 0.03, 0.0)` for world x/y/z velocity and yaw rate. Invalid,
missing, or over-limit inputs produced no library movement call.

**Acceptance and test results:** Before implementation,
`& C:\Users\victo\amaze-test-flight\.venv\Scripts\python.exe -B -m unittest algorithms.test_astrophage_collection_script.WorldVelocityCommandTests -v`
ran 2 methods and failed in 5 cases because `send_map_velocity()` was absent.
After implementation, the same command ran 2 tests, all passed, zero
failures/errors/skips. The full command
`& C:\Users\victo\amaze-test-flight\.venv\Scripts\python.exe -B -m unittest algorithms.test_astrophage_collection_script -q`
ran 71 tests and retained the same 24 known planning failures; the new tests
passed. `git diff --check` passed with only a line-ending warning. No
mutation checkpoint was due or run. No radio or physical drone was used.

**Command ownership and limits:** Installed `cflib` 0.1.33 confirms
`PositionHlCommander.go_to()` blocks while a firmware high-level trajectory
runs; its context manager also takes off and lands. A direct low-level
velocity setpoint disables the high-level source until the priority is
explicitly released. Bitcraze documents this interaction in its
[commander framework](https://www.bitcraze.io/documentation/repository/crazyflie-firmware/master/functional-areas/sensor-to-control/commanders_setpoints/)
and documents world-frame velocity units in the
[Python commander API](https://www.bitcraze.io/documentation/repository/crazyflie-lib-python/master/api/cflib/crazyflie/commander/).
Calling the new function from the telemetry callback inside the current
`go_to()` loop would compete with that trajectory and could prevent the
existing landing path from taking command. A single feedback loop must first
own travel, check fresh measurements/route/clearance, send setpoints at a
verified cadence, and hand command ownership back for controlled landing.
The current map/estimator frame alignment, vertical response, firmware
priority behavior, and watchdog timing are not physically verified. This
chunk does not make flight correction ready.

**Next small chunk and Git status:** Review replacing one blocking `go_to()`
leg with a mocked measured-pose feedback loop and an explicit handoff for
landing. Keep the new sender unused by live `fly()` until its checks and
handoff tests pass. At review, the script, separate tests, and this progress
note are uncommitted and unpushed.

**Plain-language recap:** The script now has a tested way to hand one
corrective speed request to the Crazyflie library. It does not yet call that
function during flight, because the old flight helper would still be in
charge and the two command styles would conflict.

## Measured correction during route legs and target pauses

**Purpose and acceptance:** Replace blocking `go_to()` travel with one
command loop that uses fresh measured positions. The loop must request
movement back toward the active route, reject mapped walls and boundaries,
confirm arrival from position and measured speed over time, maintain feedback
during target pauses, and release low-level command priority before the
existing controlled-landing context exits. All automated flight calls remain
mocked. This section supersedes the previous section's statement that
`send_map_velocity()` is unused by `fly()`.

**Files and functions:** In `algorithms/astrophage_collection_script.py`,
`segment_has_clearance()` checks the complete finite route leg and each
proposed short movement against conservatively expanded obstacle rectangles.
`follow_segment()` reads accepted telemetry snapshots, calculates route and
sideways velocity from the existing helpers, sends velocity setpoints, and
requires settled arrival. `fly()` now calls it for each leg and target pause
instead of using blocking `go_to()` and an uncorrected `sleep()`; it releases
low-level priority so `PositionHlCommander` can request landing. New
provisional constants near the script's existing settings expose cadence,
freshness, travel timeout, arrival tolerances, settling time and gain.
Focused mocked tests are in `algorithms/test_astrophage_collection_script.py`.

**How it works, plainly:** A telemetry callback stores the latest accepted
device timestamp, host receipt time and measured x/y/z. The command loop
requires two timely samples before travel. Each new sample yields a speed
request along the current cardinal route leg plus a sideways request toward
the nearest point on that finite leg. The total request is limited by
`SPEED`. Before sending it, the loop checks the current position, the whole
active leg, and the short proposed movement against mapped obstacles and
edges. It checks altitude separately. A pose at the target only counts as
arrival after measured horizontal speed is low and fresh packets keep it
within tolerance for the settling interval. During a target pause, the same
loop continues correcting toward that target. The loop raises a fault on
invalid or stale evidence; `fly()` then releases command priority and lets
the commander context request controlled landing. A lost radio link cannot
be assumed to deliver that landing command.

**Executed mock example:** On a horizontal leg from `(0.5, 1.0)` to
`(1.0, 1.0)` meters, a measured pose `(0.7, 1.2, 0.3)` is 0.2 m to one side.
The next usable sample `(0.8, 1.1, 0.3)` causes the mocked world-velocity API
to receive a request with positive x and positive world y: the latter is
map-negative y after the existing sign flip, toward the route. All requests
in that test stayed within the configured 0.3 m/s speed cap. This example
used fake positions and a fake clock, not a drone.

**Acceptance results:** Fresh sideways correction: passed in a mock test.
Whole-leg wall crossing: rejected before sending a command. Stale,
out-of-order or unsafe measured pose: rejected in focused tests. Target pause
feedback and measured settling: passed with fake samples. `fly()` integration:
the mocked test confirmed three follower calls for outbound travel, target
pause and return, no `go_to()` call, and priority release before exit. A
separate mocked clearance fault also released velocity priority, entered the
commander context's landing exit, stopped telemetry and never called the
low-level motor-stop API.
Physical path tracking, frame alignment, command timing, landing and
link-loss behavior: pending hardware verification.

**Exact tests and failures:** Tests for the new helper first failed because
`follow_segment()` did not exist. After implementation, the focused command
`& C:\Users\victo\amaze-test-flight\.venv\Scripts\python.exe -B -m unittest algorithms.test_astrophage_collection_script.MeasuredSegmentFollowerTests algorithms.test_astrophage_collection_script.MeasuredVelocityTests algorithms.test_astrophage_collection_script.WorldVelocityCommandTests -q`
ran 15 tests: 15 passed, zero failures/errors/skips. An old mocked `fly()`
test initially failed because its mock did not accept the new pause argument;
that test was updated to represent the new call and then passed. The full
command `& C:\Users\victo\amaze-test-flight\.venv\Scripts\python.exe -B -m unittest algorithms.test_astrophage_collection_script -q`
ran 77 tests and still had the 24 known planning/bounds failures the user
asked to leave untouched. These are real failures and prevent claiming the
whole file passes.

**Mutation checkpoint:** A passing baseline of 10 correction/follower tests
was established in an isolated temporary copy with no radio calls. Reversing
the sideways correction sign caused four behavioral test failures, including
the test requiring motion toward the route. Disabling the obstacle rectangle
intersection caused the wall-crossing test to fail because it no longer
rejected the leg before travel. The correct script was restored to the copy;
the same 10 tests passed again. No deliberate fault is in the working tree.

**Limits and next proposed chunk:** `CLEARANCE` remains a minimum mapped
wall/edge margin, not a trigger that waits until the drone enters that
margin. Waiting would be too late in a narrow maze. The new conservative
rectangle check may close some corners that Euclidean clearance allows.
The actual footprint, tracking/braking allowance, map-to-estimator alignment,
telemetry timing, estimator health, first measured-pose connection, command
watchdog and landing handoff are unverified. There is no acceleration limit
or full physical fault-response validation. Do not treat this as flight-ready.
The mocked fault-and-landing handoff test is now included above. The next
small chunk should validate the initial measured-pose connection before an
operator test.
The script, separate tests and this note are uncommitted; nothing was pushed.

**Plain-language recap:** The script now recalculates its travel command from
measured positions, steers back toward the planned line when it drifts, and
keeps doing that while pausing at a target. If the supplied map or position
data says travel is unsafe, it stops issuing route commands and requests the
existing landing path. This has only been exercised with fake drone data.

**Target-pause adjustment:** At the operator's request, `HOVER_S` in the
mission script changed from 3.0 to 4.0 seconds. `fly()` already passes this
setting to the measured target-hold loop, so no new flight path or test helper
was needed. The focused mocked follower tests still pass; a four-second
physical hover has not been tested. This adjustment remains uncommitted.
