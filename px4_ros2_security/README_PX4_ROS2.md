# 子系统 2：PX4 1.18.0 + Gazebo Sim 8.15.0 + ROS 2 Jazzy 部署与演示手册

## 1. 环境前提（直接沿用《阶段报告 1》容器）
- 宿主机：`Arch Linux`（Docker `--network host`）
- 容器镜像：`px4io/px4-sitl-gazebo-ros2`（含 PX4 1.18.0 开发构建、Gazebo Sim 8.15.0、ROS 2 Jazzy、`px4_msgs`）

## 2. 编译安装 ROS 2 功能包

将 `px4_ros2_security/` 拷入容器内的 ROS 2 工作区 `src/`（如 `~/ws_px4/src/px4_ros2_security`）：

```bash
source /opt/ros/jazzy/setup.bash
cd ~/ws_px4
colcon build --packages-select px4_ros2_security --symlink-install
source install/setup.bash
```

## 3. 启动仿真与安全节点（按顺序开 4 个终端）

**终端 1：启动 uXRCE-DDS Agent（对齐《阶段报告 1》）**
```bash
MicroXRCEAgent udp4 -p 8888
```

**终端 2：启动 PX4 SITL + Gazebo X500**
```bash
cd /path/to/PX4-Autopilot
make px4_sitl gz_x500
```
> 提示：若需在宿主机同时打开 QGroundControl 观摩轨迹，沿用《阶段报告 1》已验证的 `127.0.0.1` 回环配置，并仅用 QGC 观察遥测，所有外部航点指令统一由 `signing_bridge`（UDP `14555`）下发。

**终端 3：启动签名网桥与三级安全降级状态机**
```bash
source /opt/ros/jazzy/setup.bash
source ~/ws_px4/install/setup.bash
ros2 launch px4_ros2_security workshop_security.launch.py
```

**终端 4：一键运行用例 3 / 4 / 5 演示脚本**
```bash
# 用例 3：合法航点执行 + 未签名 / 错签 / 原样重放旧帧拦截
ros2 run px4_ros2_security gcs_attack_injector --host 127.0.0.1 --port 14555 --case 3

# 用例 4：5 s 内连续发 ≥3 错签帧 -> Alert 限速 <= 1.5 m/s -> 5 s 无异常恢复 Normal
ros2 run px4_ros2_security gcs_attack_injector --host 127.0.0.1 --port 14555 --case 4

# 用例 5：飞行中段停发 1 Hz 确认满 5 s -> 锁存定高折返 (0, 0) 上方降落上锁（中途恢复发包不解锁）
ros2 run px4_ros2_security gcs_attack_injector --host 127.0.0.1 --port 14555 --case 5
```

## 4. 导出数据与绘制报告对比图

```bash
python3 scripts/analyze_px4_results.py \
  --csv /tmp/px4_security_flight_log.csv \
  --out-png /tmp/px4_security_flight_plot.png
```
