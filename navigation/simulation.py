"""MuJoCo robot physics, moving obstacles, collision checks, and LiDAR sensing."""
from pathlib import Path
import xml.etree.ElementTree as ET

import mujoco
import numpy as np

from episodes import Obstacle, ROBOT_RADIUS

WHEEL_RADIUS = 0.033
WHEEL_SEPARATION = 0.160
MAX_LINEAR = 0.22
MAX_ANGULAR = 2.84
MAX_WHEEL = 6.388  # Conservative Burger motor target limit, about 61 RPM.


def wheel_targets(command):
    """Convert a body velocity command into left and right wheel speeds.

    Args:
        command (array): Forward velocity in m/s and yaw rate in rad/s.

    Returns:
        array: Left/right wheel targets in rad/s, scaled together when limited.
    """
    command = np.asarray(command, dtype = float)
    if (command.shape != (2,) or not np.isfinite(command).all()):
        raise ValueError("command must be two finite values: m/s, rad/s")

    v, w = np.clip(command, [-MAX_LINEAR, -MAX_ANGULAR], [MAX_LINEAR, MAX_ANGULAR])
    left_speed = v - w * WHEEL_SEPARATION / 2
    right_speed = v + w * WHEEL_SEPARATION / 2
    wheels = np.array([left_speed, right_speed]) / WHEEL_RADIUS
    scale = max(1.0, np.max(np.abs(wheels)) / MAX_WHEEL)
    return wheels / scale  # Scaling both wheels preserves the requested curvature.


class Simulation:
    """A free-body robot moved by contact forces from two actuated wheels."""
    def __init__(self, obstacles = (), room_half = 3.0):
        if (not np.isfinite(room_half) or room_half <= ROBOT_RADIUS):
            raise ValueError("room_half must be finite and larger than the robot")
        self.obstacles = tuple(obstacles)
        self.room_half = room_half

        # Load the robot, then add this episode's room and obstacles to its XML.
        model_path = Path(__file__).parent / "assets/robot.xml"
        root = ET.parse(str(model_path)).getroot()
        world = root.find("worldbody")
        ET.SubElement(world, "light", pos = "0 0 5", dir = "0 0 -1", directional = "true")
        ET.SubElement(world, "geom", name = "floor", type = "plane", size = "0 0 0.1",
                      group = "2", contype = "2", conaffinity = "1", rgba = "0.8 0.8 0.8 1")

        for axis in (0, 1):
            for sign in (-1, 1):
                position = [0, 0, 0.25]
                position[axis] = sign * (room_half + 0.05)
                size = [room_half + 0.1, room_half + 0.1, 0.25]
                size[axis] = 0.05
                position_text = " ".join(map(str, position))
                size_text = " ".join(map(str, size))
                ET.SubElement(world, "geom", name = f"wall_{axis}_{sign}", type = "box",
                              pos = position_text, size = size_text, group = "0",
                              contype = "2", conaffinity = "1", rgba = "0.4 0.5 0.6 1")

        for index, obstacle in enumerate(self.obstacles):
            values = [obstacle.x, obstacle.y, obstacle.radius,
                      obstacle.amplitude, obstacle.period, obstacle.phase]
            if (not np.isfinite(values).all() or obstacle.radius <= 0
                    or obstacle.period <= 0 or obstacle.amplitude < 0):
                raise ValueError("invalid obstacle geometry or motion")
            attributes = {"name": f"obstacle_{index}", "pos": f"{obstacle.x} {obstacle.y} 0.25"}
            if (obstacle.amplitude):
                attributes["mocap"] = "true"  # Moving obstacles follow prescribed positions.
            body = ET.SubElement(world, "body", **attributes)
            ET.SubElement(body, "geom", type = "cylinder", size = f"{obstacle.radius} 0.25",
                          group = "0", contype = "2", conaffinity = "1", rgba = "0.8 0.3 0.15 1")

        ET.SubElement(world, "site", name = "goal", type = "cylinder", pos = "1 1 0.005",
                      size = "0.20 0.005", rgba = "0.1 0.8 0.2 0.7", group = "0")
        xml = ET.tostring(root, encoding = "unicode")
        self.model = mujoco.MjModel.from_xml_string(xml)
        self.data = mujoco.MjData(self.model)
        self.robot_id = self.model.body("base_footprint").id
        self.lidar_id = self.model.site("lidar").id
        self._ray_groups = np.array([1, 0, 0, 0, 0, 0], dtype = np.uint8)
        self.reset()

    def reset(self, pose = (0.0, 0.0, 0.0), goal = (1.0, 1.0)):
        """Place the robot and goal, settle ground contacts, then start scene time.

        Args:
            pose (tuple): Starting x, y, and yaw.
            goal (tuple): Goal x/y coordinates.
        """
        if (len(pose) != 3 or len(goal) != 2 or not np.isfinite([*pose, *goal]).all()):
            raise ValueError("pose and goal must contain finite coordinates")
        mujoco.mj_resetData(self.model, self.data)
        x, y, yaw = pose
        self.data.qpos[:3] = [x, y, 0.001]
        self.data.qpos[3:7] = [np.cos(yaw / 2), 0, 0, np.sin(yaw / 2)]
        self.model.site_pos[self.model.site("goal").id] = [*goal, 0.005]
        self._move_obstacles(0.0)

        # Hold obstacle phases at zero while the robot settles onto the floor.
        for _ in range(150):
            mujoco.mj_step(self.model, self.data)
        self.data.time = 0.0
        mujoco.mj_forward(self.model, self.data)
        self.last_path_length = 0.0

    def _move_obstacles(self, time):
        """Update the prescribed position of each moving obstacle."""
        for index, obstacle in enumerate(self.obstacles):
            if (obstacle.amplitude):
                body_id = self.model.body(f"obstacle_{index}").id
                mocap_id = self.model.body_mocapid[body_id]
                self.data.mocap_pos[mocap_id] = [*obstacle.position(time), 0.25]

    @property
    def pose(self):
        """Return the base's measured x/y position and yaw."""
        rotation = self.data.xmat[self.robot_id].reshape(3, 3)
        yaw = np.arctan2(rotation[1, 0], rotation[0, 0])
        return np.array([*self.data.xpos[self.robot_id, :2], yaw])

    @property
    def velocity(self):
        """Return forward velocity and yaw rate measured in the robot's frame."""
        spatial = np.zeros(6)
        mujoco.mj_objectVelocity(self.model, self.data, mujoco.mjtObj.mjOBJ_BODY,
                                self.robot_id, spatial, 1)
        return np.array([spatial[3], spatial[2]])

    @property
    def collided(self):
        """Check for contact between a robot geom and an obstacle/wall geom."""
        for contact in self.data.contact:
            groups = self.model.geom_group[[contact.geom1, contact.geom2]]
            if (0 in groups and 1 in groups and contact.dist <= 0):
                return True
        return False

    def step(self, command, duration = 0.2):
        """Hold a command while advancing through the physics substeps.

        Args:
            command (array): Forward velocity and yaw rate.
            duration (float): Simulated seconds to advance.

        Returns:
            bool: Whether a collision occurred at any substep or at the end.
        """
        if (not np.isfinite(duration)):
            raise ValueError("duration must be finite")
        steps = round(duration / self.model.opt.timestep)
        if (steps <= 0 or not np.isclose(steps * self.model.opt.timestep, duration)):
            raise ValueError("duration must be a positive multiple of physics timestep")
        self.data.ctrl[:] = wheel_targets(command)
        collision = False
        self.last_path_length = 0.0

        for _ in range(steps):
            before = self.data.qpos[:2].copy()
            self._move_obstacles(self.data.time)
            mujoco.mj_step(self.model, self.data)
            distance = float(np.linalg.norm(self.data.qpos[:2] - before))
            self.last_path_length += distance
            collision |= self.collided

        # Refresh derived positions for the final contact check and sensor reading.
        self._move_obstacles(self.data.time)
        mujoco.mj_forward(self.model, self.data)
        return collision or self.collided

    def scan(self, beams = 72, max_range = 3.5):
        """Cast an ideal 360-degree planar scan, starting forward and moving CCW.

        Args:
            beams (int): Number of equally spaced rays.
            max_range (float): Maximum returned distance in meters.

        Returns:
            array: One float32 range for each beam.
        """
        if (not isinstance(beams, (int, np.integer)) or beams < 1
                or not np.isfinite(max_range) or max_range <= 0):
            raise ValueError("scan requires positive beam count and range")
        origin = self.data.site_xpos[self.lidar_id].copy()
        yaw = self.pose[2]
        ranges = np.empty(beams, dtype = np.float32)
        geom_id = np.zeros(1, dtype = np.int32)
        angles = yaw + np.arange(beams) * 2 * np.pi / beams
        for index, angle in enumerate(angles):
            ray = np.array([np.cos(angle), np.sin(angle), 0.0])
            distance = mujoco.mj_ray(self.model, self.data, origin, ray,
                                     self._ray_groups, True, -1, geom_id)
            if (distance < 0):
                ranges[index] = max_range  # No object was hit by this ray.
            else:
                ranges[index] = min(distance, max_range)
        return ranges
