import type { LeaderboardApi } from "./api";
import { missPercent } from "./model";

/** What the mission dashboard's Erid Docking form sends through the telemetry hub. */
interface EridGuess { name: string; turnDeg: number; distanceIn: number; submittedAt: number; }

/**
 * Listen on the telemetry hub for Erid Docking guesses and score each one
 * against the target set on Mission setup (distance in inches, turn left).
 * Reconnects every 2 s while the hub is not running.
 */
export function listenForGuesses(api: LeaderboardApi, url: string, notice: (message: string) => void) {
  const connect = () => {
    const socket = new WebSocket(url);
    socket.onmessage = event => {
      let guess: EridGuess | undefined;
      try { guess = JSON.parse(event.data).eridGuess; } catch { return; }
      if (!guess) return; // telemetry, not a guess
      const { targetDistance, targetTurn = 0 } = api.state();
      if (targetDistance === null) { notice(`Guess from ${guess.name} not scored: set the target on Mission setup first.`); return; }
      try {
        api.submit({
          id: `erid-${guess.name.trim().toLowerCase()}`, // the same name keeps its best attempt
          name: guess.name,
          error: missPercent(guess.turnDeg, guess.distanceIn, targetTurn, targetDistance),
          submittedAt: guess.submittedAt,
        });
      } catch (error) { notice(`Guess from ${guess.name} not scored: ${error instanceof Error ? error.message : String(error)}`); }
    };
    socket.onclose = () => setTimeout(connect, 2000);
  };
  connect();
}
