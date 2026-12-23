from glob import glob
import os
from setuptools import find_packages, setup

package_name = "px4_ros2_security"

setup(
    name=package_name,
    version="1.0.0",
    packages=find_packages(exclude=["tests"]),
    data_files=[
        ("share/ament_index/resource_index/packages", ["resource/" + package_name]),
        ("share/" + package_name, ["package.xml"]),
        (os.path.join("share", package_name, "launch"), glob("launch/*.launch.py")),
        (os.path.join("share", package_name, "config"), glob("config/*.yaml")),
    ],
    install_requires=["setuptools"],
    zip_safe=True,
    maintainer="Zhan Shengping, Yu Tong, Li Haodong",
    maintainer_email="team@workshop-uav.edu",
    description="MAVLink v2 signing bridge and 3-state safety controller for PX4 + ROS 2 Jazzy",
    license="MIT",
    entry_points={
        "console_scripts": [
            "signing_bridge = px4_ros2_security.signing_bridge_node:main",
            "safety_state_machine = px4_ros2_security.safety_state_machine_node:main",
            "gcs_attack_injector = px4_ros2_security.gcs_attack_injector:main",
        ],
    },
)
