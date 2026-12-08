// Erid docking's target zones: the same as ZONES in
// missions/mission5_dock_at_erid/docking_input.py (keep the two in step).
// Inches from the drone's takeoff spot: +y straight ahead, +x to its left.
export const ERID_ZONES = [
  { x: 0, y: 39.4 },
  { x: 20, y: 36 },
  { x: 36, y: 20 },
] as const

/** The turn to the left [deg] and distance [in] that reach a zone (1 to 3). */
export function zoneTarget(zone: number) {
  const { x, y } = ERID_ZONES[zone - 1]
  return { turnDeg: (Math.atan2(x, y) * 180) / Math.PI, distanceIn: Math.hypot(x, y) }
}
