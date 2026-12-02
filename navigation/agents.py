"""Create the SAC/TD3 agents, save frozen policies, and choose DWA actions."""
import json
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path

import numpy as np
from stable_baselines3 import SAC, TD3
from stable_baselines3.common.noise import NormalActionNoise

from environment import CONTRACT, EnvConfig
from episodes import ROBOT_RADIUS, write_json
from simulation import MAX_LINEAR, MAX_ANGULAR, MAX_WHEEL, WHEEL_RADIUS, WHEEL_SEPARATION

ALGORITHMS = {"sac": SAC, "td3": TD3}

# Defaults follow the downloaded code, not the shell's working directory.
DEFAULT_RESULTS = Path(__file__).resolve().parent / "results"


def final_policy_path(name, results = DEFAULT_RESULTS):
    """Return the published policy directory for SAC or TD3."""
    if (name not in ALGORITHMS):
        raise ValueError("a saved policy must be sac or td3")

    return Path(results).resolve() / "final_policy" / name


@dataclass(frozen = True)
class AgentConfig:
    """Hyperparameters shared by the two learning algorithms."""
    learning_rate: float = 3e-4
    buffer_size: int = 100_000
    learning_starts: int = 2_000
    batch_size: int = 256
    gamma: float = 0.99
    tau: float = 0.005
    hidden_size: int = 128

    def __post_init__(self):
        values = [self.learning_rate, self.gamma, self.tau]
        if (not np.isfinite(values).all() or self.learning_rate <= 0
                or not 0 < self.gamma <= 1 or not 0 < self.tau <= 1):
            raise ValueError("invalid agent hyperparameters")
        for count in [self.buffer_size, self.batch_size, self.hidden_size]:
            if (not isinstance(count, int) or count < 1):
                raise ValueError("invalid agent hyperparameters")
        if (not isinstance(self.learning_starts, int) or self.learning_starts < 0):
            raise ValueError("invalid agent hyperparameters")


def make_agent(name, env, seed, config = AgentConfig()):
    """Create an SB3 agent using the shared network and training settings.

    Args:
        name (str): Either sac or td3.
        env (Env): Environment used for collecting training experience.
        seed (int): Seed for the agent's random choices.
        config (AgentConfig): Hyperparameters for this agent.

    Returns:
        SAC or TD3: A new, untrained SB3 model.
    """
    settings = asdict(config)
    hidden_size = settings.pop("hidden_size")
    if (name == "td3"):
        # SB3 applies this exploration noise in its normalized action space.
        settings["action_noise"] = NormalActionNoise(np.zeros(2), np.full(2, 0.1))

    model = ALGORITHMS[name](
        "MlpPolicy", env,
        seed = seed,
        device = "cpu",
        verbose = 0,
        train_freq = 1,
        gradient_steps = 1,
        policy_kwargs = {"net_arch": [hidden_size, hidden_size]},
        **settings,
    )
    return model


def export_policy(model, directory, metadata):
    """Save the model and a description of the inputs and settings it expects."""
    directory = Path(directory)
    directory.mkdir(parents = True, exist_ok = True)
    model.save(directory / "policy.zip")
    policy_hash = sha256((directory / "policy.zip").read_bytes()).hexdigest()
    description = {**metadata, "contract": CONTRACT, "policy_sha256": policy_hash}
    write_json(directory / "policy.json", description)


def load_policy(directory):
    """Load a frozen policy after checking its file and observation/action spaces.

    Args:
        directory (str or Path): Folder containing policy.zip and policy.json.

    Returns:
        SAC or TD3: Model ready for deterministic prediction.
        dict: Saved policy metadata.
    """
    directory = Path(directory)
    for filename in ("policy.zip", "policy.json"):
        if (not (directory / filename).is_file()):
            raise FileNotFoundError(
                f"Missing {directory / filename}. Train the agent first or copy both "
                "policy.zip and policy.json from the machine that trained it."
            )

    spec = json.loads((directory / "policy.json").read_text())
    if (spec.get("contract") != CONTRACT or spec.get("algorithm") not in ALGORITHMS):
        raise ValueError("policy is not a reduced-project export; legacy exports need explicit migration")

    policy_hash = sha256((directory / "policy.zip").read_bytes()).hexdigest()
    if (policy_hash != spec["policy_sha256"]):
        raise ValueError("policy checksum mismatch")

    config = EnvConfig(**spec["environment"])
    model = ALGORITHMS[spec["algorithm"]].load(directory / "policy.zip", device = "cpu")
    if (model.observation_space.shape != (config.beams + 5,) or model.action_space.shape != (2,)
            or not np.allclose(model.action_space.low, [-MAX_LINEAR, -MAX_ANGULAR])
            or not np.allclose(model.action_space.high, [MAX_LINEAR, MAX_ANGULAR])):
        raise ValueError("saved spaces do not match observation/action contract")

    model.policy.set_training_mode(False)
    return model, spec


@dataclass(frozen = True)
class DWAConfig:
    """Velocity search settings; acceleration limits need hardware calibration."""
    linear_accel: float = 0.5
    angular_accel: float = 3.0
    horizon: float = 2.0
    sample_dt: float = 0.10
    linear_samples: int = 9
    angular_samples: int = 17
    margin: float = 0.04


class DWA:
    """Choose a local velocity using scan endpoints and short motion predictions.

    DWA uses no learned parameters or map. Scan points are treated as stationary
    over the prediction horizon, so this version does not predict mover motion
    and can get stuck in local traps.
    """
    def __init__(self, environment = EnvConfig(), config = DWAConfig()):
        self.env = environment
        self.config = config

    def predict(self, observation, deterministic = True):
        """Choose the best reachable velocity whose trajectory has stopping room.

        Args:
            observation (array): Same 77 inputs supplied to SAC and TD3.
            deterministic (bool): Accepted to match the SB3 prediction interface.

        Returns:
            array: Forward velocity and yaw rate in physical units.
            None: Placeholder for SB3's recurrent-state return value.
        """
        observation = np.asarray(observation)
        if (observation.shape != (self.env.beams + 5,) or not np.isfinite(observation).all()):
            raise ValueError("invalid DWA observation")
        config = self.config

        # Convert the normalized scan into obstacle points in the robot frame.
        ranges = observation[:self.env.beams] * self.env.lidar_range
        angles = np.arange(self.env.beams) * 2 * np.pi / self.env.beams
        point_x = ranges * np.cos(angles) - 0.032  # LiDAR is behind the base origin.
        point_y = ranges * np.sin(angles)
        points = np.column_stack((point_x, point_y))
        points = points[ranges < self.env.lidar_range - 1e-4]

        curr_v, curr_w = observation[-2:] * [MAX_LINEAR, MAX_ANGULAR]
        distance = observation[-5] * self.env.goal_distance_scale
        bearing = np.arctan2(observation[-4], observation[-3])
        goal = distance * np.array([np.cos(bearing), np.sin(bearing)])

        # Limit the candidate velocities to what can be reached in one control step.
        min_v = max(-MAX_LINEAR, curr_v - config.linear_accel * self.env.control_dt)
        max_v = min(MAX_LINEAR, curr_v + config.linear_accel * self.env.control_dt)
        min_w = max(-MAX_ANGULAR, curr_w - config.angular_accel * self.env.control_dt)
        max_w = min(MAX_ANGULAR, curr_w + config.angular_accel * self.env.control_dt)
        linear_velocities = np.linspace(min_v, max_v, config.linear_samples)
        angular_velocities = np.linspace(min_w, max_w, config.angular_samples)
        times = np.arange(0, config.horizon + config.sample_dt / 2, config.sample_dt)
        best_score = -np.inf
        best_action = np.zeros(2, dtype = np.float32)

        for v in linear_velocities:
            for w in angular_velocities:
                left_speed = abs(v - w * WHEEL_SEPARATION / 2)
                right_speed = abs(v + w * WHEEL_SEPARATION / 2)
                if (max(left_speed, right_speed) > MAX_WHEEL * WHEEL_RADIUS):
                    continue

                # Predict the straight path or circular arc for this velocity pair.
                if (abs(w) < 1e-8):
                    path = np.column_stack((v * times, np.zeros_like(times)))
                else:
                    path_x = v / w * np.sin(w * times)
                    path_y = v / w * (1 - np.cos(w * times))
                    path = np.column_stack((path_x, path_y))

                if (len(points)):
                    distances = np.linalg.norm(path[:, None, :] - points[None, :, :], axis = 2)
                    clearance = float(distances.min())
                else:
                    clearance = self.env.lidar_range

                # Include the footprint, sample spacing, margin, and braking distance.
                safe_radius = ROBOT_RADIUS + config.margin + abs(v) * config.sample_dt / 2
                braking_distance = v * v / (2 * config.linear_accel)
                if (clearance <= safe_radius + braking_distance):
                    continue

                goal_delta = goal - path[-1]
                remaining = float(np.linalg.norm(goal_delta))
                desired_heading = np.arctan2(goal_delta[1], goal_delta[0])
                heading_delta = desired_heading - w * config.horizon
                heading_error = np.arctan2(np.sin(heading_delta), np.cos(heading_delta))
                score = (3 * (distance - remaining) - 0.15 * abs(heading_error)
                         + 0.05 * min(clearance, 1.0) + 0.05 * v)
                if (score > best_score):
                    best_score = score
                    best_action = np.array([v, w], dtype = np.float32)

        return best_action, None
