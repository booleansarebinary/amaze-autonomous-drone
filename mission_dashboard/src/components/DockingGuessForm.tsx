import { useState, type FormEvent } from "react"
import { HUB_URL } from "../hub"

// Mission 5 (Erid Docking): each player guesses how far to turn left and how
// far to fly. Each guess is sent through the telemetry hub to the leaderboard,
// which scores it, and kept in this browser as this round's list. Start Mission
// sends the round's guesses to the mission runner, which flies them.

export type DockingGuess = {
  name: string
  turnDeg: number // turn to the left, 0 to MAX_TURN_DEG
  distanceIn: number // forward distance after the turn [in]
  submittedAt: number
}

const MAX_TURN_DEG = 90 // same cap as MAX_TURN in docking.py
const STORAGE_KEY = "amaze-erid-guesses-v1"

/** Send a guess to the leaderboard through the hub; resolves false if the hub is not running. */
function sendToLeaderboard(guess: DockingGuess): Promise<boolean> {
  return new Promise((resolve) => {
    const socket = new WebSocket(HUB_URL)
    socket.onopen = () => {
      socket.send(JSON.stringify({ eridGuess: guess }))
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
  const [name, setName] = useState("")
  const [turn, setTurn] = useState("")
  const [distance, setDistance] = useState("")
  const [error, setError] = useState("")

  function submit(event: FormEvent) {
    event.preventDefault()
    const turnDeg = Number(turn)
    const distanceIn = Number(distance)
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
      <label>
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
                {guess.turnDeg}° left · {guess.distanceIn} in
              </span>
            </li>
          ))}
        </ol>
      )}
    </form>
  )
}
