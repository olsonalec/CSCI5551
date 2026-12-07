# Episode-by-episode comparison

Each controller ran the same **40 held-out episodes**. Episode numbers are zero-based indices into `suite.json`.

## Collision index

- **sac** (2) · 8, 11
- **td3** (0) · None
- **dwa** (12) · 1, 2, 4, 16, 21, 22, 25, 27, 31, 32, 35, 39

## Different outcomes (16 episodes)

| Episode | Reached goal | Collided | Timed out |
| ------: | ------------ | -------- | --------- |
|       1 | sac, td3     | dwa      | —         |
|       2 | sac, td3     | dwa      | —         |
|       4 | sac, td3     | dwa      | —         |
|       8 | td3, dwa     | sac      | —         |
|      11 | td3          | sac      | dwa       |
|      16 | sac, td3     | dwa      | —         |
|      21 | sac, td3     | dwa      | —         |
|      22 | sac, td3     | dwa      | —         |
|      25 | sac, td3     | dwa      | —         |
|      26 | sac, td3     | —        | dwa       |
|      27 | sac, td3     | dwa      | —         |
|      28 | sac, td3     | —        | dwa       |
|      31 | sac, td3     | dwa      | —         |
|      32 | sac, td3     | dwa      | —         |
|      35 | sac, td3     | dwa      | —         |
|      39 | sac, td3     | dwa      | —         |

## All episodes

Each cell shows the outcome, elapsed time, and distance traveled up to that outcome.

| Episode | Suite seed | sac                             | td3                             | dwa                             |
| ------: | ---------: | ------------------------------- | ------------------------------- | ------------------------------- |
|       0 |      30000 | **Success** · 28.2 s · 5.26 m   | **Success** · 31.6 s · 5.52 m   | **Success** · 33.2 s · 5.37 m   |
|       1 |      30001 | **Success** · 28.2 s · 4.98 m   | **Success** · 28.4 s · 5.14 m   | **Collision** · 6.0 s · 0.93 m  |
|       2 |      30002 | **Success** · 27.8 s · 4.89 m   | **Success** · 30.8 s · 5.02 m   | **Collision** · 22.8 s · 3.94 m |
|       3 |      30003 | **Success** · 19.6 s · 3.60 m   | **Success** · 20.4 s · 3.68 m   | **Success** · 18.8 s · 3.58 m   |
|       4 |      30004 | **Success** · 31.4 s · 5.43 m   | **Success** · 30.8 s · 5.49 m   | **Collision** · 17.0 s · 2.72 m |
|       5 |      30005 | **Success** · 29.0 s · 5.14 m   | **Success** · 40.0 s · 6.40 m   | **Success** · 25.8 s · 4.81 m   |
|       6 |      30006 | **Success** · 20.4 s · 3.68 m   | **Success** · 22.2 s · 3.75 m   | **Success** · 19.8 s · 3.68 m   |
|       7 |      30007 | **Success** · 20.8 s · 3.70 m   | **Success** · 20.6 s · 3.72 m   | **Success** · 20.2 s · 3.84 m   |
|       8 |      30008 | **Collision** · 22.8 s · 3.92 m | **Success** · 96.4 s · 12.63 m  | **Success** · 29.8 s · 4.33 m   |
|       9 |      30009 | **Success** · 30.8 s · 5.49 m   | **Success** · 34.8 s · 6.13 m   | **Success** · 29.6 s · 5.17 m   |
|      10 |      30010 | **Success** · 18.2 s · 3.13 m   | **Success** · 19.0 s · 3.16 m   | **Success** · 16.4 s · 2.82 m   |
|      11 |      30011 | **Collision** · 16.0 s · 2.80 m | **Success** · 19.4 s · 3.36 m   | **Timeout** · 120.0 s · 0.49 m  |
|      12 |      30012 | **Success** · 19.2 s · 3.43 m   | **Success** · 20.2 s · 3.47 m   | **Success** · 18.6 s · 3.44 m   |
|      13 |      30013 | **Success** · 19.2 s · 3.55 m   | **Success** · 20.4 s · 3.76 m   | **Success** · 19.2 s · 3.68 m   |
|      14 |      30014 | **Success** · 25.0 s · 4.32 m   | **Success** · 34.8 s · 5.49 m   | **Success** · 27.0 s · 3.96 m   |
|      15 |      30015 | **Success** · 12.4 s · 2.30 m   | **Success** · 12.4 s · 2.26 m   | **Success** · 13.8 s · 2.59 m   |
|      16 |      30016 | **Success** · 22.8 s · 4.04 m   | **Success** · 29.0 s · 4.92 m   | **Collision** · 5.2 s · 0.86 m  |
|      17 |      30017 | **Success** · 31.0 s · 5.60 m   | **Success** · 30.6 s · 5.61 m   | **Success** · 32.4 s · 6.14 m   |
|      18 |      30018 | **Success** · 13.2 s · 2.18 m   | **Success** · 118.0 s · 14.04 m | **Success** · 12.8 s · 2.22 m   |
|      19 |      30019 | **Success** · 24.0 s · 4.48 m   | **Success** · 25.2 s · 4.61 m   | **Success** · 27.6 s · 5.34 m   |
|      20 |      30020 | **Success** · 23.6 s · 4.13 m   | **Success** · 29.6 s · 4.88 m   | **Success** · 23.4 s · 4.32 m   |
|      21 |      30021 | **Success** · 28.6 s · 4.91 m   | **Success** · 29.0 s · 4.95 m   | **Collision** · 6.0 s · 1.01 m  |
|      22 |      30022 | **Success** · 27.4 s · 4.79 m   | **Success** · 28.4 s · 4.97 m   | **Collision** · 17.0 s · 2.64 m |
|      23 |      30023 | **Success** · 29.2 s · 5.32 m   | **Success** · 29.6 s · 5.36 m   | **Success** · 30.8 s · 5.44 m   |
|      24 |      30024 | **Success** · 28.8 s · 5.34 m   | **Success** · 29.6 s · 5.36 m   | **Success** · 29.2 s · 5.51 m   |
|      25 |      30025 | **Success** · 33.4 s · 5.24 m   | **Success** · 36.6 s · 6.18 m   | **Collision** · 6.6 s · 0.99 m  |
|      26 |      30026 | **Success** · 15.2 s · 2.62 m   | **Success** · 15.8 s · 2.74 m   | **Timeout** · 120.0 s · 0.81 m  |
|      27 |      30027 | **Success** · 23.6 s · 3.66 m   | **Success** · 25.0 s · 4.05 m   | **Collision** · 9.4 s · 0.61 m  |
|      28 |      30028 | **Success** · 34.4 s · 6.07 m   | **Success** · 76.8 s · 10.44 m  | **Timeout** · 120.0 s · 1.32 m  |
|      29 |      30029 | **Success** · 28.8 s · 4.92 m   | **Success** · 29.2 s · 5.12 m   | **Success** · 25.2 s · 4.58 m   |
|      30 |      30030 | **Success** · 25.2 s · 4.73 m   | **Success** · 29.8 s · 5.27 m   | **Success** · 25.8 s · 4.81 m   |
|      31 |      30031 | **Success** · 40.0 s · 6.28 m   | **Success** · 33.6 s · 6.04 m   | **Collision** · 24.6 s · 4.48 m |
|      32 |      30032 | **Success** · 23.0 s · 4.06 m   | **Success** · 22.8 s · 4.17 m   | **Collision** · 19.8 s · 3.20 m |
|      33 |      30033 | **Success** · 23.4 s · 3.85 m   | **Success** · 22.8 s · 4.05 m   | **Success** · 20.0 s · 3.40 m   |
|      34 |      30034 | **Success** · 32.6 s · 5.59 m   | **Success** · 32.6 s · 5.65 m   | **Success** · 33.6 s · 5.46 m   |
|      35 |      30035 | **Success** · 29.0 s · 4.98 m   | **Success** · 30.0 s · 5.16 m   | **Collision** · 6.0 s · 0.90 m  |
|      36 |      30036 | **Success** · 23.6 s · 4.05 m   | **Success** · 24.2 s · 4.11 m   | **Success** · 24.6 s · 3.66 m   |
|      37 |      30037 | **Success** · 27.6 s · 4.84 m   | **Success** · 28.2 s · 4.97 m   | **Success** · 25.4 s · 4.95 m   |
|      38 |      30038 | **Success** · 12.2 s · 2.12 m   | **Success** · 12.4 s · 1.93 m   | **Success** · 17.0 s · 1.81 m   |
|      39 |      30039 | **Success** · 23.0 s · 4.08 m   | **Success** · 23.6 s · 4.16 m   | **Collision** · 5.2 s · 0.82 m  |
