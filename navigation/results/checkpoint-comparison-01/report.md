# SAC and TD3 checkpoint comparison

Selection prioritized fewest collisions, then most goal completions, then higher 10th-percentile minimum lidar range.

- **SAC** · sac-final at 350,000 training steps
- **TD3** · td3-best at 345,000 training steps

Each controller ran **40 held-out test episodes**. The comparison includes **160 controller-episode trials**.

[Episode-by-episode results and collision index](episodes.md) · [Outcome rates plot](outcomes.png) · [Navigation metrics plot](navigation.png)

| Method | Controllers | Trials | Success | Collision | Timeout | Mean successful time (s) | Mean successful path (m) | Success-weighted directness |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| sac-best | 1 | 40 | 36 (90.0%) | 2 (5.0%) | 2 (5.0%) | 28.63 | 4.60 | 0.79 |
| sac-final | 1 | 40 | 38 (95.0%) | 2 (5.0%) | 0 (0.0%) | 24.29 | 4.22 | 0.88 |
| td3-best | 1 | 40 | 38 (95.0%) | 0 (0.0%) | 2 (5.0%) | 25.98 | 4.44 | 0.85 |
| td3-final | 1 | 40 | 37 (92.5%) | 0 (0.0%) | 3 (7.5%) | 26.28 | 4.52 | 0.82 |

Time and path means use successful episodes. Success-weighted directness is the straight-line distance divided by distance traveled on successes, with zero for failures.
Error bars in the outcome plot show standard deviation across independently trained seeds.
