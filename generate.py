import math
import os
import random
import requests

USERNAME = os.getenv("GITHUB_USERNAME", "hoangvu-bit")
TOKEN = os.getenv("GITHUB_TOKEN", "")
OUTPUT_PATH = "dist/mario-contrib.svg"

# Màu sắc đồng bộ Dark Tech + Cyan (#00C6FF)
COLORS = {
    "bg": "#0d1117",
    "border": "#30363d",
    "text": "#8b949e",
    "accent": "#00C6FF",
    "grid_0": "#161b22",
    "grid_1": "#003b4d",
    "grid_2": "#006685",
    "grid_3": "#0099c6",
    "grid_4": "#00C6FF",
    "ground": "#1f2937",
    "ground_top": "#00C6FF",
    "brick": "#0099c6",
    "q_block": "#fbbf24",
    "coin": "#fde047",
}


def fetch_contributions(username: str, token: str):
    """Lấy dữ liệu commit 52 tuần gần nhất từ GitHub GraphQL API."""
    if not token:
        print("⚠️ Không tìm thấy GITHUB_TOKEN -> Đang dùng dữ liệu giả lập để test local.")
        return generate_mock_data()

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
        print("⚠️ Lỗi gọi GraphQL API:", data.get("errors"))
        return generate_mock_data()

    cal = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    weeks = cal["weeks"][-52:]  # Lấy đúng 52 tuần gần nhất
    total = cal["totalContributions"]
    print(f"✅ Đã lấy thành công dữ liệu THẬT của {username}: {total} contributions.")
    return weeks, total


def generate_mock_data():
    """Dữ liệu giả lập chỉ dùng khi chạy local không có token."""
    random.seed(42)
    weeks = []
    total = 0
    for _ in range(52):
        days = []
        for _ in range(7):
            c = random.choices([0, 1, 3, 6, 10], weights=[68, 12, 10, 6, 4])[0]
            total += c
            days.append({"contributionCount": c, "date": "2026-01-01"})
        weeks.append({"contributionDays": days})
    return weeks, total


def get_level_color(count: int) -> str:
    if count == 0:
        return COLORS["grid_0"]
    if count <= 2:
        return COLORS["grid_1"]
    if count <= 5:
        return COLORS["grid_2"]
    if count <= 9:
        return COLORS["grid_3"]
    return COLORS["grid_4"]


def build_svg(weeks, total_commits: int) -> str:
    width, height = 880, 260
    start_x, start_y = 50, 44
    cell_size, gap = 12, 3
    step_x = cell_size + gap  # 15px mỗi tuần
    ground_y = 224
    mario_w, mario_h = 16, 20

    # 1. Vẽ lưới Contribution thật (52 tuần x 7 ngày) & xác định vị trí hộp
    grid_rects = []
    obstacles = []  # (col_idx, x_center, type: 'box' | 'qblock', week_total)

    week_totals = [sum(d["contributionCount"] for d in w["contributionDays"]) for w in weeks]
    max_week = max(week_totals) if week_totals else 1
    high_threshold = max(5, int(max_week * 0.45))

    for col_idx, week in enumerate(weeks):
        col_x = start_x + col_idx * step_x
        w_total = week_totals[col_idx]

        for row_idx, day in enumerate(week["contributionDays"]):
            c = day["contributionCount"]
            cy = start_y + row_idx * step_x
            fill = get_level_color(c)
            grid_rects.append(
                f'<rect x="{col_x}" y="{cy}" width="{cell_size}" height="{cell_size}" rx="2.5" fill="{fill}" />'
            )

        # Cột nào có chấm xanh (commit > 0) -> Tạo hộp tương ứng ngay bên dưới
        if w_total > 0:
            obs_type = "qblock" if w_total >= high_threshold else "box"
            obstacles.append((col_idx, col_x + cell_size / 2, obs_type, w_total))

    # 2. Tính toán quỹ đạo nhảy parabol mượt mà (200 khung hình)
    duration = 16.0  # giây cho 1 vòng chạy
    num_frames = 200
    x_min, x_max = 18.0, 850.0

    # Gom các cột 'box' liền kề thành cụm nhảy mượt, tránh giật cục
    jump_zones = []  # (x_start, x_end, peak_height, hit_col_idx or None)
    i = 0
    while i < len(obstacles):
        col_idx, cx, obs_type, _ = obstacles[i]
        if obs_type == "qblock":
            # Nhảy lên húc khối '?'
            jump_zones.append((cx - 18, cx + 18, 34.0, col_idx))
            i += 1
        else:
            # Gom tối đa 3 hộp gạch liền kề thành 1 cú nhảy parabol đẹp mắt
            start_cx = cx
            end_cx = cx
            count = 1
            while (
                i + 1 < len(obstacles)
                and obstacles[i + 1][2] == "box"
                and obstacles[i + 1][0] == obstacles[i][0] + 1
                and count < 3
            ):
                i += 1
                end_cx = obstacles[i][1]
                count += 1
            jump_zones.append((start_cx - 16, end_cx + 16, 26.0 + count * 3.0, None))
            i += 1

    mario_keyframes = []
    run_opacity_kf = []
    jump_opacity_kf = []
    hit_times = {}  # col_idx -> phần trăm thời gian Mario húc trúng khối '?'

    for f in range(num_frames + 1):
        pct = (f / num_frames) * 100.0
        mx = x_min + (x_max - x_min) * (f / num_frames)
        my = ground_y - mario_h
        in_air = False

        for zx1, zx2, peak_h, hit_col in jump_zones:
            if zx1 <= mx <= zx2:
                t = (mx - zx1) / (zx2 - zx1)  # 0 -> 1
                # Đường cong sin mượt mà (parabol)
                arc = math.sin(math.pi * t)
                my = (ground_y - mario_h) - peak_h * arc
                if arc > 0.12:
                    in_air = True
                if hit_col is not None and 0.46 <= t <= 0.54 and hit_col not in hit_times:
                    hit_times[hit_col] = pct
                break

        mario_keyframes.append(f"  {pct:.2f}% {{ transform: translate({mx:.1f}px, {my:.1f}px); }}")
        run_opacity_kf.append(f"  {pct:.2f}% {{ opacity: {'0' if in_air else '1'}; }}")
        jump_opacity_kf.append(f"  {pct:.2f}% {{ opacity: {'1' if in_air else '0'}; }}")

    # 3. Vẽ các hộp gạch & khối '?' + hiệu ứng nảy/đồng xu khi bị húc
    obstacle_elements = []
    dynamic_styles = []

    for col_idx, cx, obs_type, _ in obstacles:
        bx = cx - 6
        if obs_type == "box":
            # Hộp gạch/ống cống trên mặt đất
            by = ground_y - 14
            obstacle_elements.append(
                f'<g class="brick">'
                f'<rect x="{bx:.1f}" y="{by}" width="12" height="14" rx="2" fill="{COLORS["brick"]}" stroke="#00C6FF" stroke-width="1"/>'
                f'<line x1="{bx:.1f}" y1="{by+5}" x2="{bx+12:.1f}" y2="{by+5}" stroke="#0d1117" stroke-width="1"/>'
                f'<line x1="{bx+6:.1f}" y1="{by}" x2="{bx+6:.1f}" y2="{by+5}" stroke="#0d1117" stroke-width="1"/>'
                f'</g>'
            )
        else:
            # Khối '?' lơ lửng phía trên
            by = ground_y - 54
            hit_p = hit_times.get(col_idx, 50.0)
            p1 = max(0.0, hit_p - 0.5)
            p2 = min(100.0, hit_p + 1.2)
            p3 = min(100.0, hit_p + 3.0)
            p4 = min(100.0, hit_p + 6.5)

            dynamic_styles.append(f"""
            @keyframes bump-{col_idx} {{
              0%, {p1:.2f}% {{ transform: translateY(0); }}
              {p2:.2f}% {{ transform: translateY(-6px); }}
              {p3:.2f}%, 100% {{ transform: translateY(0); }}
            }}
            @keyframes coin-{col_idx} {{
              0%, {p1:.2f}% {{ opacity: 0; transform: translateY(0) scale(0.8); }}
              {p2:.2f}% {{ opacity: 1; transform: translateY(-14px) scale(1.1); }}
              {p4:.2f}%, 100% {{ opacity: 0; transform: translateY(-24px) scale(0.9); }}
            }}
            .q-{col_idx} {{ animation: bump-{col_idx} {duration}s linear infinite; }}
            .c-{col_idx} {{ animation: coin-{col_idx} {duration}s linear infinite; }}
            """)

            obstacle_elements.append(
                f'<g>'
                # Đồng xu văng lên
                f'<circle class="c-{col_idx}" cx="{cx:.1f}" cy="{by - 2}" r="4" fill="{COLORS["coin"]}" stroke="#f59e0b" stroke-width="1"/>'
                # Khối '?'
                f'<g class="q-{col_idx}">'
                f'<rect x="{bx-1:.1f}" y="{by}" width="14" height="14" rx="2.5" fill="{COLORS["q_block"]}" stroke="#fef08a" stroke-width="1"/>'
                f'<text x="{cx:.1f}" y="{by+11}" font-family="monospace" font-size="10" font-weight="bold" fill="#0d1117" text-anchor="middle">?</text>'
                f'</g></g>'
            )

    # 4. Sprite nhân vật Mario Pixel Art (Dáng chạy 2 frame + Dáng nhảy)
    mario_svg = """
    <g id="mario-wrapper">
      <!-- Dáng chạy -->
      <g class="mario-run">
        <!-- Mũ đỏ -->
        <rect x="4" y="0" width="9" height="3" fill="#ef4444"/>
        <rect x="3" y="3" width="12" height="2" fill="#ef4444"/>
        <!-- Mặt & tóc -->
        <rect x="3" y="5" width="3" height="3" fill="#78350f"/>
        <rect x="6" y="5" width="7" height="5" fill="#fde68a"/>
        <rect x="10" y="6" width="2" height="2" fill="#0d1117"/>
        <rect x="9" y="8" width="5" height="2" fill="#78350f"/>
        <!-- Áo & quần yếm xanh Cyan -->
        <rect x="4" y="10" width="8" height="4" fill="#ef4444"/>
        <rect x="5" y="11" width="6" height="5" fill="#00C6FF"/>
        <!-- Chân đổi nhịp -->
        <g class="leg-a">
          <rect x="3" y="16" width="4" height="4" fill="#78350f"/>
          <rect x="9" y="16" width="4" height="3" fill="#78350f"/>
        </g>
        <g class="leg-b">
          <rect x="5" y="16" width="4" height="3" fill="#78350f"/>
          <rect x="10" y="16" width="4" height="4" fill="#78350f"/>
        </g>
      </g>

      <!-- Dáng nhảy (giơ tay húc khối) -->
      <g class="mario-jump">
        <!-- Tay giơ cao -->
        <rect x="11" y="0" width="3" height="6" fill="#fde68a"/>
        <!-- Mũ đỏ -->
        <rect x="3" y="1" width="9" height="3" fill="#ef4444"/>
        <rect x="2" y="4" width="11" height="2" fill="#ef4444"/>
        <!-- Mặt -->
        <rect x="5" y="6" width="7" height="5" fill="#fde68a"/>
        <rect x="9" y="7" width="2" height="2" fill="#0d1117"/>
        <!-- Áo & quần -->
        <rect x="3" y="11" width="9" height="5" fill="#00C6FF"/>
        <!-- Chân co khi nhảy -->
        <rect x="2" y="16" width="4" height="3" fill="#78350f"/>
        <rect x="10" y="15" width="4" height="3" fill="#78350f"/>
      </g>
    </g>
    """

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}">
  <style>
    .header {{ font-family: 'Fira Code', monospace; font-size: 12px; fill: {COLORS["text"]}; }}
    .accent {{ fill: {COLORS["accent"]}; font-weight: bold; }}
    .blink {{ animation: blink 1s step-end infinite; }}
    @keyframes blink {{ 50% {{ opacity: 0; }} }}

    #mario-wrapper {{
      animation: mario-path {duration}s linear infinite;
    }}
    .mario-run {{
      animation: show-run {duration}s step-end infinite;
    }}
    .mario-jump {{
      animation: show-jump {duration}s step-end infinite;
    }}
    .leg-a {{ animation: step-a 0.24s step-end infinite; }}
    .leg-b {{ animation: step-b 0.24s step-end infinite; }}
    @keyframes step-a {{ 0% {{ opacity: 1; }} 50% {{ opacity: 0; }} }}
    @keyframes step-b {{ 0% {{ opacity: 0; }} 50% {{ opacity: 1; }} }}

    @keyframes mario-path {{
{chr(10).join(mario_keyframes)}
    }}
    @keyframes show-run {{
{chr(10).join(run_opacity_kf)}
    }}
    @keyframes show-jump {{
{chr(10).join(jump_opacity_kf)}
    }}
{chr(10).join(dynamic_styles)}
  </style>

  <!-- Nền Dark Tech -->
  <rect x="1" y="1" width="{width-2}" height="{height-2}" rx="12" fill="{COLORS["bg"]}" stroke="{COLORS["border"]}" stroke-width="1.5"/>

  <!-- Thanh tiêu đề Terminal -->
  <text x="24" y="26" class="header">&gt; USER: <tspan class="accent">{USERNAME}</tspan> // REAL CONTRIBUTIONS: <tspan class="accent">{total_commits}</tspan><tspan class="accent blink">_</tspan></text>
  <text x="{width-24}" y="26" class="header" text-anchor="end">MARIO RUNNER v2.0</text>

  <!-- Lưới Contribution thật 52 tuần -->
  <g id="contribution-grid">
    {"".join(grid_rects)}
  </g>

  <!-- Đường chạy & Hộp chướng ngại vật khớp theo cột xanh -->
  <rect x="20" y="{ground_y}" width="{width-40}" height="2" fill="{COLORS["ground_top"]}" opacity="0.8"/>
  <rect x="20" y="{ground_y+2}" width="{width-40}" height="14" rx="3" fill="{COLORS["ground"]}"/>

  <g id="obstacles">
    {"".join(obstacle_elements)}
  </g>

  <!-- Nhân vật Mario -->
  {mario_svg}
</svg>
"""
    return svg


def main():
    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)
    weeks, total = fetch_contributions(USERNAME, TOKEN)
    svg_content = build_svg(weeks, total)
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        f.write(svg_content)
    print(f"🚀 Đã xuất file thành công: {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
