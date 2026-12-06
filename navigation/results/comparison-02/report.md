# Frozen policy comparison

Each controller ran **40 held-out test episodes**. The comparison includes **120 controller-episode trials**.

[Episode-by-episode results and collision index](episodes.md) · [Outcome rates plot](outcomes.png) · [Navigation metrics plot](navigation.png)

| Method | Controllers | Trials | Success | Collision | Timeout | Mean successful time (s) | Mean successful path (m) | Success-weighted directness |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| sac | 1 | 40 | 38 (95.0%) | 2 (5.0%) | 0 (0.0%) | 25.10 | 4.39 | 0.88 |
| td3 | 1 | 40 | 40 (100.0%) | 0 (0.0%) | 0 (0.0%) | 31.86 | 5.19 | 0.84 |
| dwa | 1 | 40 | 25 (62.5%) | 12 (30.0%) | 3 (7.5%) | 24.00 | 4.20 | 0.59 |

Time and path means use successful episodes. Success-weighted directness is the straight-line distance divided by distance traveled on successes, with zero for failures.
Error bars in the outcome plot show standard deviation across independently trained seeds.
