#!/usr/bin/env python3
"""Generate the 12-slide 10-minute 3-person relay defense deck (defense_slides.html).

Reads live verified metrics from omnet_summary.json & udp_verification_summary.json and
embeds all 5 verified raster PNG figures as base64 data URIs so the HTML deck is 100%
self-contained for browser playback, Chrome CDP layout audit, and hybrid PPTX/PDF export.
"""

from __future__ import annotations

import base64
import html
import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
OUT_HTML = Path(__file__).resolve().parent / "defense_slides.html"


def b64_img(rel_path: str) -> str:
    p = REPO_ROOT / rel_path
    data = base64.b64encode(p.read_bytes()).decode("ascii")
    return f"data:image/png;base64,{data}"


def esc_attr(text: str) -> str:
    return html.escape(text, quote=True)


def chrome_hd(sec_code: str, sec_label: str, speaker: str) -> str:
    return (
        '<div class="hd">'
        f'<div class="hd-l"><span class="sec-idx">{sec_code}</span>'
        f'<span class="hd-sep"></span><span class="hd-sec">{sec_label}</span></div>'
        f'<div class="hd-r">无人车间巡检自组网安全与降级控制原型系统　|　主讲：{speaker}</div>'
        '</div>'
        '<div class="hr-top"></div>'
    )


def chrome_ft(num: int, total: int, note: str) -> str:
    return (
        '<div class="hr-bot"></div>'
        '<div class="ft">'
        f'<span>{note}</span>'
        f'<span class="pg">{num:02d} <span class="pg-tot">/ {total:02d}</span></span>'
        '</div>'
    )


def svg_cover_corridor() -> str:
    return """
<svg viewBox="0 0 640 420" width="640" height="420" xmlns="http://www.w3.org/2000/svg" aria-label="双走廊示意图">
  <rect x="1" y="1" width="638" height="418" fill="#FFFFFF" stroke="#CBD5E1" stroke-width="1.5"/>
  <text x="28" y="38" font-family="PingFang SC, Heiti SC, sans-serif" font-size="18" font-weight="600" fill="#475569">双走廊拓扑示意（R = 786 m）</text>
  <!-- Primary corridor -->
  <polyline points="86,214 232,118 408,118 554,214" fill="none" stroke="#17365D" stroke-width="4"/>
  <!-- Backup corridor -->
  <polyline points="86,226 232,322 408,322 554,226" fill="none" stroke="#0F766E" stroke-width="3.5" stroke-dasharray="10 7"/>
  <!-- Spoofer dashed -->
  <line x1="168" y1="74" x2="96" y2="196" stroke="#A63226" stroke-width="2.5" stroke-dasharray="5 5"/>
  <!-- Cross non-adjacent reference -->
  <line x1="232" y1="142" x2="232" y2="298" stroke="#94A3B8" stroke-width="1.5" stroke-dasharray="4 6"/>
  <text x="242" y="226" font-family="Menlo, monospace" font-size="15" fill="#64748B">≥ 830 m</text>
  <!-- Nodes -->
  <circle cx="86" cy="220" r="28" fill="#17365D"/>
  <text x="86" y="227" text-anchor="middle" font-family="Menlo, sans-serif" font-size="20" font-weight="700" fill="#FFFFFF">N0</text>
  <text x="86" y="274" text-anchor="middle" font-family="PingFang SC, sans-serif" font-size="16" fill="#334155">巡检机</text>

  <circle cx="232" cy="118" r="24" fill="#FFFFFF" stroke="#17365D" stroke-width="3"/>
  <text x="232" y="125" text-anchor="middle" font-family="Menlo, sans-serif" font-size="18" font-weight="700" fill="#17365D">N1</text>

  <circle cx="408" cy="118" r="24" fill="#FFFFFF" stroke="#17365D" stroke-width="3"/>
  <text x="408" y="125" text-anchor="middle" font-family="Menlo, sans-serif" font-size="18" font-weight="700" fill="#17365D">N2</text>

  <circle cx="232" cy="322" r="24" fill="#FFFFFF" stroke="#0F766E" stroke-width="3"/>
  <text x="232" y="329" text-anchor="middle" font-family="Menlo, sans-serif" font-size="18" font-weight="700" fill="#0F766E">N3</text>

  <circle cx="408" cy="322" r="24" fill="#FFFFFF" stroke="#0F766E" stroke-width="3"/>
  <text x="408" y="329" text-anchor="middle" font-family="Menlo, sans-serif" font-size="18" font-weight="700" fill="#0F766E">N4</text>

  <circle cx="554" cy="220" r="28" fill="#0F172A"/>
  <text x="554" y="227" text-anchor="middle" font-family="Menlo, sans-serif" font-size="20" font-weight="700" fill="#FFFFFF">N5</text>
  <text x="554" y="274" text-anchor="middle" font-family="PingFang SC, sans-serif" font-size="16" fill="#334155">边缘站</text>

  <circle cx="168" cy="70" r="19" fill="#FFFFFF" stroke="#A63226" stroke-width="2.5"/>
  <text x="168" y="76" text-anchor="middle" font-family="Menlo, sans-serif" font-size="15" font-weight="700" fill="#A63226">N6</text>

  <!-- Legend -->
  <line x1="28" y1="386" x2="64" y2="386" stroke="#17365D" stroke-width="3.5"/>
  <text x="74" y="392" font-family="PingFang SC, sans-serif" font-size="16" fill="#334155">主路</text>
  <line x1="146" y1="386" x2="182" y2="386" stroke="#0F766E" stroke-width="3.5" stroke-dasharray="8 5"/>
  <text x="192" y="392" font-family="PingFang SC, sans-serif" font-size="16" fill="#334155">备路</text>
  <line x1="264" y1="386" x2="300" y2="386" stroke="#A63226" stroke-width="2.5" stroke-dasharray="5 5"/>
  <text x="310" y="392" font-family="PingFang SC, sans-serif" font-size="16" fill="#334155">外部注入</text>
  <text x="612" y="392" text-anchor="end" font-family="Menlo, monospace" font-size="16" fill="#64748B">N0-N5: 1350 m</text>
</svg>
"""


def svg_topology_detail() -> str:
    return """
<svg viewBox="0 0 980 560" width="980" height="560" xmlns="http://www.w3.org/2000/svg" aria-label="6+1双走廊物理拓扑">
  <rect x="1" y="1" width="978" height="558" fill="#FFFFFF" stroke="#CBD5E1" stroke-width="1.5"/>
  <text x="32" y="42" font-family="PingFang SC, Heiti SC, sans-serif" font-size="20" font-weight="600" fill="#17365D">6+1 节点物理坐标与射程验证（Tx 20 mW · -85 dBm · R = 786 m）</text>

  <!-- Primary edges -->
  <line x1="108" y1="292" x2="344" y2="146" stroke="#17365D" stroke-width="5"/>
  <line x1="344" y1="146" x2="636" y2="146" stroke="#17365D" stroke-width="5"/>
  <line x1="636" y1="146" x2="872" y2="292" stroke="#17365D" stroke-width="5"/>

  <!-- Backup edges -->
  <line x1="108" y1="292" x2="356" y2="438" stroke="#0F766E" stroke-width="4" stroke-dasharray="12 8"/>
  <line x1="356" y1="438" x2="636" y2="438" stroke="#0F766E" stroke-width="4" stroke-dasharray="12 8"/>
  <line x1="636" y1="438" x2="872" y2="292" stroke="#0F766E" stroke-width="4" stroke-dasharray="12 8"/>

  <!-- Spoofer edge -->
  <line x1="224" y1="92" x2="122" y2="264" stroke="#A63226" stroke-width="3" stroke-dasharray="6 6"/>

  <!-- Cross-corridor blocked -->
  <line x1="636" y1="184" x2="636" y2="400" stroke="#94A3B8" stroke-width="2" stroke-dasharray="5 7"/>
  <rect x="536" y="274" width="200" height="36" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1"/>
  <text x="636" y="299" text-anchor="middle" font-family="Menlo, monospace" font-size="18" fill="#475569">830.0 m (阻断)</text>

  <!-- Edge distance labels -->
  <rect x="200" y="218" width="96" height="28" fill="#FFFFFF"/>
  <text x="248" y="238" text-anchor="middle" font-family="Menlo, monospace" font-size="18" font-weight="600" fill="#17365D">604.8 m</text>
  <text x="490" y="128" text-anchor="middle" font-family="Menlo, monospace" font-size="18" font-weight="600" fill="#17365D">460.0 m (+4.67 dB)</text>
  <text x="774" y="198" text-anchor="middle" font-family="Menlo, monospace" font-size="18" font-weight="600" fill="#17365D">612.1 m</text>
  <text x="204" y="394" text-anchor="middle" font-family="Menlo, monospace" font-size="18" font-weight="600" fill="#0F766E">619.5 m</text>
  <text x="496" y="476" text-anchor="middle" font-family="Menlo, monospace" font-size="18" font-weight="600" fill="#0F766E">440.0 m (+5.05 dB)</text>
  <text x="776" y="394" text-anchor="middle" font-family="Menlo, monospace" font-size="18" font-weight="600" fill="#0F766E">612.1 m</text>
  <text x="114" y="156" text-anchor="middle" font-family="Menlo, monospace" font-size="17" font-weight="600" fill="#A63226">318.3 m</text>

  <!-- N0..N6 -->
  <circle cx="108" cy="292" r="36" fill="#17365D"/>
  <text x="108" y="299" text-anchor="middle" font-family="Menlo, sans-serif" font-size="22" font-weight="700" fill="#FFFFFF">N0</text>
  <text x="108" y="352" text-anchor="middle" font-family="PingFang SC, sans-serif" font-size="18" fill="#0F172A">巡检机</text>

  <circle cx="344" cy="146" r="32" fill="#FFFFFF" stroke="#17365D" stroke-width="3.5"/>
  <text x="344" y="153" text-anchor="middle" font-family="Menlo, sans-serif" font-size="20" font-weight="700" fill="#17365D">N1</text>
  <text x="344" y="102" text-anchor="middle" font-family="PingFang SC, sans-serif" font-size="16" fill="#A63226">用例 2b 黑洞</text>

  <circle cx="636" cy="146" r="32" fill="#FFFFFF" stroke="#17365D" stroke-width="3.5"/>
  <text x="636" y="153" text-anchor="middle" font-family="Menlo, sans-serif" font-size="20" font-weight="700" fill="#17365D">N2</text>

  <circle cx="356" cy="438" r="32" fill="#FFFFFF" stroke="#0F766E" stroke-width="3.5"/>
  <text x="356" y="445" text-anchor="middle" font-family="Menlo, sans-serif" font-size="20" font-weight="700" fill="#0F766E">N3</text>
  <text x="356" y="492" text-anchor="middle" font-family="PingFang SC, sans-serif" font-size="16" fill="#A63226">用例 2a 虚报</text>

  <circle cx="636" cy="438" r="32" fill="#FFFFFF" stroke="#0F766E" stroke-width="3.5"/>
  <text x="636" y="445" text-anchor="middle" font-family="Menlo, sans-serif" font-size="20" font-weight="700" fill="#0F766E">N4</text>

  <circle cx="872" cy="292" r="36" fill="#0F172A"/>
  <text x="872" y="299" text-anchor="middle" font-family="Menlo, sans-serif" font-size="22" font-weight="700" fill="#FFFFFF">N5</text>
  <text x="872" y="352" text-anchor="middle" font-family="PingFang SC, sans-serif" font-size="18" fill="#0F172A">边缘站</text>

  <circle cx="224" cy="92" r="24" fill="#FFFFFF" stroke="#A63226" stroke-width="3"/>
  <text x="224" y="99" text-anchor="middle" font-family="Menlo, sans-serif" font-size="17" font-weight="700" fill="#A63226">N6</text>
  <text x="316" y="78" text-anchor="start" font-family="PingFang SC, sans-serif" font-size="16" fill="#A63226">外部无密 (仅用例 1)</text>

  <!-- Footer bar inside SVG -->
  <line x1="32" y1="510" x2="948" y2="510" stroke="#E2E8F0" stroke-width="1.5"/>
  <text x="32" y="540" font-family="PingFang SC, sans-serif" font-size="17" fill="#334155">N0–N5 直线距离 1350 m · 跨跳距离 ≥ 982 m · 三项画布坐标回写全部关闭</text>
</svg>
"""


def svg_cross_layer_arch() -> str:
    return """
<svg viewBox="0 0 1728 380" width="1728" height="380" xmlns="http://www.w3.org/2000/svg" aria-label="三层解耦跨层架构">
  <defs>
    <marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto">
      <path d="M0 1 L10 5 L0 9 z" fill="#17365D"/>
    </marker>
  </defs>
  <!-- Box 1 (480px) -->
  <rect x="0" y="14" width="480" height="278" fill="#FFFFFF" stroke="#17365D" stroke-width="2.5"/>
  <rect x="0" y="14" width="480" height="58" fill="#17365D"/>
  <text x="26" y="52" font-family="PingFang SC, Heiti SC, sans-serif" font-size="23" font-weight="700" fill="#FFFFFF">1. 网络层安全路由（OMNeT++）</text>
  <text x="26" y="114" font-family="PingFang SC, sans-serif" font-size="21" fill="#0F172A">• 6+1 双走廊（N1→N2 / N3→N4）</text>
  <text x="26" y="158" font-family="PingFang SC, sans-serif" font-size="21" fill="#0F172A">• 16 B 认证尾部（含 8 B HMAC）</text>
  <text x="26" y="202" font-family="PingFang SC, sans-serif" font-size="21" fill="#0F172A">• 40 B N5 回执与 1 Hz 探测</text>
  <text x="26" y="256" font-family="Menlo, monospace" font-size="18" fill="#0F766E">实测：1.8 s 切路 · 2.19 s 首包</text>

  <!-- Arrow 1 -> 2 (144px clear gap, dashed to denote contract/separate test) -->
  <line x1="484" y1="154" x2="618" y2="154" stroke="#17365D" stroke-width="3.2" stroke-dasharray="9 6" marker-end="url(#ah)"/>
  <text x="551" y="136" text-anchor="middle" font-family="Menlo, monospace" font-size="16" fill="#334155">link_status</text>
  <text x="551" y="184" text-anchor="middle" font-family="PingFang SC, sans-serif" font-size="16" fill="#64748B">事件契约</text>

  <!-- Box 2 (480px) -->
  <rect x="624" y="14" width="480" height="278" fill="#FFFFFF" stroke="#0F172A" stroke-width="2.5"/>
  <rect x="624" y="14" width="480" height="58" fill="#0F172A"/>
  <text x="650" y="52" font-family="PingFang SC, Heiti SC, sans-serif" font-size="23" font-weight="700" fill="#FFFFFF">2. 控制签名网桥（UDP 14555）</text>
  <text x="650" y="114" font-family="PingFang SC, sans-serif" font-size="21" fill="#0F172A">• 单一外部入口隔离明文帧</text>
  <text x="650" y="158" font-family="PingFang SC, sans-serif" font-size="21" fill="#0F172A">• MAVLink v2 13 B 原生签名尾</text>
  <text x="650" y="202" font-family="PingFang SC, sans-serif" font-size="21" fill="#0F172A">• 12 级检验 + 防重放与数值校验</text>
  <text x="650" y="256" font-family="Menlo, monospace" font-size="18" fill="#0F766E">白名单：msgid 84 / 39001</text>

  <!-- Arrow 2 -> 3 (144px clear gap) -->
  <line x1="1108" y1="154" x2="1242" y2="154" stroke="#17365D" stroke-width="3.5" marker-end="url(#ah)"/>
  <text x="1175" y="136" text-anchor="middle" font-family="PingFang SC, sans-serif" font-size="16" fill="#334155">已验签流</text>
  <text x="1175" y="184" text-anchor="middle" font-family="PingFang SC, sans-serif" font-size="16" fill="#64748B">拒收计数</text>

  <!-- Box 3 (480px) -->
  <rect x="1248" y="14" width="480" height="278" fill="#FFFFFF" stroke="#0F766E" stroke-width="2.5"/>
  <rect x="1248" y="14" width="480" height="58" fill="#0F766E"/>
  <text x="1274" y="52" font-family="PingFang SC, Heiti SC, sans-serif" font-size="23" font-weight="700" fill="#FFFFFF">3. 机载三级降级状态机</text>
  <text x="1274" y="114" font-family="PingFang SC, sans-serif" font-size="21" fill="#0F172A">• NORMAL：≤ 3.0 m/s 正常巡航</text>
  <text x="1274" y="158" font-family="PingFang SC, sans-serif" font-size="21" fill="#0F172A">• ALERT：≤ 1.5 m/s 冻结新航点</text>
  <text x="1274" y="202" font-family="PingFang SC, sans-serif" font-size="21" fill="#0F172A">• RETURN：5.0 s 锁存定高返航</text>
  <text x="1274" y="256" font-family="Menlo, monospace" font-size="18" fill="#0F766E">20 Hz 一阶模型 · PX4 部署包待飞试</text>

  <!-- Bottom timing budget bar with generous spacing -->
  <text x="0" y="338" font-family="PingFang SC, sans-serif" font-size="17" font-weight="600" fill="#0F766E">分别验证时序预算比较：故障至首包 2.19 s · 相邻探测回执间隔 3.18 s（均 &lt; 5.0 s 锁存门槛）</text>
  <text x="1728" y="338" text-anchor="end" font-family="Menlo, monospace" font-size="17" fill="#334155">return_timeout_s = 5.0 s</text>
  <rect x="0" y="356" width="756" height="14" fill="#0F766E"/>
  <rect x="756" y="356" width="343" height="14" fill="#17365D"/>
  <rect x="1099" y="356" width="629" height="14" fill="#E2E8F0"/>
</svg>
"""


def svg_mavlink_frame() -> str:
    return """
<svg viewBox="0 0 1728 240" width="1728" height="240" xmlns="http://www.w3.org/2000/svg" aria-label="MAVLink v2 13 B 签名帧结构">
  <!-- Header 10 B -->
  <rect x="0" y="36" width="380" height="118" fill="#FFFFFF" stroke="#0F172A" stroke-width="2.5"/>
  <text x="190" y="84" text-anchor="middle" font-family="Menlo, sans-serif" font-size="24" font-weight="700" fill="#0F172A">Header (10 B)</text>
  <text x="190" y="122" text-anchor="middle" font-family="Menlo, monospace" font-size="18" fill="#475569">0xFD · flag=0x01 · msgid</text>

  <!-- Payload -->
  <rect x="380" y="36" width="440" height="118" fill="#F1F5F9" stroke="#0F172A" stroke-width="2.5"/>
  <text x="600" y="84" text-anchor="middle" font-family="PingFang SC, sans-serif" font-size="24" font-weight="700" fill="#0F172A">紧凑业务载荷 (16 B / 8 B)</text>
  <text x="600" y="122" text-anchor="middle" font-family="Menlo, monospace" font-size="18" fill="#475569">NED 航点 (84) / 1 Hz 确认 (39001)</text>

  <!-- CRC 2 B -->
  <rect x="820" y="36" width="218" height="118" fill="#FFFFFF" stroke="#0F172A" stroke-width="2.5"/>
  <text x="929" y="84" text-anchor="middle" font-family="Menlo, sans-serif" font-size="24" font-weight="700" fill="#0F172A">CRC (2 B)</text>
  <text x="929" y="122" text-anchor="middle" font-family="Menlo, monospace" font-size="18" fill="#475569">MCRF4XX</text>

  <!-- Highlighted 13 B signature trailer -->
  <rect x="1038" y="36" width="146" height="118" fill="#17365D" stroke="#17365D" stroke-width="2.5"/>
  <text x="1111" y="84" text-anchor="middle" font-family="Menlo, sans-serif" font-size="21" font-weight="700" fill="#FFFFFF">link_id</text>
  <text x="1111" y="122" text-anchor="middle" font-family="Menlo, monospace" font-size="18" fill="#E2E8F0">1 B</text>

  <rect x="1184" y="36" width="272" height="118" fill="#17365D" stroke="#17365D" stroke-width="2.5"/>
  <line x1="1184" y1="42" x2="1184" y2="148" stroke="#64748B" stroke-width="1.5"/>
  <text x="1320" y="84" text-anchor="middle" font-family="Menlo, sans-serif" font-size="21" font-weight="700" fill="#FFFFFF">timestamp_10us</text>
  <text x="1320" y="122" text-anchor="middle" font-family="Menlo, monospace" font-size="18" fill="#E2E8F0">6 B (严格递增防重放)</text>

  <rect x="1456" y="36" width="272" height="118" fill="#17365D" stroke="#17365D" stroke-width="2.5"/>
  <line x1="1456" y1="42" x2="1456" y2="148" stroke="#64748B" stroke-width="1.5"/>
  <text x="1592" y="84" text-anchor="middle" font-family="Menlo, sans-serif" font-size="21" font-weight="700" fill="#FFFFFF">SHA-256[:6]</text>
  <text x="1592" y="122" text-anchor="middle" font-family="Menlo, monospace" font-size="18" fill="#E2E8F0">6 B (恒定时间比对)</text>

  <!-- Bracket label for signature trailer -->
  <line x1="1038" y1="18" x2="1728" y2="18" stroke="#17365D" stroke-width="2"/>
  <text x="1383" y="12" text-anchor="middle" font-family="PingFang SC, sans-serif" font-size="17" font-weight="700" fill="#17365D">MAVLink v2 原生 13 B 签名尾</text>
  <text x="0" y="198" font-family="Menlo, monospace" font-size="19" fill="#0F172A">sig6 = SHA-256(secret_key_32B || frame[0 : 10+N+2] || link_id || timestamp_10us)[:6]</text>
  <text x="0" y="230" font-family="PingFang SC, sans-serif" font-size="17" fill="#64748B">说明：签名航点总长 41 B，签名确认帧总长 33 B；不宣称与 PX4 原生 53 B 航点线缆载荷直接互操作。</text>
</svg>
"""


def svg_state_machine() -> str:
    return """
<svg viewBox="0 0 920 560" width="920" height="560" xmlns="http://www.w3.org/2000/svg" aria-label="三级安全降级状态机">
  <defs>
    <marker id="as" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto">
      <path d="M0 1 L10 5 L0 9 z" fill="#0F172A"/>
    </marker>
    <marker id="at" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto">
      <path d="M0 1 L10 5 L0 9 z" fill="#0F766E"/>
    </marker>
    <marker id="ar" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto">
      <path d="M0 1 L10 5 L0 9 z" fill="#A63226"/>
    </marker>
  </defs>
  <rect x="1" y="1" width="918" height="558" fill="#FFFFFF" stroke="#CBD5E1" stroke-width="1.5"/>

  <!-- NORMAL -->
  <rect x="170" y="38" width="580" height="114" fill="#FFFFFF" stroke="#0F766E" stroke-width="3"/>
  <rect x="170" y="38" width="16" height="114" fill="#0F766E"/>
  <text x="214" y="84" font-family="Menlo, PingFang SC, sans-serif" font-size="28" font-weight="700" fill="#0F766E">NORMAL　正常巡航态</text>
  <text x="214" y="124" font-family="PingFang SC, sans-serif" font-size="22" fill="#334155">水平速度上限 ≤ 3.0 m/s · 接受已验签外部航点</text>

  <!-- NORMAL <-> ALERT -->
  <line x1="360" y1="152" x2="360" y2="222" stroke="#0F172A" stroke-width="2.8" marker-end="url(#as)"/>
  <text x="342" y="180" text-anchor="end" font-family="PingFang SC, sans-serif" font-size="18" fill="#0F172A">5 s 内拒收 ≥ 3 次</text>
  <text x="342" y="206" text-anchor="end" font-family="PingFang SC, sans-serif" font-size="18" fill="#0F172A">或 ROUTE_SWITCH</text>

  <line x1="560" y1="224" x2="560" y2="154" stroke="#0F766E" stroke-width="2.8" stroke-dasharray="7 5" marker-end="url(#at)"/>
  <text x="578" y="180" text-anchor="start" font-family="PingFang SC, sans-serif" font-size="18" fill="#0F766E">净空满 5.0 s 且滑窗清零</text>
  <text x="578" y="206" text-anchor="start" font-family="PingFang SC, sans-serif" font-size="18" fill="#0F766E">（确认帧未超时）</text>

  <!-- ALERT -->
  <rect x="170" y="226" width="580" height="114" fill="#F8FAFC" stroke="#17365D" stroke-width="3"/>
  <rect x="170" y="226" width="16" height="114" fill="#17365D"/>
  <text x="214" y="272" font-family="Menlo, PingFang SC, sans-serif" font-size="28" font-weight="700" fill="#17365D">ALERT　警戒限速态</text>
  <text x="214" y="312" font-family="PingFang SC, sans-serif" font-size="22" fill="#334155">水平速度上限 ≤ 1.5 m/s · 忽略新外部航点</text>

  <!-- ALERT -> ISOLATED_RETURN -->
  <line x1="460" y1="340" x2="460" y2="404" stroke="#A63226" stroke-width="3" marker-end="url(#ar)"/>
  <text x="480" y="370" text-anchor="start" font-family="PingFang SC, sans-serif" font-size="18" font-weight="600" fill="#A63226">确认超时 ≥ 5.0 s（最高优先级）或双路中断</text>
  <text x="480" y="394" text-anchor="start" font-family="PingFang SC, sans-serif" font-size="17" fill="#64748B">置位 latched = True，禁止中途解锁</text>

  <!-- Direct NORMAL -> ISOLATED_RETURN -->
  <path d="M 170 94 L 96 94 L 96 462 L 166 462" fill="none" stroke="#A63226" stroke-width="2.5" marker-end="url(#ar)"/>
  <text x="72" y="278" text-anchor="middle" font-family="PingFang SC, sans-serif" font-size="18" font-weight="600" fill="#A63226" transform="rotate(-90 72 278)">超时 ≥ 5.0 s 直达锁存</text>

  <!-- ISOLATED_RETURN -->
  <rect x="170" y="408" width="580" height="118" fill="#0F172A" stroke="#0F172A" stroke-width="3"/>
  <rect x="170" y="408" width="16" height="118" fill="#A63226"/>
  <text x="214" y="454" font-family="Menlo, PingFang SC, sans-serif" font-size="27" font-weight="700" fill="#FFFFFF">ISOLATED_RETURN　锁存返航</text>
  <text x="214" y="494" font-family="PingFang SC, sans-serif" font-size="21" fill="#E2E8F0">定高 2.50 m 折返 (0, 0) → 降落上锁后方可复位</text>
</svg>
"""


def parse_inter_ack_gap_s() -> float:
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


def build_deck() -> str:
    omnet = json.loads((REPO_ROOT / "omnetpp_secure_aodv/simulations/results/omnet_summary.json").read_text(encoding="utf-8"))
    udp = json.loads((REPO_ROOT / "demo_console/results/udp_verification_summary.json").read_text(encoding="utf-8"))
    if len(omnet.get("configs", [])) != 5:
        raise SystemExit(f"ERROR: expected 5 OMNeT++ configs, got {len(omnet.get('configs', []))}")
    if udp.get("all_passed") is not True:
        raise SystemExit("ERROR: udp_verification_summary.json does not have all_passed == True")

    oc = {r["config"]: r for r in omnet["configs"]}
    uc = {s["scenario"]: s for s in udp["scenarios"]}
    ext_cnt = len(udp["extended_checks"]["checks"])

    img_pdr = b64_img("omnetpp_secure_aodv/simulations/results/omnet_pdr_comparison.png")
    img_bh = b64_img("omnetpp_secure_aodv/simulations/results/omnet_blackhole_timeline.png")
    img_c3 = b64_img("demo_console/results/ctrl_case3_interception.png")
    img_c4 = b64_img("demo_console/results/ctrl_case4_alert_speed.png")
    img_c5 = b64_img("demo_console/results/ctrl_case5_isolated_return.png")

    c2on = oc["Case2b_BlackholeDefense"]
    c2off = oc["Case2b_BlackholeNoDefense"]
    c1 = oc["Case1_ExternalSpoofDefense"]
    c2a = oc["Case2a_SeqVerifyDisproof"]
    base = oc["Baseline_Clean"]
    uc3 = uc["Case3_SpoofAndReplay_UDP"]
    uc4 = uc["Case4_AlertSpeedLimit_UDP"]
    uc4b = uc["Case4b_RouteSwitchAlert_UDP"]
    uc5 = uc["Case5_IsolatedReturnLatch_UDP"]

    c3_core_rej = int(uc3["reject_total"])
    c3_total_rej = c3_core_rej + ext_cnt
    pre_latch_x = uc5.get("pre_latch_pos_x_m", uc5["latch_pos_x_m"])
    ping_rec_s = c2on["first_ping_after_switch_s"] - 12.0
    sw_t = c2on["switch_times_s"][0]
    inter_ack_gap_s = parse_inter_ack_gap_s()

    total = 12
    slides_html = f"""
<!-- SLIDE 1: COVER -->
<section class="slide s-cover is-active" data-notes="{esc_attr('第 1 棒詹笙平开场：点出课题、第二十届挑战杯背景与三人接力顺序。')}">
  <div class="cover-top">
    <span class="cover-tag">2026 秋《智能无人机》课程期末考查</span>
    <span class="cover-sub">依托项目：第二十届“挑战杯”全国大学生课外学术科技作品竞赛</span>
  </div>
  <div class="cover-left">
    <h1 class="cover-title">基于双走廊安全路由与<br/>消息签名的无人车间巡检<br/>自组网原型系统</h1>
    <p class="cover-desc">面向无 GNSS、地面 AGV 持续运行且禁入的无人车间，完成自组网安全路由仿真与控制链路签名降级验证。</p>
    <div class="relay-bar">
      <div class="relay-item"><b>第 1 棒 · 詹笙平</b><span>网络层安全路由（OMNeT++）</span></div>
      <div class="relay-item"><b>第 2 棒 · 于彤</b><span>跨层架构与签名网桥</span></div>
      <div class="relay-item"><b>第 3 棒 · 李昊东</b><span>三级状态机与验收总结</span></div>
    </div>
  </div>
  <div class="cover-right">{svg_cover_corridor()}</div>
  <div class="cover-ft"><span>10 分钟自述汇报 + 5 分钟程序演示</span><span class="pg">01 <span class="pg-tot">/ 12</span></span></div>
</section>

<!-- SLIDE 2: SEC.01 ZHAN - TOPOLOGY -->
<section class="slide" data-notes="{esc_attr('詹笙平：无人车间场景痛点与双走廊物理拓扑约束，N0-N5 直线 1350 m 超出单跳 786 m 射程，非邻接节点距离均 ≥ 830 m。')}">
  {chrome_hd("SEC.01", "网络层安全路由 · 场景与拓扑", "詹笙平")}
  <h2 class="stitle">无 GNSS 车间长廊多跳通信需要物理隔离的双路径</h2>
  <div class="s2-grid">
    <div class="s2-left">
      <div class="fact-list">
        <div class="fact-item"><span class="fact-k">01</span><div><b>长廊超距</b><p>N0 至边缘站 N5 相距 1350 m，超出单跳射程 786 m。</p></div></div>
        <div class="fact-item"><span class="fact-k">02</span><div><b>两类威胁</b><p>外部无密伪造 RREP，以及内部持密中继虚报与丢包。</p></div></div>
        <div class="fact-item"><span class="fact-k">03</span><div><b>物理防串路</b><p>跨走廊间距 ≥ 830 m，确保主备路径可独立切换。</p></div></div>
      </div>
      <div class="kpi-dark">
        <div class="kpi-lbl">用例 2b 实测业务恢复耗时</div>
        <div class="kpi-num" data-single-line="true">{ping_rec_s:.2f} s</div>
        <div class="kpi-sub">从 t=12.0 s 故障到首个恢复回包</div>
      </div>
    </div>
    <div class="s2-right">{svg_topology_detail()}</div>
  </div>
  {chrome_ft(2, total, "OMNeT++ 6.2.0 / INET 4.5.4 · seed-set = 0 · 静态位置无移动")}
</section>

<!-- SLIDE 3: SEC.01 ZHAN - CONTROL PLANE -->
<section class="slide" data-notes="{esc_attr('詹笙平：更新路由表前加两道检查。第一道群组 HMAC 拦无密 N6 的 8 份伪造；第二道 N5 回执证伪持密 N3 的 999 虚报。')}">
  {chrome_hd("SEC.01", "网络层安全路由 · 控制面防线", "詹笙平")}
  <h2 class="stitle">更新路由表前的两道检查：先验来源，再核真实性</h2>
  <div class="two-col">
    <div class="panel">
      <div class="panel-hd navy">第一道 · 用例 1（外部伪造）</div>
      <div class="panel-body">
        <p class="lead">逐跳验 <b>16 B</b> 认证尾（含 8 B HMAC，优先级 -10）。</p>
        <ul class="pts">
          <li>覆盖目的、序列号、源与跳数</li>
          <li>保留原字节供 UDP 校验</li>
          <li>N6 错签 <b>{c1['rrep_hmac_dropped']} 份</b> 全拦</li>
        </ul>
        <div class="mini-kpi">
          <div class="mk"><b data-single-line="true">{c1['rrep_hmac_dropped']} / 8</b><span>首跳丢弃</span></div>
          <div class="mk"><b data-single-line="true">N1</b><span>主路不变</span></div>
        </div>
      </div>
    </div>
    <div class="panel">
      <div class="panel-hd teal">第二道 · 用例 2a（内部虚报）</div>
      <div class="panel-body">
        <p class="lead">N3 虚报 <b>999</b>（差值 998 &gt; 15）。</p>
        <ul class="pts">
          <li>沿旧路发 <b>40 B</b> 向 N5 核实</li>
          <li>12.325 s 回执为 <b>1</b></li>
          <li>屏蔽 N3 共 30 s</li>
        </ul>
        <div class="mini-kpi">
          <div class="mk"><b data-single-line="true">{c2a['verify_disproved']} 次</b><span>回执证伪</span></div>
          <div class="mk"><b data-single-line="true">{c2a['rrep_blocked_hop_dropped']} 份</b><span>屏蔽丢弃</span></div>
        </div>
      </div>
    </div>
  </div>
  <div class="takeaway">群组密钥仅辨持密；内部欺骗须由 N0–N5 密钥回执核实。</div>
  {chrome_ft(3, total, "无修改 INET 源码 · 注册二进制序列化器兼容 PcapRecorder")}
</section>

<!-- SLIDE 4: SEC.01 ZHAN - BLACKHOLE & QTENV -->
<section class="slide" data-notes="{esc_attr('詹笙平：用例 2b 结合 1 Hz 探测与 0.8 s 超时；这里提示现场播放 Qtenv_Case2b.mp4 的 00:20 至 00:40。')}">
  {chrome_hd("SEC.01", "网络层安全路由 · 数据面探测切路", "詹笙平")}
  <h2 class="stitle">黑洞故障 1.8 s 触发屏蔽切路，2.19 s 经备路恢复业务回包</h2>
  <div class="chart-split">
    <div class="chart-box">
      <img src="{img_bh}" alt="黑洞对照 RTT 时间线" />
      <div class="img-cap">图：用例 2b 无防护（上）与有防护（下）Ping 回包 RTT 时间线</div>
    </div>
    <div class="side-col">
      <div class="kpi-dark compact">
        <div class="kpi-lbl">探测切路 / 业务恢复</div>
        <div class="kpi-num md" data-single-line="true">{sw_t - 12.0:.1f} s / {ping_rec_s:.2f} s</div>
        <div class="kpi-sub">仅丢失序号 18–21 共 4 个 Ping</div>
      </div>
      <div class="step-list">
        <div class="step"><b>12.0 s</b><span>N1 开始丢弃转发业务包</span></div>
        <div class="step"><b>12.8 s</b><span>第 1 次 1 Hz 探测超时（主路变红）</span></div>
        <div class="step"><b>13.8 s</b><span>第 2 次超时，屏蔽 N1 并清除旧路由</span></div>
        <div class="step"><b>14.19 s</b><span>经 N3→N4 收到首个探测与 Ping 回包</span></div>
      </div>
      <div class="cue-box">现场视频段：<b>Qtenv_Case2b.mp4</b>（00:20 – 00:40）<br/>半速实录与 Cmdenv 80 条回包逐条一致</div>
    </div>
  </div>
  {chrome_ft(4, total, "1 Hz 探测单次等待 0.8 s · 屏蔽时长 30 s · 连续 2 次超时触发")}
</section>

<!-- SLIDE 5: SEC.01 ZHAN - SUMMARY & HANDOFF -->
<section class="slide" data-notes="{esc_attr('詹笙平收尾：5 组实测对比表，解释 95.2% 全程与 100% 后窗差异，然后把话筒交给于彤。')}">
  {chrome_hd("SEC.01", "网络层安全路由 · 五组实测汇总", "詹笙平")}
  <h2 class="stitle">五组实测验证：防护组 14 s 后投递率由 0.0% 恢复至 100.0%</h2>
  <div class="chart-split">
    <div class="chart-box">
      <img src="{img_pdr}" alt="OMNeT++ 五组投递率对比" />
      <div class="img-cap">图：OMNeT++ 五组配置全程与 14 s 起端到端 Ping PDR 对比</div>
    </div>
    <div class="side-col wide">
      <table class="dtab">
        <thead>
          <tr><th>配置</th><th>全程</th><th>14 s 起</th><th>关键证据</th></tr>
        </thead>
        <tbody>
          <tr><td>干净基线</td><td>{base['pdr_pct']:.1f}%</td><td>{base['post_attack_pdr_pct']:.1f}%</td><td>HMAC 过 3 次</td></tr>
          <tr><td>用例 1 错签</td><td>{c1['pdr_pct']:.1f}%</td><td>{c1['post_attack_pdr_pct']:.1f}%</td><td>拦 {c1['rrep_hmac_dropped']} 份</td></tr>
          <tr><td>用例 2a 虚报</td><td>{c2a['pdr_pct']:.1f}%</td><td>{c2a['post_attack_pdr_pct']:.1f}%</td><td>证伪 1 · 拦 3</td></tr>
          <tr class="row-bad"><td>用例 2b 无防护</td><td>{c2off['pdr_pct']:.1f}%</td><td>{c2off['post_attack_pdr_pct']:.1f}%</td><td>丢 {c2off['blackhole_data_dropped']} 包</td></tr>
          <tr class="row-ok"><td>用例 2b 有防护</td><td>{c2on['pdr_pct']:.1f}%</td><td>{c2on['post_attack_pdr_pct']:.1f}%</td><td>超时 2 · 切路 1</td></tr>
        </tbody>
      </table>
      <div class="handoff-box">
        <div class="ho-t">交接第 2 棒 · 于彤</div>
        <p>分别验证时序比较：首包 <b>{ping_rec_s:.2f} s</b>、相邻回执间隔 <b>{inter_ack_gap_s:.2f} s &lt; 5.0 s</b> 门槛。若链路失效或指令伪造，由控制层验签降级。</p>
      </div>
    </div>
  </div>
  {chrome_ft(5, total, "全程 84 个 Ping（0.5 s 间隔）· 后窗为 t ≥ 14 s 发出的 62 个请求")}
</section>

<!-- SLIDE 6: SEC.02 YU - ARCHITECTURE -->
<section class="slide" data-notes="{esc_attr('第 2 棒于彤接棒：说明跨层三层架构、密钥分层隔离、分别验证下的时序预算比较，以及控制侧双载体诚实口径。')}">
  {chrome_hd("SEC.02", "跨层架构与签名网桥 · 总体设计", "于彤")}
  <h2 class="stitle">三层解耦架构：分别验证并按时序预算衔接恢复与锁存</h2>
  <div class="s6-arch">{svg_cross_layer_arch()}</div>
  <div class="three-cards">
    <div class="card">
      <h3>密钥分层隔离</h3>
      <p>中继仅持群组密钥，无核实与控制密钥，单点失陷无法伪造航点。</p>
    </div>
    <div class="card">
      <h3>时序预算比较</h3>
      <p>网络首包 2.19 s、回执间隔 3.18 s，均小于 5.0 s 锁存门槛（分别验证）。</p>
    </div>
    <div class="card">
      <h3>双载体共用内核</h3>
      <p>核心解耦 ROS 2；控制侧由真实 UDP 与一阶模型实测，PX4 包待飞试。</p>
    </div>
  </div>
  {chrome_ft(6, total, "设计原则：低算力对称密码 · 零外部证书依赖 · 单一外部控制入口")}
</section>

<!-- SLIDE 7: SEC.02 YU - MAVLINK SIGNING -->
<section class="slide" data-notes="{esc_attr('于彤：展示 MAVLink v2 13 B 原生签名尾帧格式、紧凑载荷说明，以及 12 级有序验签流水线。')}">
  {chrome_hd("SEC.02", "跨层架构与签名网桥 · 报文签名", "于彤")}
  <h2 class="stitle">单一 UDP 14555 入口复用 MAVLink v2 原生 13 B 签名尾</h2>
  <div class="s7-wire">{svg_mavlink_frame()}</div>
  <div class="two-col compact-mt">
    <div class="panel">
      <div class="panel-hd dark">核心防护策略</div>
      <div class="panel-body">
        <ul class="pts">
          <li>拒收普通心跳（<code>msgid=0</code>，含已签帧）</li>
          <li>仅白名单放行航点（<code>84</code>）与 1 Hz 确认（<code>39001</code>）</li>
          <li>先查精确载荷长度，并拦截 NaN / 越界坐标</li>
          <li>验证器支持启动底限（独立边界验证，节点可配）</li>
        </ul>
      </div>
    </div>
    <div class="panel">
      <div class="panel-hd navy">12 级有序验签流水线</div>
      <div class="panel-body">
        <div class="pipe-row"><b>1–3</b><span>魔数 <code>0xFD</code> · 已知消息 · 白名单</span></div>
        <div class="pipe-row"><b>4–6</b><span>精确载荷 · 总长一致 · CRC-16</span></div>
        <div class="pipe-row"><b>7–9</b><span>签名标志位 · <code>sysid</code> · <code>link_id</code></span></div>
        <div class="pipe-row"><b>10–12</b><span>6 B 摘要 · 单调防重放 · 非有限/越界值拦截</span></div>
      </div>
    </div>
  </div>
  {chrome_ft(7, total, "协议实现：mavlink_signer.py · 对称 SHA-256 截断 6 B + 48-bit 时间戳")}
</section>

<!-- SLIDE 8: SEC.02 YU - CASE 3 -->
<section class="slide" data-notes="{esc_attr('于彤：用例 3 真实 OS UDP 实测，3 类核心攻击与 6 类边界帧共 9/9 全部拒收，目标保持 18.0 m，然后交给李昊东。')}">
  {chrome_hd("SEC.02", "跨层架构与签名网桥 · 用例 3 实测", "于彤")}
  <h2 class="stitle">用例 3 真实 UDP 实测：{c3_total_rej} 类攻击与边界畸形帧全部被拒收</h2>
  <div class="chart-split">
    <div class="chart-box">
      <img src="{img_c3}" alt="用例 3 报文验签与目标保持" />
      <div class="img-cap">图：用例 3 报文拒收结果与注入攻击期间目标航点位置曲线（真实 UDP）</div>
    </div>
    <div class="side-col">
      <div class="kpi-dark compact">
        <div class="kpi-lbl">异常与边界帧拒收率</div>
        <div class="kpi-num" data-single-line="true">{c3_total_rej} / {c3_total_rej}</div>
        <div class="kpi-sub">合法航点 41 B 放行 · 目标误差 {uc3['target_error_m']:.1f} m</div>
      </div>
      <ul class="pts side-pts">
        <li><b>核心 {c3_core_rej} 类</b>：未签名 / 错签 / 重放全拒</li>
        <li><b>边界 {ext_cnt} 类</b>：错 link_id、短载荷、已签心跳 0、非法 sysid、旧戳、NaN 坐标全拒</li>
        <li><b>航点锁定</b>：全程保持 <b>18.0 m</b>（NORMAL）</li>
      </ul>
      <div class="handoff-box small">
        <div class="ho-t">交接第 3 棒 · 李昊东</div>
        <p>连续错签或确认中断时如何降速返航？</p>
      </div>
    </div>
  </div>
  {chrome_ft(8, total, f"AF_INET/SOCK_DGRAM 127.0.0.1 实测 · 18/18 收发 + {ext_cnt}/{ext_cnt} 边界检查")}
</section>

<!-- SLIDE 9: SEC.03 LI - STATE MACHINE -->
<section class="slide" data-notes="{esc_attr('第 3 棒李昊东接棒：讲解三级安全降级状态机、为何不能原地盲降以及锁存优先级。')}">
  {chrome_hd("SEC.03", "机载降级状态机与验收 · 状态逻辑", "李昊东")}
  <h2 class="stitle">三级降级状态机：用限速缓冲与锁存折返杜绝 AGV 区盲降</h2>
  <div class="s9-grid">
    <div class="s9-left">{svg_state_machine()}</div>
    <div class="s9-right">
      <div class="rule-card">
        <b>01　超时锁存最高优先级</b>
        <p>中断满 5.0 s 或双路全断，立即覆盖正常/警戒态并锁存返航。</p>
      </div>
      <div class="rule-card">
        <b>02　中途恢复发包不解锁</b>
        <p>锁存后拒收恢复确认与新航点，避免间歇链路诱发折返抖动。</p>
      </div>
      <div class="rule-card">
        <b>03　定高折返着陆上锁</b>
        <p>保持 2.50 m 返 (0, 0) 上方降落，仅上锁后允许本地复位。</p>
      </div>
    </div>
  </div>
  {chrome_ft(9, total, "核心实现：safety_logic.py（纯 Python 解耦，与 ROS 2 节点及演示台同源）")}
</section>

<!-- SLIDE 10: SEC.03 LI - CASE 4 -->
<section class="slide" data-notes="{esc_attr('李昊东：用例 4 连续 3 次错签在 6.00 s 进入 ALERT 限速 1.5 m/s，8.00 s 忽略合法航点，11.05 s 净空恢复；并补充 Case4b 跨层切路通知。')}">
  {chrome_hd("SEC.03", "机载降级状态机与验收 · 用例 4 实测", "李昊东")}
  <h2 class="stitle">用例 4：5 s 内连续 3 次错签触发 ALERT 限速与净空自动恢复</h2>
  <div class="chart-split">
    <div class="chart-box">
      <img src="{img_c4}" alt="用例 4 警戒限速与滑窗" />
      <div class="img-cap">图：用例 4 速度限幅曲线与 5 s 滑动拒收窗口计数（真实 UDP，一阶运动学模型）</div>
    </div>
    <div class="side-col">
      <div class="dual-kpi">
        <div class="kpi-dark mini">
          <div class="kpi-lbl">警戒指令限速（稳态）</div>
          <div class="kpi-num sm" data-single-line="true">{uc4['settled_alert_max_speed_mps']:.1f} m/s</div>
        </div>
        <div class="kpi-light mini">
          <div class="kpi-lbl">自动恢复时刻</div>
          <div class="kpi-num sm navy" data-single-line="true">{uc4['recovery_s']:.2f} s</div>
        </div>
      </div>
      <ul class="pts side-pts">
        <li><b>6.00 s 切态</b>：5.0 / 5.5 / 6.0 s 连发 3 次错签，指令限速压至 1.5 m/s</li>
        <li><b>8.00 s 冻结</b>：期间发来的合法航点 (80, 0) 被忽略</li>
        <li><b>11.05 s 恢复</b>：严格 <code>&lt; cutoff</code> 条件令滑窗次拍清零，速度回升至 {uc4['post_recovery_max_speed_mps']:.1f} m/s</li>
        <li><b>用例 4b</b>：<code>ROUTE_SWITCH</code> 通知在 {uc4b['alert_entry_s']:.2f} s 降速，{uc4b['recovery_s']:.2f} s 恢复</li>
      </ul>
    </div>
  </div>
  {chrome_ft(10, total, "AF_INET/SOCK_DGRAM 实测 · 27/27 UDP 收发 · 一阶运动学模型")}
</section>

<!-- SLIDE 11: SEC.03 LI - CASE 5 -->
<section class="slide" data-notes="{esc_attr('李昊东：用例 5 断联满 5.0 s 于 x=24.70 m AGV 区锁存，全程高度偏差 0.000 m，13/14/15 s 恢复确认、新航点、空中复位全拒，22.2 s 着陆上锁。')}">
  {chrome_hd("SEC.03", "机载降级状态机与验收 · 用例 5 实测", "李昊东")}
  <h2 class="stitle">用例 5：确认中断 5.0 s 锁存定高折返，拒收中途恢复确认</h2>
  <div class="chart-split">
    <div class="chart-box">
      <img src="{img_c5}" alt="用例 5 断联锁存定高折返" />
      <div class="img-cap">图：用例 5 走廊位置、巡航高度与确认超时计时三联曲线（一阶运动学模型）</div>
    </div>
    <div class="side-col">
      <div class="kpi-dark compact">
        <div class="kpi-lbl">返航段高度最大偏差</div>
        <div class="kpi-num" data-single-line="true">{uc5['max_return_alt_dev_m']:.3f} m</div>
        <div class="kpi-sub">全程保持 2.50 m · 最终 XY 误差 {uc5['final_xy_error_m']:.3f} m</div>
      </div>
      <div class="step-list">
        <div class="step"><b>10.00 s</b><span>停发满 5.0 s，在 x={pre_latch_x:.2f} m 处锁存</span></div>
        <div class="step"><b>13–15 s</b><span>恢复确认、新航点与空中复位均拒</span></div>
        <div class="step"><b>{uc5['land_trigger_s']:.1f} s</b><span>到达 (0, 0) 上方容差区，水平置零垂直降落</span></div>
        <div class="step"><b>{uc5['touchdown_s']:.1f} s</b><span>触地上锁，方允许本地人工复位</span></div>
      </div>
    </div>
  </div>
  {chrome_ft(11, total, "AF_INET/SOCK_DGRAM 实测 · 27/27 UDP 收发 · 杜绝走廊中段盲降")}
</section>

<!-- SLIDE 12: SEC.03 LI - SUMMARY, LIMITS & DEMO -->
<section class="slide" data-notes="{esc_attr('李昊东收束：交付清单、诚实实验边界与紧接着的 5 分钟三人接力现场演示路线。')}">
  {chrome_hd("SEC.03", "总结、实验边界与现场演示", "李昊东")}
  <h2 class="stitle">原型交付已核验闭环，进入 5 分钟程序演示</h2>
  <div class="s12-kpis">
    <div class="sk"><b data-single-line="true">5 / 5</b><span>OMNeT++ 实测 + 10 PCAP</span></div>
    <div class="sk"><b data-single-line="true">5 + {ext_cnt} + 9</b><span>UDP 场景 + 边界 + 单测</span></div>
    <div class="sk"><b data-single-line="true">4 + 1</b><span>工程文档 + 论文 PDF</span></div>
  </div>
  <div class="two-col s12-bot">
    <div class="panel">
      <div class="panel-hd dark">当前边界与下一步</div>
      <div class="panel-body">
        <ul class="pts">
          <li>单种子静态拓扑，待补多随机种子干扰</li>
          <li>两层分别验证，DUAL_LINK_DOWN 待联调</li>
          <li>控制侧为一阶模型，PX4 包待 SITL 飞试</li>
        </ul>
      </div>
    </div>
    <div class="panel">
      <div class="panel-hd teal">5 分钟现场演示（三人接力）</div>
      <div class="panel-body">
        <div class="pipe-row"><b>1m30s</b><span>詹笙平：<b>Qtenv_Case2b.mp4</b>（00:20–00:40）</span></div>
        <div class="pipe-row"><b>1m30s</b><span>于彤：点「演示 3」看真实 UDP 抓包</span></div>
        <div class="pipe-row"><b>1m40s</b><span>李昊东：点「演示 4 / 5」看限速折返</span></div>
        <div class="pipe-row"><b>0m20s</b><span>收尾：切第 2 页看 OMNeT++ 实测汇总</span></div>
      </div>
    </div>
  </div>
  {chrome_ft(12, total, "感谢各位老师聆听 · 詹笙平 / 于彤 / 李昊东")}
</section>
"""

    full_html = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>1229答辩PPT · 无人车间巡检自组网安全与降级控制原型系统</title>
<style>
:root {{
  --bg-canvas: #F8FAFC;
  --bg-surface: #FFFFFF;
  --bg-surface-alt: #F1F5F9;
  --bg-dark: #0F172A;
  --navy: #17365D;
  --teal: #0F766E;
  --brick: #A63226;
  --ink: #0F172A;
  --ink-2: #334155;
  --muted: #64748B;
  --rule: #CBD5E1;
  --f-sans: "PingFang SC", "Heiti SC", "Microsoft YaHei", sans-serif;
  --f-mono: "Menlo", "SF Mono", "Consolas", monospace;
}}
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
html, body {{ width: 100%; height: 100%; overflow: hidden; background: #0B1120; font-family: var(--f-sans); }}
body {{ -webkit-font-smoothing: antialiased; font-synthesis: none; }}
#stage, .deck {{ position: absolute; left: 0; top: 0; width: 1920px; height: 1080px; transform-origin: 0 0; }}
.slide {{
  position: absolute; inset: 0; width: 1920px; height: 1080px; overflow: hidden;
  background: var(--bg-canvas); color: var(--ink);
  visibility: hidden; opacity: 0;
  font-variant-numeric: lining-nums tabular-nums;
}}
.slide.is-active {{ visibility: visible; opacity: 1; z-index: 2; }}
html.static .deck-counter {{ display: none; }}
.deck-counter {{
  position: fixed; right: 16px; bottom: 12px; z-index: 99;
  font: 14px/1 var(--f-mono); color: #F8FAFC; background: rgba(15,23,42,.72);
  padding: 6px 10px; pointer-events: none;
}}

/* Shared academic-engineering chrome */
.hd {{
  position: absolute; left: 96px; right: 96px; top: 44px; height: 32px;
  display: flex; justify-content: space-between; align-items: center;
  font-size: 18px; color: var(--muted);
}}
.hd-l {{ display: flex; align-items: center; }}
.sec-idx {{
  font: 700 18px/1 var(--f-mono); color: #FFFFFF; background: var(--navy);
  padding: 6px 12px;
}}
.hd-sep {{ display: inline-block; width: 1px; height: 18px; background: var(--rule); margin: 0 16px; }}
.hd-sec {{ font-weight: 600; color: var(--navy); }}
.hd-r {{ font-size: 18px; color: var(--muted); }}
.hr-top {{ position: absolute; left: 96px; top: 88px; width: 1728px; height: 2px; background: var(--rule); }}
.hr-bot {{ position: absolute; left: 96px; top: 992px; width: 1728px; height: 1px; background: var(--rule); }}
.ft {{
  position: absolute; left: 96px; right: 96px; top: 1008px; height: 28px;
  display: flex; justify-content: space-between; align-items: center;
  font-size: 18px; color: var(--muted);
}}
.pg {{ font: 700 20px/1 var(--f-mono); color: var(--navy); }}
.pg-tot {{ color: #94A3B8; font-weight: 400; }}

.stitle {{
  position: absolute; left: 96px; top: 118px; width: 1728px;
  font-size: 44px; line-height: 1.2; font-weight: 700; color: var(--ink);
  letter-spacing: -0.01em;
}}

/* Slide 1: Cover */
.s-cover {{ background: var(--bg-canvas); }}
.cover-top {{
  position: absolute; left: 96px; right: 96px; top: 64px; height: 42px;
  display: flex; justify-content: space-between; align-items: center;
  border-bottom: 2px solid var(--navy); padding-bottom: 14px;
}}
.cover-tag {{ font-size: 20px; font-weight: 700; color: var(--navy); }}
.cover-sub {{ font-size: 19px; color: var(--muted); }}
.cover-left {{ position: absolute; left: 96px; top: 206px; width: 970px; }}
.cover-title {{ font-size: 62px; line-height: 1.22; font-weight: 700; color: var(--ink); letter-spacing: -0.015em; }}
.cover-desc {{ margin-top: 32px; font-size: 25px; line-height: 1.55; color: var(--ink-2); width: 880px; }}
.relay-bar {{
  margin-top: 66px; display: grid; grid-template-columns: repeat(3, 1fr); gap: 20px;
  border-top: 2px solid var(--ink); padding-top: 22px;
}}
.relay-item b {{ display: block; font-size: 22px; color: var(--navy); margin-bottom: 8px; }}
.relay-item span {{ display: block; font-size: 18px; color: var(--ink-2); }}
.cover-right {{ position: absolute; left: 1184px; top: 278px; width: 640px; height: 420px; }}
.cover-ft {{
  position: absolute; left: 96px; right: 96px; top: 1002px;
  display: flex; justify-content: space-between; align-items: center;
  border-top: 1px solid var(--rule); padding-top: 14px; font-size: 18px; color: var(--muted);
}}

/* Slide 2 */
.s2-grid {{ position: absolute; left: 96px; top: 224px; width: 1728px; display: grid; grid-template-columns: 684px 980px; gap: 64px; }}
.fact-list {{ display: flex; flex-direction: column; gap: 24px; }}
.fact-item {{ display: grid; grid-template-columns: 64px 1fr; gap: 16px; border-bottom: 1px solid var(--rule); padding-bottom: 22px; }}
.fact-k {{ font: 700 30px/1.1 var(--f-mono); color: var(--navy); }}
.fact-item b {{ display: block; font-size: 25px; color: var(--ink); margin-bottom: 6px; }}
.fact-item p {{ font-size: 21px; line-height: 1.45; color: var(--ink-2); }}
.kpi-dark {{ margin-top: 32px; background: var(--bg-dark); color: #F8FAFC; padding: 28px 34px; }}
.kpi-dark.compact {{ margin-top: 0; padding: 24px 30px; }}
.kpi-dark.mini {{ margin-top: 0; padding: 22px 24px; }}
.kpi-light.mini {{ background: var(--bg-surface); border: 2px solid var(--navy); padding: 22px 24px; }}
.kpi-lbl {{ font-size: 19px; color: #CBD5E1; margin-bottom: 10px; }}
.kpi-light .kpi-lbl {{ color: var(--muted); }}
.kpi-num {{ font: 700 66px/1.05 var(--f-mono); color: #FFFFFF; white-space: nowrap; }}
.kpi-num.md {{ font-size: 46px; }}
.kpi-num.sm {{ font-size: 44px; }}
.kpi-num.navy {{ color: var(--navy); }}
.kpi-sub {{ margin-top: 10px; font-size: 19px; color: #94A3B8; }}

/* Two-column panels */
.two-col {{
  position: absolute; left: 96px; top: 224px; width: 1728px;
  display: grid; grid-template-columns: 1fr 1fr; gap: 40px;
}}
.two-col.compact-mt {{ top: 500px; }}
.two-col.s12-bot {{ top: 416px; }}
.panel {{ background: var(--bg-surface); border: 1.5px solid var(--rule); }}
.panel-hd {{ padding: 18px 28px; font-size: 23px; font-weight: 700; color: #FFFFFF; }}
.panel-hd.navy {{ background: var(--navy); }}
.panel-hd.teal {{ background: var(--teal); }}
.panel-hd.dark {{ background: var(--bg-dark); }}
.panel-body {{ padding: 26px 30px; }}
.lead {{ font-size: 23px; line-height: 1.5; color: var(--ink); margin-bottom: 20px; }}
.pts {{ list-style: none; display: flex; flex-direction: column; gap: 15px; }}
.pts li {{ font-size: 21px; line-height: 1.48; color: var(--ink-2); padding-left: 22px; position: relative; }}
.pts li::before {{ content: "–"; position: absolute; left: 0; color: var(--navy); font-weight: 700; }}
.side-pts {{ margin-top: 26px; gap: 18px; }}
.mini-kpi {{
  margin-top: 28px; display: grid; grid-template-columns: 1fr 1fr; gap: 20px;
  border-top: 1.5px solid var(--rule); padding-top: 22px;
}}
.mk b {{ display: block; font: 700 42px/1.1 var(--f-mono); color: var(--navy); white-space: nowrap; }}
.mk span {{ display: block; margin-top: 6px; font-size: 18px; color: var(--muted); }}
.takeaway {{
  position: absolute; left: 96px; top: 866px; width: 1728px;
  background: var(--bg-surface-alt); border-left: 5px solid var(--navy);
  padding: 20px 28px; font-size: 22px; color: var(--ink);
}}

/* Chart split slides (4, 5, 8, 10, 11) */
.chart-split {{
  position: absolute; left: 96px; top: 218px; width: 1728px; height: 730px;
  display: grid; grid-template-columns: 1110px 570px; gap: 48px; align-items: start;
}}
.chart-box {{ background: #FFFFFF; border: 1.5px solid var(--rule); padding: 20px; height: 720px; display: flex; flex-direction: column; justify-content: center; }}
.chart-box img {{ width: 100%; max-height: 626px; object-fit: contain; display: block; }}
.img-cap {{ margin-top: 14px; font-size: 18px; color: var(--muted); text-align: center; }}
.side-col {{ display: flex; flex-direction: column; gap: 24px; }}
.step-list {{ display: flex; flex-direction: column; gap: 14px; }}
.step {{ display: grid; grid-template-columns: 106px 1fr; gap: 12px; align-items: baseline; border-bottom: 1px solid var(--rule); padding-bottom: 14px; }}
.step b {{ font: 700 22px/1 var(--f-mono); color: var(--navy); white-space: nowrap; }}
.step span {{ font-size: 20px; line-height: 1.4; color: var(--ink-2); }}
.cue-box {{ background: var(--bg-surface-alt); border-left: 4px solid var(--teal); padding: 18px 22px; font-size: 19px; line-height: 1.5; color: var(--ink); }}

/* Slide 5 data table */
.dtab {{ width: 100%; border-collapse: collapse; background: #FFFFFF; border-top: 3px solid var(--ink); border-bottom: 3px solid var(--ink); font-size: 20px; }}
.dtab thead tr {{ border-bottom: 2px solid var(--ink); }}
.dtab th, .dtab td {{ padding: 16px 10px; text-align: left; border-bottom: 1px solid #E2E8F0; white-space: nowrap; }}
.dtab th {{ font-weight: 700; color: var(--ink); font-size: 19px; }}
.dtab tr.row-bad td {{ color: var(--brick); font-weight: 600; }}
.dtab tr.row-ok td {{ color: var(--teal); font-weight: 700; }}
.handoff-box {{ background: var(--bg-dark); color: #F8FAFC; padding: 24px 28px; }}
.handoff-box.small {{ padding: 20px 24px; margin-top: 10px; }}
.ho-t {{ font-size: 19px; font-weight: 700; color: #FFFFFF; margin-bottom: 8px; }}
.handoff-box p {{ font-size: 20px; line-height: 1.5; color: #E2E8F0; }}

/* Slide 6 */
.s6-arch {{ position: absolute; left: 96px; top: 224px; width: 1728px; height: 380px; }}
.three-cards {{ position: absolute; left: 96px; top: 656px; width: 1728px; display: grid; grid-template-columns: repeat(3, 1fr); gap: 36px; }}
.card {{ background: var(--bg-surface); border-top: 4px solid var(--navy); border-right: 1px solid var(--rule); border-bottom: 1px solid var(--rule); border-left: 1px solid var(--rule); padding: 26px 30px; }}
.card h3 {{ font-size: 25px; color: var(--ink); margin-bottom: 12px; }}
.card p {{ font-size: 21px; line-height: 1.52; color: var(--ink-2); }}

/* Slide 7 */
.s7-wire {{ position: absolute; left: 96px; top: 220px; width: 1728px; height: 240px; }}
.pipe-row {{ display: grid; grid-template-columns: 92px 1fr; gap: 14px; padding: 14px 0; border-bottom: 1px solid var(--rule); font-size: 20px; line-height: 1.4; color: var(--ink-2); }}
.pipe-row:last-child {{ border-bottom: none; }}
.pipe-row b {{ font-family: var(--f-mono); color: var(--navy); white-space: nowrap; }}
code {{ font-family: var(--f-mono); font-size: 19px; color: var(--navy); }}

/* Slide 9 */
.s9-grid {{ position: absolute; left: 96px; top: 224px; width: 1728px; display: grid; grid-template-columns: 920px 744px; gap: 64px; align-items: start; }}
.s9-right {{ display: flex; flex-direction: column; gap: 28px; }}
.rule-card {{ background: var(--bg-surface); border-left: 5px solid var(--navy); border-top: 1px solid var(--rule); border-right: 1px solid var(--rule); border-bottom: 1px solid var(--rule); padding: 26px 30px; }}
.rule-card b {{ display: block; font-size: 24px; color: var(--ink); margin-bottom: 10px; }}
.rule-card p {{ font-size: 21px; line-height: 1.52; color: var(--ink-2); }}

/* Slide 10 */
.dual-kpi {{ display: grid; grid-template-columns: 1fr 1fr; gap: 20px; }}

/* Slide 12 */
.s12-kpis {{ position: absolute; left: 96px; top: 220px; width: 1728px; display: grid; grid-template-columns: repeat(3, 1fr); gap: 36px; }}
.sk {{ background: var(--bg-dark); color: #FFFFFF; padding: 28px 32px; }}
.sk b {{ display: block; font: 700 54px/1.05 var(--f-mono); color: #FFFFFF; white-space: nowrap; }}
.sk span {{ display: block; margin-top: 12px; font-size: 20px; color: #CBD5E1; }}
</style>
</head>
<body>
<main id="stage" class="deck">
{slides_html}
</main>
<script>
(function () {{
  const params = new URLSearchParams(location.search);
  if (params.has('static') || params.has('capture') || params.has('export')) {{
    document.documentElement.classList.add('static');
  }}
  const deck = document.querySelector('.deck');
  const slides = Array.from(document.querySelectorAll('.slide'));
  const counter = document.createElement('div');
  counter.className = 'deck-counter';
  document.body.appendChild(counter);
  let cur = 0;

  function fit() {{
    const s = Math.min(window.innerWidth / 1920, window.innerHeight / 1080);
    deck.style.transform = `translate(${{(window.innerWidth - 1920 * s) / 2}}px, ${{(window.innerHeight - 1080 * s) / 2}}px) scale(${{s}})`;
  }}
  function go(i, push) {{
    cur = Math.max(0, Math.min(slides.length - 1, i));
    slides.forEach((el, k) => el.classList.toggle('is-active', k === cur));
    counter.textContent = `${{String(cur + 1).padStart(2, '0')}} / ${{String(slides.length).padStart(2, '0')}}`;
    if (push) history.replaceState(null, '', `${{location.search}}#${{cur + 1}}`);
  }}

  const req = parseInt(params.get('slide') || params.get('p') || location.hash.slice(1) || '1', 10);
  go(Number.isFinite(req) ? req - 1 : 0, false);
  fit();
  window.addEventListener('resize', fit);
  window.addEventListener('keydown', (e) => {{
    if (['ArrowRight', 'PageDown', ' ', 'Enter'].includes(e.key)) {{ e.preventDefault(); go(cur + 1, true); }}
    else if (['ArrowLeft', 'PageUp', 'Backspace'].includes(e.key)) {{ e.preventDefault(); go(cur - 1, true); }}
    else if (e.key === 'Home') go(0, true);
    else if (e.key === 'End') go(slides.length - 1, true);
    else if (e.key === 'f' || e.key === 'F') {{
      document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen();
    }}
  }});
  window.__deck = {{ go: (n) => go(n, false), count: slides.length }};
  if (document.fonts && document.fonts.ready) {{
    window.__fontReady = document.fonts.ready;
  }}
}})();
</script>
</body>
</html>
"""
    return full_html


def main() -> None:
    content = build_deck()
    OUT_HTML.write_text(content, encoding="utf-8")
    print(f"Generated {OUT_HTML} ({OUT_HTML.stat().st_size / 1024:.1f} KB, 12 slides)")


if __name__ == "__main__":
    main()
