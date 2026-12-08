import type { LeaderboardApi } from "./api";
import { missPercent } from "./model";

/** What the mission dashboard's Erid docking form sends through the telemetry hub:
 * the guess, and the target of the zone the operator picked. */
interface EridGuess {
  name: string;
  turnDeg: number;
  distanceIn: number;
  submittedAt: number;
  zone: number;
  target: { turnDeg: number; distanceIn: number };
}

/**
 * Listen on the telemetry hub for Erid docking guesses and score each one
 * against its zone's target. Reconnects every 2 s while the hub is not running.
 */
export function listenForGuesses(api: LeaderboardApi, url: string, notice: (message: string) => void) {
  const connect = () => {
    const socket = new WebSocket(url);
    socket.onmessage = event => {
      let guess: EridGuess | undefined;
      try { guess = JSON.parse(event.data).eridGuess; } catch { return; }
      if (!guess) return; // telemetry, not a guess
      try {
        api.submit({
          id: `erid-${guess.name.trim().toLowerCase()}`, // the same name keeps its best attempt
          name: guess.name,
          error: missPercent(guess.turnDeg, guess.distanceIn, guess.target?.turnDeg, guess.target?.distanceIn),
          submittedAt: guess.submittedAt,
        });
      } catch (error) { notice(`Guess from ${guess.name} not scored: ${error instanceof Error ? error.message : String(error)}`); }
    };
    socket.onclose = () => setTimeout(connect, 2000);
  };
  connect();
}
