#!/usr/bin/env python3
"""Build the Final Course Assessment Report PDF directly from verified JSON/PNG outputs.

Pure black (#000000) academic paper styling with unshaded three-line tables (三线表),
Times New Roman + Songti SC / Heiti SC typography, inline pure-black vector Fig 1,
base64-embedded verified Figs 2-6, author contribution & signature table (supports
--sig-dir auto-embedding), and GB/T 7714 references.

Usage:
  python3 scripts/build_final_report.py
  python3 scripts/build_final_report.py --sig-dir /path/to/sigs --out-pdf /path/to/out.pdf
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def find_browser_bin() -> str:
    env_bin = os.environ.get("CHROME_BIN", "").strip()
    if env_bin and Path(env_bin).is_file():
        return env_bin
    candidates = [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]
    local_app = os.environ.get("LOCALAPPDATA", "")
    if local_app:
        candidates.append(str(Path(local_app) / "Google/Chrome/Application/chrome.exe"))
    for c in candidates:
        if Path(c).is_file():
            return c
    for name in ("google-chrome", "chromium", "chromium-browser", "chrome", "msedge"):
        hit = shutil.which(name)
        if hit:
            return hit
    raise SystemExit("ERROR: Chrome/Edge binary not found; set CHROME_BIN env var.")


CHROME_BIN = find_browser_bin()
REPO_ROOT = Path(__file__).resolve().parents[1]
WS_ROOT = REPO_ROOT.parent


def b64_img(path: Path) -> str:
    ext = path.suffix.lower().lstrip(".")
    mime = "jpeg" if ext in ("jpg", "jpeg") else ext
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:image/{mime};base64,{data}"


def find_signature(sig_dir: Path | None, prefix: str) -> Path | None:
    if sig_dir is None or not sig_dir.is_dir():
        return None
    for ext in (".png", ".jpg", ".jpeg", ".webp"):
        cand = sig_dir / f"{prefix}{ext}"
        if cand.is_file():
            return cand
    return None


def sig_cell_html(sig_dir: Path | None, prefix: str) -> str:
    p = find_signature(sig_dir, prefix)
    if p is not None:
        return (
            f'<img src="{b64_img(p)}" alt="签名" '
            'style="max-height:15mm;max-width:34mm;object-fit:contain;display:block;margin:0 auto;" />'
        )
    return '<div class="sig-slot">（待贴入个人手写签名）</div>'


def cjk_word_count(html_text: str) -> tuple[int, int]:
    """Return (non_whitespace_chars, cjk_chars_plus_latin_tokens)."""
    stripped = re.sub(r"<style[\s\S]*?</style>", "", html_text)
    stripped = re.sub(r"<script[\s\S]*?</script>", "", stripped)
    stripped = re.sub(r"<svg[\s\S]*?</svg>", "", stripped)
    stripped = re.sub(r"<[^>]+>", " ", stripped)
    stripped = html.unescape(stripped)
    non_ws = len(re.sub(r"\s+", "", stripped))
    tokens = re.findall(r"[\u4e00-\u9fff]|[A-Za-z0-9]+(?:[._:/-][A-Za-z0-9]+)*", stripped)
    return non_ws, len(tokens)


def parse_inter_ack_gap_s() -> float:
    """Read exact pre-fault to post-switch ProbeAck interval from Case2b_BlackholeDefense-#0.vec."""
    vec_path = REPO_ROOT / "omnetpp_secure_aodv/simulations/results/Case2b_BlackholeDefense-#0.vec"
    if not vec_path.is_file():
        return 3.181
    vid = None
    times: list[float] = []
    for line in vec_path.read_text(encoding="utf-8").splitlines():
        if vid is None:
            if line.startswith("vector ") and "probeAcked:vector" in line:
                vid = line.split()[1]
            continue
        parts = line.split("\t")
        if len(parts) >= 4 and parts[0] == vid:
            times.append(float(parts[2]))
    pre = [t for t in times if t < 12.0]
    post = [t for t in times if t >= 12.0]
    if pre and post:
        return round(post[0] - pre[-1], 3)
    return 3.181


def check_sequential_citations(body_html: str, expected_total: int = 9) -> None:
    """Verify every reference [1]..[N] is cited in body in strict ascending first-appearance order."""
    # Restrict check to prose before <h2>参考文献</h2>
    main_part = body_html.split("<h2>参考文献</h2>")[0]
    seen: list[int] = []
    for m in re.finditer(r"<sup>\[([0-9,\-\s]+)\]</sup>", main_part):
        spec = m.group(1)
        for tok in spec.split(","):
            tok = tok.strip()
            if "-" in tok:
                a, b = tok.split("-", 1)
                nums = list(range(int(a), int(b) + 1))
            else:
                nums = [int(tok)]
            for n in nums:
                if n not in seen:
                    seen.append(n)
    expected = list(range(1, expected_total + 1))
    if seen != expected:
        raise SystemExit(f"ERROR: Citation first-appearance order mismatch: got {seen}, expected {expected}")


def build_fig1_svg() -> str:
    """Pure black (#000000) vector diagram reflecting the actual implemented architecture."""
    return """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 315" width="100%" style="max-width:168mm;height:auto;display:block;margin:0 auto;">
  <defs>
    <marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
      <path d="M 0 1 L 10 5 L 0 9 z" fill="#000000"/>
    </marker>
  </defs>
  <!-- Left container: Cross-layer architecture -->
  <rect x="6" y="8" width="448" height="298" fill="#FFFFFF" stroke="#000000" stroke-width="1.1"/>
  <text x="230" y="27" text-anchor="middle" font-family="Heiti SC, Arial Unicode MS, sans-serif" font-size="11.5" font-weight="bold" fill="#000000">跨层安全防御原型架构（两套独立验证子系统）</text>

  <!-- Layer 3: Safety state machine -->
  <rect x="20" y="40" width="420" height="70" fill="#FFFFFF" stroke="#000000" stroke-width="1.0"/>
  <line x1="20" y1="59" x2="440" y2="59" stroke="#000000" stroke-width="0.7"/>
  <text x="30" y="53" font-family="Heiti SC, Arial Unicode MS, sans-serif" font-size="10" font-weight="bold" fill="#000000">机载安全与降级层（SafetyStateMachine · 20 Hz）</text>
  <text x="30" y="74" font-family="Songti SC, Times New Roman, serif" font-size="9" fill="#000000">• 输入：验签拒收滑窗（5.0 s）、1 Hz 签名确认计时、路由切换 / 双路中断接口</text>
  <text x="30" y="88" font-family="Songti SC, Times New Roman, serif" font-size="9" fill="#000000">• 动作：限速钳位（3.0 / 1.5 m/s）、忽略外部航点、定高 2.50 m 折返 (0, 0) 着陆</text>
  <text x="30" y="102" font-family="Songti SC, Times New Roman, serif" font-size="9" fill="#000000">• 载体：demo_console 一阶运动学（实测）；px4_ros2_security 部署包（待飞试）</text>

  <!-- Arrow Layer 2 -> Layer 3 -->
  <line x1="230" y1="133" x2="230" y2="112" stroke="#000000" stroke-width="1.0" marker-end="url(#arr)"/>
  <text x="238" y="126" font-family="Songti SC, Times New Roman, serif" font-size="8.2" fill="#000000">已验签航点 / 确认时间戳 / 拒收事件</text>

  <!-- Layer 2: Control link signing bridge -->
  <rect x="20" y="135" width="420" height="68" fill="#FFFFFF" stroke="#000000" stroke-width="1.0"/>
  <line x1="20" y1="154" x2="440" y2="154" stroke="#000000" stroke-width="0.7"/>
  <text x="30" y="148" font-family="Heiti SC, Arial Unicode MS, sans-serif" font-size="10" font-weight="bold" fill="#000000">控制链路签名网桥层（UDP 14555 · 单一外部控制入口）</text>
  <text x="30" y="169" font-family="Songti SC, Times New Roman, serif" font-size="9" fill="#000000">• 帧尾：MAVLink v2 原生 13 B 签名（link_id 1 B + 48-bit 时间戳 6 B + 摘要 6 B）</text>
  <text x="30" y="183" font-family="Songti SC, Times New Roman, serif" font-size="9" fill="#000000">• 载荷：紧凑航点（msgid 84, 16 B）与签名确认（msgid 39001, 8 B）</text>
  <text x="30" y="197" font-family="Songti SC, Times New Roman, serif" font-size="8.7" fill="#000000">• 校验：12 级有序流水线（白名单、精确长度、CRC、签名、防重放、数值校验）</text>

  <!-- Arrow Layer 1 -> Layer 2 -->
  <line x1="230" y1="226" x2="230" y2="205" stroke="#000000" stroke-width="1.0" stroke-dasharray="3,2" marker-end="url(#arr)"/>
  <text x="238" y="219" font-family="Songti SC, Times New Roman, serif" font-size="8.0" fill="#000000">事件契约 · 分别验证（间隔 3.18 s &lt; 5.0 s）</text>

  <!-- Layer 1: Network routing -->
  <rect x="20" y="228" width="420" height="68" fill="#FFFFFF" stroke="#000000" stroke-width="1.0"/>
  <line x1="20" y1="247" x2="440" y2="247" stroke="#000000" stroke-width="0.7"/>
  <text x="30" y="241" font-family="Heiti SC, Arial Unicode MS, sans-serif" font-size="10" font-weight="bold" fill="#000000">网络层安全路由（OMNeT++ 6.2.0 / INET 4.5.4 · 实测 5 组）</text>
  <text x="30" y="262" font-family="Songti SC, Times New Roman, serif" font-size="9" fill="#000000">• 拓扑：6+1 节点双走廊（主 N1→N2 / 备 N3→N4），射程 786 m 防跨跳串路</text>
  <text x="30" y="276" font-family="Songti SC, Times New Roman, serif" font-size="9" fill="#000000">• 校验：IPv4 Netfilter (-10) 逐跳 RrepAuthTrailer（16 B）HMAC + N5 回执证伪</text>
  <text x="30" y="290" font-family="Songti SC, Times New Roman, serif" font-size="9" fill="#000000">• 探测：EdgeProbeApp（UDP 9001）1 Hz 探测，2 次超时（1.8 s）屏蔽切路</text>

  <!-- Dashed connector to state machine -->
  <line x1="440" y1="75" x2="478" y2="75" stroke="#000000" stroke-width="0.9" stroke-dasharray="3,2" marker-end="url(#arr)"/>

  <!-- Right container: 3-state machine -->
  <rect x="466" y="8" width="288" height="298" fill="#FFFFFF" stroke="#000000" stroke-width="1.1"/>
  <text x="610" y="27" text-anchor="middle" font-family="Heiti SC, Arial Unicode MS, sans-serif" font-size="11.5" font-weight="bold" fill="#000000">三级安全降级状态机与时序预算比较</text>

  <!-- NORMAL -->
  <rect x="488" y="42" width="244" height="54" rx="4" fill="#FFFFFF" stroke="#000000" stroke-width="1.2"/>
  <text x="610" y="59" text-anchor="middle" font-family="Times New Roman, Heiti SC, sans-serif" font-size="10.2" font-weight="bold" fill="#000000">NORMAL（正常巡航态）</text>
  <text x="610" y="75" text-anchor="middle" font-family="Songti SC, Times New Roman, serif" font-size="8.7" fill="#000000">水平限速 ≤ 3.0 m/s · 执行已验签外部航点</text>
  <text x="610" y="89" text-anchor="middle" font-family="Songti SC, Times New Roman, serif" font-size="8.2" fill="#000000">1 Hz 签名确认正常且无异常突发</text>

  <!-- NORMAL <-> ALERT arrows -->
  <line x1="560" y1="96" x2="560" y2="128" stroke="#000000" stroke-width="1.0" marker-end="url(#arr)"/>
  <text x="554" y="110" text-anchor="end" font-family="Songti SC, Times New Roman, serif" font-size="7.8" fill="#000000">5 s 内拒收 ≥ 3</text>
  <text x="554" y="121" text-anchor="end" font-family="Songti SC, Times New Roman, serif" font-size="7.8" fill="#000000">或 ROUTE_SWITCH</text>

  <line x1="660" y1="130" x2="660" y2="98" stroke="#000000" stroke-width="1.0" stroke-dasharray="3,2" marker-end="url(#arr)"/>
  <text x="667" y="110" text-anchor="start" font-family="Songti SC, Times New Roman, serif" font-size="7.8" fill="#000000">静默满 5.0 s 且</text>
  <text x="667" y="121" text-anchor="start" font-family="Songti SC, Times New Roman, serif" font-size="7.8" fill="#000000">确认帧未超时</text>

  <!-- ALERT -->
  <rect x="488" y="130" width="244" height="54" rx="4" fill="#FFFFFF" stroke="#000000" stroke-width="1.2"/>
  <text x="610" y="147" text-anchor="middle" font-family="Times New Roman, Heiti SC, sans-serif" font-size="10.2" font-weight="bold" fill="#000000">ALERT（警戒限速态）</text>
  <text x="610" y="163" text-anchor="middle" font-family="Songti SC, Times New Roman, serif" font-size="8.7" fill="#000000">指令限速 ≤ 1.5 m/s · 忽略新外部航点</text>
  <text x="610" y="177" text-anchor="middle" font-family="Songti SC, Times New Roman, serif" font-size="8.2" fill="#000000">保持既有航向低速巡航并监测确认流</text>

  <!-- ALERT -> ISOLATED_RETURN -->
  <line x1="610" y1="184" x2="610" y2="215" stroke="#000000" stroke-width="1.1" marker-end="url(#arr)"/>
  <text x="617" y="198" text-anchor="start" font-family="Songti SC, Times New Roman, serif" font-size="7.8" fill="#000000">确认超时 ≥ 5.0 s（全入口优先）</text>
  <text x="617" y="209" text-anchor="start" font-family="Songti SC, Times New Roman, serif" font-size="7.8" fill="#000000">或 DUAL_LINK_DOWN · 置锁存</text>

  <!-- NORMAL -> ISOLATED_RETURN side shortcut -->
  <path d="M 488 69 L 474 69 L 474 242 L 486 242" fill="none" stroke="#000000" stroke-width="0.85" marker-end="url(#arr)"/>

  <!-- ISOLATED_RETURN -->
  <rect x="488" y="217" width="244" height="58" rx="4" fill="#FFFFFF" stroke="#000000" stroke-width="1.5"/>
  <text x="610" y="234" text-anchor="middle" font-family="Times New Roman, Heiti SC, sans-serif" font-size="10.2" font-weight="bold" fill="#000000">ISOLATED_RETURN（锁存返航态）</text>
  <text x="610" y="249" text-anchor="middle" font-family="Songti SC, Times New Roman, serif" font-size="8.6" fill="#000000">拒收无线航点与恢复确认 · 定高 2.50 m 返 (0, 0)</text>
  <text x="610" y="264" text-anchor="middle" font-family="Songti SC, Times New Roman, serif" font-size="8.2" fill="#000000">仅锁存且着陆上锁后，方允许本地复位</text>

  <!-- Timing budget bar at bottom right (0..5.0 s -> x=488..732) -->
  <line x1="488" y1="291" x2="732" y2="291" stroke="#000000" stroke-width="1.0"/>
  <line x1="488" y1="286" x2="488" y2="296" stroke="#000000" stroke-width="1.0"/>
  <line x1="595" y1="286" x2="595" y2="296" stroke="#000000" stroke-width="1.0"/>
  <line x1="643" y1="286" x2="643" y2="296" stroke="#000000" stroke-width="1.0"/>
  <line x1="732" y1="286" x2="732" y2="296" stroke="#000000" stroke-width="1.0"/>
  <text x="488" y="303" text-anchor="start" font-family="Times New Roman, serif" font-size="7.2" fill="#000000">0 s 故障</text>
  <text x="588" y="303" text-anchor="middle" font-family="Times New Roman, serif" font-size="7.1" fill="#000000">2.19 s 首包</text>
  <text x="652" y="303" text-anchor="middle" font-family="Times New Roman, serif" font-size="7.1" fill="#000000">3.18 s 间隔</text>
  <text x="732" y="303" text-anchor="end" font-family="Times New Roman, serif" font-size="7.2" fill="#000000">5.0 s 锁存</text>
</svg>
"""


def render_html(omnet_data: dict, udp_data: dict, sig_dir: Path | None) -> tuple[str, str]:
    """Return (full_html_for_pdf, body_html_for_word_count)."""
    omnet_by_cfg = {r["config"]: r for r in omnet_data["configs"]}
    base = omnet_by_cfg["Baseline_Clean"]
    c1 = omnet_by_cfg["Case1_ExternalSpoofDefense"]
    c2a = omnet_by_cfg["Case2a_SeqVerifyDisproof"]
    c2off = omnet_by_cfg["Case2b_BlackholeNoDefense"]
    c2on = omnet_by_cfg["Case2b_BlackholeDefense"]

    udp_by_name = {s["scenario"]: s for s in udp_data["scenarios"]}
    ub = udp_by_name["Baseline_Clean_UDP"]
    uc3 = udp_by_name["Case3_SpoofAndReplay_UDP"]
    uc4 = udp_by_name["Case4_AlertSpeedLimit_UDP"]
    uc4b = udp_by_name["Case4b_RouteSwitchAlert_UDP"]
    uc5 = udp_by_name["Case5_IsolatedReturnLatch_UDP"]
    ext = udp_data["extended_checks"]

    switch_t = c2on["switch_times_s"][0]
    detect_dur = round(switch_t - 12.0, 2)
    first_ack_dur = round(c2on["first_ack_after_switch_s"] - 12.0, 3)
    first_ping_dur = round(c2on["first_ping_after_switch_s"] - 12.0, 3)
    inter_ack_gap_s = parse_inter_ack_gap_s()
    ext_cnt = len(ext["checks"])
    c3_total_rej = int(uc3["reject_total"]) + ext_cnt
    pre_latch_x = uc5.get("pre_latch_pos_x_m", uc5["latch_pos_x_m"])

    img_pdr = b64_img(REPO_ROOT / "omnetpp_secure_aodv/simulations/results/omnet_pdr_comparison.png")
    img_bh = b64_img(REPO_ROOT / "omnetpp_secure_aodv/simulations/results/omnet_blackhole_timeline.png")
    img_c3 = b64_img(REPO_ROOT / "demo_console/results/ctrl_case3_interception.png")
    img_c4 = b64_img(REPO_ROOT / "demo_console/results/ctrl_case4_alert_speed.png")
    img_c5 = b64_img(REPO_ROOT / "demo_console/results/ctrl_case5_isolated_return.png")

    omnet_rows_html = ""
    cfg_labels = [
        ("Baseline_Clean", "干净基线"),
        ("Case1_ExternalSpoofDefense", "用例 1：外部错签"),
        ("Case2a_SeqVerifyDisproof", "用例 2a：虚高序列号"),
        ("Case2b_BlackholeNoDefense", "用例 2b：黑洞无防护"),
        ("Case2b_BlackholeDefense", "用例 2b：黑洞有防护"),
    ]
    for key, label in cfg_labels:
        r = omnet_by_cfg[key]
        sw_txt = f"{r['route_switches']}（{r['switch_times_s'][0]:.1f} s）" if r["route_switches"] else "0"
        omnet_rows_html += (
            f"<tr><td>{label}</td><td>{r['ping_rx']}/{r['ping_tx']}</td>"
            f"<td>{r['pdr_pct']:.1f}%</td><td>{r['post_attack_rx']}/{r['post_attack_tx']}</td>"
            f"<td>{r['post_attack_pdr_pct']:.1f}%</td>"
            f"<td>{r['rrep_hmac_passed']}/{r['rrep_hmac_dropped']}</td>"
            f"<td>{r['rrep_blocked_hop_dropped']}</td><td>{r['verify_disproved']}</td>"
            f"<td>{r['blackhole_data_dropped']}</td><td>{r['probe_timeout']}/{sw_txt}</td></tr>"
        )

    ext_summary_str = "、".join(f"{c['reason']}({c['bytes']} B)" for c in ext["checks"])

    body_html = f"""
<header class="title-block">
  <h1>基于双走廊安全路由与消息签名的无人车间巡检自组网原型系统设计与验证</h1>
  <p class="authors">詹笙平<sup>1</sup>，于彤<sup>2</sup>，李昊东<sup>3</sup></p>
  <p class="meta">2026 秋《智能无人机》课程期末考查总结报告　|　依托项目：第二十届“挑战杯”全国大学生课外学术科技作品竞赛</p>
  <p class="affil-note">（<sup>1</sup> 负责网络层安全路由实现与 OMNeT++ 仿真；<sup>2</sup> 负责跨层架构、控制链路签名网桥设计与全文统稿；<sup>3</sup> 负责三级降级状态机、验收核查与文档复核。详细分工与个人签名见文末。）</p>
</header>

<section class="abstract-box">
  <p class="noindent"><strong>摘　要：</strong>针对大型无人车间巡检中无卫星导航、生产期禁止人员入场且地面存在 AGV 车辆运行的约束，前期实验已分别验证 4 节点 AODV 多跳转发与单机 PX4/ROS 2 航点跟踪，但仍面临路由应答未认证、内部中继黑洞、外部航点未验签及断联原地盲降易与 AGV 冲突等问题。本文依据《阶段报告 2》方案设计并实现了跨层安全与降级控制原型系统，并对其两套子系统分别开展独立验证。网络层在 OMNeT++ 6.2.0 / INET 4.5.4 中构建 6+1 节点物理防串路双走廊拓扑，以 IPv4 <code>INetfilter</code> 钩子无侵入挂载原生 AODV，组合逐跳 16 B <code>RrepAuthTrailer</code> 群组 HMAC、边缘站 <code>N5</code> 回执证伪与 1 Hz 认证探测超时切路；控制层采用单一 UDP 14555 入口复用 MAVLink v2 原生 13 B 签名尾与 12 级边界拒收流水线，并与三级安全降级状态机联动。网络层 5 组实测表明：外部 8 份错签应答全部在首跳丢弃，内部虚报序列号 999 经 <code>N5</code> 回执证伪屏蔽，黑洞故障发生 {detect_dur:.1f} s 触发切路并在 {first_ping_dur:.3f} s 恢复业务回包（相邻探测回执间隔 {inter_ack_gap_s:.3f} s，均小于控制侧 5.0 s 锁存阈值），14 s 后投递率由 0.0% 恢复至 100.0%；控制层真实操作系统 UDP 回环与离散 20 Hz 一阶运动学模型实测表明：{uc3['reject_total']} 类核心攻击与 {ext_cnt} 类边界异常帧（共 {c3_total_rej} 类）全部拒收，连续 3 次错签在 6.00 s 转入 <code>ALERT</code> 限速 1.5 m/s 并在 11.05 s 恢复，确认流中断 5.0 s 后在 x={pre_latch_x:.3f} m 处锁存并定高 2.50 m 折返起点上方垂直着陆上锁，中途恢复发包不解锁。</p>
  <p class="noindent keywords"><strong>关键词：</strong>无人机自组网；AODV；黑洞攻击；MAVLink 签名；断联返航</p>
</section>

<h2>1 引言</h2>
<p>团队申报的第二十届“挑战杯”项目面向大型无人车间自动巡检场景。该类车间上方存在行车与金属料架遮挡，室内无卫星导航（GNSS）信号，地面有 AGV 自动导引车持续通行，且生产期间人员不得入场。巡检无人机在长廊多跳通信中面临两类突出风险：一是无线自组网可能遭受外部伪造路由应答或内部受攻陷中继发起的黑洞丢包；二是地面站控制指令若未做消息认证和防重放保护，一旦被篡改或中断，无人机在走廊中段原地盲降将直接威胁地面 AGV 与设备安全。</p>
<p>团队此前已完成两项基础验证：《实验 1》在 OMNeT++ 6.2.0<sup>[1]</sup> 与 INET 4.5.4 中基于 AODV 协议<sup>[2]</sup>测得无遮挡静止条件下单跳有效射程 786 m（发端功率 20 mW，接收灵敏度 -85 dBm），4 节点按 470 m 间距布设实现 1410 m 多跳 ping 连通；《阶段报告 1》基于 PX4 架构<sup>[3]</sup>，在 PX4 1.18.0（开发构建）、Gazebo Sim 8.15.0 与 ROS 2 Jazzy 中完成单机三角航线飞行（估计与真值三维 RMSE 为 0.348 m），并通过抓包排查修复了因 MAVLink 目标地址配置错误导致的断联问题。现有无人机自组网安全综述<sup>[4]</sup>与 MAVLink 脆弱性实测研究<sup>[5]</sup>均指出，路由控制消息未认证与明文指令可重放是飞行器遭受劫持的主要入口。</p>
<p>围绕上述基线与课程要求，本文研制了一套与配套软件工程文档完全一致的原型系统，集中解决四项具体缺口：（1）外部无密钥节点伪造 <code>RREP</code> 劫持主路径；（2）持有群组密钥的内部中继虚报高目的序列号或实施黑洞丢包；（3）控制链路未签名、错签、原样重放及越界畸形帧被飞控误执行；（4）通信异常或失联时缺乏分档限速与防盲降锁存返航机制。为准确隔离网络选路与飞控逻辑问题，系统划分为网络层安全路由子系统与控制降级子系统，当前分别开展独立可复现验证，并通过统一事件语义与时序预算比较保持衔接。</p>

<h2>2 总体架构与核心创新设计</h2>
<h3>2.1 三层解耦总体架构</h3>
<p>原型系统按“网络路由防护—控制链路签名网桥—机载三级安全降级状态机”三层解耦构建，如图 1 所示。底层复用原生 <code>inet::aodv::Aodv</code> 按需路由协议，不修改 INET 框架源码；控制层以 UDP 14555 作为唯一外部指令入口，隔离所有未认证数据；应用决策层通过独立于运行平台的纯 Python 状态机 <code>SafetyStateMachine</code> 统一输出限速速度与折返指令。该内核既可直接接入已完成接口适配的 <code>px4_ros2_security</code> 部署包（通过 ROS 2 与 uXRCE-DDS 对接 PX4 <code>Offboard</code> 模式，待后续 SITL 飞试），也可在 <code>demo_console</code> 中由真实操作系统 UDP 回环套接字与 20 Hz 一阶运动学模型驱动实时交互演示与确定性测试。</p>

<figure>
  {build_fig1_svg()}
  <figcaption>图 1　跨层安全防御原型架构与三级降级状态机时序预算比较示意图</figcaption>
</figure>

<h3>2.2 核心创新点设计</h3>
<p>结合项目实际代码实现与低算力机载约束，原型系统的工程创新集中在以下四个方面：</p>
<p>（1）<strong>无侵入优先级 -10 钩子与零 OpenSSL 三段式路由防御</strong>。针对 INET 4.5.4 原生 AODV 报文处理函数为非虚函数、难以直接继承覆写的限制，在 IPv4 <code>INetfilter</code> 中以优先级 -10 注册安全钩子，严格早于原生 AODV（优先级 0）执行。同时以单头文件实现标准 RFC 6234 SHA-256 与 RFC 2104 HMAC-SHA256，不依赖非对称证书或外部 OpenSSL 库，将“外部防伪造—内部高序列号回执证伪—数据转发周期探测”三段检查串成一体。</p>
<p>（2）<strong>密钥分层隔离与物理防串路双走廊拓扑</strong>。巡检机 <code>N0</code> 与边缘站 <code>N5</code> 独享点对点认证密钥与控制签名密钥，中继节点 <code>N1～N4</code> 仅持有路由群组密钥，即使单个中继失陷亦无法伪造航点或 <code>N5</code> 核实回执。拓扑坐标按 786 m 射程几何校核，使 6 个合法节点的跨跳与跨走廊非邻接间距均不小于 830.0 m，在物理层杜绝非预期跳级和串路。</p>
<p>（3）<strong>单一入口 MAVLink v2 原生 13 B 签名尾与 12 级边界拒收流水线</strong>。摒弃普通心跳作为连接判断依据，改用独立 <code>1 Hz</code> 带签名确认帧（<code>msgid=39001</code>）与航点指令（<code>msgid=84</code>）双白名单，并依次执行精确载荷长度校验、CRC-16/MCRF4XX、签名恒定时间比对、<code>link_id</code>/<code>sysid</code> 绑定、带可选启动底限（<code>min_timestamp_10us</code>，已在独立边界用例与单元测试验证，ROS 2 节点默认 0 可配置）的单调递增时间戳防重放，以及提交时间戳前的非有限/越界载荷数值校验。</p>
<p>（4）<strong>独立验证下的时序预算比较与 AGV 区防盲降锁存折返</strong>。网络层 2 次探测超时切路（实测故障至切路 {detect_dur:.1f} s、至首个业务回包 {first_ping_dur:.3f} s、相邻探测回执间隔 {inter_ack_gap_s:.3f} s）在时序预算上均小于飞控独立设定的断联锁存门槛（5.0 s）。控制侧所有入口均优先执行超时判定，一旦超时或收到双路中断（<code>DUAL_LINK_DOWN</code>，控制侧接口与单测就绪、网络侧自动上报待联调）即置位锁存，屏蔽返航途中的恢复确认帧与新航点，确保无人机定高折返入口起点上方并垂直着陆上锁。</p>

<table class="t1">
  <caption>表 1　跨层原型系统核心参数与时序预算汇总</caption>
  <colgroup>
    <col style="width:13%;" />
    <col style="width:27%;" />
    <col style="width:25%;" />
    <col style="width:35%;" />
  </colgroup>
  <thead>
    <tr><th class="nw">所属子系统</th><th>参数项</th><th>取值</th><th>工程依据与作用</th></tr>
  </thead>
  <tbody>
    <tr><td class="nw">网络层</td><td>发端功率 / 灵敏度 / 有效射程</td><td>20&nbsp;mW / -85&nbsp;dBm / 786&nbsp;m</td><td>沿用《实验 1》<code>FreeSpacePathLoss</code> 实测标定</td></tr>
    <tr><td class="nw">网络层</td><td><code>seqJumpThreshold</code> / <code>blockDuration</code></td><td>15 / 30&nbsp;s</td><td>RFC 3561 差值门槛与临时屏蔽时长</td></tr>
    <tr><td class="nw">网络层</td><td>探测周期 / 超时 / 连续次数</td><td>1.0&nbsp;s / 0.8&nbsp;s / 2&nbsp;次</td><td>平衡偶发丢包抗扰与故障快速切路</td></tr>
    <tr><td class="nw">控制层</td><td><code>NORMAL</code> / <code>ALERT</code> 指令限速</td><td>3.0&nbsp;m/s / 1.5&nbsp;m/s</td><td>正常巡航与异常降速警戒控制</td></tr>
    <tr><td class="nw">控制层</td><td>拒收滑窗 / 触发次数 / 恢复净空</td><td>5.0&nbsp;s / ≥ 3&nbsp;次 / 5.0&nbsp;s</td><td>区分偶发误码与持续注入攻击</td></tr>
    <tr><td class="nw">控制层</td><td>确认超时锁存 <code>return_timeout_s</code></td><td>5.0&nbsp;s</td><td>预算大于网络首包 {first_ping_dur:.3f}&nbsp;s 与回执间隔 {inter_ack_gap_s:.3f}&nbsp;s</td></tr>
    <tr><td class="nw">飞控层</td><td>巡航高度 / 到点位置与速度容差</td><td>2.50&nbsp;m / 0.5&nbsp;m 且 0.3&nbsp;m/s</td><td>对齐《阶段报告 1》<code>MIS_TAKEOFF_ALT</code> 与容差</td></tr>
  </tbody>
</table>

<h2>3 自组网双走廊安全路由子系统设计与实现</h2>
<h3>3.1 6+1 节点物理拓扑与链路预算</h3>
<p>为支持主备路径独立切换且排除跨走廊串路干扰，在 <code>WorkshopCorridor.ned</code> 中布设 6 个合法节点及用例 1 专用的外部攻击节点 <code>N6</code>。全部 21 对节点间距经 <code>verify_topology_geometry.py</code> 按自由空间损耗公式（载频 2.412 GHz，波长 0.12438 m）核算，关键链路结果见表 2。6 条合法通信边距离处于 440.0～619.5 m，接收余量均在 +2.08 dB 以上；6 个合法节点间其余 9 对非邻接间距均不小于 830.0 m（最短为 <code>N2-N4</code> 的 830.0 m，余量 -0.46 dB），从几何上消除了跳级直连和主备串路。攻击机 <code>N6 (220, 680)</code> 物理射程内可达 <code>N0</code>（318.3 m）、<code>N1</code>（287.4 m）、<code>N2</code>（704.7 m）与 <code>N3</code>（688.2 m），对 <code>N4</code>（937.2 m）和 <code>N5</code>（1153.2 m）物理阻断；在用例 1 中 <code>N6</code> 向 <code>N0</code> 单播注入错签 <code>RREP</code>。</p>

<table>
  <caption>表 2　双走廊 6+1 节点关键链路预算（<code>Tx = 13.01 dBm</code>，灵敏度 <code>-85.0 dBm</code>）</caption>
  <thead>
    <tr><th>节点对</th><th>链路属性</th><th>欧氏距离 (m)</th><th>接收功率 (dBm)</th><th>余量 (dB)</th><th>连通判定</th></tr>
  </thead>
  <tbody>
    <tr><td>N0 - N1 / N1 - N2 / N2 - N5</td><td>主走廊</td><td>604.8 / 460.0 / 612.1</td><td>-82.71 / -80.33 / -82.82</td><td>+2.29 / +4.67 / +2.18</td><td>连通</td></tr>
    <tr><td>N0 - N3 / N3 - N4 / N4 - N5</td><td>备走廊</td><td>619.5 / 440.0 / 612.1</td><td>-82.92 / -79.95 / -82.82</td><td>+2.08 / +5.05 / +2.18</td><td>连通</td></tr>
    <tr><td>N6 - N0（另物理可达 N1/N2/N3）</td><td>外部注入</td><td>318.3</td><td>-77.13</td><td>+7.87</td><td>单播注入 N0（阻断 N4/N5）</td></tr>
    <tr><td>N1 - N3 / N2 - N4</td><td>跨走廊最近非邻接</td><td>830.2 / 830.0</td><td>-85.46 / -85.46</td><td>-0.46 / -0.46</td><td>阻断</td></tr>
    <tr><td>N0 - N2 / N0 - N5</td><td>跨跳非邻接</td><td>991.1 / 1350.0</td><td>-87.00 / -89.69</td><td>-2.00 / -4.69</td><td>阻断</td></tr>
  </tbody>
</table>

<p>在 <code>omnetpp.ini</code> 中统一将 <code>N3</code> 的 <code>rreqIgnoreUntil</code> 设为 5 s，保证全部 5 组实验起始均稳定收敛至主路径 <code>N0→N1→N2→N5</code>，避免因 AODV 竞争发包导致的起始走廊随机偏移；同时显式关闭 <code>initFromDisplayString</code>、<code>updateDisplayString</code> 与 <code>updateFromDisplayString</code> 三项参数，防止 <code>Qtenv</code> 图形界面的示意画布坐标反向写入物理移动模型。</p>

<h3>3.2 RREP 逐跳群组 HMAC 校验与二进制序列化</h3>
<p>参照安全路由协议按跳认证思路<sup>[6]</sup>，<code>AodvSecurityGuard</code> 在 <code>SecureAodvPackets.msg</code> 中定义固定 16 B 大端序尾部 <code>RrepAuthTrailer</code>，包含 4 B 魔数 <code>0x53414F44</code>（<code>"SAOD"</code>）、4 B 签名跳数 <code>signedHopCount</code> 与 8 B 截断标签 <code>hmac64</code>。签名输入串覆盖目的地址、目的序列号、源发起地址与当前跳数（<code>destAddr|destSeqNum|originatorAddr|hopCount</code>），调用 <code>SimpleHmacSha256::hmac64</code> 计算<sup>[7-8]</sup>。</p>
<p>出站时，<code>datagramLocalOutHook</code> 对非 <code>HELLO</code> 的 <code>UDP 654</code> <code>RREP</code> 附加或重算尾部并同步更新 IP/UDP 总长度字段，交由 INET 在路由决策后重算实际校验和；入站时，<code>datagramPreRoutingHook</code> 采用 <code>peekDataAt</code> 只读窥视分块而不拆改原报文，保留完整字节供 UDP 校验和检查（原生 AODV 只读取 <code>RREP</code> 分块而忽略尾部）。校验失败计入独立信号 <code>rrepHmacDropped</code> 并丢弃，已屏蔽下一跳发出的应答单独计入 <code>rrepBlockedHopDropped</code>，避免不同丢弃原因混计。同时在 <code>SecureAodvSerializers.cc</code> 中注册 <code>RrepAuthTrailer</code>（16 B）与 <code>EdgeSecPacket</code>（40 B）序列化器，使 <code>PcapRecorder</code> 正常输出合法 pcap 帧。</p>

<h3>3.3 内部异常高序列号回执证伪与 1 Hz 探测切路</h3>
<p>群组 HMAC 无法区分持有群组密钥的内部节点是否虚报序列号。为此，<code>EdgeProbeApp</code> 在 <code>UDP 9001</code> 上定义 40 B 大端序认证报文 <code>EdgeSecPacket</code>（含 <code>msgType</code>、<code>seqOrNonce</code>、<code>candidateAddr</code>、<code>claimedSeq</code>、<code>actualSeq</code>、微秒级 <code>sendTimeUs</code>、点对点 <code>mac64</code> 与 4 B 保留位），由 <code>N0</code> 与 <code>N5</code> 使用独享 <code>pairwiseKey</code> 通信。</p>
<p>（1）<strong>异常序列号核实</strong>：<code>N0</code> 收到指向 <code>N5</code> 且通过 HMAC 的 <code>RREP</code> 后，按有符号 32 位差值计算 <code>delta = (int32_t)(rrepSeq - lastTrustedEdgeSeq)</code>。若 <code>delta &gt; 15</code> 且存在可用旧路，立即丢弃该可疑应答（不覆盖正常主路）并经旧路发送带递增 <code>nonce</code> 的 <code>EDGE_VERIFY_REQ</code>。<code>N5</code> 返回自身发出 <code>RREP</code> 所跟踪的目的序列号 <code>edgeLocalSeq</code>。<code>N0</code> 同步核验源地址、<code>nonce</code>、候选节点地址、所报序列号、未超 <code>0.8 s</code> 时窗及 <code>mac64</code> 后，若确认 <code>claimedSeq &gt; actualSeq</code>，触发 <code>verifyDisproved</code> 并调用 <code>blockNextHop()</code> 屏蔽该中继 30 s。</p>
<p>（2）<strong>黑洞丢包探测切路</strong>：<code>N0</code> 在 4～45 s 期间每秒发送 1 个 <code>EDGE_PROBE_REQ</code>，单次等待超时 0.8 s。当 <code>N1</code> 于 12.0 s 开启黑洞转发钩子（放行 <code>UDP 654</code>、丢弃其余转发包并计入 <code>blackholeDataDropped</code>）后，12.0 s 与 13.0 s 发出的两次探测分别于 12.8 s 与 13.8 s 超时。达到 <code>maxConsecutiveTimeouts = 2</code> 后，<code>EdgeProbeApp</code> 跨模块调用带 <code>Enter_Method</code> 保护的 <code>blockCurrentNextHopTo()</code>，将 <code>N1</code> 屏蔽 30 s 并删除旧路由，随即触发 <code>routeSwitchTriggered</code> 并在 13.85 s 提前发探促使 AODV 重建备路 <code>N3→N4→N5</code>。图形模式下，<code>refreshDisplay()</code> 直接依据路由表实时下一跳末字节（2 为 <code>N1</code>，4 为 <code>N3</code>，0 为无路由）着色主备路径并刷新回执、超时计数。</p>

<h2>4 控制链路签名网桥与三级安全降级状态机设计</h2>
<h3>4.1 单一外部入口与 MAVLink v2 原生 13 B 签名防重放</h3>
<p>依据 MAVLink 官方消息签名规范<sup>[9]</sup>，<code>mavlink_signer.py</code> 实现完整帧头（<code>0xFD</code> 起 10 B）、<code>CRC-16/MCRF4XX</code> 校验码（2 B）以及 13 B 原生签名尾：1 B <code>link_id</code>、6 B 小端单调时间戳 <code>timestamp_10us</code>（以 2015-01-01T00:00:00Z 为零点，10 μs 计数）及 6 B 截断摘要 <code>SHA-256(secret_key_32B || frame[0:10+N+2] || link_id || timestamp_10us)[0:6]</code>。需明确说明：本网桥使用官方 13 B 签名尾帧结构配合紧凑自定义载荷（<code>msgid=84</code> 航点精确 16 B <code>&lt;ffff</code>，第 4 浮点为保留位、限速由状态机统一钳位，签名帧总长 41 B；<code>msgid=39001</code> 确认帧精确 8 B <code>&lt;II</code>，签名帧总长 33 B），不宣称与 PX4 原生 53 B 航点线缆载荷字节级互操作。</p>
<p>机载网桥仅开放 UDP 14555 单一入口，对每条到达帧严格按表 3 顺序执行 12 级检验。先核对精确载荷长度（防止短帧或错长帧穿透验签），再通过 <code>hmac.compare_digest</code> 进行恒定时间摘要比对，按 <code>(link_id, sysid, compid)</code> 维护严格递增时间戳及可选重启底限 <code>min_timestamp_10us</code>，并在提交单调时间戳前拦截非有限（<code>NaN/Inf</code>）/越界坐标及非法 <code>link_status</code>。</p>

<table class="t3">
  <caption>表 3　<code>MavlinkV2Verifier.verify()</code> 12 级有序校验与拒收原因码</caption>
  <colgroup>
    <col style="width:5.5%;" />
    <col style="width:20.5%;" />
    <col style="width:24%;" />
    <col style="width:5.5%;" />
    <col style="width:22.5%;" />
    <col style="width:22%;" />
  </colgroup>
  <thead>
    <tr><th class="nw">顺序</th><th>拒收原因码</th><th>判定条件</th><th class="nw">顺序</th><th>拒收原因码</th><th>判定条件</th></tr>
  </thead>
  <tbody>
    <tr><td class="nw">1</td><td><code>MALFORMED_HEADER</code></td><td>长度 &lt; 12&nbsp;B 或首字节 ≠ <code>0xFD</code></td><td class="nw">7</td><td><code>UNSIGNED_FRAME</code></td><td><code>incompat_flags &amp; 0x01 == 0</code></td></tr>
    <tr><td class="nw">2</td><td><code>UNKNOWN_MSGID</code></td><td><code>msgid</code> 无 <code>CRC_EXTRA</code> 定义</td><td class="nw">8</td><td><code>UNTRUSTED_SYSID</code></td><td><code>sysid ≠ 255</code></td></tr>
    <tr><td class="nw">3</td><td><code>MSGID_NOT_WHITELISTED</code></td><td>非 <code>{84, 39001}</code>（含已签心跳 <code>0</code>）</td><td class="nw">9</td><td><code>BAD_LINK_ID</code></td><td><code>link_id ≠ 1</code></td></tr>
    <tr><td class="nw">4</td><td><code>BAD_PAYLOAD_LEN</code></td><td>不等于精确载荷（84→16&nbsp;B，39001→8&nbsp;B）</td><td class="nw">10</td><td><code>BAD_SIGNATURE</code></td><td>6&nbsp;B 截断 SHA-256 恒定比对失败</td></tr>
    <tr><td class="nw">5</td><td><code>LENGTH_MISMATCH</code></td><td>总长 ≠ <code>12+N+(13 if signed)</code></td><td class="nw">11</td><td><code>REPLAY_OR_STALE_TIMESTAMP</code></td><td><code>ts ≤ min_timestamp_10us</code> 或 <code>ts ≤ last_ts</code></td></tr>
    <tr><td class="nw">6</td><td><code>BAD_CRC</code></td><td><span class="nw"><code>CRC-16/MCRF4XX</code></span> 校验不符</td><td class="nw">12</td><td><code>BAD_PAYLOAD_VALUE</code></td><td>坐标 <code>NaN</code>/越界或 <code>link_status ∉ {0,1,2}</code></td></tr>
  </tbody>
</table>

<h3>4.2 三级安全状态机与定高折返控制律</h3>
<p><code>safety_logic.py</code> 以纯 Python 封装状态转移与速度钳位制导计算，不依赖任何中间件，确保单元测试、本地演示台与 ROS 2 节点行为一致。各态判定与优先级如下：</p>
<p>（1）<strong>超时锁存全入口最高优先级</strong>：无论当前处于 <code>NORMAL</code> 或 <code>ALERT</code>，在 <code>step</code> 与全部事件入口均先执行 <code>_check_timeout()</code> 判定（消除事件顺序竞态）；一旦 <code>now_s - last_auth_hb_t ≥ 5.0 s</code> 或收到 <code>DUAL_LINK_DOWN</code>，立即置位 <code>latched = True</code> 并转入 <code>ISOLATED_RETURN</code>，目标锁定为起飞前记录的入口坐标上方 <code>(home_x, home_y, -2.5)</code>。</p>
<p>（2）<strong>首确认门控、警戒降速与恢复</strong>：首次有效签名确认帧到达前拒收外部航点。在 <code>NORMAL</code> 态下，若收到带签名 <code>ROUTE_SWITCH</code> 通知（<code>link_status=2</code>）或过去 5.0 s 滑动窗口内拒收次数达 3 次，切入 <code>ALERT</code> 态，将指令速度上限压至 1.5 m/s 并拒绝新外部航点。恢复条件要求确认帧未超时、距最近异常满 5.0 s 且滑窗计数清零；由于滑窗按严格 <code>ts &lt; now_s - 5.0</code> 淘汰边界记录，触发窗口的末次攻击帧会在 5.0 s 之后的下一控制拍（如 11.05 s）退出，随后自动恢复至 <code>NORMAL</code>（3.0 m/s）。</p>
<p>（3）<strong>速度钳位与锁存复位</strong>：每步（<code>dt = 0.05 s</code>）期望水平速度取 <code>min(v_cap, horiz_dist × 1.2)</code>，避免接近航点时超调；垂直速度钳位于 <code>[-1.0, 1.0] m/s</code>。进入 <code>ISOLATED_RETURN</code> 后，<code>on_auth_heartbeat</code> 与 <code>on_verified_waypoint</code> 均直接返回 <code>False</code>。仅当无人机距返航点三维距离 <code>≤ 0.5 m</code> 且三维速度 <code>≤ 0.3 m/s</code> 时触发自动降落；只有同时满足 <code>latched == True</code>、<code>landed == True</code> 且 <code>armed == False</code> 时 <code>reset_after_disarm()</code> 才允许解除锁存。</p>

<h3>4.3 双载体实现：ROS 2 / PX4 部署包与本地真实 UDP 控制台</h3>
<p>控制子系统包含两套共用同一核心代码的载体：一是已完成接口适配的 <code>px4_ros2_security</code> 部署包（待 PX4 SITL 飞试），监听 UDP 14555（支持可配置 <code>min_timestamp_10us</code> 参数，默认 0）并以 20 Hz 经 <code>OffboardControlMode</code> 与 <code>TrajectorySetpoint</code> 对接 PX4 1.18（自动识别 <code>_v1</code> 与无后缀话题、独立 5 Hz 及变更即时发布 <code>/sec/state</code>、着陆指令 1 Hz 最多 5 次重试、自动解锁前校验确认帧就绪）；二是零第三方依赖的 <code>demo_console</code>（<code>live_runtime.py</code>、<code>run_demo.py</code> 与 <code>run_verification_suite.py</code>），在单进程内启动真实操作系统 <code>AF_INET/SOCK_DGRAM</code> 网桥线程、1 Hz 签名确认发送线程及 20 Hz 飞行控制线程。其被控对象为一阶运动学模型（巡航/返航更新 <code>v += 0.25 × (v_cmd - v)</code>、<code>p += v × 0.05</code>；达到降落容差区后理想垂直下降，水平速度置零、<code>vz = 0.85 m/s</code> 至地面上锁），用于真实协议报文检验与现场交互演示，报告中严格区分其与 PX4 SITL 动力学实飞的边界。</p>

<h2>5 原型系统实验验证与结果分析</h2>
<h3>5.1 网络层 OMNeT++ 6.2.0 / INET 4.5.4 五组实测</h3>
<p>网络层 5 组配置在 Windows x64（<code>OMNeT++ 6.2.0 / INET 4.5.4</code>，<code>seed-set = 0</code>，仿真时长 45 s，<code>crcMode = fcsMode = "computed"</code>，<code>GlobalArp</code>，底噪 -110 dBm）下运行完毕，全部原始 <code>.sca/.vec/.log</code> 与 10 份节点 pcap 文件均通过 <code>verify_cases.py</code> 只读验收。<code>N0</code> 在 <code>[3, 45) s</code> 每 0.5 s 向 <code>N5</code> 发送 Ping，全程共 84 个；后窗统计区间按发送时间 <code>[14, 45) s</code> 筛选（排除 12～14 s 切路过渡期），共 62 个。实测汇总见表 4。</p>

<table>
  <caption>表 4　OMNeT++ 6.2.0 / INET 4.5.4 五组双走廊实验实测汇总（<code>seed-set = 0</code>）</caption>
  <thead>
    <tr><th>实验配置</th><th>全程收/发</th><th>全程 PDR</th><th>14 s 起收/发</th><th>后窗 PDR</th><th>HMAC 过/拒</th><th>屏蔽丢弃</th><th>证伪</th><th>黑洞丢包</th><th>超时/切路</th></tr>
  </thead>
  <tbody>
    {omnet_rows_html}
  </tbody>
</table>

<figure>
  <img src="{img_pdr}" alt="OMNeT++ 五组端到端投递率对比" style="max-width:152mm;width:96%;height:auto;" />
  <figcaption>图 2　OMNeT++ 五组配置全程与 14 s 起端到端 Ping 投递率对比（来源：<code>omnet_pdr_comparison.png</code>）</figcaption>
</figure>

<p>（1）<strong>基线与用例 1（外部伪造拦截）</strong>：<code>Baseline_Clean</code> 全程 84/84 连通（100.0%），3 次合法 <code>RREP</code> 验签通过且未发生切路。<code>Case1_ExternalSpoofDefense</code> 中，无密钥节点 <code>N6</code> 在 12 s 起每 2 s 注入 1 份错误密钥应答（共 8 份），8 份全部在 <code>N0</code> 首跳因 HMAC 校验失败被丢弃，<code>N0</code> 下一跳采样始终保持 <code>N1</code>，业务投递率维持 100.0%。</p>
<p>（2）<strong>用例 2a（内部虚高序列号回执证伪）</strong>：<code>Case2a_SeqVerifyDisproof</code> 中，持有群组密钥的 <code>N3</code> 在 12 s 起将目的序列号虚报为 999，较 <code>N0</code> 已知可信值 1 跳变 998（超过阈值 15）。<code>N0</code> 拒绝覆盖现有主路并沿主路向 <code>N5</code> 核实；12.325 s 收到 <code>N5</code> 有效认证回执（真实值为 1），立即屏蔽 <code>N3</code> 30 s（至 42.325 s）。后续 3 份来自 <code>N3</code> 的应答在屏蔽检查中被独立丢弃（计入 <code>rrepBlockedHopDropped</code>），业务全程 84/84 保持 100.0%。</p>
<p>（3）<strong>用例 2b（内部黑洞对照与切路恢复）</strong>：如图 3 所示，相同故障（<code>N1</code> 自 12.0 s 丢弃转发业务包）下，关闭防护的对照组全程仅收 18/84（21.4%），14 s 起全部 62 个请求丢失（0.0%），<code>N1</code> 共丢弃 99 个转发包（含探测包），探测超时 33 次且未切路。开启防护后，12.8 s 与 13.8 s 两次超时触发 <code>N1</code> 屏蔽并清除路由（仅丢弃 6 个转发包，探测超时停在 2 次），14.186 s 经备路 <code>N3</code> 收到首个探测回执，14.188 s 收到首个恢复的 Ping 回包。全程仅丢失序号 18～21 共 4 包（投递率 95.2%），14 s 起后窗 62/62 恢复 100.0%。从故障发生到触发切路用时 {detect_dur:.1f} s，到首个业务回包用时 {first_ping_dur:.3f} s；按原始 <code>.vec</code> 记录，故障前末次探测回执位于 11.005 s，切换后首回执位于 14.186 s，相邻探测回执间隔为 {inter_ack_gap_s:.3f} s。按两套子系统分别验证后的时序预算比较，上述切路恢复与回执间隔均小于控制侧 5.0 s 断联锁存门槛。独立输出的 <code>Qtenv_Case2b.mp4</code> 图形实录与命令行 80 条 Ping 回包（含序号与 RTT）逐条一致。</p>

<figure>
  <img src="{img_bh}" alt="黑洞对照时间线" style="max-width:152mm;width:96%;height:auto;" />
  <figcaption>图 3　用例 2b 黑洞攻击下无防护与有防护 Ping 回包 RTT 时间线对比（来源：<code>omnet_blackhole_timeline.png</code>）</figcaption>
</figure>

<h3>5.2 控制链路与安全状态机真实 OS UDP 实测</h3>
<p>控制层验证在 <code>px4_ros2_security/tests</code> 通过 9/9 单元测试的基础上，运行 <code>demo_console/run_verification_suite.py</code>（内置显式非 <code>assert</code> 校验账本并全过才原子发布），每组场景均绑定独立 <code>127.0.0.1:0</code> 真实操作系统 UDP 套接字对收发序列化 <code>0xFD</code> 二进制帧，按离散 20 Hz 逻辑时钟（<code>dt = 0.05 s</code>，非墙钟实时步进）驱动 <code>MavlinkV2Verifier</code>、<code>SafetyStateMachine</code> 及一阶运动学模型，实测数据见表 5。所有场景逐拍收发 UDP 报文数完全一致，导出的 5 份 13 列 CSV 与 <code>analyze_px4_results.py</code> 兼容。</p>

<table class="t5">
  <caption>表 5　控制链路与降级状态机真实 OS UDP 回环验证结果（离散 20 Hz 一阶运动学模型）</caption>
  <colgroup>
    <col style="width:21%;" />
    <col style="width:7.5%;" />
    <col style="width:10.5%;" />
    <col style="width:7.5%;" />
    <col style="width:23%;" />
    <col style="width:30.5%;" />
  </colgroup>
  <thead>
    <tr><th>验证场景</th><th class="nw">时长 (s)</th><th class="nw">UDP 收/发</th><th class="nw">拒收数</th><th>状态切换时刻与原因</th><th>关键实测判据</th></tr>
  </thead>
  <tbody>
    <tr><td>干净基线（<code>Baseline_Clean</code>）</td><td>{ub['duration_s']:.1f}</td><td>{ub['udp_received']}/{ub['udp_sent']}</td><td>{ub['reject_total']}</td><td>无</td><td>最高速度 {ub['max_horiz_speed_mps']:.1f} m/s，到点误差 {ub['target_error_m']:.1f} m</td></tr>
    <tr><td>用例 3（伪造与重放）</td><td>{uc3['duration_s']:.1f}</td><td>{uc3['udp_received']}/{uc3['udp_sent']}</td><td>{uc3['reject_total']}</td><td>无（保持 <code>NORMAL</code>）</td><td>三类攻击各拒 1 次，目标保持 (18.0, 0.0, -2.5)，误差 {uc3['target_error_m']:.1f} m</td></tr>
    <tr><td>用例 3 扩展边界检查</td><td>—</td><td>{ext['udp_received']}/{ext['udp_sent']}</td><td>{ext_cnt}</td><td>单帧边界核查</td><td>{ext_cnt}/{ext_cnt} 全部拒收（含已签心跳与 NaN 坐标）</td></tr>
    <tr><td>用例 4（连续错签警戒）</td><td>{uc4['duration_s']:.1f}</td><td>{uc4['udp_received']}/{uc4['udp_sent']}</td><td>{uc4['reject_total']}</td><td>{uc4['alert_entry_s']:.2f} s <code>ALERT</code>；{uc4['recovery_s']:.2f} s <code>NORMAL</code></td><td>8.00 s 航点忽略；稳态限速 {uc4['settled_alert_max_speed_mps']:.1f} m/s；恢复 {uc4['post_recovery_max_speed_mps']:.1f} m/s</td></tr>
    <tr><td>用例 4b（跨层切路通知）</td><td>{uc4b['duration_s']:.1f}</td><td>{uc4b['udp_received']}/{uc4b['udp_sent']}</td><td>{uc4b['reject_total']}</td><td>{uc4b['alert_entry_s']:.2f} s <code>ALERT</code>；{uc4b['recovery_s']:.2f} s <code>NORMAL</code></td><td><code>ROUTE_SWITCH</code> 触发限速 {uc4b['settled_alert_max_speed_mps']:.1f} m/s，静默 5.0 s 恢复</td></tr>
    <tr><td>用例 5（断联 5 s 锁存返航）</td><td>{uc5['duration_s']:.1f}</td><td>{uc5['udp_received']}/{uc5['udp_sent']}</td><td>{uc5['reject_total']}</td><td>{uc5['latch_entry_s']:.2f} s <code>ISOLATED_RETURN</code></td><td>锁存前 x={pre_latch_x:.3f} m；高度偏差 {uc5['max_return_alt_dev_m']:.3f} m；XY 误差 {uc5['final_xy_error_m']:.3f} m</td></tr>
  </tbody>
</table>

<p><strong>用例 3 报文拦截分析（图 4）</strong>：合法航点（41 B）正常执行并驱动飞行器抵达 (18.0, 0.0, -2.5)；在 t=3.0 s、6.0 s、9.0 s 间隔注入的未签名帧、错钥签名帧与原样重放旧帧分别触发 <code>UNSIGNED_FRAME</code>、<code>BAD_SIGNATURE</code> 与 <code>REPLAY_OR_STALE_TIMESTAMP</code> 拒收，且因间隔超过滑窗累积阈值而保持 <code>NORMAL</code> 态，目标位置全程锁定 18.0 m。扩展检查中，{ext_summary_str} 共 {ext_cnt} 项全部按预期拦截（图 4 矩阵由实测抓包事件动态绘制）。</p>

<figure>
  <img src="{img_c3}" alt="用例 3 报文验签与目标保持" style="max-width:156mm;width:98%;height:auto;" />
  <figcaption>图 4　用例 3 真实 UDP 报文验签拒收矩阵与攻击期间目标航点位置曲线</figcaption>
</figure>

<p><strong>用例 4 警戒限速与恢复分析（图 5）</strong>：无人机在 1.0 s 接获目标 (50.0, 0.0, -2.5) 并加速至 3.0 m/s 后，于 5.0 s、5.5 s、6.0 s 连续注入 3 帧错签报文。第 3 帧到达时滑窗计数达到阈值 3，状态机立即转入 <code>ALERT</code> 并将指令速度上限压至 1.5 m/s（一阶运动学模型自 3.0 m/s 指数收敛至稳态 1.5 m/s）；8.00 s 注入的合法航点 (80.0, 0.0, -2.5) 被正确忽略；11.05 s 滑窗清空后自动恢复 <code>NORMAL</code>，速度重新升至 3.0 m/s。在 <code>Case4b_RouteSwitchAlert_UDP</code> 中，5.00 s 收到带签名路由切换通知亦按相同逻辑在 10.00 s 完成恢复。</p>

<figure>
  <img src="{img_c4}" alt="用例 4 警戒限速与滑窗" style="max-width:152mm;width:96%;height:auto;" />
  <figcaption>图 5　用例 4 连续错签触发 <code>ALERT</code> 限速 1.5 m/s 与滑窗清空恢复曲线</figcaption>
</figure>

<p><strong>用例 5 断联锁存定高折返分析（图 6）</strong>：无人机飞往 AGV 作业区 (25.0, 0.0, -2.5)，5.0 s 发送末次有效签名确认帧后切断确认流。计时于 10.00 s 满 5.0 s，锁存触发前位于 x={pre_latch_x:.3f} m 处，状态机立即锁存进入 <code>ISOLATED_RETURN</code>。在返航途中，13.0 s 恢复的合法 1 Hz 确认流、14.0 s 发送的合法航点 (50.0, 0.0, -2.5) 均被拒收（确认超时计时继续累加），15.0 s 尝试空中本地复位亦返回 <code>False</code>。整个水平折返阶段高度严格保持 2.50 m（最大偏差 0.000 m），19.3 s 抵达起点容差区后水平速度置零垂直降落，22.2 s 触地并上锁（最终 XY 误差 {uc5['final_xy_error_m']:.3f} m），仅着陆上锁后允许本地复位。</p>

<figure>
  <img src="{img_c5}" alt="用例 5 断联锁存定高折返" style="max-width:152mm;width:96%;height:auto;" />
  <figcaption>图 6　用例 5 确认中断 5.0 s 锁存定高折返起点与拒绝中途解锁曲线</figcaption>
</figure>

<h3>5.3 实验边界与局限性说明</h3>
<p>当前原型验证仍存在五项明确边界，后续将在此基础上继续迭代：（1）OMNeT++ 实测采用单一随机种子（<code>seed-set = 0</code>）与静态双走廊节点，未包含移动多普勒效应与突发无线干扰下的多次统计最坏恢复时延；（2）各组实验的初始主路收敛依赖 <code>N3</code> 前 5 s 忽略 <code>RREQ</code> 的设定，且两次探测超时仅能说明路径不可靠，不能单独归因第一跳具有恶意；（3）边缘站 <code>N5</code> 的真实序列号核实值跟踪自本节点发出的 <code>RREP</code>，尚未直接读取 AODV 私有计数器或验证跨重启抗重放；（4）网络层与控制层当前分别独立验证，尚未搭建 OMNeT++ 至控制网桥的实时事件桥接，<code>DUAL_LINK_DOWN</code> 在网络侧的自动上报亦待跨层联调补齐；（5）控制侧现阶段基于真实 UDP 套接字与离散 20 Hz 一阶运动学模型完成协议与逻辑验证，尚未计入四旋翼气动耦合、估计噪声与真实风扰，<code>px4_ros2_security</code> 部署包待接入 PX4 SITL Gazebo 或实机平台完成联合飞试。</p>

<h2>6 结论</h2>
<p>本文围绕第二十届“挑战杯”无人车间巡检项目，设计并实现了自组网双走廊安全路由与控制链路降级原型系统，并配套完成了需求分析、概要设计、详细设计与用户使用手册四份工程文档。实测结果表明：网络层可在无修改 INET 源码的前提下，100% 拦截无密伪造应答、通过边缘站回执证伪内部高序列号欺骗，并在主路黑洞故障后 {detect_dur:.1f} s 触发切路、{first_ping_dur:.3f} s 恢复业务连通（相邻探测回执间隔 {inter_ack_gap_s:.3f} s，14 s 后 PDR 恢复 100.0%）；控制层基于真实 UDP 与 MAVLink v2 13 B 原生签名尾拦截了全部 {c3_total_rej} 类恶意与边界异常帧，实现了警戒指令限速 1.5 m/s、断联 5.0 s 锁存及定高 2.50 m 安全折返起点着陆上锁。两套子系统分别通过独立实验核验，其网络恢复与回执间隔在时序预算上均小于控制侧 5.0 s 锁存门槛，为后续跨层联合仿真与实机飞试奠定了清晰基线。</p>

<h2>作者分工与个人签名</h2>
<table class="sig-table">
  <caption>表 6　小组成员分工与个人签名栏</caption>
  <thead>
    <tr><th style="width:14%;">成员姓名</th><th style="width:10%;">角色</th><th style="width:52%;">原型系统与本报告完成内容</th><th style="width:24%;text-align:center;">个人签名</th></tr>
  </thead>
  <tbody>
    <tr>
      <td>詹笙平</td>
      <td>实现</td>
      <td>负责网络层安全路由子系统（<code>omnetpp_secure_aodv</code>）调试与实测，修正 INET 分块校验、计数与图形坐标同步，完成 5 组仿真、<code>Qtenv_Case2b.mp4</code> 录屏与验收脚本；撰写本报告第 3 章与第 5.1 节网络实测分析。</td>
      <td style="text-align:center;vertical-align:middle;">{sig_cell_html(sig_dir, "zhan")}</td>
    </tr>
    <tr>
      <td>于彤</td>
      <td>设计</td>
      <td>负责跨层总体架构与时序协调设计、控制链路 <code>MAVLink v2</code> 签名网桥及 <code>demo_console</code> 真实 UDP 验证套件开发（生成 5 组 CSV 与图 4～图 6）；撰写本报告第 1、2、4、5.2、6 章及全文统稿排版。</td>
      <td style="text-align:center;vertical-align:middle;">{sig_cell_html(sig_dir, "yu")}</td>
    </tr>
    <tr>
      <td>李昊东</td>
      <td>审核</td>
      <td>负责机载三级降级状态机与验收用例判据核对，审校 <code>01_需求分析说明书</code>、<code>04_用户使用手册</code> 与表 1～表 6 数据一致性，复核实验边界说明与 GB/T 7714 参考文献格式。</td>
      <td style="text-align:center;vertical-align:middle;">{sig_cell_html(sig_dir, "li")}</td>
    </tr>
  </tbody>
</table>

<h2>参考文献</h2>
<ol class="refs">
  <li>VARGA A, HORNIG R. An overview of the OMNeT++ simulation environment[C]//Proceedings of the 1st International Conference on Simulation Tools and Techniques for Communications, Networks and Systems &amp; Workshops (Simutools). Brussels: ICST, 2008: 1-10.</li>
  <li>PERKINS C, BELDING-ROYER E, DAS S. Ad hoc On-Demand Distance Vector (AODV) routing: RFC 3561[R/OL]. IETF, <span class="nw">2003-07</span> <span class="nw">[2026-11-24]</span>. <span class="ref-url">https://www.rfc-editor.org/rfc/rfc3561</span>.</li>
  <li>MEIER L, HONEGGER D, POLLEFEYS M. PX4: A node-based multithreaded open source robotics framework for deeply embedded platforms[C]//2015 IEEE International Conference on Robotics and Automation (ICRA). Piscataway: IEEE, 2015: 6235-6240.</li>
  <li>TSAO K Y, GIRDLER T, VASSILAKIS V G. A survey of cyber security threats and solutions for UAV communications and flying ad-hoc networks[J]. Ad Hoc Networks, 2022, 133: 102894.</li>
  <li>KWON Y M, YU J, CHO B M, et al. Empirical analysis of MAVLink protocol vulnerability for attacking unmanned aerial vehicles[J]. IEEE Access, 2018, 6: 43203-43212.</li>
  <li>GUERRERO-ZAPATA M, ASOKAN N. Securing ad hoc routing protocols[C]//Proceedings of the 1st ACM Workshop on Wireless Security (WiSE). New York: ACM, 2002: 1-10.</li>
  <li>KRAWCZYK H, BELLARE M, CANETTI R. HMAC: Keyed-hashing for message authentication: RFC 2104[R/OL]. IETF, <span class="nw">1997-02</span> <span class="nw">[2026-12-27]</span>. <span class="ref-url">https://www.rfc-editor.org/rfc/rfc2104</span>.</li>
  <li>EASTLAKE D, HANSEN T. US secure hash algorithms (SHA and SHA-based HMAC and HKDF): RFC 6234[R/OL]. IETF, <span class="nw">2011-05</span> <span class="nw">[2026-12-27]</span>. <span class="ref-url">https://www.rfc-editor.org/rfc/rfc6234</span>.</li>
  <li>MAVLink Development Team. Message signing (authentication)[EB/OL]. <span class="nw">[2026-11-24]</span>. <span class="ref-url">https://mavlink.io/en/guide/message_signing.html</span>.</li>
</ol>
"""

    full_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>期末考查报告_无人车间巡检自组网安全与降级控制原型系统</title>
<style>
  @page {{
    size: A4 portrait;
    margin: 21mm 19mm 21mm 19mm;
    @top-center {{
      content: "2026 秋《智能无人机》课程期末考查总结报告";
      font-family: "Times New Roman", "Songti SC", "SimSun", serif;
      font-size: 8.5pt;
      color: #000000;
      border-bottom: 0.5pt solid #000000;
      padding-bottom: 2mm;
      margin-bottom: 4mm;
      width: 100%;
    }}
    @bottom-center {{
      content: counter(page) " / " counter(pages);
      font-family: "Times New Roman", "Songti SC", "SimSun", serif;
      font-size: 9pt;
      color: #000000;
    }}
  }}
  @page :first {{
    @top-center {{ content: none; border-bottom: none; }}
  }}
  * {{ box-sizing: border-box; color: #000000; background: transparent; }}
  body {{
    font-family: "Times New Roman", "Songti SC", "SimSun", serif;
    font-size: 10pt;
    line-height: 1.56;
    margin: 0;
    padding: 0;
    background: #FFFFFF;
    text-align: justify;
  }}
  .title-block {{
    text-align: center;
    margin-bottom: 11pt;
    padding-bottom: 8pt;
    border-bottom: 1pt solid #000000;
  }}
  h1 {{
    font-family: "Times New Roman", "Heiti SC", "SimHei", "Microsoft YaHei", sans-serif;
    font-size: 16pt;
    line-height: 1.32;
    font-weight: bold;
    margin: 0 0 6pt 0;
  }}
  .authors {{ font-size: 11pt; margin: 2pt 0; font-weight: bold; }}
  .meta {{ font-size: 9pt; margin: 2pt 0; }}
  .affil-note {{ font-size: 8.5pt; margin: 3pt 0 0 0; line-height: 1.35; }}
  .abstract-box {{
    margin: 8pt 0 10pt 0;
    padding: 7pt 10pt;
    border-top: 0.75pt solid #000000;
    border-bottom: 0.75pt solid #000000;
    font-size: 9.2pt;
    line-height: 1.5;
  }}
  .keywords {{ margin-top: 4pt; }}
  h2 {{
    font-family: "Times New Roman", "Heiti SC", "SimHei", "Microsoft YaHei", sans-serif;
    font-size: 12pt;
    font-weight: bold;
    margin: 13pt 0 5pt 0;
    break-after: avoid;
    page-break-after: avoid;
  }}
  h3 {{
    font-family: "Times New Roman", "Heiti SC", "SimHei", "Microsoft YaHei", sans-serif;
    font-size: 10.5pt;
    font-weight: bold;
    margin: 8pt 0 3pt 0;
    break-after: avoid;
    page-break-after: avoid;
  }}
  p {{
    margin: 0 0 4.5pt 0;
    text-indent: 2em;
    orphans: 2;
    widows: 2;
  }}
  p.noindent {{ text-indent: 0; }}
  code {{
    font-family: "SF Mono", "Menlo", "Times New Roman", monospace;
    font-size: 8.6pt;
    padding: 0;
    background: transparent;
  }}
  table {{
    width: 100%;
    border-collapse: collapse;
    margin: 7pt 0 9pt 0;
    font-size: 8.2pt;
    line-height: 1.35;
    border-top: 1.4pt solid #000000;
    border-bottom: 1.4pt solid #000000;
    break-inside: avoid;
    page-break-inside: avoid;
  }}
  caption {{
    caption-side: top;
    text-align: center;
    font-family: "Times New Roman", "Heiti SC", "SimHei", "Microsoft YaHei", sans-serif;
    font-size: 9pt;
    font-weight: bold;
    margin-bottom: 3.5pt;
  }}
  thead {{ display: table-header-group; }}
  thead tr {{ border-bottom: 0.75pt solid #000000; }}
  th, td {{
    padding: 3.5pt 4pt;
    text-align: left;
    vertical-align: middle;
    border: none;
    background: transparent;
  }}
  th {{
    font-family: "Times New Roman", "Heiti SC", "SimHei", "Microsoft YaHei", sans-serif;
    font-weight: bold;
  }}
  tr {{ break-inside: avoid; page-break-inside: avoid; }}
  .nw {{ white-space: nowrap; }}
  table.t3 th, table.t3 td {{ padding: 3pt 3pt; font-size: 7.8pt; }}
  table.t3 code {{ font-size: 7.0pt; }}
  .sig-table td {{ padding: 6pt 5pt; }}
  .sig-slot {{
    border: 0.6pt dashed #000000;
    height: 14mm;
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 7.8pt;
    color: #000000;
  }}
  figure {{
    margin: 8pt 0 9pt 0;
    text-align: center;
    break-inside: avoid;
    page-break-inside: avoid;
  }}
  figure img {{ display: block; margin: 0 auto; }}
  figcaption {{
    font-family: "Times New Roman", "Songti SC", "SimSun", serif;
    font-size: 8.8pt;
    margin-top: 3pt;
    text-align: center;
  }}
  ol.refs {{
    list-style: none;
    counter-reset: ref;
    margin: 4pt 0 0 0;
    padding-left: 2.2em;
    font-size: 8.4pt;
    line-height: 1.44;
    text-align: left;
  }}
  ol.refs li {{
    counter-increment: ref;
    position: relative;
    margin-bottom: 2.5pt;
    word-break: normal;
    overflow-wrap: break-word;
  }}
  ol.refs li::before {{
    content: "[" counter(ref) "] ";
    position: absolute;
    left: -2.2em;
    font-family: "Times New Roman", serif;
  }}
  .ref-url {{
    overflow-wrap: anywhere;
    word-break: normal;
  }}
</style>
</head>
<body>
{body_html}
</body>
</html>
"""
    return full_html, body_html


def main() -> None:
    parser = argparse.ArgumentParser(description="Build Final Course Assessment Report PDF")
    parser.add_argument(
        "--out-pdf",
        default=str(WS_ROOT / "期末考查报告_无人车间巡检自组网安全与降级控制原型系统.pdf"),
    )
    parser.add_argument("--sig-dir", default="", help="Optional dir with zhan.*, yu.*, li.* signatures")
    parser.add_argument(
        "--require-signatures",
        action="store_true",
        help="Fail build unless zhan.*, yu.*, and li.* signature images are all present in --sig-dir",
    )
    args = parser.parse_args()

    omnet_json = REPO_ROOT / "omnetpp_secure_aodv/simulations/results/omnet_summary.json"
    udp_json = REPO_ROOT / "demo_console/results/udp_verification_summary.json"
    omnet_data = json.loads(omnet_json.read_text(encoding="utf-8"))
    udp_data = json.loads(udp_json.read_text(encoding="utf-8"))

    if len(omnet_data.get("configs", [])) != 5:
        raise SystemExit(f"ERROR: expected 5 OMNeT++ configs, got {len(omnet_data.get('configs', []))}")
    if udp_data.get("all_passed") is not True:
        raise SystemExit("ERROR: udp_verification_summary.json does not have all_passed == True")

    sig_dir = Path(args.sig_dir) if args.sig_dir else None
    if args.require_signatures:
        missing = [p for p in ("zhan", "yu", "li") if find_signature(sig_dir, p) is None]
        if missing:
            raise SystemExit(f"ERROR: --require-signatures set, missing signature files for: {missing}")

    full_html, body_html = render_html(omnet_data, udp_data, sig_dir)
    check_sequential_citations(body_html, expected_total=9)

    non_ws, word_tokens = cjk_word_count(body_html)
    # Sec 1..6 body-only slice (excluding title/abstract/signatures/references)
    sec1_idx = body_html.find("<h2>1 引言</h2>")
    sig_idx = body_html.find("<h2>作者分工与个人签名</h2>")
    sec_body = body_html[sec1_idx:sig_idx] if (sec1_idx >= 0 and sig_idx > sec1_idx) else body_html
    body_non_ws, body_tokens = cjk_word_count(sec_body)
    print(
        f"Report stats: total_non_ws={non_ws}, total_tokens={word_tokens} | "
        f"sec1_6_non_ws={body_non_ws}, sec1_6_tokens={body_tokens}"
    )
    if word_tokens > 9500 or body_tokens > 10000:
        raise SystemExit(f"ERROR: word count exceeds safe limit (total={word_tokens}, body={body_tokens})")

    out_pdf = Path(args.out_pdf).resolve()
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        tmp_html = Path(td) / "report.html"
        tmp_html.write_text(full_html, encoding="utf-8")
        cmd = [
            CHROME_BIN,
            "--headless=new",
            "--disable-gpu",
            "--no-pdf-header-footer",
            f"--print-to-pdf={out_pdf}",
            tmp_html.resolve().as_uri(),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0 or not out_pdf.is_file():
            sys.stderr.write(res.stdout + "\n" + res.stderr + "\n")
            raise SystemExit(f"Chrome PDF export failed (rc={res.returncode})")

    size_kb = out_pdf.stat().st_size / 1024
    print(f"Saved PDF: {out_pdf} ({size_kb:.1f} KB)")
    try:
        import pymupdf
        doc = pymupdf.open(str(out_pdf))
        print(f"PDF page count: {len(doc)}")
        doc.close()
    except ImportError:
        pass


if __name__ == "__main__":
    main()
