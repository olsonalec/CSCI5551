"""Train one agent or both, with validation and best/final policy exports."""
import argparse
import csv
import json
import platform
import random
import re
import time
import zipfile
from dataclasses import asdict
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path


import gymnasium as gym
import numpy as np
import torch
from stable_baselines3.common.logger import configure
from stable_baselines3.common.monitor import Monitor


from agents import (ALGORITHMS, DEFAULT_RESULTS, AgentConfig, export_policy,
                    final_policy_path, make_agent)
from compare import evaluate, summarize, write_csv
from environment import EnvConfig, NavigationEnv
from episodes import Episode, NOTICE, ROBOT_RADIUS, fingerprint, make_suite, read_suite, write_json


def source_hashes():
    """Record the source versions used for this experiment."""
    root = Path(__file__).parent
    paths = sorted([
        *root.glob("*.py"),
        *root.glob("assets/*.xml"),
        root / "requirements.txt",
    ])

    # A hash identifies the exact contents, even if the filename stays the same.
    hashes = {}

    for path in paths:
        if (path.exists()):
            relative_path = str(path.relative_to(root))
            hashes[relative_path] = sha256(path.read_bytes()).hexdigest()

    return hashes


def runtime_versions():
    """Return Python and dependency versions for the experiment metadata."""
    versions = {"python": platform.python_version()}

    for package in ("numpy", "mujoco", "gymnasium", "stable-baselines3", "torch"):
        versions[package] = version(package)

    return versions


def create_training_run(output = DEFAULT_RESULTS):
    """Allocate training01, training02, ... without replacing an existing run.

    One CLI invocation, including ``all``, shares this directory. Its graph
    directory is separate from the raw data folders for each agent and seed.
    """
    parent = Path(output).resolve() / "training_data"
    parent.mkdir(parents = True, exist_ok = True)
    number = 0

    for path in parent.iterdir():
        match = re.fullmatch(r"training(\d+)", path.name)
        if (match):
            number = max(number, int(match.group(1)))

    while True:
        number += 1
        folder = parent / f"training{number:02d}"
        try:
            folder.mkdir()
        except FileExistsError:
            continue  # Another process may have claimed this number first.
        (folder / "graphs").mkdir()
        return folder


class TrainingData(gym.Wrapper):
    """Save full-precision completed-episode data while training is running.

    This wrapper records rewards before SB3 Monitor rounds its display values.
    It never changes observations, actions, rewards, or episode end conditions.
    """
    def __init__(self, env, run):
        super().__init__(env)
        self.run = Path(run)
        self.total_steps = 0
        self.episode_count = 0
        self.started = time.monotonic()
        self.reward_terms = {}

        self.fields = [
            "episode", "training_steps", "difficulty", "static_count", "moving_count",
            "scenario_seed", "scenario_generator", "static_route_blockers",
            "moving_route_crossings", "reward", "last_step_reward", "length",
            "outcome", "success", "navigation_time", "path_length",
            "minimum_lidar_range", "initial_distance", "episode_sha256",
            "reward_progress", "reward_time", "reward_proximity", "reward_terminal",
            "wall_seconds",
        ]
        self.stream = (self.run / "episodes.csv").open("x", newline = "")
        self.stream.write("# " + NOTICE + "\n")
        self.writer = csv.DictWriter(self.stream, fieldnames = self.fields)
        self.writer.writeheader()
        self.stream.flush()

        self.scenes = (self.run / "episodes.jsonl").open("x")
        self.scenes.write(json.dumps({"_comment": NOTICE}) + "\n")
        self.scenes.flush()

    def reset(self, *, seed = None, options = None):
        observation, info = self.env.reset(seed = seed, options = options)
        self.episode_return = 0.0
        self.episode_length = 0
        self.reward_terms = {"progress": 0.0, "time": 0.0, "proximity": 0.0, "terminal": 0.0}
        self.description = self.env.episode.to_dict()
        self.scene_hash = fingerprint(self.description)

        # Save the actual scene as well as its seed, so later generator changes
        # do not prevent someone from reconstructing this training episode.
        self.scenes.write(json.dumps({
            "episode": self.episode_count + 1,
            "start_training_steps": self.total_steps,
            "scenario_seed": self.env.scenario_seed,
            "episode_sha256": self.scene_hash,
            "scene": self.description,
        }, allow_nan = False) + "\n")
        self.scenes.flush()
        return observation, info

    def step(self, action):
        observation, reward, terminated, truncated, info = self.env.step(action)
        self.total_steps += 1
        self.episode_length += 1
        self.episode_return += reward
        for name, value in info["reward_terms"].items():
            self.reward_terms[name] += value

        if (terminated or truncated):
            self.episode_count += 1
            scene = self.env.episode
            static_count = 0
            moving_count = 0
            static_blockers = 0
            moving_crossings = 0
            start = np.asarray(scene.start[:2])
            delta = np.subtract(scene.goal, start)

            for obstacle in scene.obstacles:
                if (obstacle.amplitude):
                    moving_count += 1
                    if (abs(delta[0]) > 1e-9):
                        fraction = (obstacle.x - start[0]) / delta[0]
                        route_y = start[1] + fraction * delta[1]
                        if (0 < fraction < 1 and abs(route_y - obstacle.y) < obstacle.amplitude):
                            moving_crossings += 1
                else:
                    static_count += 1
                    offset = np.array([obstacle.x, obstacle.y]) - start
                    fraction = float(np.clip(np.dot(offset, delta) / np.dot(delta, delta), 0, 1))
                    distance = np.linalg.norm(offset - fraction * delta)
                    if (0 < fraction < 1 and distance < obstacle.radius + ROBOT_RADIUS):
                        static_blockers += 1

            if (moving_count):
                difficulty = "static_and_moving"
            elif (static_count == 0):
                difficulty = "empty"
            elif (static_count <= 2):
                difficulty = "sparse_static"
            else:
                difficulty = "dense_static"

            self.writer.writerow({
                "episode": self.episode_count,
                "training_steps": self.total_steps,
                "difficulty": difficulty,
                "static_count": static_count,
                "moving_count": moving_count,
                "scenario_seed": self.env.scenario_seed,
                "scenario_generator": "project_local_route_v1",
                "static_route_blockers": static_blockers,
                "moving_route_crossings": moving_crossings,
                "reward": self.episode_return,
                "last_step_reward": reward,
                "length": self.episode_length,
                "outcome": info["outcome"],
                "success": int(info["is_success"]),
                "navigation_time": info["elapsed_time"],
                "path_length": info["path_length"],
                "minimum_lidar_range": info["minimum_lidar_range"],
                "initial_distance": info["initial_distance"],
                "episode_sha256": self.scene_hash,
                "reward_progress": self.reward_terms["progress"],
                "reward_time": self.reward_terms["time"],
                "reward_proximity": self.reward_terms["proximity"],
                "reward_terminal": self.reward_terms["terminal"],
                "wall_seconds": time.monotonic() - self.started,
            })
            self.stream.flush()  # Completed episodes are readable before training ends.

        return observation, reward, terminated, truncated, info

    def close(self):
        self.stream.close()
        self.scenes.close()
        self.env.close()


def plot_history(run, validations, graphs, window = 50):
    """Generate the original six episode graphs and a validation-success graph.

    Raw values are always read from episodes.csv. The rolling curves are display
    summaries only; the raw episode measurements in the CSV are never smoothed away.
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    with (run / "episodes.csv").open(newline = "") as stream:
        stream.readline()  # Skip the required notice before reading the CSV header.
        rows = list(csv.DictReader(stream))

    graphs.mkdir(parents = True, exist_ok = True)
    prefix = f"{run.parent.name}_{run.name}"
    metrics = {
        "reward": ("Episode Reward", "Reward"),
        "success_rate": ("Success Rate", "Success (%)"),
        "collision_rate": ("Collision Rate", "Collision (%)"),
        "length": ("Episode Length", "Control steps"),
        "navigation_time": ("Navigation Time (successful episodes)", "Seconds"),
        "path_length": ("Path Length (successful episodes)", "Meters"),
    }

    for metric, (title, ylabel) in metrics.items():
        episodes = []
        values = []
        for row in rows:
            episodes.append(int(row["episode"]))
            if (metric == "success_rate"):
                value = 100.0 * int(row["success"])
            elif (metric == "collision_rate"):
                value = 100.0 * (row["outcome"] == "collision")
            elif (metric in ("navigation_time", "path_length") and not int(row["success"])):
                value = np.nan
            else:
                value = float(row[metric])
            values.append(value)

        rolling = []
        for index in range(len(values)):
            recent = np.asarray(values[max(0, index - window + 1):index + 1])
            recent = recent[np.isfinite(recent)]
            rolling.append(float(np.mean(recent)) if len(recent) else np.nan)

        fig, ax = plt.subplots(figsize = (10, 4), layout = "constrained")
        ax.plot(episodes, values, alpha = 0.25, linewidth = 0.8, label = "Individual episodes")
        ax.plot(episodes, rolling, label = f"Rolling average ({window} episodes)")
        ax.set(title = title, xlabel = "Episode number", ylabel = ylabel)
        if (metric in ("success_rate", "collision_rate")):
            ax.set_ylim(-5, 105)
        if (not rows):
            ax.text(0.5, 0.5, "No completed episodes yet", transform = ax.transAxes, ha = "center")
        elif (not np.isfinite(values).any()):
            ax.text(0.5, 0.5, "No successful episodes yet", transform = ax.transAxes, ha = "center")
        ax.legend()
        ax.grid(True, alpha = 0.3)
        fig.savefig(graphs / f"{prefix}_{metric}.png", dpi = 150, metadata = {"Description": NOTICE})
        plt.close(fig)

    steps = []
    successes = []
    for result in validations:
        steps.append(result["steps"])
        successes.append(100 * result["success_rate"])
    fig, ax = plt.subplots(figsize = (10, 4), layout = "constrained")
    ax.plot(steps, successes)
    ax.set(title = "Fixed-suite Validation Success", xlabel = "Training steps", ylabel = "Success (%)", ylim = (-5, 105))
    fig.savefig(graphs / f"{prefix}_validation.png", dpi = 150, metadata = {"Description": NOTICE})
    plt.close(fig)


def train(algorithm, *, steps = 350_000, seed = 0, output = DEFAULT_RESULTS, interval = 5_000,
          environment = EnvConfig(), agent = AgentConfig(), validation_path = None,
          training_run = None):
    """Train a fresh agent while periodically evaluating fixed validation scenes.

    Args:
        algorithm (str): Either sac or td3.
        steps (int): Total number of training steps for this run.
        seed (int): Seed for the agent and training environment.
        output (str or Path): Root containing training_data/ and final_policy/.
        interval (int): Number of training steps between validations.
        environment (EnvConfig): Environment settings used throughout the run.
        agent (AgentConfig): Learning hyperparameters.
        validation_path (Path, optional): Saved validation suite to use.
        training_run (Path, optional): Numbered directory shared by a multi-agent run.

    Returns:
        SAC or TD3: Trained model.
        dict: Paths to published/archived policies, raw data, and graphs.
    """
    # Check the settings before creating an output folder or starting a model.
    if (algorithm not in ALGORITHMS):
        raise ValueError("positive steps/interval and sac/td3 required")

    for count in (steps, interval):
        if (not isinstance(count, int) or count < 1):
            raise ValueError("positive steps/interval and sac/td3 required")

    if (not isinstance(seed, int) or seed < 0):
        raise ValueError("seed must be nonnegative")


    # Load a supplied validation suite, or generate the ten default scenes once.
    # These scenes are reused at every evaluation and do not update the agent.
    # No held-out test suite is read by this training script.
    if (validation_path):
        validation, _ = read_suite(validation_path, "validation")
    else:
        validation = make_suite("validation", range(20000, 20010))

    # Convert the saved descriptions into objects the environment can reset with.
    episodes = []

    for description in validation["episodes"]:
        episodes.append(Episode.from_dict(description))


    # Every invocation receives a numbered session. The CLI passes the same
    # session to both agents when "all" is requested.
    output = Path(output).resolve()
    if (training_run is None):
        training_run = create_training_run(output)
    training_run = Path(training_run).resolve()
    if (training_run.parent != output / "training_data" or not training_run.is_dir()
            or not re.fullmatch(r"training\d+", training_run.name)):
        raise ValueError("training_run must be a numbered directory under output/training_data")

    run = training_run / algorithm / f"seed{seed}"
    if (run.exists()):
        raise FileExistsError(f"use a fresh output directory: {run}")
    run.mkdir(parents = True)
    graphs = training_run / "graphs"
    started = time.monotonic()

    # Seed each source of randomness before creating the learning agent.
    # This allows the same experiment to be repeated from the beginning.
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)

    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)


    # The training environment requests a new randomized scene on each reset.
    # REWARD FUNCTION: defined in environment.py, in NavigationEnv.step().
    # Find its "REWARD FUNCTION" block to change progress, time, proximity,
    # and terminal rewards. This runner collects those rewards; SB3 learns from them.
    nav = NavigationEnv(environment)
    nav.reset(seed = seed)

    # Record exact raw data before the standard SB3 monitor formats its log.
    raw_data = TrainingData(nav, run)
    monitored = Monitor(raw_data, str(run / "episodes.monitor.csv"),
                        info_keywords = ("outcome", "path_length", "minimum_lidar_range"))


    # Save the settings and exact validation scenes with this experiment.
    metadata = {
        "algorithm": algorithm,
        "seed": seed,
        "environment": asdict(environment),
        "agent": asdict(agent),
        "validation_suite": validation,
        "source_sha256": source_hashes(),
        "versions": runtime_versions(),
        "target_steps": steps,
        "interval": interval,
        "training_run": training_run.name,
        "training_data": str(run.relative_to(output)),
    }

    write_json(run / "run.json", metadata)

    # Preserve the source files as well, so later reward or code edits do not
    # erase the implementation used to produce this run's results.
    with zipfile.ZipFile(run / "source.zip", "w") as archive:
        archive.comment = NOTICE.encode()

        for relative_path in metadata["source_sha256"]:
            archive.write(Path(__file__).parent / relative_path, relative_path)


    try:
        # Create one fresh agent. The same model continues learning throughout
        # this process; validation intervals do not create replacement agents.
        model = make_agent(algorithm, monitored, seed, agent)

        best_score = (-np.inf, -np.inf, -np.inf)
        validations = []

        model.set_logger(configure(str(run / "optimizer"), ["csv"]))


        while (model.num_timesteps < steps):
            # Stop the next learning interval at the requested total budget,
            # even when the remaining steps are fewer than a full interval.
            count = min(interval, steps - model.num_timesteps)

            # Keep the same model, replay, and step counter between validation intervals.
            model.learn(count, reset_num_timesteps = False, log_interval = 1)
            metadata["steps"] = int(model.num_timesteps)

            # Flush optimizer statistics even when this interval ended before an
            # episode finished. This keeps short runs and the final updates visible.
            model.logger.record("time/total_timesteps", model.num_timesteps)
            model.logger.record("training/gradient_updates", model._n_updates)
            model.logger.record("training/wall_seconds", time.monotonic() - started)
            model.logger.dump(step = model.num_timesteps)


            # Temporarily evaluate the current policy using deterministic actions.
            # evaluate() uses its own environment and makes no learning updates.
            rows = evaluate(model, episodes, environment)  # Frozen deterministic predictions.
            metrics = summarize(rows)

            validations.append({
                "steps": model.num_timesteps,
                **metrics,
                "navigation_time": metrics["mean_time"],
                "path_length": metrics["mean_path_length"],
                "mean_reward": metrics["mean_return"],
                "gradient_updates": model._n_updates,
                "wall_seconds": time.monotonic() - started,
            })

            # Store individual episode results as JSON and the validation curve as CSV.
            write_json(run / "evaluations" / f"step-{model.num_timesteps:09d}.json",
                       {"metrics": metrics, "episodes": rows})
            write_csv(run / "evaluations.csv", validations)


            # Prefer success, then fewer collisions, then a higher return.
            # Tuple comparison checks these criteria in that order.
            score = (metrics["success_rate"], -metrics["collision_rate"], metrics["mean_return"])

            if (score > best_score):
                best_score = score

                export_policy(model, run / "policies/best",
                              {**metadata, "selection": "validation", "metrics": metrics})


            plot_history(run, validations, graphs)

            print(f"{algorithm} seed={seed} steps={model.num_timesteps}/{steps} "
                  f"validation={metrics['success_rate']:.3f}", flush = True)


        # The final policy is the model at the end of the training budget.
        # It may differ from the policy selected as best during validation.
        final_metadata = {**metadata, "selection": "final training step"}
        export_policy(model, run / "policies/final", final_metadata)

        # Only a completed run replaces the public final policy. The per-run copy
        # remains available for comparing earlier experiments or different seeds.
        published = final_policy_path(algorithm, output)
        export_policy(model, published, final_metadata)

        write_json(run / "status.json", {"status": "complete", "steps": model.num_timesteps})

        return model, {
            "final": published,
            "best": run / "policies/best",
            "archived_final": run / "policies/final",
            "data": run,
            "graphs": graphs,
        }

    except KeyboardInterrupt:
        # Mark the run as interrupted; this does not save resumable training state.
        write_json(run / "status.json", {"status": "interrupted"})
        raise

    finally:
        # Close the environment even when training raises an error or is interrupted.
        monitored.close()

        # Add the required notice to the log files written by SB3.
        monitor_path = run / "episodes.monitor.csv"

        if (monitor_path.exists()):
            lines = monitor_path.read_text().splitlines()

            if (lines and lines[0].startswith("#")):
                header = json.loads(lines[0][1:])
                lines[0] = "#" + json.dumps({"_comment": NOTICE, **header})
                monitor_path.write_text("\n".join(lines) + "\n")

        progress = run / "optimizer/progress.csv"

        if (progress.exists()):
            progress.write_text("# " + NOTICE + "\n" + progress.read_text())


def main():
    """Read the run settings and train the requested agent or both agents."""
    parser = argparse.ArgumentParser(description = __doc__)

    # The positional argument selects the algorithm; the optional arguments
    # control this run's budget, random seed, outputs, and validation schedule.
    parser.add_argument("agent", choices = ["sac", "td3", "all"])
    parser.add_argument("--steps", type = int, default = 350_000, help = "training steps per fresh agent")
    parser.add_argument("--seed", type = int, default = 0)
    parser.add_argument("--output", type = Path, default = DEFAULT_RESULTS, help = "results root directory")
    parser.add_argument("--interval", type = int, default = 5000, help = "validation interval in training steps")
    parser.add_argument("--validation", type = Path)

    args = parser.parse_args()


    # "all" runs SAC and then TD3, each with its own fresh model and output folder.
    if (args.agent == "all"):
        algorithms = ["sac", "td3"]
    else:
        algorithms = [args.agent]

    training_run = create_training_run(args.output)

    for name in algorithms:
        _, paths = train(name, steps = args.steps, seed = args.seed, output = args.output,
                         interval = args.interval, validation_path = args.validation,
                         training_run = training_run)

        # Print the exported policy locations for playback or final comparison.
        printable_paths = {}

        for label, path in paths.items():
            printable_paths[label] = str(path)

        print(printable_paths)


if __name__ == '__main__':
    main()
