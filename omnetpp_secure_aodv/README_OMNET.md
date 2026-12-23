# 子系统 1：OMNeT++ 6.2.0 / INET 4.5.4 操作清单（给队友）

## Windows 本机实测（詹笙平）

[实验结果与第一棒讲稿](詹笙平_网络层实验与答辩.md) · [90 秒中文字幕 Qtenv 实录](simulations/results/Qtenv_Case2b.mp4)

在本目录打开 PowerShell 7。脚本使用本机 G 盘 manet-lab/tools 内的 OMNeT++ 6.2.0、clang64、Python 和已编译的 INET 4.5.4。换机器时用 -Tools 指定包含 omnetpp-6.2.0、inet4.5 两个子目录的路径。

~~~powershell
# 只读验收现有数据，Python 3.10+，无需编译
python scripts/verify_cases.py

# 编译并重跑五组，将覆盖同名原始数据和图表；先保留交付 ZIP
.\run_windows.ps1

# 打开 Qtenv 防护组；点 Run，输出与批量结果分开
.\run_windows.ps1 -Qtenv
~~~

## 1. Bash 环境一键编译并跑完 5 组对照实验

把整个 `omnetpp_secure_aodv/` 文件夹拷到已装好 `OMNeT++ 6.2.0` 与 `INET 4.5.4` 的目录（与 `inet4.5/` 同级，或手动传入路径），执行：

```bash
source /path/to/omnetpp-6.2.0/setenv
cd omnetpp_secure_aodv
chmod +x run_all_cases.sh
./run_all_cases.sh /path/to/inet4.5
```

脚本会自动完成：
1. 生成 `Makefile` 并编译（已注册 `RrepAuthTrailerSerializer` 与 `EdgeSecPacketSerializer`，兼容 `PcapRecorder`）；
2. 运行拓扑几何自检（确认 `R = 786 m` 下无跨跳直连）；
3. 依次在 `Cmdenv` 跑完 5 组配置并保存运行日志：
   - `Baseline_Clean`：干净基线（固定经主路径 `N0→N1→N2→N5`）；
   - `Case1_ExternalSpoofDefense`：用例 1，外部无密钥 `N6` 伪造 `RREP`，首跳 HMAC 拦下；
   - `Case2a_SeqVerifyDisproof`：用例 2a，内部 `N3` 发送带合法 HMAC 的虚高序列号 `RREP`，`N5` 回执证伪并拉黑；
   - `Case2b_BlackholeNoDefense`：用例 2b 对照组，`t=12s` `N1` 变黑洞丢弃业务包，无防护下 PDR 骤降；
   - `Case2b_BlackholeDefense`：用例 2b 防护组，`N0` 连续 2 次探测超时屏蔽 `N1`，自动切至 `N3→N4→N5` 恢复连通。
4. 解析 `.sca` / `.vec` 并自动生成 `simulations/results/omnet_summary.json` 及两张对比图。

> 若编译报错，直接把终端报错原文发回来即可定位。

## 2. 录一段 90 秒 Qtenv 图形动画（用于 12.29 现场答辩展示运行过程）

```bash
cd omnetpp_secure_aodv/simulations
source /path/to/omnetpp-6.2.0/setenv
INET_ROOT=/path/to/inet4.5
../src/omnetpp_secure_aodv -u Qtenv -c Case2b_BlackholeDefense \
  -n "..:$INET_ROOT/src" -l "$INET_ROOT/src/INET" omnetpp.ini
```

打开 Qtenv 后点 Run 录屏约 90 秒，重点录到 **t=0～12s 走上方 `N1→N2` → t=12s `N1` 开始丢包 → 约 t=14s 探测超时屏蔽 `N1` 切到下方 `N3→N4` 恢复通信**。

## 3. 跑完打包发回的文件

把 `omnetpp_secure_aodv/simulations/results/` 整个目录压缩发回即可（里面应包含 `*.sca`、`*.vec`、`*.log`、`*.pcap`、`omnet_summary.json`、`omnet_pdr_comparison.png`、`omnet_blackhole_timeline.png`）。拷回本机后，`demo_console` 的「OMNeT++ 实测结果」标签页会自动加载展示真实数据。
