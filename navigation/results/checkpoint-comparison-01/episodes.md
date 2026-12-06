# Episode-by-episode comparison

Each controller ran the same **40 held-out episodes**. Episode numbers are zero-based indices into `suite.json`.

## Collision index

- **sac-best** (2) · 5, 8
- **sac-final** (2) · 5, 18
- **td3-best** (0) · None
- **td3-final** (0) · None

## Different outcomes (7 episodes)

| Episode | Reached goal | Collided | Timed out |
|---:|---|---|---|
| 3 | sac-best, sac-final | — | td3-best, td3-final |
| 4 | sac-best, sac-final, td3-best | — | td3-final |
| 5 | td3-best, td3-final | sac-best, sac-final | — |
| 8 | sac-final, td3-best, td3-final | sac-best | — |
| 18 | sac-best, td3-best, td3-final | sac-final | — |
| 22 | sac-final | — | sac-best, td3-best, td3-final |
| 39 | sac-final, td3-best, td3-final | — | sac-best |

## All episodes

Each cell shows the outcome, elapsed time, and distance traveled up to that outcome.

| Episode | Suite seed | sac-best | sac-final | td3-best | td3-final |
|---:|---:|---|---|---|---|
| 0 | 40000 | **Success** · 31.8 s · 5.33 m | **Success** · 29.0 s · 5.31 m | **Success** · 30.6 s · 5.38 m | **Success** · 30.8 s · 5.41 m |
| 1 | 40001 | **Success** · 32.4 s · 5.30 m | **Success** · 36.0 s · 5.78 m | **Success** · 27.2 s · 4.83 m | **Success** · 27.2 s · 4.84 m |
| 2 | 40002 | **Success** · 26.6 s · 4.38 m | **Success** · 24.8 s · 4.25 m | **Success** · 24.8 s · 4.40 m | **Success** · 25.0 s · 4.39 m |
| 3 | 40003 | **Success** · 41.6 s · 6.14 m | **Success** · 30.2 s · 5.13 m | **Timeout** · 120.0 s · 13.50 m | **Timeout** · 120.0 s · 13.94 m |
| 4 | 40004 | **Success** · 24.8 s · 3.99 m | **Success** · 21.0 s · 3.50 m | **Success** · 24.8 s · 3.85 m | **Timeout** · 120.0 s · 13.65 m |
| 5 | 40005 | **Collision** · 9.4 s · 1.55 m | **Collision** · 31.2 s · 5.13 m | **Success** · 38.8 s · 6.39 m | **Success** · 38.6 s · 6.38 m |
| 6 | 40006 | **Success** · 29.4 s · 5.26 m | **Success** · 28.4 s · 5.20 m | **Success** · 30.4 s · 5.24 m | **Success** · 29.8 s · 5.25 m |
| 7 | 40007 | **Success** · 34.0 s · 5.62 m | **Success** · 27.8 s · 4.82 m | **Success** · 29.2 s · 4.97 m | **Success** · 27.6 s · 4.86 m |
| 8 | 40008 | **Collision** · 6.2 s · 1.00 m | **Success** · 23.6 s · 4.12 m | **Success** · 24.6 s · 4.22 m | **Success** · 24.6 s · 4.24 m |
| 9 | 40009 | **Success** · 29.4 s · 4.93 m | **Success** · 25.2 s · 4.52 m | **Success** · 31.6 s · 4.92 m | **Success** · 33.6 s · 5.57 m |
| 10 | 40010 | **Success** · 12.6 s · 2.09 m | **Success** · 13.6 s · 2.27 m | **Success** · 14.4 s · 2.35 m | **Success** · 16.8 s · 2.68 m |
| 11 | 40011 | **Success** · 11.2 s · 2.01 m | **Success** · 10.4 s · 1.94 m | **Success** · 12.2 s · 2.09 m | **Success** · 12.2 s · 2.06 m |
| 12 | 40012 | **Success** · 33.4 s · 5.90 m | **Success** · 34.0 s · 5.81 m | **Success** · 39.8 s · 6.62 m | **Success** · 39.6 s · 6.64 m |
| 13 | 40013 | **Success** · 16.2 s · 2.55 m | **Success** · 13.4 s · 2.26 m | **Success** · 13.4 s · 2.29 m | **Success** · 13.6 s · 2.34 m |
| 14 | 40014 | **Success** · 21.0 s · 3.24 m | **Success** · 16.0 s · 2.87 m | **Success** · 18.0 s · 3.01 m | **Success** · 17.8 s · 3.05 m |
| 15 | 40015 | **Success** · 36.0 s · 6.07 m | **Success** · 32.0 s · 5.61 m | **Success** · 31.8 s · 5.53 m | **Success** · 32.4 s · 5.50 m |
| 16 | 40016 | **Success** · 21.4 s · 3.40 m | **Success** · 17.6 s · 3.15 m | **Success** · 18.8 s · 3.04 m | **Success** · 17.4 s · 3.04 m |
| 17 | 40017 | **Success** · 24.0 s · 4.14 m | **Success** · 21.6 s · 3.97 m | **Success** · 22.2 s · 3.92 m | **Success** · 22.0 s · 3.95 m |
| 18 | 40018 | **Success** · 35.6 s · 5.70 m | **Collision** · 24.8 s · 4.19 m | **Success** · 27.6 s · 4.87 m | **Success** · 28.4 s · 4.97 m |
| 19 | 40019 | **Success** · 20.4 s · 3.12 m | **Success** · 17.6 s · 2.93 m | **Success** · 27.6 s · 4.42 m | **Success** · 30.4 s · 5.03 m |
| 20 | 40020 | **Success** · 66.4 s · 7.94 m | **Success** · 30.6 s · 5.27 m | **Success** · 30.2 s · 5.36 m | **Success** · 30.2 s · 5.39 m |
| 21 | 40021 | **Success** · 18.2 s · 2.84 m | **Success** · 14.2 s · 2.67 m | **Success** · 15.4 s · 2.73 m | **Success** · 15.4 s · 2.71 m |
| 22 | 40022 | **Timeout** · 120.0 s · 13.85 m | **Success** · 31.2 s · 4.67 m | **Timeout** · 120.0 s · 14.86 m | **Timeout** · 120.0 s · 16.37 m |
| 23 | 40023 | **Success** · 24.6 s · 3.85 m | **Success** · 22.4 s · 3.80 m | **Success** · 22.4 s · 3.69 m | **Success** · 22.8 s · 3.76 m |
| 24 | 40024 | **Success** · 36.6 s · 6.18 m | **Success** · 32.6 s · 6.02 m | **Success** · 33.8 s · 6.09 m | **Success** · 33.4 s · 6.12 m |
| 25 | 40025 | **Success** · 34.4 s · 5.89 m | **Success** · 31.8 s · 5.83 m | **Success** · 33.2 s · 5.78 m | **Success** · 31.0 s · 5.59 m |
| 26 | 40026 | **Success** · 29.0 s · 4.63 m | **Success** · 23.8 s · 4.02 m | **Success** · 24.4 s · 4.09 m | **Success** · 24.4 s · 4.12 m |
| 27 | 40027 | **Success** · 28.2 s · 4.79 m | **Success** · 26.2 s · 4.75 m | **Success** · 28.4 s · 4.95 m | **Success** · 27.8 s · 4.94 m |
| 28 | 40028 | **Success** · 33.0 s · 5.87 m | **Success** · 30.8 s · 5.66 m | **Success** · 34.2 s · 5.76 m | **Success** · 33.4 s · 5.74 m |
| 29 | 40029 | **Success** · 15.6 s · 2.68 m | **Success** · 15.2 s · 2.65 m | **Success** · 15.8 s · 2.70 m | **Success** · 16.4 s · 2.74 m |
| 30 | 40030 | **Success** · 32.4 s · 5.42 m | **Success** · 30.2 s · 5.33 m | **Success** · 33.6 s · 5.87 m | **Success** · 34.0 s · 5.87 m |
| 31 | 40031 | **Success** · 25.8 s · 4.50 m | **Success** · 23.4 s · 4.24 m | **Success** · 24.2 s · 4.37 m | **Success** · 23.8 s · 4.31 m |
| 32 | 40032 | **Success** · 53.0 s · 6.56 m | **Success** · 30.4 s · 4.83 m | **Success** · 33.4 s · 5.64 m | **Success** · 34.0 s · 5.65 m |
| 33 | 40033 | **Success** · 30.6 s · 4.76 m | **Success** · 26.0 s · 4.58 m | **Success** · 25.0 s · 4.29 m | **Success** · 25.4 s · 4.35 m |
| 34 | 40034 | **Success** · 19.0 s · 3.15 m | **Success** · 16.0 s · 2.85 m | **Success** · 16.0 s · 2.79 m | **Success** · 15.8 s · 2.80 m |
| 35 | 40035 | **Success** · 18.0 s · 2.70 m | **Success** · 15.8 s · 2.57 m | **Success** · 15.4 s · 2.66 m | **Success** · 15.4 s · 2.65 m |
| 36 | 40036 | **Success** · 40.0 s · 6.95 m | **Success** · 38.0 s · 6.71 m | **Success** · 39.0 s · 6.68 m | **Success** · 39.2 s · 6.78 m |
| 37 | 40037 | **Success** · 13.6 s · 2.41 m | **Success** · 13.6 s · 2.42 m | **Success** · 14.8 s · 2.56 m | **Success** · 15.2 s · 2.57 m |
| 38 | 40038 | **Success** · 30.4 s · 5.17 m | **Success** · 26.6 s · 4.64 m | **Success** · 27.8 s · 4.81 m | **Success** · 27.6 s · 4.82 m |
| 39 | 40039 | **Timeout** · 120.0 s · 8.12 m | **Success** · 22.2 s · 3.58 m | **Success** · 32.6 s · 5.45 m | **Success** · 39.4 s · 6.11 m |
