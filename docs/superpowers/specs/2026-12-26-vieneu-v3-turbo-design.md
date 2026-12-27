# Thiết kế tích hợp VieNeu-TTS v3 Turbo vào TTS-Studio (Hướng A — Song song)

**Ngày:** 2026-12-26
**Nhánh:** `feat/vieneu-v3-turbo`
**Trạng thái:** Đã duyệt (kèm yêu cầu tự động phát hiện GPU NVIDIA và chọn PyTorch CUDA)

## 1. Mục tiêu & lý do

Tích hợp **VieNeu-TTS v3 Turbo** (`pnnbao-ump/VieNeu-TTS-v3-Turbo`, giấy phép Apache 2.0, âm thanh 48 kHz, song ngữ Việt–Anh) vào `TTS-Studio` để chạy hoàn toàn local song song với các engine hiện có (`Edge`, `TikTok`, `Seed-VC`, `F5-TTS Việt`).

Người dùng dùng chung pipeline hiện có của app (EPUB/PDF/DOCX/SRT → MP3/WAV/SRT/ZIP/M4B) nhưng có thêm giọng Việt/Anh offline chất lượng cao và clone giọng tức thì 3–8 giây không cần Whisper hay lời thoại mẫu.

## 2. Phạm vi

### Trong phạm vi (Goals)
1. **25 giọng preset offline** (Bắc/Trung/Nam, 10 Editors' picks gắn nhãn `Hot`) xuất hiện trong `VoicePicker` với chip lọc nguồn `VieNeu (Offline)` và hỗ trợ nghe thử.
2. **Engine Clone giọng thứ 3 (`engine="vieneu"`)** trên `ClonePage`: clone tức thì từ clip 3–8 giây, tự khử nhiễu, không cần `ref_text`/Whisper, cache đặc trưng giọng (`speaker_emb` + `ref_codes`) vào file `.npz`.
3. **Tự động phát hiện GPU NVIDIA → chọn PyTorch CUDA**:
   - `vieneu_backend` mặc định `"auto"`: nếu phát hiện card NVIDIA có driver CUDA ≥ 11.8 (`nvidia-smi` / `torch.cuda`), bộ cài đề xuất và cài PyTorch CUDA + `transformers` + `safetensors` cùng SDK `vieneu`. Khi PyTorch CUDA đã sẵn sàng, runtime tự chọn `pytorch` (có `infer_batch` cho cả chương).
   - Nếu không có GPU NVIDIA (hoặc PyTorch CUDA chưa cài), runtime fallback an toàn về `onnx` CPU (`fp32`) không cần PyTorch.
   - Người dùng có thể ép cứng `onnx` hoặc `pytorch` trong Cài đặt.
4. **Cài đặt on-demand từ UI** và **kiểm tra bảo mật phụ thuộc**:
   - Giữ installer gốc nhỏ; lazy import mọi module ML để app không crash khi chưa cài `vieneu`.
   - Loại bỏ `gradio` khỏi danh sách cài đặt (cài dependency lõi rồi `vieneu>=3.9.0 --no-deps`).
5. **Cài đặt tinh chỉnh** trong `SettingsPage` (`vieneu_backend`, `vieneu_precision`) và hiển thị module `vieneu` / `onnxruntime` trong `/api/system`.

### Ngoài phạm vi (Non-goals)
- Không gỡ `Edge`, `TikTok`, `Seed-VC`, `F5-TTS Việt`.
- Không nhúng Gradio UI, OpenAI streaming server, `bore` tunnel, LoRA fine-tuning, hay `v3 Nano`.

### Anti-goals
- Không làm phình installer gốc.
- Không crash app hay làm lỗi unit test hiện có khi chưa cài `vieneu`/`onnxruntime`/`torch`.
- Không bật `VIENEU_TRUST_REMOTE_CODE=1` toàn cục.

## 3. Các phương án đã cân nhắc

| Phương án | Mô tả | Đánh đổi | Quyết định |
|---|---|---|---|
| **Hướng A — Song song** | Tích hợp SDK `vieneu` trực tiếp làm nguồn giọng preset + clone engine thứ 3, giữ nguyên Edge/TikTok/Seed-VC/F5 | Thêm 1 service & UI card nhưng giữ đủ đa ngôn ngữ, SRT word-level của Edge và offline 48 kHz của VieNeu | **Đã chọn** |
| Hướng B — VieNeu-only | Thay toàn bộ engine bằng VieNeu | Gọn nhẹ nhưng mất >20 ngôn ngữ và SRT theo từng từ | Loại |
| Hướng C — Sidecar API | Chạy VieNeu như server HTTP riêng | Cách ly deps tốt nhưng rườm rà cho desktop 1-click và khó batch/quản lý profile | Loại |

## 4. Thiết kế kỹ thuật & an toàn

- **Service riêng:** `backend/app/services/vieneu_tts.py` (tránh trùng tên package `vieneu`), giữ singleton `_model` với `_lock` và `_infer_lock` để tránh 2 job CPU chạy chồng làm tụt RTF.
- **ID giọng ASCII-safe:** `vieneu:<slug>` cho 25 giọng (khớp regex `^[A-Za-z0-9_:\-]+$` của `/api/tts/synthesize`), reverse-map sang tên tiếng Việt gốc trong SDK.
- **Lưu model cố định:** `MODELS_DIR/vieneu/` (`onnx_update`/`onnx_int8` hoặc `update` + `speaker_encoder.onnx` + `denoiser.onnx`), đánh dấu sẵn sàng codec ONNX/PyTorch bằng marker.
- **Bảo mật:**
  - Không bao giờ cài `gradio` hay khởi chạy `apps/` của VieNeu.
  - Đường ONNX: 0% `trust_remote_code`, mọi `np.load(..., allow_pickle=False)`.
  - Đường PyTorch: giữ `moss_tokenizer="OpenMOSS-Team/MOSS-Audio-Tokenizer-Nano"` để dùng exact-ID check sẵn có trong VieNeu; không đặt `VIENEU_TRUST_REMOTE_CODE=1`.
- **Xử lý âm thanh 48 kHz:**
  - Tách chunk ≤ 256 ký tự, giữ nguyên tag cảm xúc nội dòng (`[cười]`, `[thở dài]`, `[hắng giọng]`).
  - Dùng `sr=48000` khi chèn im lặng giữa các WAV raw 48 kHz của VieNeu; dùng `sr=24000` mặc định cho `per_cue` sau `audio.fit_to_duration`.
  - GPU PyTorch dùng `infer_batch` (nhóm tối đa 16 chunk/lần); CPU ONNX chạy tuần tự để tiến độ & hủy job phản hồi nhanh.
  - Áp dụng hiệu ứng tốc độ/âm lượng/cao độ qua FFmpeg `audio.apply_effects` và scale timestamp SRT theo `1 / rate`.
- **Clone cache:** `PROFILES_DIR/<pid>/vieneu_ref.npz` lưu `speaker_emb`, `codes`, `ref_mtime`, `ref_size`.

## 5. Kiểm thử

- Unit & API tests trong `backend/tests/test_config.py` và `backend/tests/test_vieneu.py` (mock SDK `vieneu`, không cần tải model):
  - Catalog 25 giọng ASCII slug duy nhất, 10 giọng `hot`.
  - Phát hiện NVIDIA → `recommended_backend`/`resolve_backend`, fallback ONNX, override thủ công.
  - Installer không bao giờ cài `gradio`; chỉ cài PyTorch CUDA + `transformers` + `safetensors` khi chọn `pytorch`.
  - Cache `.npz` clone profile với `allow_pickle=False`.
  - Pipeline `tts_engine` (`per_chapter`, `per_cue`, `rate` scaling, `clone:<pid>`) và preview.
  - API guards & endpoints `/api/clone/vieneu/status`, `/install`, `/profiles`, `/preview`.
- Frontend: `tsc -b && vite build` (và lint nếu cấu hình) sạch lỗi.
