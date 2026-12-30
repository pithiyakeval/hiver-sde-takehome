# Hiver Studio

Next.js operator workspace for the independent support-agent portfolio demo.

## Local synthetic demo

Build the UI once, then start both services from the repository root:

```bash
cd frontend && npm ci && npm run build && cd ..
python scripts/start_local_demo.py
```

Open `http://localhost:3000`. The launcher migrates an ignored local SQLite file, then starts the API and UI with matching settings. Replies are composed from fictional approved policy, so Ollama is not needed. Useful options:

| Option | Use |
|---|---|
| `--model ministral-3:3b` | Draft replies with a local Ollama model |
| `--api-port`, `--ui-port` | Choose other ports |
| `--database PATH` | Use a different local database file |
| `--build-dir DIR` | Serve another UI build folder. The default is `.next`; `NEXT_DIST_DIR` is ignored |
| `--api-only` | Start only the API, for use with `npm run dev` |

For UI development, run the launcher with `--api-only`, set `API_BASE_URL=http://127.0.0.1:8000` in `frontend/.env.local`, and run `npm run dev`. The built server does not read `.env.local`; the launcher passes its settings.

## Production

Build with `npm run build` and run with `npm run start`. Set `OPERATOR_AUTH_REQUIRED=true` and a random `SESSION_SECRET` of at least 32 characters. Operators sign in with a private token registered by hash and role in the API's `OPERATOR_KEYS_JSON`. Keep `API_BASE_URL` and `API_KEY` on the server. See the root Render runbook before any deployment.

## Verification

```bash
npm run build
npm run test:integration
npm run test:live
```

The integration tests use a controlled backend and cover error recovery, safe retries, follow-ups, stale drafts, rejection, Copilot, focus handling, themes, reduced motion, model outages and phone layout. `test:live` drives the real UI, API and database and creates cases, so point it at a scratch database with `LIVE_STACK_URL`. Both need Chrome, Edge or Chromium; set `CHROME_PATH` if it is not found. To build while another server uses `.next`, set `NEXT_DIST_DIR=.next-verify` for the build and tests. Run the backend suite from the repository root with `python -m pytest -q`.
