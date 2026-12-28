# UVA-network：无人车间巡检自组网安全与降级控制原型系统

本项目对应课程阶段报告 2《基于安全路由与消息签名的无人车间巡检自组网防御方案》及期末考查任务，围绕第二十届“挑战杯”无人车间巡检项目，在团队前期两套已验证仿真环境（`OMNeT++ 6.2.0 / INET 4.5.4` 与 `PX4 1.18.0 + Gazebo Sim 8.15.0 + ROS 2 Jazzy`）基础上，构建两套解耦、可独立复现的原型子系统及配套软件工程文档。

## 一、目录结构

```text
阶段实验2_项目原型系统/
├── README.md                              # 项目总览、目录说明与部署路线
├── docs/
│   ├── 00_接口与协议规格说明.md           # 冻结版：两套子系统帧格式、话题、状态机与参数表
│   ├── 01_需求分析说明书.md/.pdf          # 配套文档 1（v1.2，含实测边界与验收判据）
│   ├── 02_概要设计说明书.md/.pdf          # 配套文档 2（v1.2，双载体架构与钩子设计）
│   ├── 03_详细设计说明书.md/.pdf          # 配套文档 3（v1.1，字节布局、12 级验签与实测汇总）
│   ├── 04_用户使用手册.md/.pdf            # 配套文档 4（v1.1，自检、控制台、OMNeT++ 与部署手册）
│   ├── 詹笙平_网络层汇报稿.md/.docx/.pdf  # 第 1 棒答辩材料
│   └── 答辩讲稿与5分钟演示清单_于彤_李昊东.md/.pdf  # 第 2、3 棒逐字稿与现场演示流程
├── scripts/
│   ├── build_final_report.py              # 期末考查总结报告 PDF 生成脚本（支持 macOS/Windows 与 --sig-dir / --require-signatures）
│   ├── build_docs_pdf.py                  # 配套工程文档 A4 三线表 PDF 导出脚本（支持 macOS/Windows）
│   ├── build_defense_ppt.py               # 12 页 10 分钟三人接力答辩 PPT 生成脚本
│   └── defense_slides.html                # 自包含 1920×1080 答辩演示稿（Chrome CDP 双画布预检通过）
├── deliverables/                          # 组内协作终稿整理目录（期末考查报告 PDF + 12.29 答辩 PPT/PDF，供组内审阅与嵌入签名）
├── omnetpp_secure_aodv/                   # 子系统 1：OMNeT++ 6.2.0 / INET 4.5.4 工程
│   ├── Makefile                           # opp_makemake / INET 4.5.4 构建脚本
│   ├── package.ned
│   ├── src/
│   │   ├── SimpleHmacSha256.h             # 零外部依赖 RFC 6234/2104 HMAC-SHA256
│   │   ├── SecureAodvPackets.msg          # RREP HMAC 标签、N5 核实请求/回执、1 Hz 探测帧定义
│   │   ├── SecureAodvSerializers.h/.cc    # INET 4.5.4 序列化注册，避免 PcapRecorder 异常
│   │   ├── AodvSecurityGuard.ned/.h/.cc   # INetfilter 钩子：逐跳 RREP HMAC、黑洞拦截与临时屏蔽
│   │   ├── EdgeProbeApp.ned/.h/.cc        # N0↔N5 1 Hz 带认证探测 + 异常序列号 N5 回执核实
│   │   └── SecureManetRouter.ned          # 继承 ManetRouter，挂载原生 Aodv + 安全钩子与探测应用
│   ├── simulations/
│   │   ├── WorkshopCorridor.ned           # 6+1 节点主备双路径拓扑（按 786 m 单跳射程防跨跳直连）
│   │   └── omnetpp.ini                    # 5 组对照场景：基线、用例 1、用例 2a 回执证伪、用例 2b 黑洞对照与防护
│   ├── scripts/
│   │   ├── verify_topology_geometry.py    # 自由空间射程邻接矩阵自检（零外部依赖）
│   │   └── analyze_omnet_results.py       # 解析 .sca/.vec 输出 omnet_summary.json 与对比图
│   ├── run_all_cases.sh                   # 一键编译并运行全部 5 组 Cmdenv 对照实验
│   └── README_OMNET.md                    # OMNeT++ 6.2.0 / INET 4.5.4 操作清单与 Qtenv 录屏指南
├── px4_ros2_security/                     # 子系统 2：PX4 1.18.0 + Gazebo + ROS 2 Jazzy 包
│   ├── package.xml / setup.py / setup.cfg # 标准 ROS 2 ament_python 包
│   ├── config/security_params.yaml        # 统一参数：link_id、密钥、3.0/1.5 m/s、5.0 s 超时
│   ├── px4_ros2_security/
│   │   ├── mavlink_signer.py              # MAVLink v2 13 B 原生签名帧格式 + 紧凑网桥载荷验签与防重放
│   │   ├── safety_logic.py                # 独立于 ROS 2 的三级状态机与定高折返核心逻辑
│   │   ├── signing_bridge_node.py         # ROS 2 签名网桥节点（单一外部入口）
│   │   ├── safety_state_machine_node.py   # ROS 2 飞行状态机节点（Offboard 位置/速度设定点对接 PX4）
│   │   ├── gcs_attack_injector.py         # 一键攻击与断联注入器（用例 3 / 4 / 5）
│   │   └── mock_flight_sim.py             # 无 Gazebo/ROS 2 本地闭环自测（含干净基线与用例 3/4/5）
│   ├── launch/workshop_security.launch.py # ROS 2 一键启动文件
│   ├── scripts/analyze_px4_results.py     # 解析日志 CSV 绘制速度与三维折返轨迹图
│   ├── tests/test_security_core.py        # 9 项自动化单元测试（精确长度、NaN、超时竞态、用例 3/4/5）
│   └── README_PX4_ROS2.md                 # Arch Linux Docker 容器部署与 5 分钟演示流程
└── demo_console/                          # 跨平台实时交互演示台与确定性验证套件（纯 Python 标准库 + 真实本地 UDP）
    ├── live_runtime.py                    # 真实 UDP 网桥线程 + 20 Hz 运动学闭环 + OMNeT++ 结果加载器
    ├── run_demo.py                        # 启动本地 Web 交互控制台（默认 http://127.0.0.1:8088）
    ├── run_verification_suite.py          # 确定性真实 OS UDP 验证套件（5 场景 + 6 边界检查 + 3 张图，原子发布）
    ├── results/                           # 5 份 13 列 CSV、udp_verification_summary.json 与 3 张分析图
    └── static/index.html                  # 走廊俯视轨迹、速度/高度曲线、报文抓包视窗与拓扑结果页
```

**网络层答辩（詹笙平）**：[3 分钟逐字稿与答辩速查](docs/詹笙平_网络层汇报稿.md)　[可编辑 Word](docs/詹笙平_网络层汇报稿.docx)　[打印版 PDF](docs/詹笙平_网络层汇报稿.pdf)

## 二、5 个核心验证用例与对应脚本

| 编号 | 验证用例 | 运行环境 | 一键触发/配置 | 核心通过判据 |
| :--- | :--- | :--- | :--- | :--- |
| 用例 1 | 外部无密伪造 RREP | OMNeT++ / INET | `-c Case1_ExternalSpoofDefense` | 首跳 HMAC 校验失败丢弃（`rrepHmacDropped > 0`），`N0` 主路径路由表不变 |
| 用例 2a | 内部高序列号回执证伪 | OMNeT++ / INET | `-c Case2a_SeqVerifyDisproof` | 持密 `N3` 虚报序列号，经 `N5` 回执证伪（`verifyDisproved ≥ 1`）并拉黑 |
| 用例 2b | 内部黑洞探测切路 | OMNeT++ / INET | `-c Case2b_BlackholeDefense` vs `NoDefense` | `N1` 丢弃业务包后 2 次探测超时屏蔽 `N1`，切 `N3→N4` 恢复连通 |
| 用例 3 | 伪造与重放航点拦截 | PX4/ROS 2 或 `demo_console` | `gcs_attack_injector --case 3` / 页面「演示 3」 | 合法帧执行；错签、未签名及原样重放旧帧全部拒收，目标航点不变 |
| 用例 4 | 异常攻击警戒限速 | PX4/ROS 2 或 `demo_console` | `gcs_attack_injector --case 4` / 页面「演示 4」 | 确认正常时 5 s 内发 ≥3 错签帧，进入 `Alert` 限速 `≤ 1.5 m/s`，5 s 无异常恢复 |
| 用例 5 | 断联锁存折返起点 | PX4/ROS 2 或 `demo_console` | `gcs_attack_injector --case 5` / 页面「演示 5」 | 停发 `1 Hz` 确认满 `5.0 s`，锁存定高折返 `(0,0)` 上方着陆上锁，中途恢复发包不解锁 |

## 三、本机快速自检与现场实时演示台（Mac/Windows 通用）

```bash
# 1. 验证 OMNeT++ 6+1 节点坐标是否严格满足 R = 786 m 射程约束（零跨跳直连）
python3 omnetpp_secure_aodv/scripts/verify_topology_geometry.py

# 2. 运行 PX4/ROS 2 签名网桥与状态机全部自动化单元测试
python3 -m unittest discover -s px4_ros2_security/tests -v

# 3. 本地闭环模拟（干净基线 + 用例 3/4/5）并生成日志
python3 px4_ros2_security/px4_ros2_security/mock_flight_sim.py --out-dir /tmp/px4_mock_logs

# 4. 启动真实本地 UDP 实时交互 Web 演示控制台（默认 http://127.0.0.1:8088）
python3 demo_console/run_demo.py
```

> 说明：`demo_console` 通过真实本地 UDP 套接字运行 `MavlinkV2Signer` / `MavlinkV2Verifier` 与 `SafetyStateMachine`，但飞行对象为一阶运动学模型（非 PX4 SITL 动力学实飞）；Tab 2 仅在导入 `omnetpp_secure_aodv/simulations/results/` 真实仿真输出后展示实测图表。

## 四、当前进度、拟定分工与待确认项

### 4.1 当前进度

1. **网络层安全路由（詹笙平）**：Windows 实机已完成五组仿真及 Qtenv 录屏。[实测数据与讲稿](omnetpp_secure_aodv/詹笙平_网络层实验与答辩.md) · [90 秒视频](omnetpp_secure_aodv/simulations/results/Qtenv_Case2b.mp4) · [复现](omnetpp_secure_aodv/README_OMNET.md)
2. **控制链路签名与飞控降级（`px4_ros2_security/` 与 `demo_console/`）**：已完成 12 级验签网桥、三级降级状态机、9 项自动化单元测试、实时 Web 演示台以及确定性真实 OS UDP 验证套件（`demo_console/results/` 含 5 组 CSV、`udp_verification_summary.json` 与 3 张 `300 dpi` 分析图；采用离散 20 Hz 一阶运动学模型，与网络层分别独立验证，非 PX4 SITL 实飞）。`px4_ros2_security/` 部署包已完成接口适配，保留待后续接入容器/平台联调。
3. **配套文档与汇报材料**：已完成 `docs/00_接口与协议规格说明.md`、全套 4 份工程文档（`.md` + `.pdf`）、论文格式期末考查总结报告 PDF（位于上级工作区根目录，留有个人签名栏待贴图，支持 `--sig-dir <目录> --require-signatures` 强制嵌入）、12 页 10 分钟三人接力答辩 PPT（`.pptx` + `.pdf` + `defense_slides.html`）以及第 2、3 棒逐字稿与 5 分钟演示清单（`.md` + `.pdf`）。

### 4.2 拟定分工（欢迎组内调整）

| 成员 | 负责模块 | 对应验证用例与交付 | 现场接力顺序 |
| :--- | :--- | :--- | :--- |
| **詹笙平** | 网络层安全路由（OMNeT++ / INET） | 用例 1 / 2a / 2b 仿真、数据与 Qtenv 录屏，双走廊拓扑与路由攻防说明 | 第 1 棒 |
| **于彤** | 总体架构与 MAVLink v2 签名网桥 | 跨层时序协调（`~2 s` 切路 vs `5 s` 锁存）、用例 3 签名防重放、文档统稿 | 第 2 棒 |
| **李昊东** | 三级降级状态机与测试验收 | 用例 4 / 5 限速与锁存折返、单元测试核对、参考文献与报告格式复核 | 第 3 棒 |

### 4.3 待组内确认项

1. 拟定分工与答辩接力顺序是否需要调整。
2. 网络层实测结果与录屏已在本地就绪，组内确认收件与答辩播放设备。
3. 确认学校 `Ubuntu 20.04 + ROS Noetic + Prometheus PX4 + Gazebo + MAVROS` 平台当前是否可正常登录。
4. 三位成员分别准备白纸手写个人签名照片，用于插入期末报告 PDF 作者栏。
