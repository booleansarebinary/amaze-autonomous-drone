import type { LeaderboardApi } from "./api";

/** ?view=setup: the operator's screen for resetting the leaderboard.
 * The target zone is picked on the mission dashboard (Erid docking), and each
 * guess arrives through the telemetry hub already carrying its zone's target. */
export function renderSetup(host: HTMLElement, api: LeaderboardApi) {
  host.innerHTML = `<main class="mission-page">
    <a class="back-link" href="?">← Leaderboard</a>
    <p class="eyebrow">AMAZE · ERID DOCKING</p>
    <h1>Mission setup</h1>
    <p>The operator picks the target zone on the mission dashboard's Erid docking card;
      each guess is scored against its zone. Keep this screen with the mission operator.</p>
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

  const update = () => { q("storage-status").textContent = api.storageError; };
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
