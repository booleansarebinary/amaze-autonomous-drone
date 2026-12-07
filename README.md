# Mission Dashboard

The mission dashboard, the leaderboard, and the Open MCT telemetry view for the
drone missions.

## Mission dashboard (mission_dashboard/)

    cd mission_dashboard
    pnpm install
    pnpm dev

Live drone telemetry for it: see mission_dashboard/server/README.md.

## Leaderboard (leaderboard/)

    cd leaderboard
    npm install
    npm run dev

## Open MCT telemetry (dashboard/)

Run `npm install` in openmct-tutorial/ once; dashboard/index.html loads Open MCT
from there. Start dashboard/dataTest.py (with the drone) or
dashboard/dummyTelemetry.py (without one), then open dashboard/index.html.

## Layout

See docs/repo_layout.md. Notes are in docs/dashboard.md.
