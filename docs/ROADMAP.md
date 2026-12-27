# Lộ trình Chi tiết & Checkpoints: TTS-Studio → Local Voice & Cloning Research Lab

Tài liệu này là đặc tả kỹ thuật và bảng theo dõi **checkpoints** để nâng cấp **TTS-Studio** thành **phòng thí nghiệm nghiên cứu giọng đọc & clone giọng chạy hoàn toàn trên máy local (100% offline)** dựa trên nền tảng **VieNeu-TTS v3 Turbo**.

---

## Mục lục

- [Bảng theo dõi tổng quan (Master Checkpoint Tracker)](#bảng-theo-dõi-tổng-quan-master-checkpoint-tracker)
- [1. Tầm nhìn, 3 Cấp độ khả thi & Năng lực phần cứng Local](#1-tầm-nhìn-3-cấp-độ-khả-thi--năng-lực-phần-cứng-local)
- [2. Mốc nền tảng — Phase 0 (Đã hoàn tất)](#2-mốc-nền-tảng--phase-0-đã-hoàn-tất)
- [3. Chi tiết Lộ trình & Checkpoints (Phase 1 → Phase 4)](#3-chi-tiết-lộ-trình--checkpoints-phase-1--phase-4)
  - [Giai đoạn 1 — Offline-first Core (2–3 ngày)](#giai-đoạn-1--offline-first-core-23-ngày)
  - [Giai đoạn 2 — Voice & G2P Lab (4–5 ngày)](#giai-đoạn-2--voice--g2p-lab-45-ngày)
  - [Giai đoạn 3 — Clone Benchmark Studio (4–6 ngày)](#giai-đoạn-3--clone-benchmark-studio-46-ngày)
  - [Giai đoạn 4 — Dataset Curation & LoRA Studio (1–2 tuần)](#giai-đoạn-4--dataset-curation--lora-studio-12-tuần)
- [4. Giai đoạn mở rộng (Cấp 3 · Nghiên cứu Pre-train tách riêng)](#4-giai-đoạn-mở-rộng-cấp-3--nghiên-cứu-pre-train-tách-riêng)
- [5. Tiêu chuẩn hoàn thành (DoD) & Quản trị rủi ro](#5-tiêu-chuẩn-hoàn-thành-dod--quản-trị-rủi-ro)
- [6. Định hướng chiến lược: Tích hợp VieNeu vs Tự làm từ đầu](#6-định-hướng-chiến-lược-tích-hợp-vieneu-vs-tự-làm-từ-đầu)

---

## Bảng theo dõi tổng quan (Master Checkpoint Tracker)

| Mã | Giai đoạn | Hạng mục chính | Ước lượng | Phần cứng tối thiểu | Trạng thái |
|---|---|---|---|---|---|
| `CP-0.1` | Phase 0 | Tích hợp VieNeu-TTS v3 Turbo (PR #12) | Xong | CPU ONNX / NVIDIA CUDA | [x] Hoàn tất |
| `CP-0.2` | Phase 0 | Trích mẫu clone từ YouTube Share Link (PR #13) | Xong | CPU + Internet *(lúc lấy mẫu)* | [x] Hoàn tất |
| `CP-0.3` | Phase 0 | Bộ test nền (`70 passed` pytest + tsc/build/lint) | Xong | CPU | [x] Hoàn tất |
| `CP-1.1` | Phase 1 | Offline Settings & Backend Network Guard | 1 ngày | CPU | [x] Hoàn tất |
| `CP-1.2` | Phase 1 | Offline Voice Catalog & Frontend UX | 1 ngày | CPU | [x] Hoàn tất |
| `CP-1.3` | Phase 1 | Offline Gate & Regression Tests | 0.5–1 ngày | CPU | [x] Hoàn tất |
| `CP-2.1` | Phase 2 | G2P & Phoneme Inspector (Backend + Từ điển) | 1.5 ngày | CPU | [ ] Chưa bắt đầu |
| `CP-2.2` | Phase 2 | Sampling & Seed Synth Lab (Backend + Peaks) | 1.5 ngày | CPU ONNX / NVIDIA CUDA | [ ] Chưa bắt đầu |
| `CP-2.3` | Phase 2 | `LabPage.tsx` UI & So sánh Waveform A/B | 1.5 ngày | CPU | [ ] Chưa bắt đầu |
| `CP-2.4` | Phase 2 | Verification Gate Giai đoạn 2 | 0.5 ngày | CPU | [ ] Chưa bắt đầu |
| `CP-3.1` | Phase 3 | Auto-Eval Local Metrics Engine (192-d Sim, WER/CER, RTF) | 2 ngày | CPU ONNX / GPU tùy chọn | [ ] Chưa bắt đầu |
| `CP-3.2` | Phase 3 | SQLite Experiments Schema & Batch Runner | 1.5 ngày | CPU ONNX / GPU tùy chọn | [ ] Chưa bắt đầu |
| `CP-3.3` | Phase 3 | A/B Matrix UI, Blind Listening (MOS) & Export CSV/JSON | 1.5–2 ngày | CPU | [ ] Chưa bắt đầu |
| `CP-3.4` | Phase 3 | Verification Gate Giai đoạn 3 | 0.5–1 ngày | CPU | [ ] Chưa bắt đầu |
| `CP-4.1` | Phase 4 | Dataset Curation Pipeline (3–15s + `metadata.csv`) | 3 ngày | CPU + `demucs`/`whisper` | [ ] Chưa bắt đầu |
| `CP-4.2` | Phase 4 | CPU Preprocessing → `train.parquet` / `val.parquet` | 2 ngày | CPU ONNX | [ ] Chưa bắt đầu |
| `CP-4.3` | Phase 4 | On-demand LoRA Trainer & Live Metrics (WebSocket) | 3–4 ngày | NVIDIA ≥ 6–8 GB VRAM | [ ] Chưa bắt đầu |
| `CP-4.4` | Phase 4 | Merge, `make_voice`, Model Registry & Zero-shot vs LoRA A/B | 2–3 ngày | NVIDIA ≥ 6–8 GB VRAM | [ ] Chưa bắt đầu |

> **Tổng thời gian ước tính (Phase 1 → Phase 4):** ~3–5 tuần phát triển tập trung (hoặc 1–2 tuần cho Cấp 1: Phase 1–3, cộng 1–2 tuần cho Cấp 2: Phase 4).

---

## 1. Tầm nhìn, 3 Cấp độ khả thi & Năng lực phần cứng Local

### Mục tiêu cốt lõi

- **Offline-first:** Loại bỏ phụ thuộc cloud ở chế độ nghiên cứu (tắt Edge TTS / TikTok TTS / YouTube); toàn bộ suy luận, phân tích phiên âm, đánh giá chất lượng và fine-tuning chạy tại chỗ.
- **Hiểu sâu & đo lường được:** Biến TTS-Studio từ công cụ xuất audio thành môi trường thực nghiệm — soi đầu ra phiên âm (`sea-g2p`), tinh chỉnh tham số sampling, so sánh A/B nhiều kỹ thuật clone và chấm điểm tự động.
- **Cá nhân hóa giọng đọc local:** Chuẩn hóa pipeline lọc dữ liệu từ audio dài và huấn luyện **LoRA fine-tuning** trên 1 GPU cá nhân.

### Đánh giá 3 cấp độ chuyển đổi

| Tiêu chí | Cấp 1 · Research Lab *(Phase 1–3)* | Cấp 2 · LoRA Studio *(Phase 4)* | Cấp 3 · Pre-train *(Tách riêng)* |
|---|---|---|---|
| **Độ khả thi local** | **95%** | **85%** | **25%** |
| **Tái dùng TTS-Studio** | ~85% | ~65% | ~25% |
| **Thời gian** | 1–2 tuần | 2–4 tuần | Nhiều tháng |
| **Chạy hoàn toàn offline** | 100% (cả CPU/Mac) | 100% (cần GPU NVIDIA) | Khó (cần GPU cluster) |
| **Mục tiêu nghiên cứu** | Đánh giá clone, G2P, sampling, độ sạch ref | Tạo giọng độc quyền, phong cách, sửa lỗi đọc miền riêng | Kiến trúc backbone, codec, flow-matching mới |
| **Dữ liệu tối thiểu** | 3–25 giây / giọng | 10–30 phút sạch (100–300 câu / 1 người nói) | 50–200 giờ (bản mini) / ~10.000 giờ (chuẩn v3) |
| **Chỉ số đo lường tự động** | Cosine Sim (192-d), WER/CER (Whisper), RTF | Eval loss, `acc_cb0`, + toàn bộ Cấp 1 | UTMOS, DNSMOS, WER, Speaker Sim đa tập test |
| **Rủi ro chính** | Thấp — mở rộng trực tiếp UI/API sẵn có | Model merged hiện chỉ chạy PyTorch GPU (chưa xuất ONNX CPU) | Chi phí GPU, làm sạch dữ liệu & thời gian hội tụ rất lớn |

### Năng lực theo cấu hình phần cứng Local

Ước lượng dựa trên bộ dữ liệu mẫu **20 phút sạch (~200 câu)** và **3 epoch** LoRA (`r=16` chuẩn; `r=32` bám giọng sâu hơn, tốn thêm ~25% thời gian):

| Cấu hình phần cứng | Suy luận (RTF ↓) | Chuẩn bị dataset (CPU ONNX) | Train LoRA (3 epoch, 20 phút data) | Peak VRAM | Khả năng hỗ trợ |
|---|---|---|---|---|---|
| **CPU / Mac M-series** *(ONNX)* | `0.35–0.62×` (`int8` cần AVX-VNNI / `fp32` chuẩn) | ~9 phút | Không khuyến nghị *(xuất `train.parquet` train trên Colab/RunPod hoặc máy GPU)* | Không có CUDA | Cấp 1 ✅ · Cấp 2 *(Dataset Prep)* ⚠️ · Cấp 3 ❌ |
| **NVIDIA 6–8 GB VRAM** *(RTX 3060 Laptop / RTX 4060)* | `0.03–0.12×` *(PyTorch CUDA)* | ~7 phút | ~29–47 phút (`r=16`, bật `--grad-checkpoint`) | ~5.5–7.5 GB | Cấp 1 ✅ · Cấp 2 (`r=16`) ⚠️ · Cấp 3 ❌ |
| **NVIDIA 12–16 GB VRAM** *(RTX 3060 12GB / 4060 Ti — Điểm ngọt)* | `0.015–0.10×` (`infer_batch` tới ~50× real-time) | ~6 phút | ~18–29 phút (`r=16`) · ~22–36 phút (`r=32`) | ~6–9 GB | Cấp 1 ✅ · Cấp 2 ✅ · Cấp 3 *(mini ~50M)* ⚠️ |
| **NVIDIA 24 GB+ VRAM** *(RTX 3090 / RTX 4090)* | `0.01–0.06×` *(batch lớn & eval tức thì)* | ~5 phút | ~9–14 phút (`r=16`) · đủ chạy `--target all` | ~8–14 GB | Cấp 1 ✅ · Cấp 2 ✅ · Cấp 3 *(mini 50–100M)* ⚠️ |

### Bản đồ tái sử dụng kiến trúc (`TTS-Studio` → Research Lab)

| Lớp kiến trúc | Thành phần **Sẵn có** trong TTS-Studio | Mô-đun **Mới** cần xây thêm |
|---|---|---|
| **1. Dữ liệu & Xử lý audio** | • Upload file / ghi âm micro / link YouTube (`services/youtube.py`, `services/clone.py`)<br>• `demucs` + `faster-whisper` tách vocal & căn timestamp (`services/asr.py`) | • **Dataset Builder (3–15s):** `services/dataset.py` — tự cắt clip, duyệt/sửa `metadata.csv`, xuất `train.parquet` |
| **2. Engine & Lõi nghiên cứu** | • VieNeu v3 Turbo (`services/vieneu_tts.py`) + F5-TTS Việt (`services/f5.py`) + Seed-VC (`services/clone.py`) | • **Offline-only mode:** cờ `offline_only` trong `config.py` + guard mạng<br>• **G2P & Sampling Inspector:** `services/lab.py`, `api/lab.py`<br>• **LoRA Trainer & Model Registry:** `services/lora_trainer.py`, `MODELS_DIR/vieneu_custom/` |
| **3. Đo lường & Thực nghiệm** | • SQLite `jobs`, `voice_profiles` + tiến độ WebSocket (`db.py`, `jobs.py`) | • **Auto-Eval Engine (local):** `services/evaluator.py` — Cosine Sim (192-d ONNX) + WER/CER + RTF<br>• **A/B Matrix, Blind Listening & Train UI:** `LabPage.tsx`, `TrainPage.tsx` |

---

## 2. Mốc nền tảng — Phase 0 (Đã hoàn tất)

### `CP-0.1` — Tích hợp VieNeu-TTS v3 Turbo *(PR #12 · Đã merge)*
- [x] `backend/app/services/vieneu_tts.py` cung cấp 25 giọng preset Việt–Anh (`vieneu:<slug>`, 10 giọng *Hot*) và instant voice cloning 3–8 giây (cache `voices/<id>/vieneu_ref.npz`, luôn đọc bằng `allow_pickle=False`).
- [x] Tự động phát hiện GPU NVIDIA (`nvidia-smi` / `torch.cuda`) để chọn **PyTorch CUDA** (`infer_batch` batch 16); fallback an toàn sang **ONNX CPU** (`fp32` / `int8`, không cần PyTorch).
- [x] Installer on-demand không kéo `gradio` (`CORE_DEPS` + `vieneu>=3.9.0 --no-deps`), không bật `VIENEU_TRUST_REMOTE_CODE` toàn cục.

### `CP-0.2` — Trích mẫu clone từ YouTube Share Link *(PR #13 · Đã merge)*
- [x] `backend/app/services/youtube.py` kiểm soát SSRF allowlist chặt (`youtube.com`, `www.youtube.com`, `m.youtube.com`, `youtu.be`, `music.youtube.com`), chuẩn hóa video ID 11 ký tự.
- [x] Cài `yt-dlp` on-demand (`--no-playlist`, `--no-exec`, `--`), tự điền mốc `?t=`, cắt đúng **3–30 giây** mono 48 kHz WAV, tùy chọn `demucs` tách vocal.

### `CP-0.3` — Bộ kiểm thử nền
- [x] Backend: `.venv/bin/pytest -q` → **70 passed, 1 warning** (cảnh báo `fitz` deprecation có sẵn).
- [x] Frontend: `npx tsc --noEmit`, `npm run build`, `npm run lint` (`oxlint` 0 lỗi).

---

## 3. Chi tiết Lộ trình & Checkpoints (Phase 1 → Phase 4)

### Giai đoạn 1 — Offline-first Core (2–3 ngày)

> **Mục tiêu giai đoạn:** Cho phép khóa ứng dụng ở chế độ **100% Local/Offline**, bảo đảm không phát sinh bất kỳ request internet ngầm nào trong khi nghiên cứu.

#### `CP-1.1` — Offline Settings & Backend Network Guard
- **Mục tiêu:** Thêm cấu hình `offline_only` và chặn toàn bộ lời gọi dịch vụ mạng ở tầng backend khi bật.
- **File ảnh hưởng:**
  - `backend/app/config.py`
  - `backend/app/services/providers.py`
  - `backend/app/services/youtube.py`
  - `backend/app/api/clone.py`, `backend/app/api/tts.py`, `backend/app/api/core.py`
- **Contract / Tham số:**
  - `DEFAULT_SETTINGS["offline_only"] = False` (bool, lưu trong `settings.json`).
  - Khi `offline_only=True`:
    - Các endpoint gọi **Edge TTS**, **TikTok TTS**, **YouTube extract**, hoặc tải model/FFmpeg tự động từ internet trả **HTTP `403`** với `{ "detail": "Đang bật chế độ Offline-only. Tắt trong Cài đặt để dùng dịch vụ mạng." }`.
    - Đặt `HF_HUB_OFFLINE=1` cho các luồng suy luận (`vieneu_tts.py`, `asr.py`, `f5.py`, `clone.py`) để Hugging Face SDK không ping kiểm tra bản mới. Chỉ cho phép bỏ chặn khi người dùng chủ động tải model ở `offline_only=False`.
- **Tiêu chí nghiệm thu (Acceptance Criteria):**
  - [x] `Settings.update({"offline_only": True})` lưu/đọc bền vững qua khởi động lại app.
  - [x] Gọi Edge TTS / TikTok TTS / YouTube extract khi `offline_only=True` bị chặn ngay trước khi mở socket mạng.
  - [x] Không ảnh hưởng chức năng hiện có khi `offline_only=False`.
- **Cổng kiểm chứng:** API test xác nhận trả `403` đúng thông điệp tiếng Việt khi `offline_only=True` và hoạt động bình thường khi `False`.

#### `CP-1.2` — Offline Voice Catalog & Frontend UX
- **Mục tiêu:** Ẩn/khóa gọn các nguồn online trên giao diện và tự chuyển giọng mặc định về giọng local nếu đang chọn Edge/TikTok.
- **File ảnh hưởng:**
  - `backend/app/services/voices.py`
  - `frontend/src/lib/api.ts`
  - `frontend/src/pages/SettingsPage.tsx`
  - `frontend/src/pages/TtsPage.tsx`
  - `frontend/src/pages/ClonePage.tsx`
- **Hạng mục kỹ thuật:**
  - `voices.py`: khi `offline_only=True`, không gọi `edge_tts.list_voices()`; chỉ trả danh sách **25 giọng `vieneu:*`** và **voice profiles local** đã tạo. Nếu `default_voice` không thuộc nguồn local, trả kèm cảnh báo hoặc fallback tạm sang giọng VieNeu mặc định.
  - `SettingsPage.tsx`: thêm công tắc **`Chế độ 100% Offline`** + thẻ kiểm kê model local đã sẵn sàng trên đĩa (VieNeu ONNX/PyTorch, Whisper, Demucs, F5-TTS, Seed-VC, FFmpeg) kèm dung lượng MB/GB.
  - `TtsPage.tsx` & `ClonePage.tsx`: hiển thị badge `Offline-only`, ẩn nhóm Edge/TikTok và khóa tab **Link YouTube** kèm hướng dẫn tắt cờ nếu muốn trích mẫu mới.
- **Tiêu chí nghiệm thu:**
  - [x] Chuyển `offline_only` bật → danh sách giọng trên `TtsPage` chỉ còn VieNeu + clone local.
  - [x] Tab Link YouTube trên `ClonePage` hiển thị trạng thái khóa rõ ràng, không gây lỗi JS.
  - [x] Trang `SettingsPage` liệt kê chính xác trạng thái sẵn sàng của từng model local.
- **Cổng kiểm chứng:** `npx tsc --noEmit && npm run build && npm run lint` pass; kiểm tra thủ công UI bật/tắt `offline_only`.

#### `CP-1.3` — Offline Gate & Regression Tests
- **Mục tiêu:** Khóa hồi quy bằng test tự động để đảm bảo không rò rỉ request mạng khi bật chế độ offline.
- **File ảnh hưởng:** `backend/tests/test_offline.py` *(mới)*.
- **Tiêu chí nghiệm thu:**
  - [x] Monkeypatch `_fetch_edge` ném lỗi nếu có kết nối ngoài; xác minh `GET /api/voices` và các luồng local không hề đụng mạng.
  - [x] Xác minh các endpoint online (Edge/TikTok/Seed-VC/YouTube/installers) trả `403` sạch sẽ.
  - [x] Kiểm tra `GET /api/system` trả đúng `offline_only` + `local_models` inventory *(ghi chú: `HF_HUB_OFFLINE=1` được verify tự động trong unit test; smoke test tải thật model Whisper chưa cần chạy lại vì máy CI không giữ sẵn weight Whisper)*.
- **Cổng kiểm chứng:** `.venv/bin/pytest -q` pass toàn bộ (**77 passed, 1 warning**).

---

### Giai đoạn 2 — Voice & G2P Lab (4–5 ngày)

> **Mục tiêu giai đoạn:** Xây dựng trang **Lab** cho phép quan sát trực tiếp cách `sea-g2p` xử lý tiếng Việt/Anh và thử nghiệm mọi tham số sinh âm ở cấp độ câu.

#### `CP-2.1` — G2P & Phoneme Inspector (Backend + Từ điển cá nhân)
- **Mục tiêu:** Cung cấp API soi kết quả chuẩn hóa văn bản, phiên âm IPA/`sea-g2p` và quản lý từ điển phát âm riêng.
- **File ảnh hưởng:**
  - `backend/app/services/lab.py` *(mới)*
  - `backend/app/api/lab.py` *(mới)*
  - `backend/app/main.py` *(đăng ký router `/api/lab`)*
- **Contract / Schema:**
  - `POST /api/lab/g2p`:
    - Input: `{ "text": str, "text_overrides": dict[str, str], "phoneme_dict": dict[str, str], "math_mode": bool }`
    - Output: `{ "normalized_text": str, "phonemes": str, "tokens": list[dict], "warnings": list[str] }` *(cảnh báo từ viết tắt, ký hiệu lạ, từ OOV/ngoại lai chưa có trong dict)*.
  - `GET /api/lab/pronunciation-dict` & `PUT /api/lab/pronunciation-dict`: lưu trữ tại `DATA_DIR/lab/pronunciation_dict.json` (`{ "text_overrides": {...}, "phoneme_dict": {...} }`).
- **Tiêu chí nghiệm thu:**
  - [ ] Đầu vào có từ viết tắt (`BTC`, `đ/c`), số/ngày tháng, thuật ngữ tiếng Anh trả về chuỗi chuẩn hóa + phoneme rõ ràng.
  - [ ] Sửa `text_overrides` hoặc `phoneme_dict` (IPA) phản ánh ngay vào kết quả `POST /api/lab/g2p`.
  - [ ] Validate kích thước & ký tự hợp lệ của JSON từ điển, không ghi ra ngoài `DATA_DIR/lab/`.
- **Cổng kiểm chứng:** Unit test `test_lab.py` cho G2P cơ bản, overrides, math_mode và round-trip JSON dict.

#### `CP-2.2` — Sampling & Seed Synth Lab (Backend + Waveform Peaks)
- **Mục tiêu:** Mở API tổng hợp thí nghiệm 1 câu phơi toàn bộ tham số suy luận của VieNeu-TTS v3 Turbo.
- **File ảnh hưởng:** `backend/app/services/lab.py`, `backend/app/api/lab.py`, `backend/app/services/vieneu_tts.py`.
- **Contract / Schema:**
  - `POST /api/lab/synth`:
    - Input: `{ "text": str, "voice_id": str | null, "profile_id": str | null, "temperature": float (0.1–1.5), "top_k": int (1–200), "top_p": float (0.1–1.0), "repetition_penalty": float (1.0–2.0), "seed": int | null, "denoise": bool, "use_ref_codes": bool, "text_overrides": dict, "phoneme_dict": dict, "math_mode": bool }`
    - Output: `{ "audio_url": str, "sample_rate": 48000, "duration_sec": float, "elapsed_ms": int, "rtf": float, "backend_used": str, "seed_used": int, "peaks": list[float] }` *(peaks rút gọn ~200–400 điểm để vẽ waveform mượt không cần tải full PCM ở JS)*.
  - File audio tạm lưu dưới `CACHE_DIR/lab/` có cơ chế dọn FIFO (giữ tối đa ~100 clip gần nhất để không phình ổ cứng).
- **Tiêu chí nghiệm thu:**
  - [ ] Truyền cùng `seed` và cùng tham số trên cùng backend sinh ra audio tái lập được (deterministic hoặc ổn định theo hành vi RNG của backend).
  - [ ] Bật/tắt `denoise` và `use_ref_codes` hoạt động đúng đối với voice profile clone.
  - [ ] Validate range mọi siêu tham số, trả `422`/`400` khi vượt ngưỡng.
- **Cổng kiểm chứng:** API test kiểm chứng validation, cấu trúc `peaks`, `rtf > 0` và dọn cache FIFO.

#### `CP-2.3` — `LabPage.tsx` UI & So sánh Waveform A/B
- **Mục tiêu:** Xây dựng giao diện nghiên cứu trực quan trên thanh điều hướng chính.
- **File ảnh hưởng:**
  - `frontend/src/pages/LabPage.tsx` *(mới)*
  - `frontend/src/lib/api.ts`
  - `frontend/src/App.tsx` *(hoặc component sidebar điều hướng)*
- **Bố cục 3 khu vực:**
  1. **G2P Inspector:** ô nhập câu → xem song song *Text gốc / Text chuẩn hóa / Phoneme `sea-g2p`* + bảng sửa nhanh `text_overrides` & `phoneme_dict` (nút *Lưu vào từ điển cá nhân*).
  2. **Sampling & Seed Controls:** thanh trượt `temperature`, `top_k`, `top_p`, `repetition_penalty`, ô nhập `seed` (nút *Ngẫu nhiên* / *Khóa seed*), công tắc `denoise`, `use_ref_codes`, `math_mode` và **3 preset nhanh** (*Ổn định* / *Tự nhiên* / *Biểu cảm*).
  3. **A/B Waveform Compare:** lưu tối đa 2 slot gần nhất (**Run A** vs **Run B**), vẽ waveform SVG/Canvas từ mảng `peaks`, nghe luân phiên 1 click, hiển thị `RTF`, `duration`, `seed_used`, `backend_used`.
- **Tiêu chí nghiệm thu:**
  - [ ] Xem được phoneme trước khi bấm *Tổng hợp thử*.
  - [ ] Chạy 2 cấu hình khác nhau (ví dụ `temp=0.4` vs `temp=0.9`), gắn vào slot A và B rồi nghe/nhìn so sánh trực tiếp.
  - [ ] Preset lưu/tải mượt, giao diện responsive tốt trên màn hình desktop & laptop.
- **Cổng kiểm chứng:** `npx tsc --noEmit && npm run build && npm run lint` (0 lỗi) + kiểm thử giao diện trực quan.

#### `CP-2.4` — Verification Gate Giai đoạn 2
- [ ] `backend/tests/test_lab.py` pass toàn bộ (deterministic seed, range validation, pronunciation dict CRUD, FIFO cache).
- [ ] Toàn bộ test cũ (`pytest -q`) không hồi quy.
- [ ] Hoàn thành 1 phiên thử nghiệm thực tế: sửa 1 từ viết tắt + 1 từ tiếng Anh khó bằng `text_overrides`/IPA, xác nhận giọng đọc thay đổi đúng mong đợi.

---

### Giai đoạn 3 — Clone Benchmark Studio (4–6 ngày)

> **Mục tiêu giai đoạn:** Chấm điểm khách quan chất lượng clone giọng hoàn toàn offline, biến việc chọn engine / clip mẫu / siêu tham số từ "nghe cảm tính" thành số liệu reproducible.

#### `CP-3.1` — Auto-Eval Local Metrics Engine
- **Mục tiêu:** Tự động đo độ giống giọng, độ rõ chữ và hiệu năng không cần API cloud.
- **File ảnh hưởng:** `backend/app/services/evaluator.py` *(mới)*.
- **Chỉ số & Cách tính (100% local):**
  - **Speaker Cosine Similarity (`cosine_sim`, `0.0–1.0`):** tái dùng chính `speaker_encoder.onnx` (192-d) đã có của VieNeu để trích vector đặc trưng từ *audio mẫu gốc* và *audio sinh ra*, tính tích vô hướng chuẩn hóa (luôn nạp ONNX/NPZ an toàn, `allow_pickle=False`).
  - **WER / CER (`wer`, `cer`, `0.0–1.0+`):** chạy `faster-whisper` local trên audio sinh ra, chuẩn hóa cả transcript lẫn ground-truth (lowercase, bỏ dấu câu, gộp khoảng trắng, tùy chọn chuẩn hóa số) rồi tính khoảng cách Levenshtein theo từ (`WER`) và ký tự (`CER`).
  - **Tín hiệu & Hiệu năng:** `rtf`, `duration_sec`, `leading_silence_ms`, `trailing_silence_ms`, `peak_dbfs`, `clipping_ratio` (cảnh báo nếu > 0.5%).
- **Tiêu chí nghiệm thu:**
  - [ ] Đo cùng 1 file audio với chính nó cho `cosine_sim ≈ 1.0` (≥ `0.999`).
  - [ ] Đo transcript trùng khớp tuyệt đối cho `wer = 0.0` và `cer = 0.0`.
  - [ ] Không tạo kết nối internet; fallback báo lỗi rõ ràng nếu thiếu model Whisper hoặc `speaker_encoder.onnx`.
- **Cổng kiểm chứng:** `backend/tests/test_evaluator.py` (self-similarity, exact WER/CER, clipping detector).

#### `CP-3.2` — SQLite Experiments Schema & Batch Runner
- **Mục tiêu:** Lưu trữ bền vững toàn bộ thí nghiệm và chạy hàng loạt tổ hợp qua job queue có sẵn.
- **File ảnh hưởng:** `backend/app/db.py`, `backend/app/services/evaluator.py`, `backend/app/api/lab.py`.
- **Schema SQLite mới:**
  ```sql
  CREATE TABLE IF NOT EXISTS experiments (
      id TEXT PRIMARY KEY,
      name TEXT NOT NULL,
      sentences_json TEXT NOT NULL,      -- danh sách câu test chuẩn
      notes TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL
  );

  CREATE TABLE IF NOT EXISTS experiment_runs (
      id TEXT PRIMARY KEY,
      experiment_id TEXT NOT NULL REFERENCES experiments(id) ON DELETE CASCADE,
      sentence_idx INTEGER NOT NULL,
      sentence_text TEXT NOT NULL,
      engine TEXT NOT NULL,              -- vieneu | vieneu_lora | f5 | seedvc
      voice_ref_id TEXT NOT NULL,        -- preset slug hoặc profile_id
      params_json TEXT NOT NULL DEFAULT '{}',
      audio_path TEXT,
      cosine_sim REAL,
      wer REAL,
      cer REAL,
      rtf REAL,
      duration_sec REAL,
      mos_score INTEGER,                 -- 1..5 từ nghe mù (tùy chọn)
      status TEXT NOT NULL DEFAULT 'queued',
      error TEXT,
      created_at TEXT NOT NULL
  );
  CREATE INDEX IF NOT EXISTS idx_exp_runs_exp ON experiment_runs(experiment_id);
  ```
- **Bộ câu test chuẩn mặc định (`benchmark_vi_default`):** 6–10 câu bao phủ: câu ngắn đời thường, câu dài nhiều dấu phẩy/chấm, tên riêng Việt Nam, số/ngày tháng/tiền tệ, code-switching Việt–Anh và câu cảm thán (`[cười]`, `[thở dài]`).
- **Batch Runner:** tái dùng `jobs.py` (thread-pool + sự kiện WebSocket `progress`, `current_item`, hỗ trợ hủy giữa chừng và ghi kết quả từng run ngay khi xong để không mất dữ liệu nếu dừng sớm).
- **Tiêu chí nghiệm thu:**
  - [ ] CRUD `experiments` và `experiment_runs` hoạt động ổn định, `ON DELETE CASCADE` xóa sạch bản ghi con và dọn file audio liên quan.
  - [ ] Batch chạy không block API chính, cập nhật tiến độ real-time qua WebSocket và hủy an toàn.
  - [ ] Bộ câu `benchmark_vi_default` luôn sẵn có ngay sau khi khởi tạo DB.
- **Cổng kiểm chứng:** Test CRUD SQLite, migration idempotent (không mất `jobs`/`voice_profiles` cũ) và test hủy batch job.

#### `CP-3.3` — A/B Matrix UI, Blind Listening & Export
- **Mục tiêu:** Trực quan hóa ma trận kết quả thí nghiệm và hỗ trợ đánh giá chủ quan MOS.
- **File ảnh hưởng:** `frontend/src/pages/LabPage.tsx` *(tab Benchmark)*, `frontend/src/lib/api.ts`.
- **Tính năng UI:**
  - Form tạo thí nghiệm: chọn/sửa bộ câu test × chọn nhiều cấu hình `(engine, profile/clip 3s/5s/8s, params)` → bấm *Chạy Benchmark*.
  - **Bảng điểm ma trận:** hiển thị trung bình `Cosine Sim ↑`, `WER ↓`, `CER ↓`, `RTF ↓`, `MOS ↑` theo từng cấu hình; sắp xếp theo cột và tự highlight ô tốt nhất mỗi hàng.
  - **Chế độ Nghe mù (Blind A/B):** xáo trộn ngẫu nhiên ẩn tên engine/cấu hình, cho phép nghe từng câu và chấm MOS `1–5` → lưu thẳng vào `experiment_runs.mos_score`, sau đó mới bấm *Mở kết quả* để tránh thiên lệch.
  - **Xuất báo cáo:** tải về **CSV** hoặc **JSON** chứa đầy đủ metadata + metrics.
- **Tiêu chí nghiệm thu:**
  - [ ] Chạy được ma trận tối thiểu 2 cấu hình × 3 câu và xem điểm trung bình cập nhật sau khi xong.
  - [ ] Blind mode ẩn hoàn toàn tên engine/tham số cho tới khi người dùng bấm *Tiết lộ*.
  - [ ] File CSV/JSON xuất ra mở đúng UTF-8 tiếng Việt (Excel/Pandas).
- **Cổng kiểm chứng:** `tsc --noEmit && npm run build && npm run lint` pass + kiểm tra file CSV xuất ra.

#### `CP-3.4` — Verification Gate Giai đoạn 3
- [ ] `backend/tests/test_evaluator.py` pass toàn bộ.
- [ ] Chạy thành công 1 benchmark E2E thực tế trên CPU ONNX (so sánh ít nhất 2 clip mẫu độ dài khác nhau trên cùng 1 giọng) và lưu kết quả xem lại được sau khi restart server.

---

### Giai đoạn 4 — Dataset Curation & LoRA Studio (1–2 tuần)

> **Mục tiêu giai đoạn:** Xây dựng pipeline trọn gói từ audio thô → dataset sạch → `train.parquet` → huấn luyện LoRA trên 1 GPU NVIDIA → merge & A/B trực tiếp với zero-shot clone.

#### `CP-4.1` — Dataset Curation Pipeline (3–15s Clips + `metadata.csv`)
- **Mục tiêu:** Tự động tạo bộ dữ liệu sạch 1 người nói để huấn luyện giọng độc quyền.
- **File ảnh hưởng:**
  - `backend/app/services/dataset.py` *(mới)*
  - `backend/app/api/datasets.py` *(mới, gắn router trong `main.py`)*
  - `frontend/src/pages/TrainPage.tsx` *(mới — tab Datasets)*
- **Quy trình kỹ thuật:**
  1. Nhận nguồn từ: upload file audio dài (WAV/MP3/M4A/FLAC), thư mục WAV local, hoặc link YouTube *(chỉ khi `offline_only=False`)*.
  2. Tùy chọn chạy `demucs` để tách bỏ nhạc nền/tạp âm.
  3. Chạy `faster-whisper` lấy timestamp theo câu/từ → tự gộp/cắt thành các đoạn **3–15 giây**, convert chuẩn **mono 48 kHz WAV** qua FFmpeg.
  4. Bộ lọc chất lượng tự động: loại clip quá ngắn (< 2.5s) / quá dài (> 15.5s), RMS quá thấp (im lặng), hoặc clipping quá ngưỡng.
  5. Lưu cấu trúc chuẩn `DATA_DIR/datasets/<dataset_id>/wavs/*.wav` + `metadata.csv` (định dạng `file_name|text`, UTF-8, **kiểm tra chặt path traversal** trên `dataset_id` và `file_name`).
- **Tiêu chí nghiệm thu:**
  - [ ] Cắt được file audio dài 5–10 phút thành các clip 3–15s kèm transcript nháp trong `metadata.csv`.
  - [ ] Giao diện duyệt từng clip: nghe thử, sửa text inline, bật/tắt đưa vào tập train, hiển thị tổng thời lượng sạch (phút) và cảnh báo nếu < 10 phút.
  - [ ] Chặn ký tự lạ/`..` trong `dataset_id` và `file_name`.
- **Cổng kiểm chứng:** `backend/tests/test_dataset.py` (parse/save `metadata.csv`, lọc duration/silence, chặn path traversal).

#### `CP-4.2` — CPU Preprocessing → `train.parquet` / `val.parquet`
- **Mục tiêu:** Tiền xử lý toàn bộ dataset bằng CPU ONNX để sẵn sàng cho bước huấn luyện LoRA (hoặc xuất mang đi máy GPU/cloud khác).
- **File ảnh hưởng:** `backend/app/services/dataset.py`, `backend/app/api/datasets.py`, `frontend/src/pages/TrainPage.tsx`.
- **Hạng mục kỹ thuật:**
  - Cài on-demand `pyarrow` nếu chưa có (không nhét vào bộ cài gốc).
  - Pipeline tương đương `finetune/prepare_dataset.py`: chuẩn hóa văn bản → phiên âm `sea-g2p` → encode codec MOSS ONNX → trích 192-d speaker embedding (`speaker_encoder.onnx`) → chia ngẫu nhiên có seed **90% `train.parquet` / 10% `val.parquet`** + file `stats.json` (số clip hợp lệ, số clip lỗi, tổng phút audio, độ dài token max/min).
  - Thêm nút **Xuất gói `train.parquet` (.zip)** gồm `train.parquet`, `val.parquet`, `stats.json` và hướng dẫn chạy ngoài (Colab/RunPod/máy GPU khác) dành cho người dùng CPU/Mac M-series.
- **Tiêu chí nghiệm thu:**
  - [ ] Chạy hoàn toàn trên **CPU** (không yêu cầu PyTorch CUDA).
  - [ ] Báo cáo chi tiết clip nào bị bỏ qua và lý do (lỗi text/phoneme/quá dài).
  - [ ] File `.zip` xuất ra chứa đầy đủ `train.parquet`, `val.parquet` đọc được bằng `pyarrow.parquet.read_table()`.
- **Cổng kiểm chứng:** Unit/integration test tạo mini-dataset giả lập → kiểm tra schema các cột của `train.parquet` và split 90/10.

#### `CP-4.3` — On-demand LoRA Trainer & Live Metrics (WebSocket)
- **Mục tiêu:** Huấn luyện LoRA trực tiếp trên 1 GPU NVIDIA ngay trong ứng dụng với biểu đồ theo dõi thời gian thực.
- **File ảnh hưởng:** `backend/app/services/lora_trainer.py` *(mới)*, `backend/app/api/datasets.py`, `frontend/src/pages/TrainPage.tsx`.
- **Hạng mục kỹ thuật:**
  - **Preflight phần cứng:** kiểm tra GPU NVIDIA & VRAM trống trước khi chạy; **chặn lịch sự** nếu không có CUDA (hướng dẫn dùng gói export từ `CP-4.2`); tự đề xuất `--grad-checkpoint` + `r=16` khi VRAM ≤ 8 GB, mở tùy chọn `r=32` / `--target all` khi VRAM ≥ 16–24 GB.
  - **Cài on-demand:** `peft`, `accelerate` (cùng PyTorch CUDA nếu chưa cài) — tuyệt đối không kéo `gradio`.
  - **Subprocess cô lập:** chạy theo pattern `services/procs.py` để dừng sạch (terminate/kill process tree) không treo GPU.
  - **Cấu hình chính:** `rank` (`16`/`32`), `lora_alpha`, `learning_rate`, `epochs` (mặc định `3`), `batch_size`/`grad_accum`, `grad_checkpoint`, `target_modules` (`backbone` / `all`), `bf16`/`fp16`.
  - **Live Metrics qua WebSocket:** parse log đẩy `step`, `total_steps`, `epoch`, `train_loss`, `eval_loss`, `acc_cb0` *(mốc tham khảo khỏe mạnh: khởi đầu `0.2–0.4` → tăng dần)*, `vram_gb`, `eta_sec`. Tự giữ checkpoint có `eval_loss` tốt nhất.
- **Tiêu chí nghiệm thu:**
  - [ ] Trên máy không có GPU NVIDIA, UI hiển thị rõ lý do và nút export `train.parquet` (không crash).
  - [ ] Nút **Dừng train** giải phóng hoàn toàn process GPU và giữ nguyên checkpoint đã lưu trước đó.
  - [ ] Biểu đồ `train_loss`, `eval_loss`, `acc_cb0` cập nhật live qua WebSocket và lưu lịch sử run trong SQLite.
- **Cổng kiểm chứng:** Test unit log parser, preflight VRAM decision logic, subprocess cleanup; smoke test 1 epoch trên máy có GPU NVIDIA (nếu môi trường có GPU).

#### `CP-4.4` — Merge, `make_voice`, Local Model Registry & Zero-shot vs LoRA A/B
- **Mục tiêu:** Đóng gói adapter thành giọng dùng trực tiếp trong TTS-Studio và kiểm chứng chất lượng vượt trội so với zero-shot clone.
- **File ảnh hưởng:** `backend/app/services/lora_trainer.py`, `backend/app/services/vieneu_tts.py`, `backend/app/services/voices.py`, `frontend/src/pages/TrainPage.tsx`, `frontend/src/pages/TtsPage.tsx`.
- **Hạng mục kỹ thuật:**
  - Chạy `merge_lora` + `make_voice` tạo `voices_v3_turbo.json` (embedding-only) vào `MODELS_DIR/vieneu_custom/<model_id>/` kèm `manifest.json` (dataset ID, hyperparameters, `eval_loss`, `acc_cb0`, ngày tạo, base model).
  - Đăng ký vào `vieneu_tts.py` như nhóm giọng `vieneu_custom:<model_id>` — **gắn nhãn rõ `"PyTorch/GPU only"`** trên UI vì model merged chưa chạy trực tiếp trên đồ thị ONNX CPU của SDK VieNeu.
  - Nút **1-click Benchmark Zero-shot vs LoRA:** gọi lại `evaluator.py` (Phase 3) chạy cùng bộ câu test chuẩn giữa *voice profile zero-shot gốc* và *model LoRA vừa merge*, hiển thị chênh lệch `Cosine Sim`, `WER/CER`, `RTF`.
- **Tiêu chí nghiệm thu:**
  - [ ] Model merged xuất hiện trong danh sách giọng ở `TtsPage` và `LabPage` kèm nhãn `"PyTorch/GPU only"`.
  - [ ] Có thể xóa an toàn model custom từ UI (xác nhận trước, dọn thư mục đúng trong `MODELS_DIR/vieneu_custom/`).
  - [ ] Nút so sánh Zero-shot vs LoRA tạo ra 1 experiment hợp lệ trong `experiments` và xem lại được ở tab Benchmark.
- **Cổng kiểm chứng:** Kiểm thử registry load/list/delete an toàn (không path traversal), xác minh chọn đúng backend PyTorch cho model custom và chặn rõ ràng nếu người dùng đang ép backend ONNX CPU.

---

## 4. Giai đoạn mở rộng (Cấp 3 · Nghiên cứu Pre-train tách riêng)

> **Điều kiện mở khóa:** Chỉ nên triển khai sau khi hoàn tất **Phase 3 (Auto-Eval Benchmark)** và **Phase 4 (Dataset Pipeline)**, đồng thời bạn thực sự có nhu cầu nghiên cứu kiến trúc học thuật lõi hoặc ngôn ngữ ngoài phạm vi Việt–Anh.

- **Phạm vi khả thi trên 1 máy local:** Không nhắm tới clone ngang cỡ VieNeu v3 Turbo (~10.000 giờ audio + cluster A100/H100). Thay vào đó, thử nghiệm **mô hình mini (~30–50M tham số Flow-Matching / Nano)** trên tập dữ liệu mở **50–200 giờ** với GPU **16–24 GB VRAM**.
- **Nguyên tắc kiến trúc:** Giữ tách biệt trong repo hoặc thư mục notebook nghiên cứu riêng (`research/`) — **không nhồi code pre-train vào bộ cài desktop `TTS-Studio`**.
- **Tích hợp kiểm chứng:** Khi mô hình mini sinh được WAV 48 kHz/24 kHz, đưa trực tiếp vào **`evaluator.py` (Phase 3)** của `TTS-Studio` để đo khách quan (`Cosine Sim`, `WER/CER`, `RTF`, Blind MOS) so với baseline VieNeu v3 Turbo.

---

## 5. Tiêu chuẩn hoàn thành (DoD) & Quản trị rủi ro

### Definition of Done (áp dụng cho mọi Checkpoint `CP-x.y`)
- [ ] **Chất lượng code:** `ruff` sạch cho code mới, frontend `npx tsc --noEmit`, `npm run build`, `npm run lint` đạt 0 error.
- [ ] **Kiểm thử:** có unit/API test mới cho phần thay đổi; toàn bộ suite `.venv/bin/pytest -q` pass 100%.
- [ ] **Bảo vệ bộ cài gốc:** mọi thư viện nặng (`torch`, `peft`, `accelerate`, `pyarrow`, `demucs`, `yt-dlp`) tiếp tục cài **on-demand**, **không kéo `gradio`**.
- [ ] **An toàn & bảo mật:** luôn `allow_pickle=False` cho `.npz`/`.npy`, không bật `VIENEU_TRUST_REMOTE_CODE` toàn cục, kiểm tra path traversal cho mọi `dataset_id` / `model_id` / `file_name`, giữ SSRF allowlist cho YouTube.
- [ ] **Tài liệu:** tick `[x]` trạng thái checkpoint tương ứng trong bảng **Master Checkpoint Tracker** ngay trong PR hoàn thành nó.

### Bảng rủi ro kỹ thuật & hướng xử lý

| Rủi ro | Mức độ | Ảnh hưởng | Hướng giảm thiểu |
|---|---|---|---|
| **Model LoRA merged chưa chạy được trên ONNX CPU** | Cao | Máy không có GPU NVIDIA không chạy trực tiếp giọng LoRA vừa merge | Gắn nhãn rõ `"PyTorch/GPU only"`, cho phép xuất `train.parquet` dùng trên Colab/GPU; theo dõi upstream nếu VieNeu hỗ trợ export ONNX tùy chỉnh sau này |
| **OOM VRAM trên GPU 6–8 GB khi train LoRA** | Trung bình | Job train crash giữa chừng | Tự preflight VRAM, mặc định bật `--grad-checkpoint` + `r=16` + batch nhỏ, hướng dẫn giảm `max_length` khi VRAM thấp |
| **Phình dung lượng bộ cài Windows portable** | Trung bình | Bundle vượt xa ~420 MB ban đầu | Giữ nguyên kiến trúc cài **on-demand** cho `peft`/`accelerate`/`pyarrow`/`torch`/`demucs`/`yt-dlp` vào `.venv` hoặc `DATA_DIR` |
| **Bảo mật & file độc hại** | Trung bình | Pickle RCE, path traversal khi duyệt dataset/model, SSRF | Bắt buộc `allow_pickle=False`, canonicalize & check `path.resolve().is_relative_to(...)`, giữ chặt allowlist URL YouTube và cờ `--no-exec` |
| **Bản quyền dữ liệu huấn luyện** | Trung bình | Rủi ro pháp lý nếu dùng giọng người khác thương mại | Ghi cảnh báo rõ trong UI tạo dataset: chỉ dùng audio của chính bạn hoặc nguồn được phép sử dụng/huấn luyện |

---

## 6. Định hướng chiến lược: Tích hợp VieNeu vs Tự làm từ đầu

Lộ trình này áp dụng **chiến lược Hybrid**:

1. **Dùng VieNeu-TTS v3 Turbo (`Apache 2.0`) làm nền tảng & baseline** để hoàn thiện trước **Cấp 1 (Phase 1–3) + Cấp 2 (Phase 4)** — tận dụng ngay chất lượng 48 kHz, `sea-g2p`, ONNX CPU real-time, PyTorch CUDA batch ~50× và giấy phép thân thiện thương mại.
2. **Tự xây toàn bộ hạ tầng Dataset Curation + Auto-Eval Benchmark + A/B Matrix** — lớp công cụ này hoàn toàn độc lập với model, dùng chung được cho mọi engine (`VieNeu`, `F5-TTS`, `Seed-VC`, checkpoint fine-tune cộng đồng hoặc model tự nghiên cứu sau này).
3. **Chỉ cân nhắc tự pre-train từ đầu (Cấp 3)** khi có nhu cầu nghiên cứu học thuật lõi (kiến trúc codec / backbone / flow-matching mới), cần sở hữu 100% trọng số độc quyền không phụ thuộc upstream, hoặc mở rộng sang ngôn ngữ/miền ngoài Việt–Anh. Khi đó, bộ benchmark từ Giai đoạn 3 sẽ là thước đo khách quan để so trực tiếp model tự train với VieNeu.
