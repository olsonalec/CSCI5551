"""Describe episodes, generate random scenes, and save evaluation scenes."""
import argparse
import json
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path


import numpy as np


NOTICE = "THIS FILE WAS MADE BY A CODEX AGENT AND MAY CONTAIN CODE WRITTEN BY AI"

# Use a conservative footprint when checking whether the robot can fit in a scene.
ROBOT_RADIUS = 0.125

# Each split has its own random namespace. The same integer seed produces a
# different scene in training, validation, and testing.
SPLITS = {"train": 11, "validation": 23, "test": 37}


# Each entry gives the probability and the minimum/maximum obstacle counts.
# (probability, minimum static, maximum static, minimum moving, maximum moving)
# Change these entries to adjust the training distribution for a new experiment.
DIFFICULTIES = (
    (0.10, 0, 0, 0, 0),
    (0.10, 1, 2, 0, 0),
    (0.15, 3, 6, 0, 0),
    (0.65, 2, 6, 1, 2),
)


def write_json(path, value):
    """Save a dictionary as JSON with the required file notice.

    Args:
        path (str or Path): Location where the JSON file will be saved.
        value (dict): Information to write to the file.
    """
    path = Path(path)
    path.parent.mkdir(parents = True, exist_ok = True)

    # JSON does not support ordinary comments, so the notice is a named member.
    contents = {"_comment": NOTICE, **value}

    text = json.dumps(contents, indent = 2, allow_nan = False)
    path.write_text(text + "\n")


def fingerprint(value):
    """Return a repeatable hash that can be used to compare scene descriptions."""
    # Sorting dictionary keys makes the hash depend on their values rather than
    # the order in which the keys were added.
    text = json.dumps(value, sort_keys = True, allow_nan = False)

    return sha256(text.encode()).hexdigest()


def episode_rng(seed, split):
    """Create a random generator for one seed and dataset split.

    Args:
        seed (int): Nonnegative seed used to reproduce a scene.
        split (str): Training, validation, or test namespace.

    Returns:
        Generator: NumPy random generator for this seed and split.
    """
    if (split not in SPLITS or not isinstance(seed, (int, np.integer)) or seed < 0):
        raise ValueError("use a nonnegative integer seed and train/validation/test split")

    seed_sequence = np.random.SeedSequence([SPLITS[split], int(seed)])

    return np.random.default_rng(seed_sequence)


@dataclass(frozen = True)
class Obstacle:
    """A circular obstacle; a nonzero amplitude makes it move along the y axis."""
    # x/y describe the center of motion. Radius and amplitude are in meters;
    # period is in seconds, and phase is in radians.
    x: float
    y: float
    radius: float = 0.20
    amplitude: float = 0.0
    period: float = 12.0
    phase: float = 0.0

    def position(self, time):
        """Return the obstacle's x/y position at the given simulation time."""
        # Zero amplitude leaves the obstacle stationary. Otherwise its y position
        # oscillates above and below its center according to this sine wave.
        angle = 2 * np.pi * time / self.period + self.phase
        curr_y = self.y + self.amplitude * np.sin(angle)

        return np.array([self.x, curr_y])


@dataclass(frozen = True)
class Episode:
    """Starting pose, goal, obstacles, and room size for one navigation attempt."""
    # All coordinates use the world frame. Start includes yaw; goal is x/y only.
    # A room_half of 3.0 creates a 6 m by 6 m room centered at the origin.
    start: tuple[float, float, float]
    goal: tuple[float, float]
    obstacles: tuple[Obstacle, ...] = ()
    room_half: float = 3.0

    def validate(self):
        """Check the geometry and return this episode if all checks pass.

        The entire area swept by a moving obstacle is reserved. This keeps
        endpoints clear and leaves space for the robot to pass between objects.
        """
        # Validate the description before any simulator needs to load this scene.
        if (len(self.start) != 3 or len(self.goal) != 2):
            raise ValueError("start is (x,y,yaw); goal is (x,y)")

        coordinates = [*self.start, *self.goal, self.room_half]
        if (not np.isfinite(coordinates).all() or self.room_half < 1):
            raise ValueError("finite coordinates and room_half >= 1 required")

        # Check the start and goal against the walls and each other.
        for point in (self.start[:2], self.goal):
            furthest_axis = max(abs(point[0]), abs(point[1]))
            if (furthest_axis >= self.room_half - ROBOT_RADIUS - 0.05):
                raise ValueError("start/goal too close to wall")

        distance = np.linalg.norm(np.subtract(self.start[:2], self.goal))
        if (distance < 0.25):
            raise ValueError("start and goal must be separated by >= .25 m")

        for index, obstacle in enumerate(self.obstacles):

            # First reject invalid sizes, motion periods, or nonfinite coordinates.
            values = list(asdict(obstacle).values())

            if (not np.isfinite(values).all() or obstacle.radius <= 0
                    or obstacle.amplitude < 0 or obstacle.period <= 0):
                raise ValueError("invalid obstacle geometry or motion")

            # Include the whole motion envelope, rather than only the t=0 position.
            envelope = obstacle.radius + obstacle.amplitude
            furthest_axis = max(abs(obstacle.x), abs(obstacle.y))

            if (furthest_axis + envelope + 2 * ROBOT_RADIUS + 0.05 >= self.room_half):
                raise ValueError("obstacle swept envelope leaves no wall detour")

            # Neither endpoint should be inside an obstacle's reserved motion area.
            for point in (self.start[:2], self.goal):
                distance = np.linalg.norm(np.subtract(point, [obstacle.x, obstacle.y]))

                if (distance <= envelope + ROBOT_RADIUS + 0.05):
                    raise ValueError("start/goal intersects inflated swept envelope")


            # Compare only earlier obstacles so each pair is checked once.
            # The gap includes room for the robot diameter and an extra margin.
            for other in self.obstacles[:index]:
                distance = np.linalg.norm([obstacle.x - other.x, obstacle.y - other.y])
                gap = distance - envelope - other.radius - other.amplitude

                if (gap < 2 * ROBOT_RADIUS + 0.10):
                    raise ValueError("swept obstacle envelopes need a robot-width detour")


        return self

    def to_dict(self):
        """Return a dictionary that can be written to JSON."""
        return asdict(self)

    @classmethod
    def from_dict(cls, value):
        """Rebuild and validate an episode from its saved dictionary."""
        # Recreate obstacle objects before assembling the full episode object.
        obstacles = []

        for description in value.get("obstacles", []):
            obstacles.append(Obstacle(**description))

        episode = cls(
            tuple(value["start"]),
            tuple(value["goal"]),
            tuple(obstacles),
            value.get("room_half", 3.0),
        )

        return episode.validate()


def sample_episode(seed, split = "train", *, static_count = None,
                   moving_count = None, room_half = 3.0):
    """Generate a scene with random endpoints and route-relevant obstacles.

    Args:
        seed (int): Seed used to reproduce the scene.
        split (str): Dataset namespace. Defaults to training.
        static_count (int, optional): Number of static obstacles.
        moving_count (int, optional): Number of moving obstacles.
        room_half (float): Distance from the room center to each wall.

    Returns:
        Episode: A valid randomized scene.

    Supply both counts to choose the obstacle numbers yourself. Otherwise the
    difficulty mixture chooses them. Movers cross the direct route with timing
    based on a hypothetical 0.15 m/s trip; the controller does not see this timing.
    """
    # This generator only builds a scene description. It does not run physics,
    # calculate rewards, or update a policy.
    rng = episode_rng(seed, split)

    # Both counts must be supplied together for an explicitly chosen difficulty.
    if ((static_count is None) != (moving_count is None)):
        raise ValueError("provide both obstacle counts, or neither")


    # Otherwise choose a difficulty using its probability, then sample the number
    # of statics and movers within that difficulty's inclusive count ranges.
    if (static_count is None):
        probabilities = []

        for difficulty in DIFFICULTIES:
            probabilities.append(difficulty[0])

        difficulty_index = int(rng.choice(len(DIFFICULTIES), p = probabilities))
        difficulty = DIFFICULTIES[difficulty_index]
        static_count = int(rng.integers(difficulty[1], difficulty[2] + 1))
        moving_count = int(rng.integers(difficulty[3], difficulty[4] + 1))


    # Keep placement requests within the limits supported by this sampler.
    for count in (static_count, moving_count):
        if (not isinstance(count, int) or count < 0):
            raise ValueError("counts must be nonnegative integers, total <= 8; room_half >= 2")

    if (static_count + moving_count > 8 or not np.isfinite(room_half) or room_half < 2):
        raise ValueError("counts must be nonnegative integers, total <= 8; room_half >= 2")


    # Route anchors are positions reserved for one static blocker (if requested)
    # and every moving obstacle. Additional static obstacles are placed afterward.
    anchors = int(static_count > 0) + moving_count

    for _ in range(500):  # Restart placement if a complete scene cannot be built.

        # Draw endpoints inside the room, with a half-meter margin from its walls.
        start = rng.uniform(-room_half + 0.5, room_half - 0.5, 2)
        goal = rng.uniform(-room_half + 0.5, room_half - 0.5, 2)

        delta = goal - start
        length = float(np.linalg.norm(delta))

        # The route needs space for its anchors. Movers travel along y, so a
        # sufficiently horizontal route lets them cross rather than follow it.
        if (length < max(1.5, 1.5 * anchors)
                or (moving_count and abs(delta[0]) / length < 0.65)):
            continue


        # This unit vector points perpendicular to the direct start-to-goal line.
        # It is later used to spread static obstacles into possible detour areas.
        normal = np.array([-delta[1], delta[0]]) / length

        obstacles = []
        types = []

        if (static_count):
            types.append(False)  # Put one static blocker on the direct route.

        types += [True] * moving_count

        # Shuffle which route anchors get statics or movers to vary the layouts.
        rng.shuffle(types)

        # Fractions locate anchors along the route: 0 is the start and 1 the goal.
        if (anchors > 1):
            fractions = np.linspace(0.22, 0.78, anchors)
        else:
            fractions = [0.5] * anchors

        failed = False

        for fraction, moving in zip(fractions, types):
            point = start + fraction * delta
            radius = float(rng.uniform(0.15, 0.28))

            if (moving):
                amplitude = 0.25

                # Set the mover's phase so it crosses its anchor around the time
                # a hypothetical straight-line trip at 0.15 m/s would arrive.
                # This sets up an interaction; it does not control the real policy.
                phase = float(-2 * np.pi * (fraction * length / 0.15) / 12)
            else:
                amplitude = 0.0
                phase = 0.0

            obstacle = Obstacle(float(point[0]), float(point[1]), radius, amplitude, 12.0, phase)

            # Check each candidate against the obstacles already placed.
            try:
                candidate = Episode((*start, 0.0), tuple(goal), tuple([*obstacles, obstacle]), room_half)
                candidate.validate()
            except ValueError:
                failed = True
                break

            # Only accept the obstacle after its geometry passes validation.
            obstacles.append(obstacle)


        if (failed):
            continue


        # Add the remaining statics near the route or elsewhere in the room.
        for _ in range(static_count - int(static_count > 0)):

            for _ in range(300):
                # Most candidates lie near the route; the others provide room-wide
                # variety. Random draws stay in this order to preserve seed behavior.
                if (rng.random() < 0.8):
                    point = start + rng.uniform(0.1, 0.9) * delta + normal * rng.uniform(-1.4, 1.4)
                else:
                    point = rng.uniform(-room_half + 0.6, room_half - 0.6, 2)

                obstacle = Obstacle(float(point[0]), float(point[1]), float(rng.uniform(0.15, 0.28)))

                try:
                    candidate = Episode((*start, 0.0), tuple(goal), tuple([*obstacles, obstacle]), room_half)
                    candidate.validate()
                except ValueError:
                    continue

                obstacles.append(obstacle)
                break

            else:
                # The inner loop found no valid placement. Start a new full scene.
                failed = True
                break


        if (not failed):
            # Randomize the robot's initial heading only after the layout is valid.
            start_pose = (float(start[0]), float(start[1]), float(rng.uniform(-np.pi, np.pi)))
            goal_position = (float(goal[0]), float(goal[1]))

            episode = Episode(start_pose, goal_position, tuple(obstacles), room_half)

            return episode.validate()

    # Bounded attempts prevent impossible geometry requests from looping forever.
    raise RuntimeError("placement failed; reduce counts or enlarge room")


def make_suite(split, seeds):
    """Return a fixed validation/test suite generated from unique seeds."""
    seeds = list(seeds)

    if (split not in ("validation", "test") or not seeds or len(set(seeds)) != len(seeds)):
        raise ValueError("nonempty unique seeds and validation/test split required")

    # Training requests scenes on demand from sample_episode(). A fixed suite
    # instead stores the descriptions now, so evaluations can reuse exact scenes.
    episodes = []

    for seed in seeds:
        episode = sample_episode(seed, split)
        episodes.append(episode.to_dict())

    return {"version": 1, "split": split, "seeds": seeds, "episodes": episodes}


def read_suite(path, expected_split):
    """Load a suite, check its split, and rebuild its episode objects.

    Returns:
        dict: Saved suite metadata and descriptions.
        list: Validated Episode objects in their saved order.
    """
    suite = json.loads(Path(path).read_text())

    # A validation runner must not accidentally load a held-out test suite.
    if (suite.get("version") != 1 or suite.get("split") != expected_split or not suite.get("episodes")):
        raise ValueError(f"expected a nonempty {expected_split} suite, version 1")

    episodes = []
    hashes = set()

    for description in suite["episodes"]:
        episode = Episode.from_dict(description)
        episodes.append(episode)
        hashes.add(fingerprint(episode.to_dict()))

    # Reject duplicate geometry even when the descriptions have different seeds.
    if (len(hashes) != len(episodes)):
        raise ValueError("suite contains duplicate geometry")

    return suite, episodes


def assert_disjoint(first, second):
    """Reject validation and test suites that contain the same scene geometry."""
    first_hashes = set()
    second_hashes = set()

    # Compare geometry rather than trusting split labels or seed numbers alone.
    for description in first["episodes"]:
        episode = Episode.from_dict(description)
        first_hashes.add(fingerprint(episode.to_dict()))

    for description in second["episodes"]:
        episode = Episode.from_dict(description)
        second_hashes.add(fingerprint(episode.to_dict()))

    if (first_hashes & second_hashes):
        raise ValueError("validation and test suites overlap")


def main():
    """Read the command line and save a fixed evaluation suite."""
    parser = argparse.ArgumentParser(description = "Create an immutable evaluation suite")

    parser.add_argument("split", choices = ["validation", "test"])
    parser.add_argument("output", type = Path)
    parser.add_argument("--count", type = int, default = 40)
    parser.add_argument("--seed", type = int, default = 30000)

    args = parser.parse_args()

    # Refuse to overwrite a saved suite so its scenes are not silently replaced.
    if (args.output.exists()):
        parser.error("output already exists")

    # Constructing the suite and writing JSON are separate steps. Importing this
    # module during training does not automatically create a JSON file.
    seeds = range(args.seed, args.seed + args.count)
    suite = make_suite(args.split, seeds)
    write_json(args.output, suite)


if __name__ == '__main__':
    main()
