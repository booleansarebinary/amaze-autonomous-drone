import { useState, type FormEvent } from "react"
import { ERID_ZONES, zoneTarget } from "../data/eridZones"
import { HUB_URL } from "../hub"

// Mission 5 (Erid docking): the operator picks the target zone, then each player
// guesses how far to turn left and how far to fly. Each guess goes through the
// telemetry hub to the leaderboard with its zone's target, which it is scored
// against, and is kept in this browser as this round's list. Start Mission sends
// the round's closest guess (by the leaderboard's score) to the mission runner,
// which flies it.

export type DockingGuess = {
  name: string
  turnDeg: number // turn to the left, 0 to MAX_TURN_DEG
  distanceIn: number // forward distance after the turn [in]
  submittedAt: number
  zone: number // 1 to 3, picked by the operator
}

const MAX_TURN_DEG = 90 // same cap as MAX_TURN in docking.py
const STORAGE_KEY = "amaze-erid-guesses-v1"
const ZONE_KEY = "amaze-erid-zone-v1"

/** Send a guess to the leaderboard through the hub; resolves false if the hub is not running. */
function sendToLeaderboard(guess: DockingGuess): Promise<boolean> {
  return new Promise((resolve) => {
    const socket = new WebSocket(HUB_URL)
    socket.onopen = () => {
      socket.send(JSON.stringify({ eridGuess: { ...guess, target: zoneTarget(guess.zone) } }))
      socket.close()
      resolve(true)
    }
    socket.onerror = () => resolve(false)
  })
}

/** This round's guesses, emptying the list for the next round. */
export function takeRoundGuesses(): DockingGuess[] {
  const guesses = loadGuesses().reverse() // in the order they were made
  localStorage.removeItem(STORAGE_KEY)
  return guesses
}

function loadGuesses(): DockingGuess[] {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? "[]")
    return Array.isArray(saved) ? saved : []
  } catch {
    return []
  }
}

export default function DockingGuessForm() {
  const [guesses, setGuesses] = useState(loadGuesses)
  const [zone, setZone] = useState(() => Number(localStorage.getItem(ZONE_KEY)) || 0)
  const [name, setName] = useState("")
  const [turn, setTurn] = useState("")
  const [distance, setDistance] = useState("")
  const [error, setError] = useState("")

  function submit(event: FormEvent) {
    event.preventDefault()
    const turnDeg = Number(turn)
    const distanceIn = Number(distance)
    if (!zone) return setError("Operator: pick the target zone first.")
    if (!name.trim()) return setError("Enter the player's name.")
    if (turn.trim() === "" || !Number.isFinite(turnDeg) || turnDeg < 0)
      return setError("Turns are to the left only: enter 0 or more degrees.")
    if (!Number.isFinite(distanceIn) || distanceIn <= 0)
      return setError("Enter a distance of more than 0 inches.")
    const guess: DockingGuess = {
      name: name.trim(),
      turnDeg: Math.min(turnDeg, MAX_TURN_DEG),
      distanceIn,
      submittedAt: Date.now(),
      zone,
    }
    const next = [guess, ...guesses]
    setGuesses(next)
    localStorage.setItem(STORAGE_KEY, JSON.stringify(next))
    const capped = turnDeg > MAX_TURN_DEG ? `Turn capped at ${MAX_TURN_DEG}°. ` : ""
    setError(capped)
    void sendToLeaderboard(guess).then((sent) => {
      if (!sent) setError(`${capped}Not sent to the leaderboard: start telemetry_server.py.`)
    })
    setName("")
    setTurn("")
    setDistance("")
  }

  return (
    <form className="docking-guess" noValidate onSubmit={submit}>
      <fieldset className="docking-zones">
        <legend>Target zone (operator)</legend>
        {ERID_ZONES.map((_, index) => (
          <button
            aria-pressed={zone === index + 1}
            className={zone === index + 1 ? "active" : ""}
            key={index}
            onClick={() => {
              setZone(index + 1)
              localStorage.setItem(ZONE_KEY, String(index + 1))
              setError("")
            }}
            type="button"
          >
            Zone {index + 1}
          </button>
        ))}
      </fieldset>
      <label className="docking-player">
        <span>Player</span>
        <input onChange={(e) => setName(e.target.value)} placeholder="Name" value={name} />
      </label>
      <label>
        <span>Turn left (0–{MAX_TURN_DEG}°)</span>
        <input
          inputMode="decimal"
          max={MAX_TURN_DEG}
          min={0}
          onChange={(e) => setTurn(e.target.value)}
          placeholder="45"
          type="number"
          value={turn}
        />
      </label>
      <label>
        <span>Distance (in)</span>
        <input
          inputMode="decimal"
          min={0}
          onChange={(e) => setDistance(e.target.value)}
          placeholder="40"
          type="number"
          value={distance}
        />
      </label>
      <button type="submit">Submit guess</button>
      {error && <p role="status">{error}</p>}
      {guesses.length > 0 && (
        <ol aria-label="Guesses">
          {guesses.map((guess) => (
            <li key={guess.submittedAt}>
              <b>{guess.name}</b>
              <span>
                {guess.turnDeg}° left · {guess.distanceIn} in · zone {guess.zone}
              </span>
            </li>
          ))}
        </ol>
      )}
    </form>
  )
}
