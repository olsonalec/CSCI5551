"""Gymnasium task, observations, rewards, and episode end conditions."""
from dataclasses import dataclass

import gymnasium as gym
from gymnasium import spaces
import numpy as np

from episodes import Episode, sample_episode, SPLITS
from simulation import Simulation, MAX_LINEAR, MAX_ANGULAR

CONTRACT = "lidar72-goal3-bodyvelocity2-SI-v1"

# REWARD FUNCTION LOCATION: NavigationEnv.step(), in the labeled block below.
# Both SAC and TD3 learn from this same reward definition.


@dataclass(frozen = True)
class EnvConfig:
    """Sensor settings, control interval, and navigation task limits."""
    beams: int = 72
    lidar_range: float = 3.5
    control_dt: float = 0.2
    max_steps: int = 600
    goal_radius: float = 0.20
    goal_distance_scale: float = float(6 * np.sqrt(2))

    def __post_init__(self):
        values = [self.lidar_range, self.control_dt, self.goal_radius, self.goal_distance_scale]
        if (self.beams != 72 or not isinstance(self.max_steps, int) or self.max_steps < 1):
            raise ValueError("invalid environment configuration (fixed 72-beam contract)")
        if (not np.isfinite(values).all() or self.lidar_range <= 0
                or self.control_dt <= 0 or self.goal_distance_scale <= 0
                or not 0 < self.goal_radius < 0.25):
            raise ValueError("invalid environment configuration (fixed 72-beam contract)")
        if (not np.isclose(round(self.control_dt / 0.002) * 0.002, self.control_dt)):
            raise ValueError("invalid environment configuration (fixed 72-beam contract)")


def encode_observation(scan, goal_delta_body, velocity, config = EnvConfig()):
    """Combine sensor readings and relative goal information into one observation.

    Args:
        scan (array): 72 forward-first, counterclockwise LiDAR ranges in meters.
        goal_delta_body (array): Goal x/y displacement in the robot's frame.
        velocity (array): Measured forward velocity and yaw rate.
        config (EnvConfig): Scaling values used for the observation.

    Returns:
        array: 77 float32 values in the policy's fixed input order.
    """
    scan = np.asarray(scan, dtype = float)
    delta = np.asarray(goal_delta_body, dtype = float)
    velocity = np.asarray(velocity, dtype = float)
    if (scan.shape != (config.beams,) or delta.shape != (2,) or velocity.shape != (2,)):
        raise ValueError("invalid observation component dimensions")
    for values in (scan, delta, velocity):
        if (not np.isfinite(values).all()):
            raise ValueError("observation components must be finite; ranges nonnegative")
    if ((scan < 0).any()):
        raise ValueError("observation components must be finite; ranges nonnegative")

    # Scale each part separately so the input order is easy to inspect.
    distance = float(np.linalg.norm(delta))
    bearing = np.arctan2(delta[1], delta[0])
    ranges = np.clip(scan / config.lidar_range, 0, 1)
    goal = [min(1, distance / config.goal_distance_scale), np.sin(bearing), np.cos(bearing)]
    body_velocity = np.clip(velocity / [MAX_LINEAR, MAX_ANGULAR], -1, 1)
    observation = np.concatenate((ranges, goal, body_velocity))
    return observation.astype(np.float32)


def body_delta(pose, goal):
    """Convert a world-frame goal displacement into robot-frame x/y coordinates."""
    dx, dy = np.subtract(goal, pose[:2])
    cosine = np.cos(pose[2])
    sine = np.sin(pose[2])
    body_x = cosine * dx + sine * dy
    body_y = -sine * dx + cosine * dy
    return np.array([body_x, body_y])


class NavigationEnv(gym.Env):
    """Connect physical simulation to the observation/action/reward interface."""
    metadata = {"render_modes": ["human", "rgb_array"], "render_fps": 5}

    def __init__(self, config = EnvConfig(), *, split = "train", render_mode = None):
        if (split not in SPLITS or render_mode not in (None, "human", "rgb_array")):
            raise ValueError("invalid split or render_mode")
        self.config = config
        self.split = split
        self.render_mode = render_mode

        # Actions are physical forward velocity and yaw rate.
        low = np.array([-MAX_LINEAR, -MAX_ANGULAR], np.float32)
        high = np.array([MAX_LINEAR, MAX_ANGULAR], np.float32)
        self.action_space = spaces.Box(low, high)
        self.observation_space = spaces.Box(-1.0, 1.0, (config.beams + 5,), np.float32)
        self.sim = None
        self.viewer = None
        self.renderer = None
        self.done = True

    def reset(self, *, seed = None, options = None):
        """Start a supplied episode, or generate a new scene for this split.

        Returns:
            array: Initial observation for the controller.
            dict: Initial episode measurements.
        """
        super().reset(seed = seed)
        episode = (options or {}).get("episode")
        self.scenario_seed = None
        if (episode is None):
            episode_seed = int(self.np_random.integers(0, 2**63))
            self.scenario_seed = episode_seed
            episode = sample_episode(episode_seed, self.split)
        if (not isinstance(episode, Episode)):
            raise ValueError("options['episode'] must be an Episode")
        episode.validate()

        self.close()  # Close any viewer or renderer attached to the previous scene.
        self.episode = episode
        self.sim = Simulation(episode.obstacles, episode.room_half)
        self.sim.model.site_size[self.sim.model.site("goal").id, 0] = self.config.goal_radius
        self.sim.reset(episode.start, episode.goal)
        self.steps = 0
        self.path_length = 0.0
        self.initial_distance = self.distance()
        self.previous_distance = self.initial_distance
        self.done = False
        observation = self.observation()
        self.minimum_scan = float(self.scan.min())
        return observation, self.info("running")

    def distance(self):
        """Return the current straight-line distance to the goal in meters."""
        delta = np.subtract(self.episode.goal, self.sim.pose[:2])
        return float(np.linalg.norm(delta))

    def observation(self):
        """Read the simulated sensors and encode the controller's observation."""
        self.scan = self.sim.scan(self.config.beams, self.config.lidar_range)
        goal_delta = body_delta(self.sim.pose, self.episode.goal)
        return encode_observation(self.scan, goal_delta, self.sim.velocity, self.config)

    def info(self, outcome):
        """Return measurements for logging; these are not extra policy inputs."""
        return {
            "outcome": outcome,
            "is_success": outcome == "success",
            "goal_distance": self.distance(),
            "path_length": self.path_length,
            "elapsed_time": float(self.sim.data.time),
            "minimum_lidar_range": self.minimum_scan,
            "initial_distance": self.initial_distance,
        }

    def step(self, action):
        """Apply one action, then calculate the reward and episode outcome.

        Args:
            action (array): Requested forward velocity and yaw rate.

        Returns:
            tuple: Observation, reward, termination flag, truncation flag, and info.
        """
        if (self.done):
            raise RuntimeError("reset required before step")
        action = np.asarray(action, dtype = float)
        if (action.shape != (2,) or not np.isfinite(action).all()):
            raise ValueError("action must be two finite SI velocities")

        command = np.clip(action, self.action_space.low, self.action_space.high)
        collision = self.sim.step(command, self.config.control_dt)
        self.steps += 1
        self.path_length += self.sim.last_path_length

        # Escaping the room or tipping over counts as a physical failure.
        outside = max(abs(value) for value in self.sim.pose[:2]) >= self.episode.room_half
        tipped = self.sim.data.xmat[self.sim.robot_id].reshape(3, 3)[2, 2] < 0.7
        collision |= (outside or tipped)
        distance = self.distance()
        success = distance <= self.config.goal_radius and not collision
        terminated = bool(collision or success)
        truncated = bool(self.steps >= self.config.max_steps and not terminated)
        observation = self.observation()
        self.minimum_scan = min(self.minimum_scan, float(self.scan.min()))

        # =====================================================================
        # REWARD FUNCTION -- edit the components below for reward experiments.
        # =====================================================================
        # Each control step receives the sum of four terms:
        #     reward = progress + time + proximity + terminal
        # These values provide learning feedback; they do not directly set actions.
        # Train a fresh policy in a new output directory when testing a change.

        # 1. PROGRESS: reward reduction in straight-line goal distance (meters).
        #    Moving closer is positive; moving farther away is negative. A useful
        #    obstacle detour can temporarily earn negative progress reward.
        #    The coefficient 5 controls the importance of this distance change.
        progress_reward = 5 * (self.previous_distance - distance)

        # 2. TIME: a fixed cost for every control step, encouraging shorter trips
        #    and discouraging standing still. This is a per-step cost, not per-second;
        #    its cost per simulated second depends on config.control_dt.
        time_reward = -0.01

        # 3. PROXIMITY: penalize the closest CURRENT scan reading below 0.40 m.
        #    The cost is zero at/above 0.40 m and increases linearly in magnitude
        #    toward -0.10 as the reading approaches zero. Change -0.10 to adjust
        #    its weight and both 0.40 values to change the caution distance.
        #    Range is measured from the LiDAR origin, not the robot's body edge.
        proximity_reward = -0.10 * max(0.0, (0.40 - float(self.scan.min())) / 0.40)

        # 4. TERMINAL: give +10 for reaching the goal without collision, -10 for
        #    collision/failure (including escaping the room or tipping), or zero
        #    otherwise. A time-limit truncation has no EXTRA terminal penalty;
        #    the normal progress, time, and proximity terms still apply that step.
        if (success):
            terminal_reward = 10.0
        elif (collision):
            # terminal_reward = -10.0 # Collision penalty is equal to success reward on negative side
            terminal_reward = -15.0 # Increased collision penalty to -15.0 to encourage safer navigation
        else:
            terminal_reward = 0.0

        # Keep the components separate in info["reward_terms"] so you can inspect
        # which part of the reward dominates before changing weights or thresholds.
        terms = {
            "progress": progress_reward,
            "time": time_reward,
            "proximity": proximity_reward,
            "terminal": terminal_reward,
        }

        reward = float(sum(terms.values()))

        # ====================== END REWARD FUNCTION ===========================

        self.previous_distance = distance
        self.done = terminated or truncated

        if (collision):
            outcome = "collision"
        elif (success):
            outcome = "success"
        elif (truncated):
            outcome = "timeout"
        else:
            outcome = "running"
        info = self.info(outcome)
        info["reward_terms"] = terms
        return observation, reward, terminated, truncated, info

    def render(self):
        """Update the GUI, or return an offscreen frame for rgb_array mode."""
        if (self.sim is None):
            raise RuntimeError("reset before rendering")
        if (self.render_mode == "human"):
            import mujoco.viewer
            if (self.viewer is None):
                self.viewer = mujoco.viewer.launch_passive(self.sim.model, self.sim.data)
                self.viewer.cam.distance = 9
                self.viewer.cam.elevation = -65
            self.viewer.sync()
        elif (self.render_mode == "rgb_array"):
            return self.frame()

    def frame(self):
        """Return an offscreen image that can also be recorded while the GUI runs."""
        import mujoco
        if (self.renderer is None):
            self.renderer = mujoco.Renderer(self.sim.model, height = 480, width = 640)
        camera = mujoco.MjvCamera()
        mujoco.mjv_defaultCamera(camera)
        camera.distance = 9
        camera.elevation = -70
        self.renderer.update_scene(self.sim.data, camera = camera)
        return self.renderer.render().copy()

    def close(self):
        """Release graphics resources when an episode or rollout is finished."""
        for resource in (self.viewer, self.renderer):
            if (resource is not None):
                resource.close()
        self.viewer = None
        self.renderer = None
