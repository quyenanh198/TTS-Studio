# Ghi chú Kỹ thuật (Technical Notes)

Tài liệu này ghi lại các chi tiết kỹ thuật quan trọng, quyết định kiến trúc và lưu ý vận hành khi triển khai từng giai đoạn trong [ROADMAP.md](ROADMAP.md).

---

## Phase 1 — Offline-first Core (`CP-1.1` – `CP-1.3`)

### 1. Cơ chế `offline_only` và `HF_HUB_OFFLINE`
- Cờ `offline_only: bool = False` được lưu bền vững trong `settings.json` (`backend/app/config.py`).
- Hàm `sync_offline_env()` tự động đặt `os.environ["HF_HUB_OFFLINE"] = "1"` khi `offline_only=True` (và gỡ biến này khi `False`) ngay khi khởi động backend cũng như mỗi lần `Settings.update()` thay đổi `offline_only`.
- Nhờ vậy các thư viện `huggingface_hub` / `faster-whisper` / `transformers` không gửi request ping kiểm tra phiên bản mới ra internet.

### 2. Chặn dịch vụ mạng ở cả tầng API và Service
- Tất cả endpoint online trả **HTTP `403`** kèm thông điệp tiếng Việt (`OFFLINE_ERROR_MSG`):
  - `POST /api/voices/preview` và `POST /api/tts/synthesize` với giọng `edge` hoặc `tiktok`.
  - `POST /api/clone/install`, `/api/clone/f5/install`, `/api/clone/vieneu/install`, `/api/clone/youtube/install`, `/api/clone/youtube/extract`.
  - `POST /api/transcript/gpu/install` và `POST /api/transcript/models/download` *(nếu model Whisper chưa có sẵn trên đĩa)*.
  - `POST /api/system/ffmpeg/install` *(nếu FFmpeg chưa có sẵn trên máy)*.
- Ở tầng service (`providers.py`, `youtube.py`), các hàm `synth_edge()`, `synth_tiktok()`, `youtube.install()`, `youtube.extract_sample()` đều tự kiểm tra `is_offline_only()` để chặn cả lời gọi nội bộ trực tiếp.

### 3. Vì sao giọng clone `Seed-VC` bị chặn khi `offline_only=True`?
- Trong kiến trúc hiện tại, `Seed-VC` là mô hình *voice conversion* cần một giọng TTS nền để tạo audio nguồn trước khi chuyển âm sắc; mặc định giọng nền đó dùng **Edge TTS** (online).
- Vì vậy `POST /api/tts/synthesize` kiểm tra `db.get_profile(pid)["engine"] == "seedvc"` và trả `403` khi bật `offline_only`, hướng dẫn người dùng chuyển sang **VieNeu v3** hoặc **F5-TTS Việt**.

### 4. Catalog giọng & kiểm kê model local
- Khi `offline_only=True`, `voices.edge_voices()` trả `[]` ngay lập tức (không bao giờ gọi `edge_tts.list_voices()`), và `voices.all_voices()` chỉ trả **25 giọng `vieneu:*`**.
- `PUT /api/settings`: nếu bật `offline_only=True` khi `default_voice` đang trỏ tới Edge/TikTok, backend tự động fallback về `vieneu:ngoc-huyen`.
- `GET /api/system` trả thêm trường `offline_only` và `local_models` (kiểm kê trạng thái `ready` + dung lượng `size_mb` của `vieneu`, `whisper`, `f5`, `seedvc`, `ffmpeg` từ `MODELS_DIR`).

### 5. Đồng bộ UI trực tiếp (Mounted pages)
- Vì `App.tsx` giữ các trang ở trạng thái mounted (`hidden`), `SettingsPage.tsx` phát sự kiện `window.dispatchEvent(new Event('settings-changed'))` mỗi khi lưu cài đặt để `VoicePicker`, `TtsPage` và `ClonePage` tự cập nhật danh sách giọng, badge `Offline-only` và khóa tab **Link YouTube** mà không cần reload trang.
