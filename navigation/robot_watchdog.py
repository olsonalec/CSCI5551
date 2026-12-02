"""Run on the ROS Kinetic robot with Python 2.7 and stop expired commands.

Only this node should publish /cmd_vel while the laptop controls the robot.
"""
from __future__ import print_function
import math
import threading
import time


def monotonic():
    """Return monotonic wall time, including on Kinetic's Python 2.7 runtime."""
    if (hasattr(time, "monotonic")):
        return time.monotonic()

    # Python 2.7 needs Linux's CLOCK_MONOTONIC through ctypes.
    import ctypes
    class Timespec(ctypes.Structure):
        _fields_ = [("seconds", ctypes.c_long), ("nanoseconds", ctypes.c_long)]

    result = Timespec()
    clock_result = ctypes.CDLL("librt.so.1", use_errno = True).clock_gettime(1, ctypes.byref(result))
    if (clock_result != 0):
        raise RuntimeError("CLOCK_MONOTONIC unavailable")
    return result.seconds + result.nanoseconds * 1e-9


def valid_command(v, w, age):
    """Check command values, trial speed limits, and source timestamp age.

    Args:
        v (float): Requested forward velocity in m/s.
        w (float): Requested yaw rate in rad/s.
        age (float): Difference between robot ROS time and the command stamp.

    Returns:
        bool: Whether the command is within the limits shared with robot.py.
    """
    for value in (v, w, age):
        if (math.isnan(value) or math.isinf(value)):
            return False
    return abs(v) <= 0.100001 and abs(w) <= 0.800001 and -0.05 <= age <= 0.5


def main():
    """Forward valid commands at 20 Hz and stop when their arrival expires."""
    import rospy
    from geometry_msgs.msg import Twist, TwistStamped

    rospy.init_node("codex_command_watchdog")
    publisher = rospy.Publisher("/cmd_vel", Twist, queue_size = 1)
    lock = threading.Lock()
    state = {"last": float("-inf"), "command": Twist()}

    def receive(message):
        """Save a valid stamped command, or replace an invalid command with zero."""
        v = message.twist.linear.x
        w = message.twist.angular.z
        age = (rospy.Time.now() - message.header.stamp).to_sec()
        stop = v == 0.0 and w == 0.0
        with lock:
            if (stop or valid_command(v, w, age)):
                command = Twist()
                command.linear.x = v
                command.angular.z = w
                state.update(last = monotonic(), command = command)
            else:
                state.update(last = float("-inf"), command = Twist())

    def stop():
        """Send zero when ROS shuts this node down."""
        publisher.publish(Twist())

    rospy.Subscriber("/codex/cmd_vel", TwistStamped, receive, queue_size = 1)
    rospy.on_shutdown(stop)
    try:
        while (not rospy.is_shutdown()):
            with lock:
                if (monotonic() - state["last"] <= 0.6):
                    command = state["command"]
                else:
                    command = Twist()
                publisher.publish(command)
            time.sleep(0.05)  # Wall time keeps the watchdog working if ROS time pauses.
    finally:
        publisher.publish(Twist())


if __name__ == '__main__':
    main()
