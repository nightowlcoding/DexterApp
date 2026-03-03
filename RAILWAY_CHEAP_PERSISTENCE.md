# Cheapest Persistence Setup (Railway)

This keeps your app affordable while preventing `company_data` from resetting on redeploy.

## Plan

- Keep your app on Railway
- Add one Railway **Volume**
- Mount it to the app path where your code writes files

Your app writes to `company_data/...`, so mount the volume to:

- `/app/company_data`

The Railway entrypoint also auto-creates `company_data` at startup if missing.

## Steps in Railway

1. Open your project/service in Railway.
2. Go to **Volumes**.
3. Click **New Volume**.
4. Mount path: `/app/company_data`
5. Redeploy service.

After redeploy, any files under `company_data/` stay persistent.

## Required Variables

In Railway → **Variables**, set:

- `SECRET_KEY` = long random string (required)
- `PYTHONUNBUFFERED` = `1`

## Verify persistence

1. Open app and create/update something that writes to files (daily log, employees, etc).
2. Trigger a redeploy in Railway.
3. Refresh app and confirm data is still there.

## Quick uptime check

Use this endpoint any time:

- `/health` returns `{"status": "ok"}`

Examples:

- `https://<your-railway-domain>/health`
- `https://app.yourdomain.com/health`

## Cost notes

- This is usually the cheapest reliable option on Railway.
- Object storage / managed DB is better long-term, but volume is fastest + lowest effort right now.

## Optional next hardening

Later, move from file storage to Postgres/S3 for stronger reliability and easier scaling.
