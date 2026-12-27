// Typed API client for the local FastAPI backend.

export type JobStatus = 'queued' | 'running' | 'done' | 'error' | 'cancelled'

export interface Job<R = unknown> {
  id: string
  kind: string
  status: JobStatus
  progress: number
  message: string
  params: Record<string, unknown>
  result: R | null
  error: string | null
  created_at: string
  updated_at: string
}

export interface LocalModelInfo {
  label: string
  ready: boolean
  size_mb: number
}

export interface SystemInfo {
  platform: string
  python: string
  data_dir: string
  ffmpeg: string | null
  ffprobe: string | null
  gpu: { cuda: boolean; name: string | null; vram_mb: number | null; torch: string | null }
  offline_only?: boolean
  local_models?: Record<string, LocalModelInfo>
  logs_dir?: string
  session_log?: string | null
  modules: Record<string, boolean>
}

export interface Settings {
  output_dir: string
  tiktok_session_id: string
  default_voice: string
  default_format: 'mp3' | 'wav'
  default_rate: number
  default_volume: number
  keep_pitch: boolean
  asr_model: string
  asr_device: string
  vc_device: string
  vc_steps: number
  vieneu_backend: 'auto' | 'onnx' | 'pytorch'
  vieneu_precision: 'fp32' | 'int8'
  offline_only: boolean
  concurrency: number
  language_ui: string
}

export interface Voice {
  id: string
  name: string
  provider: 'edge' | 'tiktok' | 'vieneu' | 'clone'
  locale: string
  lang: string
  gender: 'female' | 'male' | 'unknown'
  hot?: boolean
  engine?: string // clone voices: 'seedvc' | 'f5vi' | 'vieneu'
  description?: string
}

export interface Chapter {
  index: number
  title: string
  text: string
  chars: number
  cues?: Cue[] | null
}

export interface Cue {
  index: number
  start: number
  end: number
  text: string
}

export interface Book {
  title: string
  source: string
  format: string
  chapters: Chapter[]
  total_chars: number
}

export interface VoiceProfile {
  id: string
  name: string
  gender: 'female' | 'male'
  language: string
  ref_path: string
  engine: 'seedvc' | 'f5vi' | 'vieneu' | string
  base_voice: string | null
  notes: string
  created_at: string
  samples?: EmotionSample[]
}

export interface EmotionSample {
  emotion: string
  wav: string
  text: string
  duration: number
}

export interface F5Status {
  installed: boolean
  models_ready: boolean
  device: string
  license: string
  message: string
  torch: { installed: boolean; version: string | null; cuda: boolean; device_name: string | null }
}

export interface VieneuStatus {
  installed: boolean
  models_ready: boolean
  backend: 'onnx' | 'pytorch' | string
  recommended_backend: 'onnx' | 'pytorch' | string
  configured_backend: 'auto' | 'onnx' | 'pytorch' | string
  precision: 'fp32' | 'int8' | string
  device: string
  nvidia: { present: boolean; cuda_driver: number | null; name: string | null; cuda_supported: boolean }
  torch: { installed: boolean; version: string | null; cuda: boolean; device_name: string | null }
  pytorch_ready: boolean
  onnx_ready: boolean
  license: string
  message: string
}

export interface YoutubeStatus {
  installed: boolean
  version: string | null
  ffmpeg: boolean
  demucs: boolean
  message: string
}

export interface YoutubeClipResult {
  clip_id: string
  path: string
  url: string
  duration: number
  title: string
  video_id: string
  start: number
}

const BASE = ''

/** Fire-and-forget helper for actions whose only feedback is a toast (open folder, cancel…). */
export async function safeCall(p: Promise<unknown>, title = 'Có lỗi xảy ra'): Promise<void> {
  try {
    await p
  } catch (e) {
    const { toastError } = await import('../store/ui')
    toastError(e, title)
  }
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(BASE + path, {
    headers: init?.body instanceof FormData ? undefined : { 'Content-Type': 'application/json' },
    ...init,
  })
  if (!res.ok) {
    let detail = res.statusText
    try {
      const j = await res.json()
      detail = j.detail ?? JSON.stringify(j)
    } catch {
      /* ignore */
    }
    throw new Error(typeof detail === 'string' ? detail : JSON.stringify(detail))
  }
  if (res.status === 204) return undefined as T
  return (await res.json()) as T
}

const json = (body: unknown) => ({ method: 'POST', body: JSON.stringify(body) })

export const api = {
  system: () => req<SystemInfo>('/api/system'),
  installFfmpeg: () => req<Job>('/api/system/ffmpeg/install', { method: 'POST' }),
  openPath: (path: string) => req<{ ok: boolean }>('/api/system/open', json({ path })),
  /** Fire-and-forget: UI errors go to the backend's per-session error log. Never throws. */
  reportClientError: (body: { message: string; stack?: string; source?: string; url?: string }) => {
    try {
      fetch(`${BASE}/api/system/client-error`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), keepalive: true }).catch(() => undefined)
    } catch { /* ignore */ }
  },
  fileUrl: (path: string) => `/api/system/file?path=${encodeURIComponent(path)}`,

  settings: () => req<Settings>('/api/settings'),
  saveSettings: (s: Partial<Settings>) =>
    req<Settings>('/api/settings', { method: 'PUT', body: JSON.stringify(s) }),

  jobs: (kind?: string, limit = 100) =>
    req<Job[]>(`/api/jobs?limit=${limit}${kind ? `&kind=${kind}` : ''}`),
  job: (id: string) => req<Job>(`/api/jobs/${id}`),
  cancelJob: (id: string) => req<{ ok: boolean }>(`/api/jobs/${id}/cancel`, { method: 'POST' }),
  deleteJob: (id: string) => req<{ ok: boolean }>(`/api/jobs/${id}`, { method: 'DELETE' }),

  // ---- TTS (Phase 2) ----
  voices: () => req<Voice[]>('/api/voices'),
  previewVoice: (voice: string, text?: string) =>
    req<{ path: string; url: string }>('/api/voices/preview', json({ voice, text })),
  synthesize: (body: SynthesizeRequest) => req<Job>('/api/tts/synthesize', json(body)),

  // ---- Inputs (Phase 3) ----
  parseText: (text: string, title?: string) => req<Book>('/api/inputs/text', json({ text, title })),
  parseFile: (file: File) => {
    const fd = new FormData()
    fd.append('file', file)
    return req<Book>('/api/inputs/file', { method: 'POST', body: fd })
  },

  // ---- Transcript (Phase 5) ----
  transcribe: (body: TranscribeRequest) => req<Job>('/api/transcript', json(body)),
  gpu: () => req<GpuStatus>('/api/transcript/gpu'),
  installGpu: () => req<Job>('/api/transcript/gpu/install', { method: 'POST' }),
  exportTranscript: (body: ExportTranscriptRequest) =>
    req<{ out_dir: string; outputs: { name: string; path: string; kind: string }[] }>('/api/transcript/export', json(body)),
  uploadMedia: (file: File) => {
    const fd = new FormData()
    fd.append('file', file)
    return req<{ path: string; duration: number }>('/api/transcript/upload', { method: 'POST', body: fd })
  },
  asrModels: () => req<AsrModelInfo[]>('/api/transcript/models'),
  downloadAsrModel: (name: string) => req<Job>('/api/transcript/models/download', json({ name })),

  // ---- Voice clone (Phase 6) ----
  profiles: () => req<VoiceProfile[]>('/api/clone/profiles'),
  createProfile: (fd: FormData) => req<VoiceProfile>('/api/clone/profiles', { method: 'POST', body: fd }),
  deleteProfile: (id: string) => req<{ ok: boolean }>(`/api/clone/profiles/${id}`, { method: 'DELETE' }),
  cloneStatus: () => req<CloneStatus>('/api/clone/status'),
  installClone: () => req<Job>('/api/clone/install', { method: 'POST' }),
  previewProfile: (id: string, lang: string, emotion?: string) =>
    req<Job>(`/api/clone/profiles/${id}/preview`, json({ lang, emotion })),
  f5Status: () => req<F5Status>('/api/clone/f5/status'),
  installF5: () => req<Job>('/api/clone/f5/install', { method: 'POST' }),
  vieneuStatus: () => req<VieneuStatus>('/api/clone/vieneu/status'),
  installVieneu: () => req<Job>('/api/clone/vieneu/install', { method: 'POST' }),
  youtubeStatus: () => req<YoutubeStatus>('/api/clone/youtube/status'),
  installYtdlp: () => req<Job>('/api/clone/youtube/install', { method: 'POST' }),
  extractYoutube: (body: { url: string; start?: string | number; duration?: number; separate_vocals?: boolean }) =>
    req<Job<YoutubeClipResult>>('/api/clone/youtube/extract', json(body)),
  emotions: () => req<{ id: string; label: string }[]>('/api/clone/emotions'),
  addSample: (id: string, fd: FormData) => req<EmotionSample>(`/api/clone/profiles/${id}/samples`, { method: 'POST', body: fd }),
  deleteSample: (id: string, emotion: string) =>
    req<{ ok: boolean }>(`/api/clone/profiles/${id}/samples/${emotion}`, { method: 'DELETE' }),

  // ---- Voice & G2P Lab (Phase 2) ----
  getPronunciationDict: () => req<PronunciationDict>('/api/lab/pronunciation-dict'),
  savePronunciationDict: (body: PronunciationDict) =>
    req<PronunciationDict>('/api/lab/pronunciation-dict', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  labG2p: (body: { text: string; text_overrides?: Record<string, string>; phoneme_dict?: Record<string, string>; math_mode?: boolean; use_saved_dict?: boolean }) =>
    req<G2pResult>('/api/lab/g2p', json(body)),
  labSynth: (body: LabSynthRequest) => req<LabSynthResult>('/api/lab/synth', json(body)),

  // ---- Clone Benchmark Studio (Phase 3) ----
  benchmarkDefaults: () => req<{ sentences: string[] }>('/api/lab/benchmark/defaults'),
  listExperiments: () => req<ExperimentListItem[]>('/api/lab/experiments'),
  createExperiment: (body: CreateExperimentRequest) =>
    req<{ experiment: ExperimentListItem; job: Job }>('/api/lab/experiments', json(body)),
  getExperiment: (id: string) => req<ExperimentDetail>(`/api/lab/experiments/${id}`),
  deleteExperiment: (id: string) => req<{ ok: boolean }>(`/api/lab/experiments/${id}`, { method: 'DELETE' }),
  setRunMos: (expId: string, runId: string, mosScore: number) =>
    req<{ ok: boolean; run_id: string; mos_score: number }>(`/api/lab/experiments/${expId}/runs/${runId}/mos`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ mos_score: mosScore }),
    }),
  exportExperimentUrl: (expId: string, format: 'csv' | 'json') => `/api/lab/experiments/${expId}/export?format=${format}`,

  // ---- Dataset Curation & LoRA Studio (Phase 4) ----
  listDatasets: () => req<DatasetSummary[]>('/api/datasets'),
  createDataset: (name: string, notes = '') => req<DatasetDetail>('/api/datasets', json({ name, notes })),
  getDataset: (id: string) => req<DatasetDetail>(`/api/datasets/${id}`),
  deleteDataset: (id: string) => req<{ ok: boolean }>(`/api/datasets/${id}`, { method: 'DELETE' }),
  ingestDatasetAudio: (id: string, fd: FormData) => req<Job>(`/api/datasets/${id}/ingest`, { method: 'POST', body: fd }),
  updateDatasetClip: (dsId: string, fileName: string, body: { text?: string; included?: boolean }) =>
    req<DatasetDetail>(`/api/datasets/${dsId}/clips/${encodeURIComponent(fileName)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }),
  deleteDatasetClip: (dsId: string, fileName: string) =>
    req<DatasetDetail>(`/api/datasets/${dsId}/clips/${encodeURIComponent(fileName)}`, { method: 'DELETE' }),
  prepareDatasetParquet: (dsId: string, valRatio = 0.1) =>
    req<Job>(`/api/datasets/${dsId}/prepare`, json({ val_ratio: valRatio })),
  exportDatasetZipUrl: (dsId: string) => `/api/datasets/${dsId}/export-zip`,
  loraPreflight: () => req<LoraPreflight>('/api/lora/preflight'),
  installLoraDeps: () => req<Job>('/api/lora/install', { method: 'POST' }),
  startLoraTrain: (body: LoraTrainRequest) => req<Job>('/api/lora/train', json(body)),
  listLoraModels: () => req<CustomLoraModel[]>('/api/lora/models'),
  deleteLoraModel: (modelId: string) => req<{ ok: boolean }>(`/api/lora/models/${modelId}`, { method: 'DELETE' }),
  benchmarkLoraVsZeroshot: (modelId: string, profileId: string) =>
    req<{ experiment: ExperimentListItem; job: Job }>(`/api/lora/models/${modelId}/benchmark`, json({ profile_id: profileId })),
}

export interface DatasetClip {
  file_name: string
  text: string
  duration_sec: number
  peak_dbfs: number
  clipping_ratio: number
  included: boolean
  warning: string | null
  audio_url: string | null
}

export interface DatasetStats {
  total_clips: number
  valid_clips: number
  skipped_clips: number
  train_rows: number
  val_rows: number
  total_minutes: number
  has_speaker_emb: boolean
  created_at: string
}

export interface DatasetSummary {
  id: string
  name: string
  notes: string
  created_at: string
  clip_count: number
  included_count: number
  total_included_sec: number
  total_included_min: number
  warning_under_10m: boolean
  parquet_ready: boolean
  stats: DatasetStats | null
}

export interface DatasetDetail extends DatasetSummary {
  clips: DatasetClip[]
}

export interface LoraPreflight {
  can_train_local: boolean
  tier: string
  advice: string
  vram_mb: number | null
  deps: Record<string, boolean>
  deps_ready: boolean
  offline_only: boolean
  finetune_script_configured: boolean
  recommended: {
    rank: number
    grad_checkpoint: boolean
    target_modules: 'backbone' | 'all'
    batch_size: number
    grad_accum: number
    epochs: number
  }
}

export interface LoraTrainRequest {
  dataset_id: string
  rank: number
  epochs: number
  learning_rate: number
  batch_size: number
  grad_accum: number
  grad_checkpoint: boolean
  target_modules: 'backbone' | 'all'
}

export interface CustomLoraModel {
  id: string
  voice_id: string
  name: string
  dataset_id: string
  base_model: string
  backend_requirement: string
  metrics: Record<string, number>
  path: string
  created_at: string
}

export interface BenchmarkConfig {
  label: string
  engine: 'vieneu' | 'f5vi'
  voice_ref_id: string
  params: Record<string, unknown>
}

export interface CreateExperimentRequest {
  name: string
  sentences: string[]
  configs: BenchmarkConfig[]
  notes?: string
  compute_wer?: boolean
  compute_sim?: boolean
}

export interface ExperimentListItem {
  id: string
  name: string
  sentences: string[]
  notes: string
  created_at: string
  total_runs?: number
  done_runs?: number
}

export interface ExperimentRun {
  id: string
  experiment_id: string
  sentence_idx: number
  sentence_text: string
  engine: string
  voice_ref_id: string
  config_label: string
  params: Record<string, unknown>
  audio_path: string | null
  audio_url: string | null
  cosine_sim: number | null
  wer: number | null
  cer: number | null
  rtf: number | null
  duration_sec: number | null
  clipping_ratio: number | null
  mos_score: number | null
  status: string
  error: string | null
  created_at: string
}

export interface ExperimentSummary {
  key: string
  config_label: string
  engine: string
  voice_ref_id: string
  params: Record<string, unknown>
  avg_cosine_sim: number | null
  avg_wer: number | null
  avg_cer: number | null
  avg_rtf: number | null
  avg_mos: number | null
  ok_count: number
  error_count: number
  total_count: number
}

export interface ExperimentDetail extends ExperimentListItem {
  runs: ExperimentRun[]
  summary: ExperimentSummary[]
}

export interface PronunciationDict {
  text_overrides: Record<string, string>
  phoneme_dict: Record<string, string>
}

export interface G2pToken {
  word: string
  phoneme: string
  overridden: boolean
  warning: string | null
}

export interface G2pResult {
  original_text: string
  normalized_text: string
  phonemes: string
  tokens: G2pToken[]
  warnings: string[]
}

export interface LabSynthRequest {
  text: string
  voice_id?: string | null
  profile_id?: string | null
  temperature: number
  top_k: number
  top_p: number
  repetition_penalty: number
  seed?: number | null
  denoise: boolean
  use_ref_codes: boolean
  math_mode: boolean
  use_saved_dict?: boolean
  text_overrides?: Record<string, string>
  phoneme_dict?: Record<string, string>
}

export interface LabSynthResult {
  clip_id: string
  path: string
  audio_url: string
  sample_rate: number
  duration_sec: number
  elapsed_ms: number
  rtf: number
  backend_used: string
  seed_used: number
  peaks: number[]
}

export interface SynthesizeRequest {
  title: string
  chapters: { title: string; text: string; cues?: Cue[] | null }[]
  voice: string
  rate: number
  volume: number
  keep_pitch: boolean
  pitch: number
  format: 'mp3' | 'wav'
  export_mode: 'per_chapter' | 'merged' | 'range' | 'per_cue'
  range_start?: number
  range_end?: number
  merge_every?: number
  make_srt: boolean
  make_zip: boolean
  make_m4b: boolean
  clone_profile?: string | null
  output_dir?: string | null
  expressive?: boolean
  expressive_level?: number
}

export interface TranscribeRequest {
  path: string
  model: string
  language: string | null
  device: string
  separate_vocals: boolean
  word_timestamps: boolean
  formats: string[]
  initial_prompt?: string | null
}

export interface ExportTranscriptRequest {
  cues: Cue[]
  formats: string[]
  stem: string
  out_dir?: string | null
  title?: string
}

export interface GpuStatus {
  cuda: boolean
  libs_installed: boolean
  demucs: boolean
}

export interface AsrModelInfo {
  name: string
  size_mb: number
  downloaded: boolean
  desc: string
}

export interface CloneStatus {
  installed: boolean
  device: string
  engines: string[]
  message: string
  torch: { installed: boolean; version: string | null; cuda: boolean; device_name: string | null }
  models_ready: boolean
}
