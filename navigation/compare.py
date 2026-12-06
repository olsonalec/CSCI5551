"""Evaluate frozen controllers on identical episodes and report their results."""
import argparse
import csv
from collections import defaultdict
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path

import numpy as np

from agents import DWA, load_policy
from environment import EnvConfig, NavigationEnv
from episodes import assert_disjoint, read_suite, write_json, fingerprint


def evaluate(policy, episodes, config = EnvConfig()):
    """Run a frozen controller on each supplied episode without learning.

    Args:
        policy (object): Controller with a predict method, including DWA.
        episodes (list): Episode objects to evaluate in their supplied order.
        config (EnvConfig): Environment settings shared by all controllers.

    Returns:
        list: One dictionary of measurements for each completed episode.
    """
    env = NavigationEnv(config, split = "validation")
    rows = []
    try:
        for index, episode in enumerate(episodes):
            observation, _ = env.reset(options = {"episode": episode})
            total_reward = 0.0
            while True:
                action, _ = policy.predict(observation, deterministic = True)
                observation, reward, terminated, truncated, info = env.step(action)
                total_reward += reward
                if (terminated or truncated):
                    break

            # A failed trip contributes zero to success-weighted directness.
            if (info["is_success"]):
                path_length = max(info["path_length"], 1e-9)
                directness = min(1.0, info["initial_distance"] / path_length)
            else:
                directness = 0.0
            rows.append({
                "episode": index,
                "episode_sha256": fingerprint(episode.to_dict()),
                "outcome": info["outcome"],
                "return": total_reward,
                "path_length": info["path_length"],
                "time": info["elapsed_time"],
                "minimum_lidar_range": info["minimum_lidar_range"],
                "success_weighted_directness": directness,
            })
    finally:
        env.close()
    return rows


def summarize(rows):
    """Calculate outcome rates and average measurements for one controller.

    Args:
        rows (list): Per-episode measurements returned by evaluate.

    Returns:
        dict: Outcome rates, all-trip means, and success-only time/path means.
    """
    if (not rows):
        raise ValueError("cannot summarize an empty evaluation")

    successes = []
    for row in rows:
        if (row["outcome"] == "success"):
            successes.append(row)

    metrics = {}
    for outcome in ("success", "collision", "timeout"):
        count = 0
        for row in rows:
            if (row["outcome"] == outcome):
                count += 1
        metrics[f"{outcome}_rate"] = count / len(rows)

    for key in ("return", "path_length", "time", "minimum_lidar_range", "success_weighted_directness"):
        values = []
        for row in rows:
            values.append(row[key])
        metrics[f"mean_{key}"] = float(np.mean(values))

    if (successes):
        success_times = []
        success_paths = []
        for row in successes:
            success_times.append(row["time"])
            success_paths.append(row["path_length"])
        metrics["mean_success_time"] = float(np.mean(success_times))
        metrics["mean_success_path_length"] = float(np.mean(success_paths))
    else:
        metrics["mean_success_time"] = None
        metrics["mean_success_path_length"] = None
    return metrics


def write_csv(path, rows):
    """Write dictionaries with a shared header to a CSV file."""
    with Path(path).open("w", newline = "") as stream:
        writer = csv.DictWriter(stream, fieldnames = list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def compare(policies, suite_path, output):
    """Evaluate the chosen exports and DWA on the same held-out scenes.

    Args:
        policies (dict): Display labels mapped to export directories or 'dwa'.
        suite_path (str or Path): Saved test suite.
        output (str or Path): New directory where reports will be saved.

    Returns:
        dict: Metrics grouped by algorithm, including variation across seeds.
    """
    if (not policies or list(policies.values()).count("dwa") > 1):
        raise ValueError("provide policies and at most one deterministic DWA baseline")
    suite, episodes = read_suite(suite_path, "test")
    output = Path(output)
    if (output.exists()):
        raise FileExistsError(output)

    loaded = {}
    configs = []
    validation_sets = []
    identities = set()
    for label, path in policies.items():
        if (path == "dwa"):
            continue
        model, spec = load_policy(path)
        identity = (spec["algorithm"], spec["seed"])
        if (identity in identities):
            raise ValueError("choose one policy per algorithm/seed; best and final are not independent seeds")
        identities.add(identity)
        configs.append(spec["environment"])
        validation_sets.append(spec["validation_suite"])
        loaded[label] = (model, spec)

    # All methods need the same task settings and a test suite separate from validation.
    if (configs):
        for settings in configs:
            if (settings != configs[0]):
                raise ValueError("all policies must use identical environments")
        config = EnvConfig(**configs[0])
    else:
        config = EnvConfig()
    for validation in validation_sets:
        assert_disjoint(validation, suite)

    output.mkdir(parents = True)
    write_json(output / "suite.json", suite)
    per_policy = []
    per_episode = []
    groups = defaultdict(list)
    provenance = {}
    for label, path in policies.items():
        if (path == "dwa"):
            model = DWA(config)
            spec = {"algorithm": "dwa", "seed": None, "steps": 0}
        else:
            model, spec = loaded[label]
        rows = evaluate(model, episodes, config)
        metrics = summarize(rows)
        per_policy.append({"label": label, "algorithm": spec["algorithm"],
                           "seed": spec["seed"], "training_steps": spec["steps"], **metrics})
        for row in rows:
            per_episode.append({"label": label, **row})
        groups[spec["algorithm"]].append(metrics)
        provenance[label] = {
            "path": str(path),
            "policy_sha256": spec.get("policy_sha256"),
            "steps": spec["steps"],
            "seed": spec["seed"],
            "training_source_sha256": spec.get("source_sha256"),
            "training_versions": spec.get("versions"),
            "agent": spec.get("agent"),
        }

    # First summarize each trained policy, then measure variation across training seeds.
    aggregate = {}
    for algorithm, results in groups.items():
        algorithm_metrics = {"runs": len(results)}
        for key in results[0]:
            values = []
            for metrics in results:
                if (metrics[key] is not None):
                    values.append(metrics[key])
            if (not values):
                continue
            if (len(values) > 1):
                seed_sd = float(np.std(values, ddof = 1))
            else:
                seed_sd = None
            algorithm_metrics[key] = {"mean": float(np.mean(values)), "seed_sd": seed_sd}
        aggregate[algorithm] = algorithm_metrics

    write_csv(output / "per_episode.csv", per_episode)
    write_csv(output / "per_policy.csv", per_policy)
    root = Path(__file__).parent
    source_hashes = {}
    for path in [*root.glob("*.py"), *root.glob("assets/*.xml")]:
        source_hashes[str(path.relative_to(root))] = sha256(path.read_bytes()).hexdigest()
    write_json(output / "summary.json", {
        "environment": asdict(config),
        "results": aggregate,
        "policies": provenance,
        "suite_sha256": fingerprint(suite),
        "evaluation_source_sha256": source_hashes,
    })
    write_reports(output, suite, aggregate, per_episode)
    return aggregate


def write_episode_report(path, seeds, rows):
    """Show paired results in suite order and collect disagreements and collisions."""
    outcomes = {"success": "Success", "collision": "Collision", "timeout": "Timeout"}
    labels = list(dict.fromkeys(row["label"] for row in rows))
    display = {label: label.replace("|", r"\|") for label in labels}
    paired = {(row["episode"], row["label"]): row for row in rows}
    expected = {(index, label) for index in range(len(seeds)) for label in labels}
    if len(paired) != len(rows) or paired.keys() != expected:
        raise ValueError("expected one result per episode and controller")

    lines = [
        "# Episode-by-episode comparison", "",
        f"Each controller ran the same **{len(seeds)} held-out episodes**. "
        "Episode numbers are zero-based indices into `suite.json`.", "",
        "## Collision index", "",
    ]
    for label in labels:
        collisions = [str(index) for index in range(len(seeds))
                      if paired[index, label]["outcome"] == "collision"]
        indices = ", ".join(collisions) if collisions else "None"
        lines.append(f"- **{display[label]}** ({len(collisions)}) · {indices}")

    differences = []
    detail = []
    for index, seed in enumerate(seeds):
        cells = []
        by_outcome = defaultdict(list)
        for label in labels:
            row = paired[index, label]
            outcome = row["outcome"]
            by_outcome[outcome].append(display[label])
            cells.append(f"**{outcomes[outcome]}** · {row['time']:.1f} s · {row['path_length']:.2f} m")
        detail.append(f"| {index} | {seed} | " + " | ".join(cells) + " |")
        if len(by_outcome) > 1:
            groups = [", ".join(by_outcome[outcome]) if by_outcome[outcome] else "—"
                      for outcome in outcomes]
            differences.append(f"| {index} | " + " | ".join(groups) + " |")

    lines += ["", f"## Different outcomes ({len(differences)} episodes)", ""]
    if differences:
        lines += ["| Episode | Reached goal | Collided | Timed out |",
                  "|---:|---|---|---|", *differences]
    else:
        lines.append("All controllers had the same outcome on each episode.")
    lines += [
        "", "## All episodes", "",
        "Each cell shows the outcome, elapsed time, and distance traveled up to that outcome.", "",
        "| Episode | Suite seed | " + " | ".join(display.values()) + " |",
        "|---:|---:|" + "---|" * len(labels),
        *detail,
    ]
    path.write_text("\n".join(lines) + "\n", encoding = "utf-8")


def write_reports(output, suite, aggregate, per_episode):
    """Write the human-readable summary, plots, and paired episode report."""
    episode_count = len(suite["episodes"])
    seeds = suite.get("seeds")
    if not isinstance(seeds, list) or len(seeds) != episode_count:
        seeds = ["—"] * episode_count
    write_episode_report(output / "episodes.md", seeds, per_episode)

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    # Plot outcome rates with error bars across independent training seeds.
    fig, axes = plt.subplots(1, 3, figsize = (12, 4), layout = "constrained")
    for ax, metric in zip(axes, ("success_rate", "collision_rate", "timeout_rate")):
        names = list(aggregate)
        means = []
        errors = []
        for name in names:
            means.append(aggregate[name][metric]["mean"])
            errors.append(aggregate[name][metric]["seed_sd"] or 0)
        ax.bar(names, means, yerr = errors, capsize = 4)
        ax.set(title = metric.replace("_", " "), ylim = (0, 1.05))
    fig.suptitle(f"{episode_count} held-out episodes per controller · error bars show training-seed SD")
    fig.savefig(output / "outcomes.png", dpi = 160)
    plt.close(fig)

    # Label undefined success-only statistics rather than plotting them as measured zeros.
    fig, axes = plt.subplots(1, 3, figsize = (12, 4), layout = "constrained")
    for ax, metric in zip(axes, ("mean_success_time", "mean_success_path_length",
                                "mean_success_weighted_directness")):
        names = list(aggregate)
        values = []
        heights = []
        for name in names:
            value = aggregate[name].get(metric, {}).get("mean")
            values.append(value)
            if (value is None):
                heights.append(0.0)
            else:
                heights.append(value)
        ax.bar(range(len(names)), heights)
        ax.set_xticks(range(len(names)), names)
        if (max(heights) > 0):
            top = max(heights) * 1.2
        else:
            top = 1.0
        ax.set_ylim(0, top)
        for index, value in enumerate(values):
            if (value is None):
                label = "N/A"
            else:
                label = f"{value:.3f}"
            ax.text(index, heights[index] + top * 0.025, label, ha = "center")
        titles = {"mean_success_time": "success time (s)",
                  "mean_success_path_length": "success path length (m)",
                  "mean_success_weighted_directness": "success weighted directness"}
        ax.set_title(titles[metric], fontsize = 10)
    fig.suptitle("Time and path on successes · directness counts failures as zero")
    fig.savefig(output / "navigation.png", dpi = 160)
    plt.close(fig)

    lines = [
        "# Frozen policy comparison", "",
        f"Each controller ran **{episode_count} held-out test episodes**. "
        f"The comparison includes **{len(per_episode)} controller-episode trials**.", "",
        "[Episode-by-episode results and collision index](episodes.md) · "
        "[Outcome rates plot](outcomes.png) · [Navigation metrics plot](navigation.png)", "",
        "| Method | Controllers | Trials | Success | Collision | Timeout | "
        "Mean successful time (s) | Mean successful path (m) | Success-weighted directness |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, metrics in aggregate.items():
        trials = metrics["runs"] * episode_count
        cells = [name, str(metrics["runs"]), str(trials)]
        for outcome in ("success", "collision", "timeout"):
            rate = metrics[f"{outcome}_rate"]["mean"]
            cells.append(f"{round(rate * trials)} ({rate:.1%})")
        for metric in ("mean_success_time", "mean_success_path_length", "mean_success_weighted_directness"):
            value = metrics.get(metric, {}).get("mean")
            cells.append(f"{value:.2f}" if value is not None else "—")
        lines.append("| " + " | ".join(cells) + " |")
    lines += [
        "", "Time and path means use successful episodes. Success-weighted directness is the "
        "straight-line distance divided by distance traveled on successes, with zero for failures.",
        "Error bars in the outcome plot show standard deviation across independently trained seeds.",
    ]
    (output / "report.md").write_text("\n".join(lines) + "\n", encoding = "utf-8")


def main():
    """Read labeled policy paths and write the final comparison."""
    parser = argparse.ArgumentParser(description = __doc__)
    parser.add_argument("--suite", type = Path, required = True)
    parser.add_argument("--output", type = Path, required = True)
    parser.add_argument("--policies", nargs = "+", required = True, help = "label=directory ... dwa=dwa")
    args = parser.parse_args()

    policies = {}
    for entry in args.policies:
        pair = entry.split("=", 1)
        if (len(pair) != 2 or not pair[0] or pair[0] in policies):
            parser.error("use unique label=directory entries")
        policies[pair[0]] = pair[1]
    print(compare(policies, args.suite, args.output))


if __name__ == '__main__':
    main()
