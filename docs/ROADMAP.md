# Lộ trình: TTS-Studio → Local Voice & Cloning Research Lab

Tài liệu này mô tả đánh giá khả thi, yêu cầu phần cứng local, bản đồ tái sử dụng kiến trúc và lộ trình 4 giai đoạn để nâng cấp **TTS-Studio** thành **phòng thí nghiệm nghiên cứu giọng đọc & clone giọng chạy hoàn toàn trên máy local (100% offline)** dựa trên nền tảng **VieNeu-TTS v3 Turbo**.

---

## Tổng quan & Mục tiêu

- **Offline-first:** Loại bỏ phụ thuộc cloud ở chế độ nghiên cứu (tắt Edge TTS / TikTok TTS / YouTube), toàn bộ suy luận, phân tích phiên âm, đánh giá chất lượng và fine-tuning chạy tại chỗ.
- **Hiểu sâu & đo lường được:** Biến TTS-Studio từ công cụ xuất audio thành môi trường thực nghiệm — soi đầu ra phiên âm (`sea-g2p`), tinh chỉnh tham số sampling, so sánh A/B nhiều kỹ thuật clone và chấm điểm tự động.
- **Cá nhân hóa giọng đọc local:** Chuẩn hóa pipeline lọc dữ liệu từ audio dài và huấn luyện **LoRA fine-tuning** trên 1 GPU cá nhân.

---

## 1. Đánh giá 3 cấp độ & Độ khả thi

### Cấp 1 — Local Voice Research Lab *(Khả thi: 95% · Tái dùng TTS-Studio: ~85% · 1–2 tuần)*

Chạy 100% offline ngay trên cả CPU, Mac Apple Silicon và Windows phổ thông (không cần GPU rời).

- **G2P & Phoneme Inspector:** Hiển thị đầu ra của `sea-g2p` trước khi đọc; thử nghiệm trực tiếp `text_overrides` (`BTC`, `đ/c`, thuật ngữ), `phoneme_dict` (IPA) và `math_mode`.
- **Sampling & Seed Lab:** Phơi các tham số `temperature`, `top_k`, `top_p`, `repetition_penalty`, `seed`, `denoise` ON/OFF, `ref_codes` ON/OFF để quan sát độ ổn định và tránh tạp âm.
- **Auto-Eval Local (không cần cloud):** Tính Speaker Cosine Similarity bằng chính `speaker_encoder.onnx` (192-d) có sẵn của VieNeu, tính WER/CER bằng `faster-whisper` local và đo RTF/latency.
- **A/B Matrix & SQLite Experiments:** Chạy cùng 1 tập câu chuẩn qua VieNeu / F5-TTS / Seed-VC hoặc nhiều clip mẫu `3s / 5s / 8s`, lưu điểm số + audio để nghe so sánh side-by-side.

### Cấp 2 — Local LoRA Fine-tuning Studio *(Khả thi: 85% · Tái dùng TTS-Studio: ~65% · 2–4 tuần)*

Huấn luyện giọng độc quyền / phong cách đọc riêng trên **VieNeu-TTS v3 Turbo** bằng quy trình LoRA chính chủ (10–30 phút audio sạch, 1 GPU NVIDIA ≥ 6–8 GB VRAM).

- **Dataset Curation Pipeline:** Tái dùng YouTube/file dài + `demucs` tách nhạc + `faster-whisper` tự tách câu 3–15s + giao diện duyệt/sửa `metadata.csv` (`file_name|text`) loại bỏ clip ồn.
- **Tiền xử lý CPU (`train.parquet`):** Gọi pipeline tương đương `finetune/prepare_dataset.py`: chuẩn hóa, phiên âm `sea-g2p`, encode MOSS ONNX và trích 192-d speaker embedding.
- **LoRA Trainer + Live Metrics:** Cài on-demand `peft` / `accelerate` / `pyarrow`; chạy nền qua job manager hiện có và stream `train loss`, `eval loss`, `acc_cb0` (mục tiêu khởi đầu `0.2–0.4` → tăng dần) qua WebSocket.
- **Merge, đóng gói & Registry:** Merge LoRA adapter + tạo `voices_v3_turbo.json` bằng `make_voice` (embedding-only), lưu vào `MODELS_DIR/vieneu_custom/` để chọn trực tiếp và A/B với zero-shot clone.

> **Lưu ý kỹ thuật quan trọng:** Model LoRA đã merge hiện chỉ chạy trên backend **PyTorch/GPU** — đường ONNX CPU của SDK VieNeu sử dụng các đồ thị export sẵn nên chưa nạp trực tiếp được trọng số fine-tune.

### Cấp 3 — Tự Pre-train kiến trúc TTS từ đầu *(Khả thi: 25% · Tái dùng TTS-Studio: ~25% · Nhiều tháng)*

Huấn luyện một kiến trúc backbone TTS cỡ **VieNeu v3 Turbo** (~12-layer Qwen3-style + acoustic decoder + codec 48 kHz) đòi hỏi ~10.000 giờ dữ liệu sạch và cluster nhiều GPU A100/H100.

- **Nút thắt dữ liệu:** Thu thập, lọc tạp âm, khử trùng lặp, diarization 1 người nói và căn chỉnh phiên âm hàng trăm đến hàng nghìn giờ tiếng Việt sạch.
- **Nút thắt tính toán:** 1 máy RTX 3090/4090 có thể tốn nhiều tuần đến nhiều tháng cho model cỡ v3 Turbo; chỉ hợp lý khi thuê cloud GPU hoặc nghiên cứu ở quy mô học thuật.
- **Ngoại lệ khả thi local:** Thử nghiệm mô hình mini (~30–50M tham số kiểu Flow-Matching / Nano) trên tập dữ liệu mở 50–200 giờ với GPU 16–24 GB VRAM để học thuật toán. Nên tách thành notebook/repo nghiên cứu riêng, không nhồi vào app desktop TTS-Studio.

### Bảng so sánh nhanh 3 cấp độ

| Tiêu chí | Cấp 1 · Research Lab | Cấp 2 · LoRA Studio | Cấp 3 · Pre-train |
|---|---|---|---|
| **Chạy hoàn toàn offline** | 100% (cả CPU/Mac) | 100% (cần GPU NVIDIA) | Khó (cần GPU cluster) |
| **Mục tiêu nghiên cứu** | Đánh giá clone, G2P, sampling, độ sạch ref | Tạo giọng độc quyền, phong cách, sửa lỗi đọc miền riêng | Kiến trúc backbone, codec, flow-matching mới |
| **Dữ liệu tối thiểu** | 3–25 giây / giọng | 10–30 phút sạch (100–300 câu / 1 người nói) | 50–200 giờ (bản mini) / ~10.000 giờ (chuẩn v3) |
| **Chỉ số đo lường tự động** | Cosine Sim (192-d), WER/CER (Whisper), RTF | Eval loss, `acc_cb0`, + toàn bộ Cấp 1 | UTMOS, DNSMOS, WER, Speaker Sim đa tập test |
| **Rủi ro chính** | Thấp — mở rộng trực tiếp UI/API sẵn có | Model merged hiện chỉ chạy PyTorch GPU (chưa xuất ONNX CPU) | Chi phí GPU, làm sạch dữ liệu & thời gian hội tụ rất lớn |

---

## 2. Năng lực theo cấu hình phần cứng Local

Ước lượng dựa trên bộ dữ liệu mẫu **20 phút sạch (~200 câu)** và **3 epoch** LoRA (`r=16` chuẩn; `r=32` bám giọng sâu hơn, tốn thêm ~25% thời gian):

| Cấu hình phần cứng | Suy luận (RTF ↓) | Chuẩn bị dataset (CPU ONNX) | Train LoRA (3 epoch, 20 phút data) | Peak VRAM | Khả năng hỗ trợ |
|---|---|---|---|---|---|
| **CPU / Mac M-series** *(ONNX)* | `0.35–0.62×` (`int8` cần AVX-VNNI / `fp32` chuẩn) | ~9 phút | Không khuyến nghị *(xuất `train.parquet` train trên Colab/RunPod hoặc máy GPU)* | Không có CUDA | Cấp 1 ✅ · Cấp 2 *(Dataset Prep)* ⚠️ · Cấp 3 ❌ |
| **NVIDIA 6–8 GB VRAM** *(RTX 3060 Laptop / RTX 4060)* | `0.03–0.12×` *(PyTorch CUDA)* | ~7 phút | ~29–47 phút (`r=16`, bật `--grad-checkpoint`) | ~5.5–7.5 GB | Cấp 1 ✅ · Cấp 2 (`r=16`) ⚠️ · Cấp 3 ❌ |
| **NVIDIA 12–16 GB VRAM** *(RTX 3060 12GB / 4060 Ti — Điểm ngọt)* | `0.015–0.10×` (`infer_batch` tới ~50× real-time) | ~6 phút | ~18–29 phút (`r=16`) · ~22–36 phút (`r=32`) | ~6–9 GB | Cấp 1 ✅ · Cấp 2 ✅ · Cấp 3 *(mini ~50M)* ⚠️ |
| **NVIDIA 24 GB+ VRAM** *(RTX 3090 / RTX 4090)* | `0.01–0.06×` *(batch lớn & eval tức thì)* | ~5 phút | ~9–14 phút (`r=16`) · đủ chạy `--target all` | ~8–14 GB | Cấp 1 ✅ · Cấp 2 ✅ · Cấp 3 *(mini 50–100M)* ⚠️ |

> **Gợi ý:**
> - Máy CPU / Mac M-series vẫn làm rất tốt toàn bộ **Cấp 1** và khâu **Dataset Builder** của Cấp 2 (không cần PyTorch).
> - Máy **12–16 GB VRAM** là điểm ngọt để hoàn thiện cả Cấp 1 lẫn Cấp 2 tại chỗ.
> - Máy **24 GB+ VRAM** cho phép bật `--target all` (fine-tune cả backbone + acoustic decoder) và grid-search siêu tham số.

---

## 3. Bản đồ tái sử dụng kiến trúc (`TTS-Studio` → Research Lab)

| Lớp kiến trúc | Thành phần **Sẵn có** trong TTS-Studio | Mô-đun **Mới** cần xây thêm |
|---|---|---|
| **1. Dữ liệu & Xử lý audio** | • Upload file / ghi âm micro / link YouTube (`youtube.py`, `clone.py`)<br>• `demucs` + `faster-whisper` tách vocal & căn timestamp (`asr.py`) | • **Dataset Builder (3–15s):** tự cắt clip, duyệt/sửa `metadata.csv`, xuất `train.parquet` |
| **2. Engine & Lõi nghiên cứu** | • VieNeu v3 Turbo + F5-TTS Việt + Seed-VC | • **Offline-only mode:** tắt Edge/TikTok/YouTube<br>• **G2P & Sampling Inspector:** `sea-g2p`, `text_overrides`, IPA dict, seed/temp/top-k<br>• **LoRA Trainer & Model Registry:** `peft` train/merge, live loss & `acc_cb0` |
| **3. Đo lường & Thực nghiệm** | • SQLite `jobs` + tiến độ WebSocket (`db.py`, `jobs.py`) | • **Auto-Eval Engine (local):** Cosine Sim (192-d ONNX) + WER/CER (Whisper) + RTF<br>• **A/B Matrix & Waveform Lab:** nghe so sánh ref vs clone vs LoRA theo câu |

---

## 4. Lộ trình thực hiện 4 giai đoạn

| Giai đoạn | Thời gian | Module chính | Đầu ra kiểm chứng được |
|---|---|---|---|
| **Giai đoạn 1 — Offline-first Core** | 2–3 ngày | `backend/app/config.py` · `services/voices.py` · `services/tts_engine.py` · `frontend/src/pages/SettingsPage.tsx` | Bật công tắc **`Offline-only`** → ẩn/chặn mọi request Edge, TikTok, YouTube; app hoạt động độc lập với VieNeu v3 + F5-TTS + Seed-VC + Whisper. |
| **Giai đoạn 2 — Voice & G2P Lab** | 4–5 ngày | `backend/app/services/lab.py` · `backend/app/api/lab.py` · `frontend/src/pages/LabPage.tsx` | Trang **Lab** soi đầu ra phoneme `sea-g2p`, chỉnh `text_overrides` / IPA dict / `math_mode`, chỉnh `temperature`, `top_k`, `top_p`, `repetition_penalty`, `seed`, `denoise`, `ref_codes` và so sánh waveform. |
| **Giai đoạn 3 — Clone Benchmark Studio** | 4–6 ngày | `backend/app/services/evaluator.py` · `backend/app/db.py` *(bảng `experiments`)* · `LabPage.tsx` | Chạy 1 bộ câu test chuẩn qua nhiều clip mẫu / engine / tham số → bảng điểm **Cosine Sim (192-d ONNX)**, **WER/CER (faster-whisper)**, **RTF** và trình phát A/B side-by-side. |
| **Giai đoạn 4 — Dataset Curation & LoRA Studio** | 1–2 tuần | `backend/app/services/dataset.py` · `backend/app/services/lora_trainer.py` · `api/lab.py` · `frontend/src/pages/TrainPage.tsx` | Audio dài / YouTube → `demucs` + Whisper tự cắt clip 3–15s → duyệt text → `train.parquet` → train LoRA (live loss & `acc_cb0` qua WebSocket) → merge & nạp voice profile PyTorch để A/B với zero-shot clone. |

---

## 5. Định hướng chiến lược: Tích hợp VieNeu vs Tự làm từ đầu

Lộ trình này áp dụng **chiến lược Hybrid**:

1. **Dùng VieNeu-TTS v3 Turbo (`Apache 2.0`) làm nền tảng & baseline** để hoàn thiện trước **Cấp 1 + Cấp 2** — tận dụng ngay chất lượng 48 kHz, `sea-g2p`, ONNX CPU real-time, PyTorch CUDA batch ~50× và giấy phép thân thiện thương mại.
2. **Tự xây toàn bộ hạ tầng Dataset Curation + Auto-Eval Benchmark + A/B Matrix** — lớp công cụ này hoàn toàn độc lập với model, dùng chung được cho mọi engine (`VieNeu`, `F5-TTS`, `Seed-VC`, checkpoint fine-tune cộng đồng hoặc model tự nghiên cứu sau này).
3. **Chỉ cân nhắc tự pre-train từ đầu (Cấp 3)** khi có nhu cầu nghiên cứu học thuật lõi (kiến trúc codec / backbone / flow-matching mới), cần sở hữu 100% trọng số độc quyền không phụ thuộc upstream, hoặc mở rộng sang ngôn ngữ/miền ngoài Việt–Anh. Khi đó, bộ benchmark từ Giai đoạn 3 sẽ là thước đo khách quan để so trực tiếp model tự train với VieNeu.
