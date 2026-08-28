# Deploying SentryNet to a public URL

This is a single Flask service that serves the dashboard AND the API
together, so it deploys as one web service on any host that runs
Python. These steps use **Render** (has a free tier, no credit card
needed for the free plan, gives you a public `https://your-app.onrender.com`
URL automatically).

## 1. Put this folder in a GitHub repo

```powershell
cd path\to\this\folder
git init
git add .
git commit -m "SentryNet"
```
Create a new empty repo on github.com, then:
```powershell
git remote add origin https://github.com/YOUR_USERNAME/sentrynet.git
git branch -M main
git push -u origin main
```

## 2. Create the web service on Render

1. Go to https://render.com and sign up / log in (GitHub login is easiest).
2. Click **New +** -> **Web Service**.
3. Connect your GitHub account and pick the repo you just pushed.
4. Render should auto-detect Python. Set these if it doesn't fill them in:
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `gunicorn server:app`
   - **Instance Type**: Free
5. Click **Create Web Service**.

That's it — Render builds it, runs `gunicorn server:app`, and gives you
a URL like `https://sentrynet-xyz.onrender.com`. That IS a public
domain — anyone with the link can open it.

## 3. (Optional) Point your own domain at it

If you own a domain (Namecheap, GoDaddy, Cloudflare, etc.):
1. In Render, go to your service -> **Settings** -> **Custom Domains**.
2. Add your domain, e.g. `sentrynet.yourdomain.com`.
3. Render shows you a CNAME record to add at your domain registrar.
4. Add that CNAME in your registrar's DNS settings, wait a few minutes.

## Notes / limits worth knowing

- **Free tier sleeps.** Render's free web services spin down after ~15
  minutes of no traffic and take ~30-50s to wake up on the next
  request. Fine for a demo/portfolio piece; not fine for something you
  need always-on without a paid plan.
- **This has no authentication.** Anyone with the URL can hit `/predict`
  and see the dashboard. Fine for a demo; add auth (e.g. a login wall,
  or at minimum an API key check on `/predict`) before treating this as
  anything beyond a public demo.
- **The model artifacts (`*.joblib`, `flow_pool.csv`) are ~1MB total** and
  are committed directly to the repo, which is fine at this size. If you
  swap in a much larger model later, use Git LFS or load it from cloud
  storage at startup instead of committing it.
- **`/predict` samples from a fixed pool of real historical flows**
  (`flow_pool.csv`), not live traffic — same as the local version. It's
  real model inference on real data, just not YOUR network's live data.
