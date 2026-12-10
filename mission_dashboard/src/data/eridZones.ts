// Erid docking's target zones: the same as ZONES in
// missions/mission5_dock_at_erid/docking_input.py (keep the two in step).
// Measured from the drone's takeoff spot: turn left this many degrees, then
// fly this many inches straight ahead.
export const ERID_ZONES = [
  { turnDeg: 30, distanceIn: 55.5 },
  { turnDeg: 5, distanceIn: 87.3 },
  { turnDeg: 45, distanceIn: 104.5 },
] as const

/** The turn to the left [deg] and distance [in] that reach a zone (1 to 3). */
export function zoneTarget(zone: number) {
  const { turnDeg, distanceIn } = ERID_ZONES[zone - 1]
  return { turnDeg, distanceIn }
}

/**
 * How far a guess lands from its zone, as a % of the zone's distance: the
 * leaderboard's score (missPercent in leaderboard/src/model.ts). 0 is a
 * perfect dock. Guesses for different zones compare fairly by this number.
 */
export function guessMissPercent(turnDeg: number, distanceIn: number, zone: number) {
  const target = zoneTarget(zone)
  const point = (deg: number, d: number) => [
    d * Math.cos((deg * Math.PI) / 180),
    d * Math.sin((deg * Math.PI) / 180),
  ]
  const [x, y] = point(turnDeg, distanceIn)
  const [tx, ty] = point(target.turnDeg, target.distanceIn)
  return (Math.hypot(x - tx, y - ty) / target.distanceIn) * 100
}
