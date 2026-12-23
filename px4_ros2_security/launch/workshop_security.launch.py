"""ROS 2 launch file starting signing_bridge and safety_state_machine together."""

import os
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch_ros.actions import Node


def generate_launch_description():
    pkg_share = get_package_share_directory("px4_ros2_security")
    params_file = os.path.join(pkg_share, "config", "security_params.yaml")

    return LaunchDescription(
        [
            Node(
                package="px4_ros2_security",
                executable="signing_bridge",
                name="signing_bridge",
                parameters=[params_file],
                output="screen",
            ),
            Node(
                package="px4_ros2_security",
                executable="safety_state_machine",
                name="safety_state_machine",
                parameters=[params_file],
                output="screen",
            ),
        ]
    )
