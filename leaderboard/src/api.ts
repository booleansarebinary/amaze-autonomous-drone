import { BODY_COLORS, HATS, OUTFITS, type Look } from "./art/characters";
import { Mission, type ScoreInput } from "./mission";
export type { ScoreInput } from "./mission";
import type { Director } from "./director";
import { SEQS } from "./director";
import { calm } from "./ease";

const STORAGE_KEY = "amaze-distance-mission-v1";
const BACKUP_URL = "/__mission-backup";

const pickOne = <T,>(xs: T[]) => xs[Math.floor(Math.random() * xs.length)];
export const randomLook = (): Look => ({
  color: pickOne(Object.keys(BODY_COLORS)),
  outfit: pickOne(Object.keys(OUTFITS).filter(o => o !== "None")),
  hat: pickOne(Object.keys(HATS).filter(h => h !== "None" && !/^Hat\d+$/.test(h))),
});

/** The public API, also exposed as window.Leaderboard. */
export class LeaderboardApi {
  private mission = new Mission(randomLook);
  private listeners = new Set<() => void>();
  private pollTimer = 0;
  private loadVersion = 0;
  private backupReady = false;
  private backupTimer = 0;
  storageError = "";

  constructor(private director: Director | null, private persistent = true) {
    if (persistent) {
      let hadLocal = false;
      try {
        const saved = localStorage.getItem(STORAGE_KEY);
        if (saved) { this.mission.restore(JSON.parse(saved)); hadLocal = true; }
      } catch (error) { this.storageError = `Could not restore mission: ${String(error)}`; }
      if (hadLocal) this.backupReady = true;
      else void this.restoreFromFile();
      window.addEventListener("storage", event => {
        if (event.key !== STORAGE_KEY) return;
        // Another tab reset storage: reload so this tab can't write stale data back over the reset.
        if (!event.newValue) { location.reload(); return; }
        try { this.mission.restore(JSON.parse(event.newValue)); this.render(false); }
        catch (error) { console.error("Invalid mission update", error); }
      });
    }
    this.render(false);
  }

  state() { return this.mission.snapshot(); }
  configure(targetDistance: number, unit = "cm", targetTurn = 0) { this.mission.configure(targetDistance, unit, targetTurn); this.render(); }
  /** `phone` is optional and private (prize contact only): omit to keep what's on file, "" to remove. */
  registerPlayer(name: string, look: Partial<Look> = {}, id?: string, phone?: string) {
    const player = this.mission.register(name, look, id, phone);
    this.render();
    return player;
  }
  submitGuess(playerId: string, guess: number) {
    const attempt = this.mission.submitGuess(playerId, guess);
    this.render();
    return attempt;
  }
  onChange(listener: () => void) {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  submit(s: ScoreInput) {
    const attempt = this.mission.submit(s);
    this.render();
    return attempt;
  }

  /** Replace every player at once (for example from your game server). */
  setPlayers(list: ScoreInput[]) {
    this.mission.setPlayers(list);
    this.render();
  }

  remove(id: string) { this.mission.remove(id); this.render(); }
  clear() { this.mission.clear(); this.render(); }
  players() { return this.mission.standings(); }

  /** Load players once from a JSON URL: an array of ScoreInput, or { players: ScoreInput[] }. */
  async load(url: string) {
    const version = ++this.loadVersion;
    const res = await fetch(url, { cache: "no-store" });
    if (!res.ok) throw new Error(`Leaderboard request failed (${res.status}).`);
    const data = await res.json();
    if (version !== this.loadVersion) return;
    this.setPlayers(Array.isArray(data) ? data : data.players);
  }
  /** Re-load the URL every `ms` milliseconds; differences animate. */
  poll(url: string, ms = 3000) {
    if (!Number.isFinite(ms) || ms < 250) throw new Error("Polling interval must be at least 250 milliseconds.");
    clearInterval(this.pollTimer);
    void this.load(url).catch(console.error);
    this.pollTimer = window.setInterval(() => void this.load(url).catch(console.error), ms);
  }
  stopPolling() { clearInterval(this.pollTimer); this.loadVersion++; }

  calm(on: boolean) { calm.on = on; }
  /** Force the next exit and/or entrance by id, e.g. forceNext({ exit: "anvil", entrance: "meteor" }). */
  forceNext(f: { exit?: string; entrance?: string }) { if (this.director) this.director.force = { ...this.director.force, ...f }; }
  sequences() { return Object.values(SEQS).map(s => ({ id: s.id, name: s.name, kind: s.kind, sound: s.sound })); }
  /** Listen for sound cues, e.g. onSound(({ cue }) => audio[cue]?.play()). */
  onSound(cb: (d: { cue: string; id: string }) => void) {
    const h = (e: Event) => cb((e as CustomEvent).detail);
    window.addEventListener("leaderboard:sound", h);
    return () => window.removeEventListener("leaderboard:sound", h);
  }

  /**
   * Clear ONLY this browser's localStorage, then reload. The disk backup is kept,
   * so the page reloads with whatever the backup file holds (or empty if there is none).
   */
  resetLocal() {
    this.stopBackups();
    localStorage.removeItem(STORAGE_KEY);
    location.reload();
  }

  /**
   * Clear the disk backup AND localStorage, then reload with an empty mission.
   * The old backup file is archived to data/history/cleared-*.json, not deleted.
   */
  async resetAll() {
    this.stopBackups();
    const res = await fetch(BACKUP_URL, { method: "DELETE" });
    if (!res.ok) throw new Error(`Could not clear the backup file (${res.status}); nothing was cleared.`);
    localStorage.removeItem(STORAGE_KEY);
    location.reload();
  }

  /** Cancel any queued backup write and block new ones (the page reloads right after). */
  private stopBackups() {
    clearTimeout(this.backupTimer);
    this.backupReady = false;
  }

  /** Browser storage is empty (new browser, cleared data): fall back to the disk backup served by Vite. */
  private async restoreFromFile() {
    try {
      const res = await fetch(BACKUP_URL, { cache: "no-store" });
      if (res.ok) {
        this.mission.restore(await res.json());
        this.backupReady = true;
        this.render();
        return;
      }
    } catch { /* no backup server (e.g. static hosting) or no file yet */ }
    this.backupReady = true;
  }

  /** Mirror the mission to disk, coalescing bursts of changes into one write. */
  private backupToFile(json: string) {
    if (!this.backupReady) return; // don't overwrite the file before we've checked it
    clearTimeout(this.backupTimer);
    this.backupTimer = window.setTimeout(() => {
      fetch(BACKUP_URL, { method: "POST", headers: { "Content-Type": "application/json" }, body: json, keepalive: true })
        .then(r => { if (!r.ok) console.warn(`Mission backup failed (${r.status}).`); })
        .catch(() => { /* no backup server: localStorage still has the data */ });
    }, 300);
  }

  private render(save = true) {
    if (save && this.persistent) {
      const json = JSON.stringify(this.mission.snapshot());
      try { localStorage.setItem(STORAGE_KEY, json); this.storageError = ""; }
      catch { this.storageError = "Browser storage is unavailable or full. Changes will not survive a reload."; }
      this.backupToFile(json);
    }
    this.director?.show(this.mission.standings());
    this.listeners.forEach(listener => listener());
    window.dispatchEvent(new CustomEvent("leaderboard:change", { detail: this.state() }));
  }
}
