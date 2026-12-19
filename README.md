# 🍄 Mario Contribution Runner

Widget SVG động cho GitHub Profile của **[@hoangvu-bit](https://github.com/hoangvu-bit)**: một pixel runner chạy qua 52 tuần commit gần nhất, mỗi tuần là một mảnh địa hình.

<p align="center">
  <img src="dist/mario-contrib.svg" alt="Mario contribution runner" width="100%">
</p>

| Commit trong tuần (theo percentile) | Địa hình |
|---|---|
| 0 | Mặt đất phẳng |
| Thấp | Ô sàn phát sáng |
| Trung bình | Khối gạch neon (16px) |
| Cao | Ống cống cyan (30px) |
| Đỉnh (top ~15%) | Khối `?` lơ lửng → Mario húc trúng, bật ra coin hoặc `</>` kèm `+N` commit |

**Cách hoạt động:** `generate.py` mô phỏng quỹ đạo theo trục x. Độ cao của runner là đường bao trên của các parabol (cùng một hằng số trọng lực), cộng thêm mặt đất/ống cống bên dưới. Nhờ vậy nhân vật không bao giờ xuyên qua chướng ngại vật, và đỉnh cú nhảy chạm đúng đáy khối `?`. Quỹ đạo sau đó được lấy mẫu thành CSS `@keyframes` (0–100%). Hiệu ứng nảy khối, đồng xu và thanh quét trên lưới cũng dùng đúng các mốc % đó. File SVG không có `<script>`, không dùng font hay ảnh bên ngoài: toàn bộ là `<rect>`/`<path>` và CSS.

## Chạy local

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate   |   macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

# 1) Test giao diện ngay, không cần token (dữ liệu demo)
python generate.py --demo

# 2) Dữ liệu thật
#   PowerShell: $env:GITHUB_TOKEN="ghp_xxx"
#   bash:       export GITHUB_TOKEN=ghp_xxx
python generate.py
```

Mở `dist/mario-contrib.svg` bằng trình duyệt để xem animation.

| Biến môi trường / flag | Mặc định | Ý nghĩa |
|---|---|---|
| `GITHUB_USERNAME` / `--user` | `hoangvu-bit` | User cần render |
| `GITHUB_TOKEN` | — | Thiếu token → dùng dữ liệu demo |
| `WEEKS` / `--weeks` | `52` | Số tuần hiển thị (30–53) |
| `STRICT_MODE=1` / `--strict` | `0` | Báo lỗi thay vì fallback sang demo (dùng trong CI) |
| `OUTPUT_PATH` / `--out` | `dist/mario-contrib.svg` | File đầu ra |

## GitHub Actions

`.github/workflows/update-mario.yml` chạy mỗi ngày lúc 00:00 UTC, có nút chạy tay (`workflow_dispatch`) và tự commit `dist/mario-contrib.svg` lên `main`.

1. Push repo này lên `hoangvu-bit/mario-contribforvu`.
2. **Settings → Actions → General → Workflow permissions → Read and write permissions**.
3. *(Tùy chọn)* Tạo secret `GH_PAT` (classic PAT, scope `read:user`) nếu muốn tính cả contribution private. Không có secret này thì workflow dùng `GITHUB_TOKEN` mặc định (chỉ có contribution public).
4. Vào **Actions → Update Mario contribution widget → Run workflow** để tạo file lần đầu.

## Nhúng vào GitHub Profile

Dán vào `README.md` của repo profile `hoangvu-bit/hoangvu-bit`:

```html
<p align="center">
  <a href="https://github.com/hoangvu-bit">
    <img src="https://raw.githubusercontent.com/hoangvu-bit/mario-contribforvu/main/dist/mario-contrib.svg"
         alt="hoangvu-bit's contributions as a Mario level" width="100%">
  </a>
</p>
```

> GitHub cache ảnh qua camo vài giờ. Nếu vừa cập nhật mà chưa thấy thay đổi, hãy chờ một lúc hoặc thêm `?v=2` vào cuối URL.
