# Testing on the Physical Robot

Training of the SAC and TD3 agents was conducted in a simulated 6x6 meter room with walls.
The size of the room and the walls should not be strict requirements for testing the physical robot,
but it is worth examining if that effects the results at all.
The agents both use the same input data: LiDAR scans, odometry, and a goal position.

## Setting up the space

Start with a clear area that is level and assign a goal.
For the first couple of runs leave the testing area free of obstacles and use short distances
with no angles for the goal.
On later tests obstacles and more randomly selected angles can be used.

Once a few tests have confirmed the robot is able to navigate to a simple goal increase the difficulty
of the episode.
Increase the distance to the goal, introduce an angle for the direction of the goal, or add an obstacle
for the robot to navigate around.
It is important that if any obstacles are introduced there is ample space on all sides of the obstacle
for the robot to navigate around it.

For the obstacles use stable, opaque objects that are at least as tall as the plane of the LiDAR scan.
You can verify that the obstacle appears in the scan.

If needed use tape to mark the starting position and the goal positions on the floor, these will not
interface with the agents decisions or knowledge of the environment.

The robot does not measure distance from the outside of its body, but rather from the robots configured
base reference point.

## What we should measure

Measure in meters from the robot's base reference point. For our trial layout,
positive x is forward and positive y is left.

| Measurement                                         | Why we need it                                  |
| --------------------------------------------------- | ----------------------------------------------- |
| Starting position and heading                       | Reset each agent to the same initial condition  |
| Goal's forward and sideways distance from the start | Work out the goal coordinates                   |
| Obstacle positions, widths, and heights             | Repeat the layout for SAC, TD3, and DWA         |
| Narrowest clear passage between obstacle edges      | Check that there is enough room to pass         |
| LiDAR height and mounting direction                 | Check what the sensor can actually detect       |
| Actual finishing distance from the goal             | Compare physical arrival with reported arrival  |
| Time taken for the robot to reach the goal          | Compare efficency of path chosen between agents |

Obstacle measurements are for our records. The agent detects obstacles through
`/scan`; we don't enter their coordinates into the policy.

## Giving the robot a goal

`--goal X Y` is an **absolute odometry-frame position**, not a displacement from
wherever the robot happens to be.

Check the starting odometry from a terminal with the robot's ROS environment:

```bash
rostopic echo -n 1 /odom
```

If the starting pose is approximately `x=0, y=0, yaw=0`, a goal 2 meters straight
ahead can be tested from the laptop with:

```bash
python robot.py sac --url ws://ROBOT_IP:9090 --goal 2.0 0.0 --log results/robot_runs/sac-layout01-dry.jsonl
```

This is a dry run. Check the sensors, frames, watchdog, and proposed commands
before adding `--execute` for movement. Use a new log filename for each run.
Replace `sac` with `td3` or `dwa` for the other controllers.

Starting `robot.py` does not reset odometry. If the starting pose is
`(x0, y0, theta0)` and the goal is `f` meters forward and `l` meters left of that
starting heading, convert it first:

```text
x_goal = x0 + f*cos(theta0) - l*sin(theta0)
y_goal = y0 + f*sin(theta0) + l*cos(theta0)
```

`theta0` is the starting yaw in radians. Re-establish this coordinate relationship
if we pick up or manually reposition the robot.

To skip this conversion, add `--relative`. `--goal F L` then means `F` meters
forward and `L` meters left of the robot's pose when the run starts; `robot.py`
reads the first fresh odometry message, prints the resulting odometry-frame goal,
and records both in the log:

```bash
python robot.py sac --url ws://ROBOT_IP:9090 --goal 0.5 0.0 --relative --log results/robot_runs/sac-rel-dry.jsonl
```

In either mode, `robot.py` refuses to start if the robot is already within the goal
radius before moving. This usually means the goal was written for an earlier
odometry pose.

## Checking obstacle detection while stationary

Keep `--execute` off. With the robot in the same pose and the same goal, log a
clear view, then run again with a tall, opaque box about 0.5 m ahead of the
LiDAR. Use a new log filename for each run. Move the box slightly left and
right for two more runs if the forward check passes.

- `raw_scan_min_m` and `raw_scan_min_bearing_deg` describe the closest return
  across the full scan, capped at the policy range. A box that supplies the
  closest return should read near 0° directly ahead, positive on the left, and
  negative on the right. Use RViz to confirm the box if another object is closer.
- `policy_scan_m` contains the 72 sampled ranges before normalization. Beam 0
  points forward, beam 18 left, and beam 54 right. If the box shows up in the
  raw scan but disappears from these readings, it may fall between the selected
  rays. If it appears on the wrong side, verify the `base_footprint` to
  `base_scan` transform and the configured scan yaw.
- `proposed_action` is the controller's forward velocity and yaw rate in m/s
  and rad/s. Compare it with `action`, the velocity after the runner's limits
  and stop checks. On a dry run, neither value is sent to the robot.

## Checking uneven wheel motion

In an open area, stop the policy runner and its watchdog before using teleop.
Use `rostopic info /cmd_vel` to check that teleop is the only publisher during
the test. Command a short straight drive at about 0.05 m/s with zero yaw rate.
Record the final velocity commands and wheel feedback in another terminal:

```bash
rosbag record -O straight-drive.bag /cmd_vel /joint_states /odom
```

For straight travel, both wheel positions in `/joint_states` should advance
at similar rates. If one wheel stalls during steady straight teleop, check the
drivetrain and motor control before resuming obstacle tests. If teleop is
smooth, compare the next clear-floor policy run with the teleop recording.
The policy JSON field `wheel_targets_rad_s` shows the estimated left and
right wheel targets from the runner's final body-velocity command. It can
show whether the policy is asking one wheel to slow or reverse.

## Things to keep consistent

- Keep the same start, heading, goal, and obstacle layout when comparing agents.
- Check odometry against measured movement. It can drift; the default 0.20 meter
  goal tolerance uses the **estimated** position.
- Use real measurements in meters. Don't resize coordinates or change the saved
  policy's normalization to match the physical testing area's dimensions.
- Inspect scan readings during the dry run. The current runner stops on null,
  NaN, and under-range readings, so check how the sensor reports open space.

ROS coordinate references: [REP 103](https://github.com/ros-infrastructure/rep/blob/master/rep-0103.rst)
and [REP 105](https://github.com/ros-infrastructure/rep/blob/master/rep-0105.rst).

## Second Round of Testing

A new round of training was completed with a harsher proximity penalty applied to
ensure that the robot does not go too close to any obstacle.
In the training episodes this seemed to not work very well, but that could have been due to the
explorative nature of the agents being used.

After the training completed the checkpoint policies were also examined
to determine if any of them performed better than the "final" policy.

It was found that the final SAC policy was in fact the "best" policy.
On the other hand the TD3 policy at 345,000 steps performed better than the "final" policy.
