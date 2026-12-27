# TTS Studio

Ứng dụng **Tạo giọng nói (TTS) · Phụ đề/Transcript (ASR) · Clone giọng** ưu tiên tiếng Việt — hỗ trợ cả **Desktop Windows** (`pywebview`) lẫn **Self-host Web / Docker** (macOS, Linux).  
Không cần đăng nhập, không license — chạy hoàn toàn trên máy (chỉ Edge/TikTok TTS và bước lấy mẫu YouTube cần internet).

---

## Tính năng nổi bật

| Mảng | Chi tiết |
|---|---|
| **Nguồn văn bản** | Dán text · TXT/MD · **EPUB · PDF · DOCX** · SRT (đọc theo mốc thời gian) · MOBI/AZW3 (cần Calibre). Tự tách chương (`Chương 1`, `Chapter 2`, `第三章`…), sửa/xóa từng chương. |
| **Giọng đọc** | **VieNeu-TTS v3 Turbo** offline 48 kHz (25 giọng Bắc/Trung/Nam, 10 giọng *Hot*, hỗ trợ thẻ `[cười]` / `[thở dài]` / `[hắng giọng]`) · **Microsoft Edge Neural** (300+ giọng, 20+ ngôn ngữ, miễn phí) · **TikTok** (cần `sessionid`) · **Giọng clone** của bạn. |
| **Điều chỉnh & biểu cảm** | Tốc độ `0.5–2.0×` · âm lượng · giữ/đổi cao độ · dịch cao độ `±6` nửa cung · biểu cảm theo ngữ cảnh · WAV/MP3. |
| **Xuất file** | Mỗi chương một file · gộp cả sách · khoảng chương/nhóm `N` · theo dòng SRT (giữ timing) · **SRT tự động** · ZIP · **M4B audiobook có chương**. |
| **Transcript / ASR** | `faster-whisper` offline (`tiny` → `large-v3-turbo`), CPU/GPU, mốc thời gian theo từ, sửa từng dòng, xuất **SRT / VTT / TXT / LRC**, tách vocal (`demucs`, tùy chọn), *Gửi sang TTS*. |
| **Clone giọng & lấy mẫu** | 3 engine cài on-demand (**VieNeu-TTS v3 Turbo**, **Seed-VC**, **F5-TTS Việt**). Nhập mẫu bằng **tải file**, **ghi âm micro**, hoặc **dán link Share YouTube** (tự điền mốc `?t=`, cắt đúng 3–30 s, tùy chọn tách nhạc nền `demucs`, nghe thử trước khi tạo profile). |

---

## So sánh nhanh 3 Engine Clone giọng

| Engine | Ngôn ngữ | Độ dài mẫu | Cần lời thoại mẫu? | Phần cứng & backend | Giấy phép model |
|---|---|---|---|---|---|
| **VieNeu-TTS v3 Turbo** *(khuyên dùng)* | Việt – Anh (48 kHz) | **3–8 giây** | Không (tự khử nhiễu) | Tự chọn **PyTorch CUDA** nếu có GPU NVIDIA (driver ≥ 11.8, hỗ trợ batch); fallback **ONNX CPU** (`fp32`/`int8`, không cần PyTorch) | **Apache 2.0** (dùng thương mại được) |
| **Seed-VC** | Đa ngôn ngữ (Edge + VC) | 10–25 giây | Không | PyTorch (CUDA / MPS / CPU fallback) | GPL-3.0 (cài riêng qua pip) |
| **F5-TTS Việt** | Tiếng Việt (offline) | 3–12 giây | Có (tự nhập hoặc Whisper) | PyTorch (CUDA / MPS / CPU) · hỗ trợ bộ mẫu **6 cảm xúc** | CC-BY-NC-SA-4.0 (phi thương mại) |

> Các engine nặng (`vieneu`, `torch`, `seed-vc`, `f5-tts`, `yt-dlp`) đều được **cài on-demand từ giao diện** để giữ bộ cài gốc nhỏ và tránh lỗi khi chưa cài.

---

## Kiến trúc

```text
launcher.py                 pywebview window (WebView2) + uvicorn trong 1 process
Dockerfile                  Build frontend + FastAPI backend cho self-host Docker
backend/app/
  main.py                   FastAPI, mount frontend/dist, router động, TrustedHostMiddleware
  config.py                 Đường dẫn dữ liệu & Settings (JSON) có validation
  db.py / jobs.py           SQLite (jobs, voice_profiles), thread-pool + tiến độ WebSocket
  errlog.py                 Nhật ký lỗi theo phiên (logs/errors/session-*.log)
  api/                      core · tts · inputs · transcript · clone
  services/
    voices.py               Catalog Edge (cache) + VieNeu (25 giọng) + TikTok
    providers.py            edge-tts (word boundary → SRT) · TikTok API
    vieneu_tts.py           VieNeu-TTS v3 Turbo (NVIDIA/PyTorch auto-detect, ONNX fallback, cache .npz)
    clone.py                Seed-VC pipeline, voice profiles, chuẩn hóa mẫu & preview
    f5.py                   F5-TTS Việt (bộ mẫu cảm xúc, Whisper fallback)
    youtube.py              Parse & validate link Share YouTube, cắt mẫu 3–30 s qua yt-dlp + ffmpeg
    tts_engine.py           chunk → synth (batch GPU / sequential CPU) → concat → effects → export
    prosody.py / text.py    Biểu cảm theo ngữ cảnh, chuẩn hóa & tách câu
    parsers.py / srt.py     TXT/EPUB/PDF/DOCX/SRT → Book{chapters} · helper SRT/VTT/LRC
    asr.py                  faster-whisper, quản lý model, demucs vocal separation
    audio.py / ffmpeg.py    FFmpeg wrapper (tự tải build tĩnh vào thư mục dữ liệu)
frontend/                   React 19 + TypeScript + Vite + Tailwind v4 + Zustand
```

Dữ liệu người dùng mặc định:
- **Windows:** `%LOCALAPPDATA%\TTSStudio\`
- **Linux / macOS:** `~/.local/share/TTSStudio/` (ghi đè bằng biến môi trường `TTS_STUDIO_DATA`)

Bên trong gồm: `settings.json`, `studio.sqlite3`, `models/`, `output/`, `voices/`, `cache/`, `bin/`, `logs/errors/`.

---

## Cài đặt & chạy phát triển

Yêu cầu: **Python 3.12**, **Node.js 22+**, và **FFmpeg** (có thể cài từ giao diện **Cài đặt → Tải FFmpeg tự động**).

```bash
# 1. Tạo Python 3.12 venv & cài phụ thuộc
pip install uv
uv venv --python 3.12 .venv
uv pip install --python .venv/Scripts/python.exe -r requirements.txt pytest pytest-asyncio ruff
# (Linux/macOS thay .venv/Scripts/python.exe bằng .venv/bin/python)

# 2. Build frontend
cd frontend && npm ci && npm run build && cd ..

# 3. Chạy ứng dụng desktop
.venv/Scripts/python.exe launcher.py

# Hoặc chạy chế độ dev (backend :8765 + Vite :5173 hot reload)
.venv/Scripts/python.exe launcher.py --dev
cd frontend && npm run dev
```

Lần đầu sử dụng:
- **FFmpeg:** vào **Cài đặt → Tải FFmpeg tự động**.
- **VieNeu-TTS v3 Turbo:** vào **Clone giọng → Engine 3** (hoặc chọn giọng `VieNeu` ở trang Tạo giọng nói rồi bấm cài đặt).
- **Lấy mẫu từ YouTube:** vào **Clone giọng → Tạo voice profile → tab Link YouTube → Cài đặt yt-dlp** (~3 MB).
- **Transcript:** tải model Whisper ngay trong trang **Transcript**.

### Self-host bằng Docker

```bash
docker build -t tts-studio .
docker run -d --name tts-studio \
  -p 8000:8000 \
  -v /path/to/models:/models \
  -v /path/to/output:/output \
  -e TTS_STUDIO_ALLOWED_HOSTS="*" \
  tts-studio
```

Truy cập giao diện web tại `http://localhost:8000`.

---

## Kiểm thử & Lint

```bash
# Backend unit & API tests
.venv/bin/pytest -q

# Frontend typecheck, build & lint
cd frontend && npx tsc --noEmit && npm run build && npm run lint
```

---

## Đóng gói Windows (portable + installer)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build.ps1        # → dist\TTSStudio\ (Python nhúng + deps + UI, ~420 MB)
powershell -ExecutionPolicy Bypass -File scripts\installer.ps1    # → dist\TTSStudio-Setup-*.exe (cần Inno Setup 6)
```

- `dist\TTSStudio\TTS Studio.bat` chạy trực tiếp; `TTS Studio (no console).vbs` chạy ẩn console.
- Installer cài per-user vào `%LOCALAPPDATA%\Programs\TTSStudio` (không cần quyền admin), tạo shortcut Start Menu / Desktop và gỡ qua *Settings → Apps*.
- Yêu cầu **Windows 10+** và **Microsoft Edge WebView2 Runtime** (app tự kiểm tra và mở trang tải nếu thiếu).
- Log lỗi theo phiên: `%LOCALAPPDATA%\TTSStudio\logs\errors\session-*.log`.

---

## Lộ trình phát triển (Roadmap)

Hướng phát triển **TTS-Studio** thành **Local Voice & Cloning Research Lab** chạy 100% offline — xem bảng theo dõi **15 checkpoints (`CP-1.1` → `CP-4.4`)**, đặc tả API/schema SQLite, tiêu chí nghiệm thu, cổng kiểm chứng, cấu hình phần cứng và bảng rủi ro tại [docs/ROADMAP.md](docs/ROADMAP.md).

1. **Giai đoạn 1 — Offline-first Core (`CP-1.1`–`CP-1.3`):** Công tắc `Offline-only`, backend network guard, lọc catalog giọng local và test chặn rò rỉ mạng.
2. **Giai đoạn 2 — Voice & G2P Lab (`CP-2.1`–`CP-2.4`):** Soi phoneme `sea-g2p`, từ điển phát âm (`text_overrides`/IPA), sampling/seed synth và so sánh 2 waveform A/B.
3. **Giai đoạn 3 — Clone Benchmark Studio (`CP-3.1`–`CP-3.4`):** Auto-eval local (Cosine Sim 192-d ONNX, WER/CER Whisper, RTF), SQLite `experiments`, Blind Listening (MOS) và xuất CSV/JSON.
4. **Giai đoạn 4 — Dataset Curation & LoRA Studio (`CP-4.1`–`CP-4.4`):** Tự cắt clip 3–15 s + `metadata.csv`, xuất `train.parquet`, train LoRA (live loss & `acc_cb0`), merge `make_voice` và A/B Zero-shot vs LoRA.

---

## Ghi chú kỹ thuật, bảo mật & bản quyền

- **VieNeu-TTS v3 Turbo:**
  - Bộ cài **không kéo `gradio`** (cài các gói runtime lõi rồi `vieneu>=3.9.0 --no-deps`), không chạy `apps/` hay server tunnel của VieNeu.
  - Không bật `VIENEU_TRUST_REMOTE_CODE` toàn cục; đường **ONNX CPU** không chạy `trust_remote_code`.
  - Đặc trưng giọng clone được cache tại `voices/<id>/vieneu_ref.npz` và luôn nạp bằng `np.load(..., allow_pickle=False)`.
  - Ở chế độ `vieneu_backend = "auto"` (mặc định), app tự kiểm tra card NVIDIA qua `nvidia-smi` / `torch.cuda` để ưu tiên cài và chạy **PyTorch CUDA** (`infer_batch` theo lô 16 chunk); nếu chưa có GPU/CUDA thì fallback sang **ONNX CPU** (`fp32`, hoặc `int8` cho CPU có AVX-VNNI).
  - Các khoảng im lặng giữa chunk raw 48 kHz dùng `sr=48000` để tránh lệch sample rate khi nối bằng FFmpeg.
- **Lấy mẫu từ YouTube:**
  - Chặn SSRF chặt: chỉ nhận `http`/`https` thuộc `youtube.com`, `www.youtube.com`, `m.youtube.com`, `youtu.be`, `music.youtube.com` (chặn userinfo, port lạ, `file://`), chuẩn hóa mã video 11 ký tự thành `https://www.youtube.com/watch?v=<id>`.
  - Luôn gọi `yt-dlp` với `--no-playlist`, `--no-exec`, `--socket-timeout 20`, `--retries 2` và dấu `--` trước URL; giới hạn độ dài cắt **3–30 giây** và giữ tối đa 20 clip cache.
  - **Lưu ý bản quyền:** chỉ nên trích mẫu từ video của chính bạn hoặc nguồn được phép sử dụng.
- **Xử lý âm thanh & phụ đề:**
  - Edge TTS dùng `rate` / `volume` / `pitch` native và `WordBoundary` để tạo cue phụ đề gắn lại dấu câu gốc.
  - VieNeu / TikTok / Seed-VC xử lý tốc độ/cao độ hậu kỳ qua FFmpeg (`atempo`, `asetrate`) và scale timestamp SRT tương ứng.
  - SRT đầu vào được tổng hợp từng dòng rồi ép khớp thời lượng (đệm im lặng / tăng tốc tối đa `1.35×`).
- **Giấy phép bên thứ ba:** VieNeu-TTS v3 Turbo (`Apache 2.0`), Seed-VC (`GPL-3.0`, cài riêng qua pip), F5-TTS Việt (`CC-BY-NC-SA-4.0`, chỉ phi thương mại). TikTok TTS là API không chính thức và có thể ngừng hoạt động bất kỳ lúc nào.
