"""Play a frozen SAC/TD3 policy or DWA, show the simulation, and record an MP4."""
import argparse
import json
import time
from dataclasses import asdict
from pathlib import Path

from agents import DEFAULT_RESULTS, DWA, final_policy_path, load_policy
from environment import EnvConfig, NavigationEnv
from episodes import Episode, NOTICE, sample_episode, write_json


def play(agent, *, policy = None, episode = None, seed = 90000,
         video = "videos/rollout.mp4", gui = True, results = DEFAULT_RESULTS):
    """Run one controller on a development scene and save the recorded rollout.

    Args:
        agent (str): sac, td3, or dwa.
        policy (Path, optional): Override results/final_policy/sac or td3.
        episode (Episode, optional): Scene to use instead of a random scene.
        seed (int): Seed for random development-scene generation.
        video (str or Path): New MP4 filename.
        gui (bool): Whether to display the passive MuJoCo viewer.
        results (Path): Results root containing the final policy folders.

    Returns:
        dict: Measurements and outcome at the end of the rollout.
    """
    if (agent == "dwa"):
        config = EnvConfig()
        controller = DWA(config)
        spec = {"algorithm": "dwa"}
    else:
        policy = Path(policy) if policy else final_policy_path(agent, results)
        controller, spec = load_policy(policy)
        if (spec["algorithm"] != agent):
            raise ValueError("agent argument differs from policy metadata")
        config = EnvConfig(**spec["environment"])

    # Playback uses development scenes; keep held-out test scenes for comparison.
    episode = episode or sample_episode(seed, "train")
    video = Path(video)
    sidecar = video.with_suffix(".json")
    if (video.exists() or sidecar.exists()):
        raise FileExistsError("use a new video filename")
    video.parent.mkdir(parents = True, exist_ok = True)

    import imageio.v2 as imageio
    if (gui):
        render_mode = "human"
    else:
        render_mode = "rgb_array"
    env = NavigationEnv(config, render_mode = render_mode)
    total_reward = 0.0
    try:
        observation, _ = env.reset(options = {"episode": episode})
        with imageio.get_writer(video, fps = 1 / config.control_dt, codec = "libx264",
                                output_params = ["-metadata", "comment=" + NOTICE]) as writer:
            writer.append_data(env.frame())  # Include the starting scene in the video.
            while True:
                started = time.monotonic()
                action, _ = controller.predict(observation, deterministic = True)
                observation, reward, terminated, truncated, info = env.step(action)
                total_reward += reward
                writer.append_data(env.frame())
                if (gui):
                    env.render()
                    if (not env.viewer.is_running()):
                        info["outcome"] = "viewer_closed"
                        break
                    elapsed = time.monotonic() - started
                    time.sleep(max(0.0, config.control_dt - elapsed))
                if (terminated or truncated):
                    break

        if (policy):
            policy_path = str(policy)
        else:
            policy_path = None
        write_json(sidecar, {
            "agent": agent,
            "policy": policy_path,
            "environment": asdict(config),
            "episode": episode.to_dict(),
            "outcome": info["outcome"],
            "return": total_reward,
            "metrics": info,
        })
        return info
    finally:
        env.close()


def main():
    """Read the playback settings and run the selected controller."""
    parser = argparse.ArgumentParser(description = __doc__)
    parser.add_argument("agent", choices = ["sac", "td3", "dwa"])
    parser.add_argument("--policy", type = Path)
    parser.add_argument("--results", type = Path, default = DEFAULT_RESULTS)
    parser.add_argument("--episode", type = Path, help = "JSON containing a single Episode description")
    parser.add_argument("--seed", type = int, default = 90000)
    parser.add_argument("--video", type = Path, default = Path("videos/rollout.mp4"))
    parser.add_argument("--headless", action = "store_true")
    args = parser.parse_args()

    if (args.episode):
        description = json.loads(args.episode.read_text())
        episode = Episode.from_dict(description)
    else:
        episode = None
    info = play(args.agent, policy = args.policy, episode = episode, seed = args.seed,
                video = args.video, gui = not args.headless, results = args.results)
    print(info)


if __name__ == '__main__':
    main()
