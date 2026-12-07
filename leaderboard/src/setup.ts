import type { LeaderboardApi } from "./api";

/** ?view=setup: the operator's screen for the Erid Docking target and resets.
 * Guesses are entered on the mission dashboard and arrive through the telemetry hub. */
export function renderSetup(host: HTMLElement, api: LeaderboardApi) {
  host.innerHTML = `<main class="mission-page">
    <a class="back-link" href="?">← Leaderboard</a>
    <p class="eyebrow">AMAZE · ERID DOCKING</p>
    <h1>Mission setup</h1>
    <p>Set the target zone before the first guess: the turn to the left and the distance from takeoff.
      Each guess is scored by how far from the target it would land, as a percentage of the target distance.
      Keep this screen with the mission operator.</p>
    <form id="setup-form" class="mission-card"><h2>Target zone</h2>
      <label>Turn left (0–90°)<input id="turn" type="number" min="0" max="90" step="any" required></label>
      <label>Distance (in)<input id="target" type="number" min="0.000001" step="any" required></label>
      <button>Save mission settings</button><p id="config-status"></p></form>
    <section class="mission-card"><h2>Reset data</h2>
      <p>Clear this browser's saved copy only. The page reloads from the disk backup if one exists.</p>
      <button id="reset-local" type="button">Clear browser storage only</button>
      <p>Wipe everything: browser storage and the disk backup. The old backup is archived in <code>data/history</code>.</p>
      <button id="reset-all" type="button">Clear ALL data (browser + backup file)</button></section>
    <p id="feedback" role="status" aria-live="polite"></p>
    <p id="storage-status" role="alert"></p>
  </main>`;
  const q = <T extends HTMLElement>(id: string) => host.querySelector<T>(`#${id}`)!;
  const feedback = (message: string) => { q("feedback").textContent = message; };
  const action = (fn: () => void) => { try { fn(); } catch (error) { feedback(error instanceof Error ? error.message : String(error)); } };

  const update = () => {
    const state = api.state();
    q<HTMLInputElement>("target").value = state.targetDistance?.toString() ?? "";
    q<HTMLInputElement>("turn").value = state.targetDistance === null ? "" : String(state.targetTurn ?? 0);
    q<HTMLInputElement>("target").disabled = state.attempts.length > 0;
    q<HTMLInputElement>("turn").disabled = state.attempts.length > 0;
    q("config-status").textContent = state.attempts.length ? "Settings are locked because this mission has submissions." : "Settings lock after the first submission.";
    q("storage-status").textContent = api.storageError;
  };
  q("setup-form").addEventListener("submit", event => {
    event.preventDefault();
    action(() => { api.configure(q<HTMLInputElement>("target").valueAsNumber, "in", q<HTMLInputElement>("turn").valueAsNumber); feedback("Mission settings saved."); });
  });
  q("reset-local").addEventListener("click", () => {
    if (confirm("Clear this browser's saved data? It will reload from the disk backup if one exists.")) api.resetLocal();
  });
  q("reset-all").addEventListener("click", () => {
    if (!confirm("Clear ALL data, including the disk backup? The board will be empty.")) return;
    if (!confirm("Really clear everything? This cannot be undone from the page.")) return;
    api.resetAll().catch(error => feedback(error instanceof Error ? error.message : String(error)));
  });
  api.onChange(update); update();
}
