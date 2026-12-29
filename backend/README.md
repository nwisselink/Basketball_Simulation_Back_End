# API

FastAPI over the simulation in `basketball_sim`, for the React app in [Basketball_Simulation_Front_End](https://github.com/nwisselink/Basketball_Simulation_Front_End). It runs without the Streamlit dashboard.

```
pip install -r backend/requirements.txt
python -m uvicorn backend.main:app        # from the project folder: http://127.0.0.1:8000, docs at /docs
```

| Environment variable | |
|---|---|
| `SAVES_DIR` | Where careers, lab data and uploaded names are kept. Without it: `data/cbb` |
| `FRONTEND_ORIGINS` | Addresses of apps hosted somewhere else that may use the API, separated by commas |

Always run one worker (uvicorn's default). Open careers, single live games and jobs are in its memory.

## Put it on Render

[../render.yaml](../render.yaml) has everything Render needs to know.

1. In Render: *New*, *Blueprint*, pick this repository.
2. Render asks for `FRONTEND_ORIGINS`. Give it the app's address without a path, such as `https://my-app.vercel.app`. If there is none yet, put in
   something like `https://example.com` and change it later under *Environment*.
3. When it is live, `https://<your service>.onrender.com/api/health` answers `{"status":"ok"}`.
4. Use that address, without `/api/health`, as `VITE_API_URL` on Vercel ([how](https://github.com/nwisselink/Basketball_Simulation_Front_End#put-it-on-vercel)), and deploy the app.
5. Set `FRONTEND_ORIGINS` to the address Vercel gave you.

What to know:

- **It costs money.** The disk that keeps the careers needs a paid plan. On the free plan every restart deletes them.
- **There is no login.** Everybody who opens the app shares the same careers and can overwrite them, and so can anybody who finds the API's
  address. `FRONTEND_ORIGINS` only stops other websites. Add a login before you share it widely.
- **Deploys restart it.** It is away for a moment. Careers go on from their last save, but a season being simulated has to be started again and single
  live games are gone.
- **Size.** Two open careers take about 250 MB of memory early in a season. A career takes about 20 MB of disk to start with, and up to 70 MB more a
  season with the advanced engine for every game. Make the disk bigger in Render when it fills up.
- **Careers on your own computer** stay there. The server starts with none.
