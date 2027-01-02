# API

FastAPI over the simulation in `basketball_sim`, for the React app in [Basketball_Simulation_Front_End](https://github.com/nwisselink/Basketball_Simulation_Front_End).

```
pip install -r backend/requirements.txt
python -m uvicorn backend.main:app        # from the project folder: http://127.0.0.1:8000, docs at /docs
```

| Environment variable | |
|---|---|
| `DATABASE_URL` | A Postgres to keep careers, lab data and uploaded names in. Without it they are files |
| `SAVES_DIR` | Where those files are. Without it: `data/cbb` |
| `FRONTEND_ORIGINS` | Addresses of apps hosted somewhere else that may use the API, separated by commas |
| `BIGGEST_UPLOAD_MB` | The biggest file somebody can upload. Without it: 200 |
| `CAREERS_PER_HOUR` | How many careers one user, or without a login one visitor, can start in an hour. Without it: no limit |
| `GAMES_PER_MINUTE` | How many times a minute one user can simulate: a single game, a step of a career, a practice. A sixth of it for a series. Without it: 60 with a login, no limit without one. 0: no limit |
| `SUPABASE_URL` | The Supabase project whose users can log in, such as `https://abcd.supabase.co`. Without it there is no login and everybody shares the same careers, so a server on Railway or Render, or with a database that isn't on the same computer, doesn't start |
| `CAREERS_PER_USER` | With a login: how many careers somebody can have. Without it: 1. 0: no limit |
| `UPLOADS_PER_USER_MB` | With a login: how much lab data somebody can keep. Without it: no limit |
| `MOST_OPEN_CAREERS` | How many careers stay in memory. Without it: 2. Another one is read from the database again |
| `VISITOR_HEADER` | Behind a proxy: the header with the visitor's address. Only set it there, because anybody can send headers |

Always run one worker (uvicorn's default). Open careers, single live games and jobs are in its memory.

The server makes and updates its own tables when it starts, from [../basketball_sim/storage/migrations](../basketball_sim/storage/migrations). To change
them, add a file with the next number. Never edit one that has been used.

## Try it with a database on your own computer

With Docker running:

```
pip install -r requirements-dev.txt
docker compose up -d
python -m pytest --postgres
```

To use the server with it, put this in a file called `.env` in the project folder (git ignores it):

```
DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:54329/postgres
```

and start it with `python -m uvicorn backend.main:app --env-file .env`. Each test process uses a database of its own (`sim_test_...`), so the tests leave these careers alone.

## Put it online

The database is on Supabase, the app on Vercel, and this server on Railway. [Render](#render-instead) works too.

### 1. Supabase

Make a project in the region nearest to the server's. Under *Connect*, copy the **session pooler** string (port 5432), which works without IPv6. Put the database password in it. If the
password has characters like `@`, `/` or `#`, they have to be percent-encoded, so one with only letters and digits is easier.

For the login:

1. [*JWT signing keys*](https://supabase.com/dashboard/project/_/settings/jwt): the project has to sign with these (ES256), and not with the legacy secret. If it still uses the secret, press *Migrate JWT secret* and then rotate to the new key. The server
   only accepts these, and says so in its log if there are none.
2. [*URL configuration*](https://supabase.com/dashboard/project/_/auth/url-configuration): set the *Site URL* to the app's address, `https://my-app.vercel.app`, and add `http://localhost:5173` to the *Redirect URLs* to try it on your own computer. The links in e-mails go there.
3. **E-mail.** Supabase's own e-mail service only sends to the members of your Supabase team, and 2 an hour. That is enough to try it yourself, but nobody else can sign up. So either set up your
   own e-mail server in the [*SMTP settings*](https://supabase.com/dashboard/project/_/auth/smtp) (Resend and others have free plans, but need a domain of yours), or turn off *Confirm email* for [the e-mail provider](https://supabase.com/dashboard/project/_/auth/providers). Then
   anybody can sign up with any address, and somebody who forgets the password can't get a new one.
4. For the app, under [*API keys*](https://supabase.com/dashboard/project/_/settings/api-keys), copy the **publishable** key. The secret key isn't needed anywhere.

The tables are in the schema `sim`, which Supabase's own API doesn't show. Don't add it to the *Exposed schemas*: this server is what decides who sees what.

### 2. Railway

[../railway.json](../railway.json) and the [../Dockerfile](../Dockerfile) have the build, the health check and the 30 seconds a server gets to save live games when it is replaced.

1. *New Project*, *Deploy from GitHub repo*, pick this repository. In the service's settings, pick the region near the Supabase project and leave it at one replica.
2. Under *Variables*, *Raw Editor*, paste this with your own first three lines:

   ```
   DATABASE_URL=<the string from Supabase>
   SUPABASE_URL=https://abcd.supabase.co
   FRONTEND_ORIGINS=https://my-app.vercel.app
   VISITOR_HEADER=X-Real-IP
   CAREERS_PER_HOUR=3
   BIGGEST_UPLOAD_MB=25
   UPLOADS_PER_USER_MB=50
   MOST_OPEN_CAREERS=6
   ```

   `DATABASE_URL` is a password: only the server and your own `.env` should have it, never Vercel or git. `FRONTEND_ORIGINS` is the app's address without a path. Vercel's preview
   deployments have other addresses, which don't work unless you add them, separated by commas.
3. Under *Settings*, *Networking*, generate a domain. `https://<that domain>/api/health` answers `{"status":"ok"}`. If the deploy fails, look in its log: a server that can't reach its database doesn't start.
4. In the workspace's *Usage* page, set an email alert and a hard limit. At the hard limit Railway stops the server until you raise it or the month ends.

### 3. Vercel

Set `VITE_API_URL` to the server's address, without `/api/health`, and `VITE_SUPABASE_URL` and `VITE_SUPABASE_PUBLISHABLE_KEY` for the login ([how](https://github.com/nwisselink/Basketball_Simulation_Front_End#put-it-on-vercel)), and deploy the app again, because they are built in.

### Render instead

In Render: *New*, *Blueprint*, pick this repository. [../render.yaml](../render.yaml) has the rest, and Render asks for `DATABASE_URL`, `SUPABASE_URL` and `FRONTEND_ORIGINS`. Then do step 3 with the service's address.
Don't run both servers on the same database for long: a career played on both is refused by the one that is behind.

### Try the container on your own computer

```
docker build -t basketball-api .
docker run --rm -p 8000:8000 basketball-api      # careers are gone when it stops, unless it has a DATABASE_URL
```

What to know:

- **No login, no server.** Without `SUPABASE_URL` the server doesn't start on Railway or Render, or with a database somewhere else, and its log says why. On another
  host without a database it does start, and then everybody who finds its address shares the same careers. `FRONTEND_ORIGINS` only stops other websites.
- **Careers made without a login** belong to nobody, so they don't show once it is on.
- **Deleting a user** in Supabase doesn't delete the careers, yet.
- **Limits.** With a login, a user has one career (`CAREERS_PER_USER`) and has to delete it to start another. One user can start 3 careers an hour (`CAREERS_PER_HOUR`), and the server works on 2 careers at the same time (`MOST_RUNNING` in `careers.py`). Others are asked
  to try again. Without a login a visitor is an address, so people on one network share it. After the first deploy, start 3 careers from
  one network and check that another, such as a phone on mobile data, can still start one. That matters most on Render, which doesn't document the header `render.yaml` uses.
- **Deploys restart it.** Careers and their live games go on where they were. A season being simulated has to be started again from its last save, and single live
  games (not in a career) are gone. After a crash a live game can be up to 15 seconds back.
- **Supabase's free plan** has 500 MB and pauses a project after a week without use. Then the API answers that the database can't be reached, until you
  wake it in Supabase's dashboard.
- **Size and speed:** on one full processor, as on Railway, a season with the simple engine took a bit over a minute in a container on a laptop. The rest here was measured before the engine got faster, in a container as big as Render's Starter plan (half a processor, 512 MB). A new career takes about 25 seconds and a full season with the
  simple engine about 6 minutes; with the advanced engine for every game it is about 15 (estimated from 533 games). Memory stayed under 200 MB with one career open. A career takes about
  10 MB of database, and each season about 10 MB more (simple) or 18 MB (advanced, estimated). Seasons older than three shrink to about 4 MB. See
  [the plan](../docs/supabase_migration.md#measured-in-postgres).
- **Careers on your own computer** stay there. The server starts with none.
