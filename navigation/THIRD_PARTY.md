# Robot model provenance

The robot subtree is adapted from:

- Hakoniwa Lab, LLC, copyright 2025, MIT license.
- Repository: https://github.com/hakoniwalab/hakoniwa-mujoco-robots
- Commit: `4642f1650324bdeb9faf0bfe89c3d63334681940`
- File: `models/tb3/turtlebot3_burger_world.xml`.
- Retained license: `assets/HAKONIWA_LICENSE.txt`.

The original source notes ROS/ROBOTIS-derived Burger geometry and retains the
ROBOTIS Apache 2.0 license. That full license text is also retained here in
`assets/ROBOTIS_LICENSE.txt`.

The provided adaptation replaces the demonstration world, removes the camera,
adds a LiDAR site, corrects wheel orientation, adds hinge damping, uses a fixed
low-friction caster sphere, and applies collision groups, .002 s timestep,
wheel speed limits, and motor torque limits. This reference retains those choices.
It does not download meshes or depend on the upstream PDU/controller runtime.
The primitive model remains an uncalibrated approximation of the physical robot.
