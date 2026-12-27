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

---

## Phase 2 — Voice & G2P Lab (`CP-2.1` – `CP-2.4`)

### 1. API `sea-g2p` thực tế (`SEAPipeline`)
- `sea_g2p.SEAPipeline` **không hỗ trợ gọi trực tiếp dạng callable** (`pipeline(text)` gây `TypeError`).
- Đúng API: dùng `pipeline.normalizer.normalize(work_text)` để xem chuỗi chuẩn hóa và `pipeline.run(work_text, math_mode=math_mode)` để lấy chuỗi phoneme IPA.
- Khi bật `math_mode=True`, gọi thêm `sea_g2p.normalize_math_text(work_text)` trước để bắt gọn `MathTextError` và trả cảnh báo thân thiện thay vì crash.

### 2. Từ điển phát âm cá nhân
- Lưu tại `DATA_DIR/lab/pronunciation_dict.json` gồm `text_overrides` (đổi cách đọc trước G2P) và `phoneme_dict` (ép chuỗi IPA theo từ).
- Giới hạn an toàn: tối đa `500` mục mỗi loại, khóa `≤ 120` ký tự, giá trị `≤ 200` ký tự, không cho phép ghi ra ngoài `DATA_DIR/lab/`.

### 3. Kiểm soát `seed` và `denoise=False` ở `vieneu_tts.synth_lab()`
- `V3TurboVieNeuTTS.infer()` không nhận tham số `seed` trực tiếp, do đó `synth_lab()` khóa `_infer_lock` rồi set `random.seed()`, `np.random.seed()` (và `torch.manual_seed` / `cuda.manual_seed_all` nếu `torch` đã nạp) ngay trước khi gọi `m.infer(...)`.
- Khi thử nghiệm `denoise=False` trên voice profile clone, `synth_lab()` encode trực tiếp ref audio thay vì ghi đè file cache `vieneu_ref.npz` mặc định (vốn được encode với `denoise=True`).

### 4. Waveform peaks & FIFO cache
- `compute_waveform_peaks()` trích rút gọn `240` điểm biên độ chuẩn hóa `[0.0..1.0]` từ WAV PCM để vẽ SVG mượt mà trên UI không cần tải/decode full buffer trong JavaScript.
- Audio tạm dưới `CACHE_DIR/lab/` được tự động dọn FIFO giữ tối đa `100` file WAV mới nhất.

---

## Phase 3 — Clone Benchmark Studio (`CP-3.1` – `CP-3.4`)

### 1. Tái sử dụng `speaker_encoder.onnx` (192-d)
- `extract_speaker_embedding()` gọi `m._enroll_reference(wav_path, denoise=False, use_ref_codes=False)` (fallback `m.encode_reference`) dưới `vieneu_tts._infer_lock` để trích riêng vector đặc trưng người nói 192 chiều mà không tốn chi phí mã hóa codec `ref_codes`.
- Trong một benchmark batch, vector embedding của mỗi file audio mẫu gốc (`ref_path`) được cache trong RAM (`ref_emb_cache`) theo phiên job để không encode lặp lại.

### 2. Tính WER/CER bằng Whisper hoàn toàn offline
- `transcribe_for_wer()` chỉ dùng model Whisper đã tải sẵn (`local_files_only=True`). Nếu máy chưa tải model Whisper nào, hàm trả `None` thay vì tự mở kết nối mạng — đảm bảo tương thích tuyệt đối với chế độ `offline_only`.
- Khi chuẩn hóa văn bản tiếng Việt để tính Levenshtein WER/CER (`normalize_for_wer()`), các thẻ biểu cảm `[cười]`, `[thở dài]`… được loại bỏ trước để không làm sai lệch điểm lỗi đọc chữ.

### 3. SQLite `PRAGMA foreign_keys = ON` & Cascade delete
- Bảng `experiment_runs` dùng `REFERENCES experiments(id) ON DELETE CASCADE` và kết nối SQLite bật `PRAGMA foreign_keys = ON` ngay trong `Database.__init__()`.
- Khi gọi `DELETE /api/lab/experiments/{exp_id}`, backend xóa cả thư mục audio `DATA_DIR/experiments/{exp_id}` (sau khi kiểm tra `is_relative_to()` chống path traversal) lẫn toàn bộ dòng con trong `experiment_runs`.

### 4. Xuất CSV tương thích Microsoft Excel
- Endpoint `GET /api/lab/experiments/{exp_id}/export?format=csv` tự chèn **UTF-8 BOM (`\ufeff`)** ở đầu file để Excel hiển thị đúng dấu tiếng Việt ngay khi mở trực tiếp.

---

## Phase 4 — Dataset Curation & LoRA Studio (`CP-4.1` – `CP-4.4`)

### 1. Chống path traversal tuyệt đối cho Dataset & Custom Model
- `dataset.dataset_dir()`, `dataset.clip_path()`, và `lora_trainer.custom_model_dir()` kiểm tra song song:
  1. Regex chặt (`_ID_RE = ^[A-Za-z0-9_-]{3,48}$`, `_CLIP_NAME_RE = ^[A-Za-z0-9_.-]{1,80}\.wav$`), chặn `..`, `/`, `\`.
  2. `resolved.is_relative_to(root.resolve())` trước mọi thao tác đọc/ghi/xóa.
- `metadata.csv` luôn làm sạch ký tự `\r`, `\n`, và `|` trong lời thoại để không phá định dạng `file_name|text`.

### 2. Tiền xử lý CPU & gói `.zip` cho máy không có GPU
- `dataset.prepare_parquet()` chạy hoàn toàn trên CPU (tái dùng `sea-g2p` + `speaker_encoder.onnx` 192-d nếu VieNeu sẵn sàng) để tạo `train.parquet`, `val.parquet` (split 90/10 theo `seed`) và `stats.json`.
- `export_parquet_zip()` đóng gói kèm `README_COLAB.txt` giúp người dùng CPU / Mac M-series có thể chuẩn bị dữ liệu trên máy local rồi train LoRA trên Colab / RunPod / máy GPU khác.
- Khi chưa có Whisper local, `ingest_audio_to_dataset()` fallback sang cắt đoạn cố định 8 s thay vì tự tải model qua mạng.

### 3. On-demand LoRA dependencies & tự chọn cấu hình theo VRAM
- `lora_trainer.install_training_deps()` chỉ cài `peft`, `accelerate`, `pyarrow` khi được bấm (và bị chặn `403` khi `offline_only=True`), **tuyệt đối không kéo `gradio`**.
- Hàm `preflight()` phân tầng cấu hình đề xuất theo VRAM:
  - Không có CUDA → `cpu_only` (`can_train_local=False`, gợi ý xuất `.zip`).
  - `≤ 8.5 GB` → `rank=16`, `grad_checkpoint=True`, `target=backbone`, `batch_size=1`, `grad_accum=8`.
  - `9–16.5 GB` → `rank=16`, `grad_checkpoint=True`, `target=backbone`, `batch_size=2`, `grad_accum=4`.
  - `≥ 17 GB` → `rank=32`, `grad_checkpoint=False`, `target=all`, `batch_size=4`, `grad_accum=2`.
- Biến môi trường `VIENEU_FINETUNE_SCRIPT` dùng để trỏ tới `finetune/train_lora.py` của VieNeu; log stdout được parse live (`step`, `epoch`, `train_loss`, `eval_loss`, `acc_cb0`, `vram_gb`) và đẩy qua WebSocket.

### 4. Hạn chế kỹ thuật của model LoRA đã merge (`vieneu_custom:*`)
- Các model merged đăng ký dưới `MODELS_DIR/vieneu_custom/<model_id>/` được gắn nhãn **`PyTorch/GPU only`**.
- `vieneu_tts.ensure_custom_backend_supported()` chặn rõ ràng nếu người dùng gọi `vieneu_custom:*` trên backend `onnx` vì đồ thị ONNX CPU của SDK VieNeu được export sẵn, chưa nạp trực tiếp trọng số fine-tune.
- Nút **Benchmark vs Zero-shot** tạo trực tiếp một thí nghiệm trong `experiments` (Phase 3) để so sánh `clone:<profile_id>` và `vieneu_custom:<model_id>` trên cùng tập câu chuẩn.
