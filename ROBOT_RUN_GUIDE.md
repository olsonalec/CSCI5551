# Running the Agents on the TurtleBot3

Step-by-step setup for running SAC, TD3, and DWA on the physical TurtleBot3 Burger.
For the test layout and what to measure, see
[`navigation/PHYSICAL_ROBOT_TESTING.md`](navigation/PHYSICAL_ROBOT_TESTING.md).

## What runs where

| Machine | Runs | Python |
|---|---|---|
| Laptop | `navigation/robot.py`: loads the trained policy, reads `/scan` and `/odom`, sends commands | Python 3, inside the repo's `.venv` |
| Raspberry Pi | Robot bringup, rosbridge, and `robot_watchdog.py` | **Python 2.7** (ROS Kinetic), **no** venv |

The laptop talks to the Pi over Wi-Fi through rosbridge (`ws://PI_IP:9090`).
`robot.py` publishes commands to `/codex/cmd_vel`. The watchdog on the Pi checks each
command and forwards valid ones to `/cmd_vel`, which drives the wheels. If commands stop
arriving for 0.6 s, the watchdog sends zero velocity.

**Placeholders used below:**

| Placeholder | Replace with |
|---|---|
| `PI_IP` | The Pi's IP address (the same one you SSH into). A typo or leftover placeholder gives `Temporary failure in name resolution`. |
| `PI_USER` | Your username on the Pi |
| `AGENT` | `sac`, `td3`, or `dwa` |
| `GX GY` | Goal coordinates in meters (see [Choosing the goal](#choosing-the-goal)) |
| `LOGNAME` | A new, unused log filename for each run, e.g. `sac-layout01-run03` |

---

## One-time setup

### Laptop: virtual environment

**Yes, run `robot.py` inside the venv.** The packages it needs (numpy, torch,
stable-baselines3, gymnasium, mujoco, websocket-client) are installed only in the repo's
`.venv`, not in the system Python. mujoco is needed because `robot.py` imports
`simulation.py`, even though nothing is simulated.

```bash
cd ~/projects/school/csci5551
source .venv/bin/activate
uv pip install -r navigation/requirements.txt     # once; skip if already installed
python -c "import torch, stable_baselines3, mujoco, gymnasium, websocket; print('ok')"
```

If you'd rather not activate it, calling the venv's Python directly works too:
`../.venv/bin/python robot.py ...` from inside `navigation/`.

### Pi: copy the watchdog

`robot_watchdog.py` is the only project file the Pi needs. From the repo root on the
laptop, connected to the Pi's Wi-Fi but **not** SSH'd in:

```bash
scp navigation/robot_watchdog.py PI_USER@PI_IP:~/
```

**Don't create or use a venv on the Pi.** ROS Kinetic's Python libraries only work with
Python 2.7. Running the watchdog with `python3` (or with a venv active, where `python`
means Python 3) fails with `ImportError: No module named 'rospkg'`. Don't install
`rospkg` for Python 3 to fix it; run it with `python2` instead.

---

## Setting up the terminals (every session)

Connect the laptop to the Pi's Wi-Fi. Open **three SSH sessions** that stay running, plus
**one extra SSH session** for checks and odometry resets (all three running terminals are
busy), plus **one laptop terminal**.

### Pi terminal 1: robot bringup

```bash
ssh PI_USER@PI_IP
sudo systemctl stop magni-base
rosnode list            # if /teleop_twist_joy or /motor_node appear, run: rosnode cleanup
export TURTLEBOT3_MODEL=burger
roslaunch turtlebot3_bringup turtlebot3_robot.launch
```

### Pi terminal 2: rosbridge

```bash
ssh PI_USER@PI_IP
roslaunch rosbridge_server rosbridge_websocket.launch unregister_timeout:=3600
```

### Pi terminal 3: watchdog

```bash
ssh PI_USER@PI_IP
deactivate 2>/dev/null                 # leave any venv, if one is active
source /opt/ros/kinetic/setup.bash     # harmless if .bashrc already does this
python2 ~/robot_watchdog.py
```

It prints nothing while it's working. Leave it running for the whole session.
**Don't run teleop or `tests/communication_layer/test.py` while the watchdog is
running.** It publishes zeros to `/cmd_vel` 20 times a second, so they would compete for
control.

### Pi terminal 4: checks and odometry resets

```bash
ssh PI_USER@PI_IP
rostopic info /cmd_vel                 # Publishers: only /codex_command_watchdog
rostopic echo -n 1 /scan/header        # frame_id: "base_scan"
rostopic echo -n 1 /odom               # frame_id: "odom", child_frame_id: "base_footprint"
```

`robot.py` stops with an error if the frame names don't match the constants at the top of
`navigation/robot.py`. `rostopic` only works on the Pi; the laptop has no ROS installed and
doesn't need it.

### Laptop terminal

```bash
cd ~/projects/school/csci5551/navigation
source ../.venv/bin/activate
```

Optional connectivity check: `nc -zv PI_IP 9090` should report the port as open.

---

## Odometry

`/odom` does **not** reset between runs. It counts wheel rotation since bringup started
(or since the last reset). It also can't tell when the robot is picked up and carried
back to the start. `z` is always 0; only `x`, `y`, and the heading matter.

**Reset odometry** (in Pi terminal 4, with the robot sitting still) whenever you put the
robot back on the start mark by hand:

```bash
rostopic pub --once /reset std_msgs/Empty "{}"
sleep 3
rostopic echo -n 1 /odom    # position should be ~0; orientation z ~0, w ~1
```

> This command comes from general knowledge of the TurtleBot3 firmware and hasn't been
> checked against this robot's firmware version. Always confirm with the `echo` that the
> position actually went back to ~0. The reset probably also recalibrates the gyro, so
> keep the robot still for a few seconds. If it doesn't work, restarting bringup
> (terminal 1) should also reset odometry.

---

## Choosing the goal

There are two ways to give a goal.

**Relative (`--relative`), the easiest option.** `--goal F L` means `F` meters forward
and `L` meters left of wherever the robot is when the run starts. `robot.py` reads the
first odometry message and prints the converted goal, e.g.
`start pose [0.852 0.053 -0.121] -> goal_odom [1.348 -0.007]`. No odometry reset is
needed. The robot must be **stationary at the start** and must not be moved by hand
during the run.

**Absolute (default).** `--goal GX GY` is a fixed point in odometry coordinates, not a
distance from the robot. After an odometry reset, `--goal 0.5 0.0` means 0.5 m straight
ahead. Without a reset, convert from the current `/odom` reading:

```bash
python -c "
import math
x0, y0, qz, qw = 0.0, 0.0, 0.0, 1.0   # from /odom: position.x, position.y, orientation.z, orientation.w
f, l = 0.5, 0.0                       # meters forward, meters left
th = 2*math.atan2(qz, qw)
print(round(x0 + f*math.cos(th) - l*math.sin(th), 3), round(y0 + f*math.sin(th) + l*math.cos(th), 3))
"
```

In both modes, `robot.py` refuses to start if the robot is already within 0.20 m of the
goal. This almost always means the goal was meant for an earlier odometry pose.

---

## Choosing the policy

**Without `--policy`, `robot.py` runs the older round-2 policies, not the newest ones.**

| Folder (under `navigation/`) | Training | Selected checkpoint | How to run it |
|---|---|---|---|
| `results/final_policy/best/sac` | Round 3, stronger proximity penalty | SAC final, 350,000 steps | `sac --policy results/final_policy/best/sac` |
| `results/final_policy/best/td3` | Round 3, stronger proximity penalty | TD3 checkpoint at 345,000 steps | `td3 --policy results/final_policy/best/td3` |
| `results/final_policy/sac`, `results/final_policy/td3` | Round 2 (`training02`) | Final, 350,000 steps | `sac` / `td3` with no `--policy` (the default) |
| none | Not trained | DWA baseline | `dwa`, which never takes `--policy` |

The round-3 policies are the ones chosen in
`navigation/results/checkpoint-comparison-01/report.md`. In that comparison, round-3
training used a penalty that starts at 0.40 m and is twice as strong as before.
`AGENT` must match the policy folder. Running `sac` with a TD3 folder stops with
"agent argument differs from policy metadata".

Each log's first line records `policy` and `policy_sha256`, so you can check later which
policy a run used. The round-3 SAC hash starts with `5d98a6fc` and the round-3 TD3 hash
starts with `91f847bf`.

> The `training_run` field inside the two `best/` `policy.json` files says
> `training02`/`training01`. The comparison's `selection.json` shows they actually came
> from `training03_proximity_v1`, which isn't in the repo. The policy files themselves
> match the selection by hash.

---

## Running `robot.py`

From the laptop terminal (in `navigation/`, venv active). Leave out `--policy` only for
DWA or to rerun the round-2 policies:

```bash
# 1. Dry run: computes and logs actions, sends NO motion commands
python robot.py AGENT --policy results/final_policy/best/AGENT --url ws://PI_IP:9090 --goal GX GY [--relative] --log results/robot_runs/LOGNAME-dry.jsonl

# 2. Real run: add --execute
python robot.py AGENT --policy results/final_policy/best/AGENT --url ws://PI_IP:9090 --goal GX GY [--relative] --execute --seconds 60 --log results/robot_runs/LOGNAME.jsonl
```

Example: round-3 SAC, 1 m straight ahead of the current position:

```bash
python robot.py sac --policy results/final_policy/best/sac --url ws://PI_IP:9090 --goal 1.0 0.0 --relative --execute --seconds 60 --log results/robot_runs/sac-r3-layout01-run01.jsonl
```

Use the same command with `td3` in both places for round-3 TD3. Put the round in the log
name (`-r3-`) so these runs don't get mixed up with earlier ones.

| Option | Required? | Meaning |
|---|---|---|
| `AGENT` | yes | `sac`, `td3`, or `dwa` (DWA is the non-learned baseline) |
| `--url ws://PI_IP:9090` | yes | rosbridge address on the Pi |
| `--goal X Y` | yes | Goal in meters: absolute odometry coordinates, or forward/left with `--relative` |
| `--relative` | no | Treat `--goal` as forward/left of the starting pose |
| `--execute` | no | Actually send commands. Without it, the run is a dry run. |
| `--seconds S` | no | Maximum run length in seconds (default 120). At 0.05 m/s, 1 m straight takes at least 20 s, so use about 60 s per meter of goal distance. |
| `--log PATH` | no, but always set it | New log file. Default is `robot-run.jsonl` in the current directory. `robot.py` refuses to overwrite an existing log (`FileExistsError`), even after a failed run, so **use a new name every time**. |
| `--policy DIR` | for round 3, yes | Saved policy folder to load. Round 3: `results/final_policy/best/AGENT`. Without it, `results/final_policy/AGENT` (round 2) is used. |
| `--results DIR` | no | Different results root containing `final_policy/sac` and `final_policy/td3` |

### Stopping a run

- **Ctrl+C on the laptop.** `robot.py` sends zero velocity three times as it exits.
- **Laptop disconnects or freezes:** the watchdog stops the wheels by itself after 0.6 s.
- **Anything else:** pick the robot up or switch off its power.

Your partner lowered `robot.py`'s speed cap to **0.05 m/s** (`REAL_MAX_LINEAR`); the turn
cap is still **0.8 rad/s**. The watchdog still allows up to 0.10 m/s, so it doesn't need
re-copying to the Pi. The policies were trained with up to 0.22 m/s and 2.84 rad/s, so
the real robot drives at about a quarter of the simulated speed. Expect runs to take
much longer than in simulation.

---

## What the output means

Each line is the status for one 0.2 s step, followed by the command `[m/s, rad/s]`.

| Status | Meaning |
|---|---|
| `waiting_for_fresh_sensors` | No recent scan and odometry pair yet. A few lines at startup are normal. If it lasts more than a few seconds, the scan and odometry timestamps are probably more than 0.3 s apart. |
| `policy` | Normal driving |
| `goal_reached` | Within 0.20 m of the goal, **according to odometry**. Measure the real distance to the tape mark. |
| `clearance_stop` | A LiDAR reading was closer than 0.15 m (old value was 0.197m). This is a deliberate safety stop, not a crash. See [Known limitations](#known-limitations). |
| `deadline_or_staleness_stop` | The policy chose a move, but sensor data went stale or the step took too long, so zero was sent instead |

The log file has more detail on each line than the terminal. Besides `status` and
`action`, it records `proposed_action` (the policy's command before the speed caps),
`wheel_targets_rad_s`, `raw_scan_min_m` and `raw_scan_min_bearing_deg` (closest LiDAR
return and its direction), `policy_scan_m` (the 72 ranges the policy sees), and
`measured_velocity`. `navigation/PHYSICAL_ROBOT_TESTING.md` explains how to use these
in two checks: a stationary dry-run check that an obstacle shows up on the correct side,
and a check for uneven wheel motion.

**What to expect from each agent.** The notes below came from the **earlier** policies
in a simplified obstacle-free model with a 0.10 m/s cap. They haven't been checked for
the round-3 policies or the new 0.05 m/s cap, so treat them only as a rough guide:

- **SAC:** curved slightly left at first, then straightened out.
- **TD3:** usually **spun in place** at the start before driving. That is how that policy
  behaved, not a malfunction.
- **Dry runs** repeat the same command every step because the robot never moves, so the
  policy sees the same input each time. SAC asking for a constant left turn in a dry run
  is normal.

---

## Known limitations

- **Clearance stop vs. training.** In simulation a collision only counts on actual
  contact, so the policies learned to pass close to obstacles. Round 3's stronger
  proximity penalty was meant to reduce this. In the 40 simulated test episodes of
  `checkpoint-comparison-01`, 4 of 38 successful round-3 SAC runs and 7 of 38
  successful round-3 TD3 runs still came closer than 0.15 m (old value of 0.197m). On the robot, those runs
  would end in `clearance_stop`, usually while going around an obstacle. The simulated
  minimum uses the policy's 72 rays, while the robot checks every LiDAR reading, so the
  robot may stop slightly more often. **Record `clearance_stop` as its own outcome** (a
  near-collision) alongside success, collision, and timeout. This gap between simulation
  and the real robot is worth discussing in the report.
- **LiDAR zeros mean "nothing in range."** The LDS reports 0.0 when a beam gets no
  return, and `robot.py` treats that as open space. It likely also reports 0.0 for dark
  or light-absorbing surfaces and for anything closer than about 0.12 m (inferred, not
  tested). Use **light-colored, opaque obstacles at least as tall as the LiDAR**. If more
  than half the readings are 0.0, `robot.py` stops with "too many empty scan readings":
  check that nothing covers the LiDAR. In a very large open space, this check could also
  trigger legitimately.
- **Odometry drifts.** `goal_reached` uses the robot's estimated position, so always
  measure the actual finishing distance from the goal mark.

---

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `ImportError: No module named 'rospkg'` on the Pi | Watchdog run with Python 3. Use `python2 robot_watchdog.py`, outside any venv. |
| `rostopic: command not found` on the laptop | `rostopic` only exists on the Pi. Run it over SSH. |
| `Temporary failure in name resolution` | `PI_IP` in `--url` isn't a real address. Use the Pi's IP. |
| `FileExistsError` | That log name was already used (even by a failed run). Pick a new `--log` name. |
| "agent argument differs from policy metadata" | `AGENT` doesn't match the `--policy` folder, e.g. `sac` with `best/td3`. |
| "policy checksum mismatch" | `policy.zip` doesn't match its `policy.json`, usually from an incomplete pull or copy. Run `git status` and `git pull` again. |
| `goal_reached` immediately / "already within 0.2 m of the goal" | Odometry wasn't reset, so the old goal is near the current pose. Reset odometry or use `--relative`. |
| "relative goal is inside the goal radius" | A `--relative` goal under 0.20 m away. Use a farther goal. |
| `scan includes unknown/invalid returns` | Null, NaN, or under-range LiDAR readings (zeros are handled). Check `rostopic echo -n 1 /scan`. |
| "scan frame differs" / "goal must be expressed in the configured odometry frame" | Frame names don't match. Compare with the checks in Pi terminal 4 and the constants at the top of `robot.py`. |
| Output shows `policy [...]` but the robot doesn't move | Check `rostopic echo /codex/cmd_vel` (are commands arriving?) and `rostopic echo /cmd_vel` (all zeros means the watchdog is rejecting them, most likely its timestamp check). Is the watchdog running? Without `--execute`, nothing is sent at all. |
| Robot moves without `robot.py` running, or jerks | Something else is publishing `/cmd_vel` (teleop, `test.py`). `rostopic info /cmd_vel` should list only the watchdog. |

---

## Keeping runs comparable

- Same start position, heading, goal, and obstacle layout for SAC, TD3, and DWA.
- Reset odometry (or use `--relative`) before every run. Re-check `/odom` if the robot
  was moved by hand.
- New log file name for every run. Logs go to `navigation/results/robot_runs/`.
- Use the same policy round for SAC and TD3 in one comparison (round 3: both
  `--policy results/final_policy/best/AGENT`). Don't compare round-3 runs directly with
  earlier runs, because the speed cap was 0.10 m/s then and 0.05 m/s now.
- Record for each run: policy round, outcome (`goal_reached`, `clearance_stop`, collision, timeout),
  actual finishing distance from the goal mark, and time taken. See the measurement table
  in `navigation/PHYSICAL_ROBOT_TESTING.md`.
- Start simple (short, straight, no obstacles), then add distance, angled goals, and
  obstacles with plenty of room on every side.
