# Railway + GoDaddy Deployment (Manager App)

This guide deploys your Flask app from this repo to Railway and connects it to your GoDaddy domain.

## 1) Push code to GitHub

From the project root (`AIO-Python`):

Run preflight first:

```powershell
.\deploy_check.ps1
```

Or run everything in one command (preflight + commit if needed + push):

```powershell
.\deploy_push.ps1
```

```powershell
git init
git add .
git commit -m "Prepare Railway deployment"
```

Create a new empty GitHub repo, then run:

```powershell
git remote add origin https://github.com/<your-username>/<your-repo>.git
git branch -M main
git push -u origin main
```

If this folder is already a git repo, just do:

```powershell
git add .
git commit -m "Railway deploy files"
git push
```

## 2) Deploy on Railway

1. Go to Railway dashboard.
2. Click **New Project**.
3. Choose **Deploy from GitHub Repo**.
4. Select your repo.
5. Wait for build + deploy.

Railway will use:
- `requirements.txt`
- `railway.json` start command
- `railway_manager_app.py` app entrypoint

## 3) Set Railway Environment Variables

In Railway service → **Variables**, add:

- `SECRET_KEY` = long random string (at least 32 chars)
- `PYTHONUNBUFFERED` = `1`

Optional but recommended:
- `TZ` = your timezone, example `America/Chicago`

## 3.1) Health check endpoint

Your app now exposes:

- `/health` → returns `{"status": "ok"}`

After deploy, verify:

- `https://<your-railway-domain>/health`
- `https://app.yourdomain.com/health`

### Generate a safe SECRET_KEY

Run locally in your activated venv:

```powershell
C:/Users/arnol/OneDrive/Desktop/AIO-Python/venv/Scripts/python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
```

Copy output into Railway `SECRET_KEY`.

## 4) Domain setup on GoDaddy (recommended: subdomain)

Use a subdomain like `app.yourdomain.com` (easiest and cheapest).

1. In Railway service → **Settings** → **Domains** → **Custom Domain**.
2. Enter `app.yourdomain.com`.
3. Railway gives you a DNS target (usually a CNAME target like `xxx.up.railway.app`).
4. In GoDaddy DNS, create:
   - Type: `CNAME`
   - Host: `app`
   - Points to: `<Railway target>`
   - TTL: default
5. Save and wait for propagation.

After it resolves, open:

- `https://app.yourdomain.com`

## 5) Important production note (data persistence)

Your app currently writes files under `company_data/`.
On Railway, local container storage is not guaranteed to persist across redeploy/restarts.

For production-safe data, move persistent data to a managed database or object storage.

## 6) Quick troubleshooting

- Build fails on dependencies: confirm `requirements.txt` is in repo root.
- App boots but errors: check Railway **Deploy Logs**.
- Domain not working: verify exact CNAME target from Railway and wait up to 24h DNS propagation.
- Login/session odd behavior: confirm `SECRET_KEY` is set and stable in Railway Variables.
- Service looks down: open `/health` first to separate app uptime from page/template issues.
