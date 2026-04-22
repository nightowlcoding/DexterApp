# Next Steps (Tomorrow)

## Current status (already done)

- Code pushed to GitHub: `https://github.com/nightowlcoding/DexterApp.git`
- Railway deploy files added:
  - `requirements.txt`
  - `railway.json`
  - `railway_manager_app.py`
- Health route added: `/health`
- Session config fixed to use `SECRET_KEY` env var
- Preflight script ready: `deploy_check.ps1`
- Push helper script ready: `deploy_push.ps1`

## 1) Railway finish steps

1. Open Railway dashboard.
2. New Project → Deploy from GitHub → select `nightowlcoding/DexterApp`.
3. Wait for first successful deploy.
4. Service → Variables:
   - `SECRET_KEY` = long random value
   - `PYTHONUNBUFFERED` = `1`
5. Service → Volumes:
   - Add volume mount path: `/app/company_data`
6. Redeploy service.
7. Test health endpoint:
   - `https://<railway-domain>/health`
   - Expected response: `{"status":"ok"}`

## 2) Find Railway domain

- Service → Settings → Domains
- Copy the default Railway domain (`*.up.railway.app`)

## 3) GoDaddy DNS

Use subdomain `app.yourdomain.com`:

- Type: `CNAME`
- Host: `app`
- Points to: `<railway-domain-target shown by Railway>`
- TTL: default

Then test:

- `https://app.yourdomain.com/health`

## 4) Local commands (if needed)

```powershell
.\deploy_check.ps1
```

```powershell
.\deploy_push.ps1
```

## 5) First message to send me tomorrow

Paste this exactly:

`I am back. Railway domain is: <paste-domain>. GoDaddy domain is: <paste-domain>. Continue from DNS setup.`
