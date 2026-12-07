"""Run laptop policy inference using the robot's ROS 1 rosbridge connection."""
import argparse
import json
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from agents import DEFAULT_RESULTS, DWA, final_policy_path, load_policy
from environment import EnvConfig, body_delta, encode_observation
from simulation import wheel_targets, WHEEL_RADIUS, WHEEL_SEPARATION

# Change these constants to match the topics and frames on the physical robot.
SCAN_TOPIC = "/scan"
ODOM_TOPIC = "/odom"
COMMAND_TOPIC = "/codex/cmd_vel"  # The robot watchdog forwards this to /cmd_vel.
ODOM_FRAME = "odom"
BASE_FRAME = "base_footprint"
SCAN_FRAME = "base_scan"
SCAN_YAW = 0.0  # Rotation from the LiDAR frame to the robot base, in radians.
SENSOR_TIMEOUT = 0.6
MAX_SENSOR_SKEW = 0.3
REAL_MAX_LINEAR = 0.05 # 0.10  # Initial trial limits; these need hardware calibration.
REAL_MAX_ANGULAR = 0.8
MAX_NO_RETURN_FRACTION = 0.5  # More empty readings than this suggests a blocked or failed LiDAR.
# The OpenCR stamps /odom with a clock it re-syncs to the Pi over rosserial, and each
# correction can step it back by tens of milliseconds. Drop such a slightly older
# message; a larger step means odometry or the board reset, so stop the run.
MAX_STAMP_STEP_BACK = 0.5


def stamp_seconds(message):
    """Convert a ROS message's header timestamp into seconds."""
    stamp = message["header"]["stamp"]
    value = float(stamp["secs"]) + float(stamp["nsecs"]) * 1e-9
    if (not np.isfinite(value) or value <= 0):
        raise ValueError("missing/invalid robot ROS timestamp")
    return value


def scan_ranges(message, config = EnvConfig(), scan_yaw = SCAN_YAW):
    """Resample a ROS scan into the simulation's forward-first beam order.

    Args:
        message (dict): LaserScan message received through rosbridge.
        config (EnvConfig): Number of beams and range expected by the policy.
        scan_yaw (float): Mounting rotation from scan frame to base frame.

    Returns:
        array: 72 nearest-ray readings in meters.
        float: Minimum range across the entire raw scan.
        float or None: Bearing of the closest return within policy range,
            in degrees from robot forward, positive to the left.

    Positive infinity and exactly 0.0 (the TurtleBot3 LDS driver's value) mean no
    return. Null, NaN, negative, and other under-range readings mean unknown space
    and cause a stop instead of being treated as clear.
    """
    if (message["header"]["frame_id"].lstrip("/") != SCAN_FRAME):
        raise ValueError("scan frame differs from configured extrinsic")

    readings = []
    for value in message["ranges"]:
        if (value is None):
            readings.append(np.nan)
        else:
            readings.append(float(value))
    raw = np.array(readings)
    increment = float(message["angle_increment"])
    angle_min = float(message["angle_min"])
    sensor_min = float(message["range_min"])
    sensor_max = float(message["range_max"])
    values = [increment, angle_min, sensor_min, sensor_max]
    if (not np.isfinite(values).all() or not 0 <= sensor_min < sensor_max
            or sensor_max < config.lidar_range or len(raw) < config.beams
            or abs(increment) * len(raw) < 2 * np.pi - 0.15):
        raise ValueError("full 360-degree scan with adequate range required")

    # Match each policy beam to the nearest real beam, including mounting rotation.
    source_angles = angle_min + np.arange(len(raw)) * increment + scan_yaw
    target_angles = np.arange(config.beams) * 2 * np.pi / config.beams
    angle_delta = source_angles[:, None] - target_angles
    error = np.abs(np.arctan2(np.sin(angle_delta), np.cos(angle_delta)))
    index = error.argmin(axis = 0)
    allowed_error = max(abs(increment) * 0.75, np.pi / config.beams)
    if ((error[index, np.arange(config.beams)] > allowed_error).any()):
        raise ValueError("scan has angular coverage gaps")

    # Check all raw readings, including objects between the policy's selected rays.
    # The TurtleBot3 LDS driver reports 0.0 when a beam has no return; treat that as open space.
    no_return = raw == 0.0
    if (no_return.mean() > MAX_NO_RETURN_FRACTION):
        raise ValueError("too many empty scan readings; check that the LiDAR is unobstructed")
    raw[no_return] = np.inf
    invalid = np.isnan(raw) | np.isneginf(raw) | (raw < sensor_min)
    if (invalid.any()):
        raise ValueError("scan includes unknown/invalid returns")
    sanitized = np.clip(raw, 0.0, config.lidar_range)
    closest = sanitized.argmin()
    minimum = float(sanitized[closest])
    bearing = None
    if (minimum < config.lidar_range):
        angle = source_angles[closest]
        bearing = float(np.degrees(np.arctan2(np.sin(angle), np.cos(angle))))
    return sanitized[index].astype(np.float32), minimum, bearing


def odometry(message):
    """Read the base pose and measured body velocity from a ROS Odometry message.

    Returns:
        array: World-frame x/y position and yaw in the configured odometry frame.
        array: Robot-frame forward velocity and yaw rate.
    """
    if (message["header"]["frame_id"].lstrip("/") != ODOM_FRAME):
        raise ValueError("goal must be expressed in the configured odometry frame")
    if (message["child_frame_id"].lstrip("/") != BASE_FRAME):
        raise ValueError("odometry twist must use the configured robot base frame")

    pose = message["pose"]["pose"]
    twist = message["twist"]["twist"]
    quaternion_values = []
    for key in ("x", "y", "z", "w"):
        quaternion_values.append(pose["orientation"][key])
    quaternion = np.array(quaternion_values, dtype = float)
    position = [pose["position"]["x"], pose["position"]["y"]]
    velocity = [twist["linear"]["x"], twist["angular"]["z"]]
    if (not np.isfinite([*quaternion, *position, *velocity]).all()
            or not 0.95 < np.linalg.norm(quaternion) < 1.05):
        raise ValueError("invalid odometry pose/velocity")

    x, y, z, w = quaternion / np.linalg.norm(quaternion)
    yaw = np.arctan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))
    return np.array([*position, yaw]), np.array(velocity, dtype = float)


def relative_goal(pose, offset):
    """Convert meters forward/left of a starting pose into an odometry-frame goal.

    Args:
        pose (array): Starting odometry x/y position and yaw.
        offset (list): Meters forward and meters left of the starting heading.

    Returns:
        array: Goal x/y coordinates in the odometry frame.
    """
    forward, left = offset
    cosine = np.cos(pose[2])
    sine = np.sin(pose[2])
    return np.array([pose[0] + forward * cosine - left * sine,
                     pose[1] + forward * sine + left * cosine])


@dataclass
class Telemetry:
    """Latest message, local arrival time, and source ROS timestamp for a topic."""
    message: dict
    received: float
    stamp: float


class Rosbridge:
    """Receive sensor messages in a background thread and send guarded commands."""
    def __init__(self, url):
        import websocket
        self.websocket = websocket
        self.ws = websocket.create_connection(url, timeout = 0.2)
        self.lock = threading.Lock()
        self.latest = {}
        self.error = None
        self.closed = threading.Event()
        self.dropped = {SCAN_TOPIC: 0, ODOM_TOPIC: 0}  # Slightly out-of-order messages ignored.

        self.send({"op": "advertise", "topic": COMMAND_TOPIC, "type": "geometry_msgs/TwistStamped"})
        for topic, kind in ((SCAN_TOPIC, "sensor_msgs/LaserScan"), (ODOM_TOPIC, "nav_msgs/Odometry")):
            self.send({"op": "subscribe", "topic": topic, "type": kind,
                       "queue_length": 1, "throttle_rate": 0})
        self.reader = threading.Thread(target = self.receive, daemon = True)
        self.reader.start()

    def send(self, value):
        """Send one rosbridge JSON message."""
        self.ws.send(json.dumps(value, allow_nan = False))

    def receive(self):
        """Keep the newest valid sensor message for each subscribed topic."""
        while (not self.closed.is_set()):
            try:
                value = json.loads(self.ws.recv())
                if (value.get("op") == "status" and value.get("level") == "error"):
                    raise RuntimeError(value.get("msg", "rosbridge error"))
                topic = value.get("topic")
                if (value.get("op") != "publish" or topic not in (SCAN_TOPIC, ODOM_TOPIC)):
                    continue
                stamp = stamp_seconds(value["msg"])
                with self.lock:
                    previous = self.latest.get(topic)
                    if (previous is not None and stamp < previous.stamp):
                        step_back = previous.stamp - stamp
                        if (step_back > MAX_STAMP_STEP_BACK):
                            raise ValueError(f"{topic} time moved backwards by {step_back:.3f} s; "
                                             "restart after odometry reset")
                        # Keep the newer stored message; the staleness check still stops
                        # the robot if no newer message arrives in time.
                        self.dropped[topic] += 1
                        continue
                    # A repeated old source stamp must not renew the arrival deadline.
                    if (previous is None or stamp > previous.stamp):
                        self.latest[topic] = Telemetry(value["msg"], time.monotonic(), stamp)
            except self.websocket.WebSocketTimeoutException:
                continue
            except Exception as error:
                if (not self.closed.is_set()):
                    with self.lock:
                        self.error = str(error)
                return

    def snapshot(self):
        """Return a thread-safe copy of the most recent sensor messages."""
        with self.lock:
            if (self.error):
                raise RuntimeError(self.error)
            return self.latest.copy()

    def command(self, velocity, robot_time):
        """Publish a TwistStamped command using the source robot timestamp."""
        seconds = int(robot_time)
        nanoseconds = int((robot_time - seconds) * 1e9)
        self.send({
            "op": "publish",
            "topic": COMMAND_TOPIC,
            "msg": {
                "header": {"stamp": {"secs": seconds, "nsecs": nanoseconds}, "frame_id": BASE_FRAME},
                "twist": {
                    "linear": {"x": float(velocity[0]), "y": 0.0, "z": 0.0},
                    "angular": {"x": 0.0, "y": 0.0, "z": float(velocity[1])},
                },
            },
        })

    def close(self):
        """Close the connection and allow the receiver thread to finish."""
        self.closed.set()
        self.ws.close()
        self.reader.join(timeout = 1.0)


def fresh(telemetry, now):
    """Check that both sensors are recent and their source times are close."""
    for topic in (SCAN_TOPIC, ODOM_TOPIC):
        if (topic not in telemetry):
            return False
        if (not now - telemetry[topic].received <= SENSOR_TIMEOUT):
            return False
    time_difference = abs(telemetry[SCAN_TOPIC].stamp - telemetry[ODOM_TOPIC].stamp)
    return time_difference <= MAX_SENSOR_SKEW


def run(url, goal, *, agent = "sac", policy = None, results = DEFAULT_RESULTS,
        execute = False, seconds = 120.0, log = "robot-run.jsonl", relative = False):
    """Read real sensors, choose actions, and optionally send guarded commands.

    Args:
        url (str): Robot's rosbridge WebSocket URL.
        goal (list): Goal x/y coordinates in the odometry frame, or meters
            forward/left of the starting pose when relative is True.
        agent (str): sac, td3, or the untrained dwa control.
        policy (Path, optional): Override the chosen agent's final policy path.
        results (Path): Root containing final_policy/sac and final_policy/td3.
        execute (bool): Send commands when True; otherwise only log predictions.
        seconds (float): Maximum duration of this run in wall-clock seconds.
        log (str or Path): New JSON-lines log file.
        relative (bool): Resolve the goal from the first fresh odometry pose.
    """
    if (not np.isfinite([*goal, seconds]).all() or len(goal) != 2 or seconds <= 0):
        raise ValueError("finite x/y goal and positive duration required")
    if (agent not in ("sac", "td3", "dwa")):
        raise ValueError("agent must be sac, td3, or dwa")

    # Resolve and validate the policy before opening a WebSocket or sending motion.
    # Paths follow this checkout, so the laptop does not need Codex or the
    # original training machine's absolute filesystem paths.
    if (agent != "dwa"):
        policy = Path(policy) if policy else final_policy_path(agent, results)
        controller, spec = load_policy(policy)
        if (spec["algorithm"] != agent):
            raise ValueError("agent argument differs from policy metadata")
    else:
        if (policy is not None):
            raise ValueError("DWA does not load a learned policy")
        controller = DWA()
        spec = {"environment": {}}
    config = EnvConfig(**spec["environment"])
    if (relative and np.hypot(*goal) <= config.goal_radius):
        raise ValueError("relative goal is inside the goal radius; the robot would not move")
    path = Path(log)
    path.parent.mkdir(parents = True, exist_ok = True)

    # Refuse an existing log before connecting so a filename mistake cannot move the robot.
    with path.open("x") as output:
        # A relative goal is resolved, and its odometry coordinates logged, once odometry arrives.
        goal_odom = None if relative else np.array(goal, dtype = float)
        output.write(json.dumps({"agent": agent, "goal_input": list(goal), "relative": relative,
                                 "goal_odom": None if relative else list(goal), "execute": execute,
                                 "policy": str(policy), "policy_sha256": spec.get("policy_sha256"),
                                 "scan_yaw_rad": SCAN_YAW, "url": url}) + "\n")
        bridge = Rosbridge(url)
        end = time.monotonic() + seconds
        first_check = True
        try:
            while (time.monotonic() < end):
                tick = time.monotonic()
                telemetry = bridge.snapshot()
                action = np.zeros(2)
                wheels = np.zeros(2)
                status = "waiting_for_fresh_sensors"
                done = False
                diagnostics = {}
                if (fresh(telemetry, tick)):
                    scan, raw_min, raw_bearing = scan_ranges(telemetry[SCAN_TOPIC].message, config)
                    pose, velocity = odometry(telemetry[ODOM_TOPIC].message)
                    if (goal_odom is None):
                        goal_odom = relative_goal(pose, goal)
                        output.write(json.dumps({"start_pose": pose.tolist(),
                                                 "goal_odom": goal_odom.tolist()}) + "\n")
                        print("start pose", pose.round(3), "-> goal_odom", goal_odom.round(3), flush = True)
                    delta = body_delta(pose, goal_odom)
                    diagnostics.update(
                        raw_scan_min_m = raw_min,
                        raw_scan_min_bearing_deg = raw_bearing,
                        policy_scan_m = scan.tolist(),
                        goal_delta_body_m = delta.tolist(),
                        measured_velocity = velocity.tolist(),
                    )
                    # A goal that is already reached before any motion usually means stale
                    # odometry or a goal from an earlier run, so stop instead of reporting success.
                    if (first_check):
                        first_check = False
                        if (np.linalg.norm(delta) <= config.goal_radius):
                            raise ValueError(
                                f"robot is already within {config.goal_radius} m of the goal at the start "
                                f"(odometry pose {pose.round(3).tolist()}); reset odometry, use --relative, "
                                "or recompute the goal")
                    if (np.linalg.norm(delta) <= config.goal_radius):
                        done = True
                        status = "goal_reached"
                    elif (raw_min < 0.15):      # old value: 0.125 + 0.032 + 0.04
                        done = True
                        status = "clearance_stop"
                    else:
                        observation = encode_observation(scan, delta, velocity, config)
                        proposed, _ = controller.predict(observation, deterministic = True)
                        proposed = np.asarray(proposed, dtype = float)
                        if (proposed.shape != (2,) or not np.isfinite(proposed).all()):
                            raise ValueError("policy returned invalid command")
                        diagnostics["proposed_action"] = proposed.tolist()
                        limited = np.clip(proposed, [-REAL_MAX_LINEAR, -REAL_MAX_ANGULAR],
                                          [REAL_MAX_LINEAR, REAL_MAX_ANGULAR])
                        wheels = wheel_targets(limited)
                        forward_velocity = WHEEL_RADIUS * sum(wheels) / 2
                        yaw_rate = WHEEL_RADIUS * (wheels[1] - wheels[0]) / WHEEL_SEPARATION
                        action = np.array([forward_velocity, yaw_rate])
                        status = "policy"

                # Check the deadline again because inference itself may have been slow.
                now = time.monotonic()
                # Only label a stop when this tick would otherwise have moved the robot.
                if (status == "policy" and (now - tick > config.control_dt or not fresh(telemetry, now))):
                    action = np.zeros(2)
                    wheels = np.zeros(2)
                    status = "deadline_or_staleness_stop"
                odom = telemetry.get(ODOM_TOPIC)
                if (odom):
                    robot_time = odom.stamp
                else:
                    robot_time = 0.0
                if (execute):
                    bridge.command(action, robot_time)

                sensor_stamps = {}
                for topic, reading in telemetry.items():
                    sensor_stamps[topic] = reading.stamp
                output.write(json.dumps({"monotonic": now, "status": status,
                                         "action": action.tolist(),
                                         "wheel_targets_rad_s": wheels.tolist(),
                                         "sensor_stamps": sensor_stamps,
                                         **diagnostics}) + "\n")
                output.flush()
                print(status, action, flush = True)
                if (done):
                    break
                elapsed = time.monotonic() - tick
                time.sleep(max(0.0, config.control_dt - elapsed))
        finally:
            # The watchdog accepts a zero command even without a valid sensor stamp.
            if (execute):
                for _ in range(3):
                    try:
                        bridge.command([0.0, 0.0], 0.0)
                    except Exception:
                        break
                    time.sleep(0.05)
            bridge.close()
            output.write(json.dumps({"out_of_order_dropped": bridge.dropped}) + "\n")
            if (any(bridge.dropped.values())):
                print("ignored slightly out-of-order messages:", bridge.dropped, flush = True)


def main():
    """Read robot connection settings and start a dry run or commanded run."""
    parser = argparse.ArgumentParser(description = __doc__)
    parser.add_argument("agent", choices = ["sac", "td3", "dwa"])
    parser.add_argument("--url", required = True, help = "ws://ROBOT_IP:9090")
    parser.add_argument("--goal", nargs = 2, type = float, required = True,
                        metavar = ("X", "Y"),
                        help = "odom-frame meters, or meters forward/left of the start with --relative")
    parser.add_argument("--relative", action = "store_true",
                        help = "treat --goal as meters forward and left of the robot's starting pose")
    parser.add_argument("--results", type = Path, default = DEFAULT_RESULTS,
                        help = "results root; defaults to results/ beside this code")
    parser.add_argument("--policy", type = Path, help = "optional override of the selected final policy")
    parser.add_argument("--execute", action = "store_true", help = "send commands to robot-side watchdog")
    parser.add_argument("--seconds", type = float, default = 120.0)
    parser.add_argument("--log", type = Path, default = Path("robot-run.jsonl"))
    args = parser.parse_args()
    run(args.url, args.goal, agent = args.agent, policy = args.policy, results = args.results,
        execute = args.execute,
        seconds = args.seconds, log = args.log, relative = args.relative)


if __name__ == '__main__':
    main()
