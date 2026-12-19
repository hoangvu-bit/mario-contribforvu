import datetime
import os
import requests

USERNAME = os.getenv("GITHUB_USERNAME", "hoangvu-bit")
TOKEN = os.getenv("GITHUB_TOKEN", "")
OUTPUT_PATH = "dist/stats-card.svg"

# Bảng màu & hiệu ứng theo 5 cấp độ (LV.1 -> LV.5)
LEVEL_THEMES = {
    1: {"name": "SLATE",  "color": "#94a3b8", "glow": "#64748b", "badge_bg": "#1e293b"},
    2: {"name": "EMERALD","color": "#10b981", "glow": "#34d399", "badge_bg": "#064e3b"},
    3: {"name": "CYBER",  "color": "#00C6FF", "glow": "#38bdf8", "badge_bg": "#082f49"},
    4: {"name": "PLASMA", "color": "#a855f7", "glow": "#c084fc", "badge_bg": "#3b0764"},
    5: {"name": "SOLAR",  "color": "#f59e0b", "glow": "#fde047", "badge_bg": "#451a03"},
}


def get_level_info(value: int, thresholds: list[int]):
    """Tính cấp độ (1-5) và % thanh tiến trình XP lên cấp tiếp theo."""
    level = 1
    for idx, t in enumerate(thresholds):
        if value >= t:
            level = idx + 2
    level = min(level, 5)

    if level == 5:
        return level, 100.0, "MAX"

    low = 0 if level == 1 else thresholds[level - 2]
    high = thresholds[level - 1]
    pct = max(0.0, min(100.0, ((value - low) / (high - low)) * 100.0))
    return level, pct, f"{value}/{high}"


def fetch_real_stats(username: str, token: str):
    """Lấy số liệu thật từ GitHub GraphQL API và tính Total, Current Streak, Longest Streak."""
    if not token:
        print("⚠️ Không có GITHUB_TOKEN -> Dùng số liệu mẫu để test local.")
        return 342, 12, 24

    query = """
    query($userName: String!) {
      user(login: $userName) {
        contributionsCollection {
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays {
                contributionCount
                date
              }
            }
          }
        }
      }
    }
    """
    headers = {"Authorization": f"Bearer {token}"}
    resp = requests.post(
        "https://api.github.com/graphql",
        json={"query": query, "variables": {"userName": username}},
        headers=headers,
        timeout=15,
    )
    resp.raise_for_status()
    data = resp.json()

    if "errors" in data or not data.get("data", {}).get("user"):
        print("⚠️ Lỗi GraphQL API:", data.get("errors"))
        return 342, 12, 24

    cal = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    total = cal["totalContributions"]

    # Gộp tất cả các ngày theo thứ tự thời gian
    days = []
    for w in cal["weeks"]:
        for d in w["contributionDays"]:
            days.append((d["date"], d["contributionCount"]))

    # 1. Tính Longest Streak
    longest = 0
    temp = 0
    for _, count in days:
        if count > 0:
            temp += 1
            if temp > longest:
                longest = temp
        else:
            temp = 0

    # 2. Tính Current Streak (tính từ hôm nay hoặc hôm qua lùi về trước)
    today_str = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    current = 0
    valid_days = [d for d in days if d[0] <= today_str]
    if valid_days:
        idx = len(valid_days) - 1
        # Nếu hôm nay chưa commit, cho phép tính chuỗi liên tiếp từ hôm qua
        if valid_days[idx][1] == 0 and idx > 0:
            idx -= 1
        while idx >= 0 and valid_days[idx][1] > 0:
            current += 1
            idx -= 1

    print(f"✅ Dữ liệu THẬT ({username}): Total={total}, Current={current}, Longest={longest}")
    return total, current, longest


def render_particles(cx: int, cy: int, color: str, level: int) -> str:
    """Tạo hiệu ứng hạt năng lượng bay lên cho LV.4 và LV.5."""
    if level < 4:
        return ""
    coords = [(-48, 25, "0s"), (45, 30, "0.8s"), (-30, -35, "1.5s"), (38, -28, "0.4s")]
    if level == 5:
        coords.extend([(-60, 0, "1.1s"), (60, 5, "1.8s")])
    dots = []
    for dx, dy, delay in coords:
        dots.append(
            f'<circle cx="{cx + dx}" cy="{cy + dy}" r="2" fill="{color}" opacity="0.8">'
            f'<animate attributeName="cy" values="{cy + dy};{cy + dy - 18};{cy + dy}" dur="2.6s" begin="{delay}" repeatCount="indefinite"/>'
            f'<animate attributeName="opacity" values="0;0.9;0" dur="2.6s" begin="{delay}" repeatCount="indefinite"/>'
            f'</circle>'
        )
    return "".join(dots)


def render_crown(cx: int, cy: int, level: int) -> str:
    """Vẽ vương miện phát sáng riêng cho LV.5."""
    if level < 5:
        return ""
    return (
        f'<path d="M{cx-9},{cy} L{cx-7},{cy-7} L{cx-3},{cy-3} L{cx},{cy-9} '
        f'L{cx+3},{cy-3} L{cx+7},{cy-7} L{cx+9},{cy} Z" '
        f'fill="#fde047" stroke="#f59e0b" stroke-width="1"/>'
    )


def build_stats_svg(total: int, current: int, longest: int) -> str:
    # Ngưỡng thăng cấp cho từng chỉ số (bạn có thể tùy chỉnh thoải mái)
    t_lv, t_pct, t_next = get_level_info(total,   [50, 200, 500, 1000])
    c_lv, c_pct, c_next = get_level_info(current, [3, 7, 14, 30])
    l_lv, l_pct, l_next = get_level_info(longest, [5, 14, 30, 60])

    t_th = LEVEL_THEMES[t_lv]
    c_th = LEVEL_THEMES[c_lv]
    l_th = LEVEL_THEMES[l_lv]

    # Chu vi vòng tròn giữa (r = 52 -> C = 2 * pi * 52 ≈ 326.7)
    ring_c = 326.7
    ring_offset = ring_c * (1 - c_pct / 100.0)

    # Độ rộng thanh XP 2 bên (max 124px)
    t_bar_w = max(8.0, 124.0 * (t_pct / 100.0))
    l_bar_w = max(8.0, 124.0 * (l_pct / 100.0))

    # Vòng xoay kép cho Current Streak khi đạt LV.5
    outer_ring = ""
    if c_lv == 5:
        outer_ring = f"""
        <circle cx="340" cy="108" r="61" fill="none" stroke="{c_th['glow']}" stroke-width="1.2" stroke-dasharray="6 8" opacity="0.65">
          <animateTransform attributeName="transform" type="rotate" from="360 340 108" to="0 340 108" dur="14s" repeatCount="indefinite"/>
        </circle>"""

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 680 210" width="680" height="210">
  <defs>
    <!-- Viền sáng chuyển sắc -->
    <linearGradient id="top-beam" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{t_th['color']}" stop-opacity="0.2"/>
      <stop offset="50%" stop-color="{c_th['color']}" stop-opacity="1"/>
      <stop offset="100%" stop-color="{l_th['color']}" stop-opacity="0.2"/>
    </linearGradient>

    <!-- Hào quang nền cho vòng giữa -->
    <radialGradient id="center-aura" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{c_th['color']}" stop-opacity="0.28"/>
      <stop offset="100%" stop-color="#0d1117" stop-opacity="0"/>
    </radialGradient>

    <!-- Shimmer lướt sáng cho thanh XP (LV.3+) -->
    <linearGradient id="shimmer" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0"/>
      <stop offset="50%" stop-color="#ffffff" stop-opacity="0.55"/>
      <stop offset="100%" stop-color="#ffffff" stop-opacity="0"/>
    </linearGradient>
  </defs>

  <style>
    .title {{ font-family: 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; font-size: 11px; font-weight: 600; fill: #8b949e; letter-spacing: 1.2px; text-transform: uppercase; }}
    .num {{ font-family: 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; font-size: 32px; font-weight: 800; fill: #f0f6fc; }}
    .num-center {{ font-family: 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; font-size: 38px; font-weight: 800; fill: #ffffff; }}
    .sub {{ font-family: 'Fira Code', monospace; font-size: 10px; fill: #8b949e; }}
    .badge-txt {{ font-family: 'Fira Code', monospace; font-size: 10px; font-weight: 700; }}
    .aura {{ animation: pulse 3.2s ease-in-out infinite; transform-origin: 340px 108px; }}
    @keyframes pulse {{
      0%, 100% {{ opacity: 0.55; transform: scale(0.96); }}
      50% {{ opacity: 1; transform: scale(1.06); }}
    }}
  </style>

  <!-- Khung nền chính -->
  <rect x="1" y="1" width="678" height="208" rx="16" fill="#0d1117" stroke="#30363d" stroke-width="1.5"/>
  <!-- Dải sáng phía trên -->
  <rect x="40" y="1" width="600" height="2.5" rx="1.2" fill="url(#top-beam)"/>

  <!-- Đường chia ngăn tinh tế -->
  <line x1="226" y1="36" x2="226" y2="174" stroke="#21262d" stroke-width="1"/>
  <line x1="454" y1="36" x2="454" y2="174" stroke="#21262d" stroke-width="1"/>

  <!-- ================= CỘT 1: TOTAL CONTRIBUTIONS ================= -->
  <g id="col-total">
    {render_particles(113, 105, t_th['glow'], t_lv)}
    {render_crown(113, 36, t_lv)}
    <!-- Badge cấp độ -->
    <rect x="73" y="40" width="80" height="20" rx="10" fill="{t_th['badge_bg']}" stroke="{t_th['color']}" stroke-width="1"/>
    <text x="113" y="53.5" class="badge-txt" fill="{t_th['glow']}" text-anchor="middle">LV.{t_lv} {t_th['name']}</text>

    <!-- Số liệu -->
    <text x="113" y="106" class="num" text-anchor="middle">{total:,}</text>
    <text x="113" y="128" class="title" text-anchor="middle">Total Commits</text>

    <!-- Thanh XP tiến hóa -->
    <rect x="51" y="144" width="124" height="6" rx="3" fill="#161b22"/>
    <rect x="51" y="144" width="{t_bar_w:.1f}" height="6" rx="3" fill="{t_th['color']}"/>
    {f'<rect x="51" y="144" width="36" height="6" rx="3" fill="url(#shimmer)"><animate attributeName="x" values="25;175" dur="2.2s" repeatCount="indefinite"/></rect>' if t_lv >= 3 else ''}
    <text x="113" y="166" class="sub" text-anchor="middle">XP: {t_next}</text>
  </g>

  <!-- ================= CỘT 2: CURRENT STREAK (TÂM ĐIỂM) ================= -->
  <g id="col-streak">
    <!-- Hào quang thở nhẹ -->
    <circle cx="340" cy="108" r="72" fill="url(#center-aura)" class="aura"/>
    {render_particles(340, 108, c_th['glow'], c_lv)}
    {outer_ring}

    <!-- Vòng nền & vòng tiến độ XP -->
    <circle cx="340" cy="108" r="52" fill="#0d1117" stroke="#161b22" stroke-width="6"/>
    <circle cx="340" cy="108" r="52" fill="none" stroke="{c_th['color']}" stroke-width="6"
            stroke-linecap="round" stroke-dasharray="{ring_c:.1f}" stroke-dashoffset="{ring_offset:.1f}"
            transform="rotate(-90 340 108)"/>

    <!-- Vòng hạt xoay nhẹ (LV.3+) -->
    {f'<circle cx="340" cy="108" r="57" fill="none" stroke="{c_th["glow"]}" stroke-width="1" stroke-dasharray="3 10" opacity="0.7"><animateTransform attributeName="transform" type="rotate" from="0 340 108" to="360 340 108" dur="18s" repeatCount="indefinite"/></circle>' if c_lv >= 3 else ''}

    <!-- Vương miện LV.5 hoặc Tia sét Neon -->
    {render_crown(340, 44, c_lv) if c_lv == 5 else f'<path d="M342,35 L335,46 L340,46 L338,54 L346,43 L341,43 Z" fill="{c_th["glow"]}"/>'}

    <!-- Số Streak -->
    <text x="340" y="116" class="num-center" text-anchor="middle">{current}</text>
    <text x="340" y="135" class="badge-txt" fill="{c_th['glow']}" text-anchor="middle">LV.{c_lv} {c_th['name']}</text>

    <!-- Nhãn phía dưới -->
    <text x="340" y="182" class="title" fill="{c_th['glow']}" text-anchor="middle">Current Streak</text>
    <text x="340" y="196" class="sub" text-anchor="middle">NEXT: {c_next} DAYS</text>
  </g>

  <!-- ================= CỘT 3: LONGEST STREAK ================= -->
  <g id="col-longest">
    {render_particles(567, 105, l_th['glow'], l_lv)}
    {render_crown(567, 36, l_lv)}
    <!-- Badge cấp độ -->
    <rect x="527" y="40" width="80" height="20" rx="10" fill="{l_th['badge_bg']}" stroke="{l_th['color']}" stroke-width="1"/>
    <text x="567" y="53.5" class="badge-txt" fill="{l_th['glow']}" text-anchor="middle">LV.{l_lv} {l_th['name']}</text>

    <!-- Số liệu -->
    <text x="567" y="106" class="num" text-anchor="middle">{longest}</text>
    <text x="567" y="128" class="title" text-anchor="middle">Longest Streak</text>

    <!-- Thanh XP tiến hóa -->
    <rect x="505" y="144" width="124" height="6" rx="3" fill="#161b22"/>
    <rect x="505" y="144" width="{l_bar_w:.1f}" height="6" rx="3" fill="{l_th['color']}"/>
    {f'<rect x="505" y="144" width="36" height="6" rx="3" fill="url(#shimmer)"><animate attributeName="x" values="479;629" dur="2.2s" repeatCount="indefinite"/></rect>' if l_lv >= 3 else ''}
    <text x="567" y="166" class="sub" text-anchor="middle">XP: {l_next}</text>
  </g>
</svg>
"""
    return svg


def main():
    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)
    total, current, longest = fetch_real_stats(USERNAME, TOKEN)
    svg = build_stats_svg(total, current, longest)
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        f.write(svg)
    print(f"🚀 Đã xuất thẻ thống kê thành công: {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
