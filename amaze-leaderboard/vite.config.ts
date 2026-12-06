import { defineConfig, type Plugin } from "vite";
import { mkdirSync, readFileSync, writeFileSync, renameSync, copyFileSync, existsSync } from "node:fs";
import { join } from "node:path";

const DATA_DIR = join(process.cwd(), "data");
const BACKUP = join(DATA_DIR, "mission-backup.json");
const HISTORY_DIR = join(DATA_DIR, "history");
const HISTORY_EVERY_MS = 10 * 60 * 1000;
const MAX_BYTES = 5 * 1024 * 1024;
let lastHistory = 0;

/** Disk backup of the mission: GET returns it, POST replaces it. Works under `dev` and `preview`. */
function missionBackup(): Plugin {
  const middleware = (req: any, res: any, next: () => void) => {
    if (req.url?.split("?")[0] !== "/__mission-backup") return next();
    if (req.method === "GET") {
      if (!existsSync(BACKUP)) { res.statusCode = 404; return res.end(); }
      res.setHeader("Content-Type", "application/json");
      res.setHeader("Cache-Control", "no-store");
      return res.end(readFileSync(BACKUP));
    }
    if (req.method === "DELETE") {
      // Archive instead of destroying, so an accidental wipe can still be undone from data/history.
      try {
        if (existsSync(BACKUP)) {
          mkdirSync(HISTORY_DIR, { recursive: true });
          renameSync(BACKUP, join(HISTORY_DIR, `cleared-${new Date().toISOString().replace(/[:.]/g, "-")}.json`));
        }
        res.statusCode = 204;
      } catch { res.statusCode = 500; }
      return res.end();
    }
    if (req.method !== "POST") { res.statusCode = 405; return res.end(); }
    let body = "", size = 0, tooBig = false;
    req.on("data", (chunk: Buffer) => {
      size += chunk.length;
      if (size > MAX_BYTES) tooBig = true; else body += chunk;
    });
    req.on("end", () => {
      try {
        if (tooBig) throw new Error("too large");
        JSON.parse(body); // refuse to overwrite the backup with garbage
        mkdirSync(HISTORY_DIR, { recursive: true });
        const tmp = BACKUP + ".tmp";
        writeFileSync(tmp, body);
        renameSync(tmp, BACKUP);
        if (Date.now() - lastHistory > HISTORY_EVERY_MS) {
          lastHistory = Date.now();
          copyFileSync(BACKUP, join(HISTORY_DIR, `mission-${new Date().toISOString().replace(/[:.]/g, "-")}.json`));
        }
        res.statusCode = 204;
      } catch { res.statusCode = 400; }
      res.end();
    });
  };
  return {
    name: "mission-backup",
    configureServer(server) { server.middlewares.use(middleware); },
    configurePreviewServer(server) { server.middlewares.use(middleware); },
  };
}

// Fixed port: localStorage is per-origin, so a changing port would hide saved data.
export default defineConfig({
  plugins: [missionBackup()],
  server: { port: 5173, strictPort: true },
  preview: { port: 5173, strictPort: true },
});
