import { useCallback, useEffect, useRef, useState } from 'react'
import { BarChart3, Cpu, Database, Download, Loader2, Play, Plus, RefreshCw, Square, Trash2, Upload } from 'lucide-react'
import {
  api,
  type CustomLoraModel,
  type DatasetDetail,
  type DatasetSummary,
  type LoraPreflight,
  type VoiceProfile,
} from '../lib/api'
import { selectJobsByKind, useJobs } from '../store/jobs'
import { toastError, toastOk } from '../store/ui'
import { Alert, Card, Field, PageHeader, ProgressBar, Segmented } from '../components/ui'

export default function TrainPage() {
  const [tab, setTab] = useState<'datasets' | 'lora' | 'registry'>('datasets')
  const [datasets, setDatasets] = useState<DatasetSummary[]>([])
  const [activeId, setActiveId] = useState<string | null>(null)
  const [detail, setDetail] = useState<DatasetDetail | null>(null)
  const [newName, setNewName] = useState('')
  const [separateVocals, setSeparateVocals] = useState(false)
  const fileRef = useRef<HTMLInputElement>(null)

  const [preflight, setPreflight] = useState<LoraPreflight | null>(null)
  const [rank, setRank] = useState(16)
  const [epochs, setEpochs] = useState(3)
  const [lr, setLr] = useState(0.0002)
  const [batchSize, setBatchSize] = useState(1)
  const [gradAccum, setGradAccum] = useState(4)
  const [gradCkpt, setGradCkpt] = useState(true)
  const [target, setTarget] = useState<'backbone' | 'all'>('backbone')

  const [models, setModels] = useState<CustomLoraModel[]>([])
  const [profiles, setProfiles] = useState<VoiceProfile[]>([])
  const [compareProfileId, setCompareProfileId] = useState('')

  const [playingClip, setPlayingClip] = useState<string | null>(null)
  const audioRef = useRef<HTMLAudioElement | null>(null)

  const ingestJob = useJobs(selectJobsByKind('dataset_ingest'))[0]
  const prepJob = useJobs(selectJobsByKind('dataset_prepare'))[0]
  const loraInstallJob = useJobs(selectJobsByKind('lora_install'))[0]
  const loraTrainJob = useJobs(selectJobsByKind('lora_train'))[0]
  const cancelJob = useJobs((s) => s.cancel)

  const isActive = (j?: { status: string }) => !!j && (j.status === 'queued' || j.status === 'running')

  const refreshDatasets = useCallback(() => {
    api.listDatasets().then((list) => {
      setDatasets(list)
      setActiveId((prev) => prev ?? list[0]?.id ?? null)
    }).catch(() => undefined)
  }, [])

  const refreshDetail = useCallback((id: string) => {
    api.getDataset(id).then(setDetail).catch((e) => toastError(e, 'Không tải được dataset'))
  }, [])

  const refreshPreflight = useCallback(() => {
    api.loraPreflight().then((pf) => {
      setPreflight(pf)
      setRank(pf.recommended.rank)
      setGradCkpt(pf.recommended.grad_checkpoint)
      setTarget(pf.recommended.target_modules)
      setBatchSize(pf.recommended.batch_size)
      setGradAccum(pf.recommended.grad_accum)
    }).catch(() => undefined)
  }, [])

  const refreshModels = useCallback(() => {
    api.listLoraModels().then(setModels).catch(() => undefined)
    api.profiles().then((ps) => {
      setProfiles(ps)
      setCompareProfileId((prev) => prev || ps[0]?.id || '')
    }).catch(() => undefined)
  }, [])

  useEffect(() => {
    refreshDatasets()
    refreshPreflight()
    refreshModels()
    return () => { audioRef.current?.pause() }
  }, [refreshDatasets, refreshPreflight, refreshModels])

  useEffect(() => {
    if (activeId) refreshDetail(activeId)
    else setDetail(null)
  }, [activeId, refreshDetail])

  const prevIngest = useRef<string | undefined>(undefined)
  useEffect(() => {
    if (prevIngest.current && prevIngest.current !== 'done' && ingestJob?.status === 'done') {
      refreshDatasets()
      if (activeId) refreshDetail(activeId)
      toastOk('Đã cắt clip vào dataset')
    }
    prevIngest.current = ingestJob?.status
  }, [ingestJob?.status, activeId, refreshDatasets, refreshDetail])

  const prevPrep = useRef<string | undefined>(undefined)
  useEffect(() => {
    if (prevPrep.current && prevPrep.current !== 'done' && prepJob?.status === 'done') {
      refreshDatasets()
      if (activeId) refreshDetail(activeId)
      toastOk('Đã xuất train.parquet & val.parquet')
    }
    prevPrep.current = prepJob?.status
  }, [prepJob?.status, activeId, refreshDatasets, refreshDetail])

  const prevInstall = useRef<string | undefined>(undefined)
  useEffect(() => {
    if (prevInstall.current && prevInstall.current !== 'done' && loraInstallJob?.status === 'done') {
      refreshPreflight()
      toastOk('Đã cài phụ thuộc LoRA')
    }
    prevInstall.current = loraInstallJob?.status
  }, [loraInstallJob?.status, refreshPreflight])

  const createDs = async () => {
    if (!newName.trim()) return
    try {
      const ds = await api.createDataset(newName.trim())
      setNewName('')
      refreshDatasets()
      setActiveId(ds.id)
      toastOk('Đã tạo dataset', ds.name)
    } catch (e) {
      toastError(e, 'Không tạo được dataset')
    }
  }

  const removeDs = async (id: string) => {
    try {
      await api.deleteDataset(id)
      if (activeId === id) setActiveId(null)
      refreshDatasets()
      toastOk('Đã xóa dataset')
    } catch (e) {
      toastError(e, 'Không xóa được dataset')
    }
  }

  const uploadIngest = async (f: File) => {
    if (!activeId) return
    const fd = new FormData()
    fd.append('file', f)
    fd.append('separate_vocals', String(separateVocals))
    try {
      await api.ingestDatasetAudio(activeId, fd)
      toastOk('Đang cắt clip từ audio dài…')
    } catch (e) {
      toastError(e, 'Không tải lên được audio')
    }
  }

  const togglePlay = async (clipName: string, url: string) => {
    if (playingClip === clipName) {
      audioRef.current?.pause()
      setPlayingClip(null)
      return
    }
    audioRef.current?.pause()
    const a = new Audio(url)
    audioRef.current = a
    a.onended = () => setPlayingClip(null)
    try {
      await a.play()
      setPlayingClip(clipName)
    } catch (e) {
      setPlayingClip(null)
      toastError(e, 'Không phát được clip')
    }
  }

  const runPrepare = async () => {
    if (!activeId) return
    try {
      await api.prepareDatasetParquet(activeId)
      toastOk('Đang tiền xử lý CPU → train.parquet…')
    } catch (e) {
      toastError(e, 'Không chạy được tiền xử lý')
    }
  }

  const startTrain = async () => {
    if (!activeId) return
    try {
      await api.startLoraTrain({
        dataset_id: activeId,
        rank,
        epochs,
        learning_rate: lr,
        batch_size: batchSize,
        grad_accum: gradAccum,
        grad_checkpoint: gradCkpt,
        target_modules: target,
      })
      toastOk('Đã đưa job Train LoRA vào hàng đợi')
    } catch (e) {
      toastError(e, 'Không bắt đầu được train LoRA')
    }
  }

  const runCompareBenchmark = async (modelId: string) => {
    if (!compareProfileId) {
      toastError(new Error('Chưa có voice profile gốc để so sánh'))
      return
    }
    try {
      await api.benchmarkLoraVsZeroshot(modelId, compareProfileId)
      toastOk('Đã khởi tạo Benchmark Zero-shot vs LoRA', 'Mở Voice Lab → Clone Benchmark để xem điểm')
    } catch (e) {
      toastError(e, 'Không tạo được benchmark')
    }
  }

  return (
    <div className="mx-auto max-w-[1440px] p-6">
      <PageHeader
        title="Dataset & LoRA Studio"
        subtitle="Cắt & duyệt dữ liệu 3–15s, tiền xử lý CPU → train.parquet, huấn luyện LoRA cho VieNeu-TTS v3 Turbo và quản lý Model Registry"
        right={
          <div className="w-[420px] shrink-0">
            <Segmented
              ariaLabel="Chế độ LoRA Studio"
              value={tab}
              onChange={setTab}
              options={[
                { value: 'datasets', label: '1. Dataset Builder' },
                { value: 'lora', label: '2. Huấn luyện LoRA' },
                { value: 'registry', label: '3. Model Registry' },
              ]}
            />
          </div>
        }
      />

      {/* TAB 1: DATASET BUILDER */}
      <div hidden={tab !== 'datasets'} className="grid gap-5 xl:grid-cols-[340px_minmax(0,1fr)]">
        <div className="flex flex-col gap-4">
          <Card title="Danh sách Dataset" icon={<Database size={14} />}>
            <div className="flex flex-col gap-2.5">
              <div className="flex gap-2">
                <input className="input h-9! flex-1 text-xs" placeholder="Tên bộ dữ liệu (vd: Giọng Nam A)" value={newName} onChange={(e) => setNewName(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && createDs()} />
                <button className="btn-primary btn-sm" type="button" onClick={createDs} disabled={!newName.trim()}><Plus size={14} /> Tạo</button>
              </div>
              {datasets.length === 0 ? (
                <div className="py-4 text-center text-xs text-fg-muted">Chưa có dataset nào.</div>
              ) : (
                <div className="flex flex-col gap-1.5">
                  {datasets.map((ds) => (
                    <div
                      key={ds.id}
                      className={`flex items-center justify-between gap-2 rounded-[var(--radius-sm)] border px-3 py-2 text-xs ${
                        ds.id === activeId ? 'border-primary bg-secondary-soft/40' : 'border-line bg-surface-2'
                      }`}
                    >
                      <button type="button" className="min-w-0 flex-1 text-left" onClick={() => setActiveId(ds.id)}>
                        <div className="truncate font-semibold">{ds.name}</div>
                        <div className="text-[11px] text-fg-muted">
                          {ds.included_count}/{ds.clip_count} clip · {ds.total_included_min} phút
                          {ds.parquet_ready ? ' · parquet ✓' : ''}
                        </div>
                      </button>
                      <button type="button" className="btn-icon btn-icon-sm text-fg-subtle hover:text-danger" onClick={() => removeDs(ds.id)} aria-label={`Xóa ${ds.name}`}>
                        <Trash2 size={13} />
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </Card>

          <Alert kind="warning">
            <b>Lưu ý bản quyền:</b> Chỉ xây dựng dataset huấn luyện từ giọng nói của chính bạn hoặc nguồn đã được phép sử dụng/huấn luyện mô hình.
          </Alert>
        </div>

        <Card
          title={detail ? `Dataset: ${detail.name}` : 'Chọn hoặc tạo một Dataset'}
          icon={<Database size={14} />}
          right={
            detail && (
              <div className="flex flex-wrap gap-1.5">
                <button className="btn-primary btn-sm" type="button" disabled={isActive(prepJob)} onClick={runPrepare}>
                  {isActive(prepJob) ? <Loader2 size={13} className="animate-spin" /> : <Cpu size={13} />}
                  Tạo train.parquet (CPU)
                </button>
                {detail.parquet_ready && (
                  <a className="btn-ghost btn-sm" href={api.exportDatasetZipUrl(detail.id)} download>
                    <Download size={13} /> Xuất gói .zip (Colab/GPU)
                  </a>
                )}
              </div>
            )
          }
        >
          {!detail ? (
            <div className="py-10 text-center text-xs text-fg-muted">Tạo một dataset ở cột trái để bắt đầu cắt & duyệt dữ liệu 3–15s.</div>
          ) : (
            <div className="flex flex-col gap-3">
              <div className="subcard flex flex-wrap items-center gap-3">
                <input ref={fileRef} type="file" accept="audio/*,video/*" hidden onChange={(e) => { const f = e.target.files?.[0]; if (f) uploadIngest(f); e.target.value = '' }} />
                <button className="btn-ghost btn-sm" type="button" disabled={isActive(ingestJob)} onClick={() => fileRef.current?.click()}>
                  <Upload size={13} /> Nạp audio dài → Tự cắt 3–15s
                </button>
                <label className="inline-flex cursor-pointer items-center gap-1.5 text-xs text-fg-muted">
                  <input type="checkbox" checked={separateVocals} onChange={(e) => setSeparateVocals(e.target.checked)} />
                  Tách nhạc nền (demucs)
                </label>
                <span className="ml-auto text-xs">
                  Tổng sạch: <b>{detail.total_included_min} phút</b> ({detail.included_count} clip)
                </span>
              </div>

              {detail.warning_under_10m && (
                <Alert kind="info">Để huấn luyện LoRA chất lượng tốt nên có <b>10–30 phút</b> audio sạch (100–300 câu của 1 người nói). Hiện đang có {detail.total_included_min} phút.</Alert>
              )}
              {isActive(ingestJob) && <ProgressBar value={ingestJob.progress} label={ingestJob.message} status={ingestJob.status} />}
              {isActive(prepJob) && <ProgressBar value={prepJob.progress} label={prepJob.message} status={prepJob.status} />}

              {detail.clips.length === 0 ? (
                <div className="py-6 text-center text-xs text-fg-muted">Chưa có clip nào. Bấm <b>Nạp audio dài</b> để tự động cắt câu 3–15s (48 kHz mono).</div>
              ) : (
                <div className="flex flex-col gap-2">
                  {detail.clips.map((c) => (
                    <div key={c.file_name} className="subcard flex flex-wrap items-center gap-2.5 text-xs">
                      <input
                        type="checkbox"
                        checked={c.included}
                        onChange={(e) => api.updateDatasetClip(detail.id, c.file_name, { included: e.target.checked }).then(setDetail).catch((err) => toastError(err))}
                        aria-label={`Chọn ${c.file_name}`}
                      />
                      {c.audio_url && (
                        <button type="button" className="btn-primary btn-sm" onClick={() => togglePlay(c.file_name, c.audio_url!)}>
                          {playingClip === c.file_name ? <Square size={11} /> : <Play size={11} />}
                        </button>
                      )}
                      <span className="w-28 shrink-0 font-mono text-[11px] text-fg-muted">{c.duration_sec.toFixed(1)}s · {c.peak_dbfs.toFixed(0)}dB</span>
                      <input
                        className="input h-8! min-w-[200px] flex-1 text-xs"
                        defaultValue={c.text}
                        placeholder="Nhập lời thoại tiếng Việt chuẩn…"
                        onBlur={(e) => {
                          if (e.target.value !== c.text) {
                            api.updateDatasetClip(detail.id, c.file_name, { text: e.target.value }).then(setDetail).catch((err) => toastError(err))
                          }
                        }}
                      />
                      {c.warning && <span className="tag tag-warning text-[10px]">{c.warning}</span>}
                      <button type="button" className="btn-icon btn-icon-sm text-fg-subtle hover:text-danger" onClick={() => api.deleteDatasetClip(detail.id, c.file_name).then(setDetail).catch((err) => toastError(err))} aria-label="Xóa clip">
                        <Trash2 size={13} />
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </Card>
      </div>

      {/* TAB 2: LORA TRAINING */}
      <div hidden={tab !== 'lora'} className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <Card
          title="Kiểm tra phần cứng (Preflight)"
          icon={<Cpu size={14} />}
          right={<button className="btn-ghost btn-sm" type="button" onClick={refreshPreflight}><RefreshCw size={13} /> Kiểm tra lại</button>}
        >
          {preflight && (
            <div className="flex flex-col gap-3 text-xs">
              <Alert kind={preflight.can_train_local ? 'info' : 'warning'}>{preflight.advice}</Alert>
              <div className="flex flex-wrap gap-1.5">
                {Object.entries(preflight.deps).map(([k, ok]) => (
                  <span key={k} className={`tag ${ok ? 'tag-success' : 'tag-muted'}`}>{k}{ok ? ' ✓' : ''}</span>
                ))}
              </div>
              {!preflight.deps_ready && (
                <div>
                  <button className="btn-primary btn-sm" type="button" disabled={preflight.offline_only || isActive(loraInstallJob)} onClick={() => api.installLoraDeps().catch((e) => toastError(e))}>
                    <Download size={13} /> Cài peft + accelerate + pyarrow (không cài gradio)
                  </button>
                  {isActive(loraInstallJob) && <div className="mt-2"><ProgressBar value={loraInstallJob.progress} label={loraInstallJob.message} status={loraInstallJob.status} /></div>}
                </div>
              )}
            </div>
          )}
        </Card>

        <Card title="Cấu hình huấn luyện LoRA" icon={<Play size={14} />}>
          <div className="flex flex-col gap-3 text-xs">
            <Field label="Dataset (đã có train.parquet)">
              <select className="input" value={activeId ?? ''} onChange={(e) => setActiveId(e.target.value || null)}>
                {datasets.map((ds) => <option key={ds.id} value={ds.id}>{ds.name} ({ds.total_included_min}p){ds.parquet_ready ? ' ✓' : ' — chưa tạo parquet'}</option>)}
              </select>
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label="LoRA Rank (r)">
                <select className="input" value={rank} onChange={(e) => setRank(Number(e.target.value))}>
                  <option value={8}>8 (rất nhẹ)</option>
                  <option value={16}>16 (chuẩn, tiết kiệm VRAM)</option>
                  <option value={32}>32 (bám giọng sâu hơn)</option>
                </select>
              </Field>
              <Field label="Epochs">
                <input className="input" type="number" min={1} max={30} value={epochs} onChange={(e) => setEpochs(Number(e.target.value))} />
              </Field>
              <Field label="Learning rate">
                <input className="input font-mono" type="number" step={0.00005} value={lr} onChange={(e) => setLr(Number(e.target.value))} />
              </Field>
              <Field label="Target modules">
                <select className="input" value={target} onChange={(e) => setTarget(e.target.value as 'backbone' | 'all')}>
                  <option value="backbone">backbone (tiết kiệm VRAM)</option>
                  <option value="all">all (backbone + acoustic, GPU ≥ 24 GB)</option>
                </select>
              </Field>
            </div>
            <label className="inline-flex cursor-pointer items-center gap-1.5 text-fg-muted">
              <input type="checkbox" checked={gradCkpt} onChange={(e) => setGradCkpt(e.target.checked)} />
              Bật gradient checkpointing (khuyên dùng cho VRAM ≤ 12 GB)
            </label>
            <div className="flex gap-2">
              <button className="btn-primary flex-1 justify-center" type="button" disabled={!preflight?.can_train_local || !activeId || isActive(loraTrainJob)} onClick={startTrain}>
                <Play size={14} /> Bắt đầu Train LoRA
              </button>
              {isActive(loraTrainJob) && (
                <button className="btn-ghost" type="button" onClick={() => cancelJob(loraTrainJob.id)}>
                  <Square size={14} /> Dừng an toàn
                </button>
              )}
            </div>
            {loraTrainJob && (
              <ProgressBar value={loraTrainJob.progress} label={loraTrainJob.message} status={loraTrainJob.status} />
            )}
          </div>
        </Card>
      </div>

      {/* TAB 3: CUSTOM MODEL REGISTRY */}
      <div hidden={tab !== 'registry'}>
        <Card
          title="Kho Model LoRA Custom (MODELS_DIR/vieneu_custom/)"
          icon={<BarChart3 size={14} />}
          right={
            <div className="flex items-center gap-2">
              <select className="input h-8! w-52 text-xs" value={compareProfileId} onChange={(e) => setCompareProfileId(e.target.value)} aria-label="Chọn profile gốc để so sánh">
                {profiles.length === 0 && <option value="">Chưa có profile gốc</option>}
                {profiles.map((p) => <option key={p.id} value={p.id}>So sánh với: {p.name}</option>)}
              </select>
              <button className="btn-ghost btn-sm" type="button" onClick={refreshModels}><RefreshCw size={13} /> Làm mới</button>
            </div>
          }
        >
          <div className="mb-3">
            <Alert kind="info">Model LoRA đã merge chỉ chạy trên backend <b>PyTorch/GPU only</b> (đồ thị ONNX CPU của SDK VieNeu được export sẵn nên chưa nạp trực tiếp trọng số fine-tune).</Alert>
          </div>
          {models.length === 0 ? (
            <div className="py-8 text-center text-xs text-fg-muted">Chưa có model custom nào. Sau khi huấn luyện & merge LoRA, model sẽ xuất hiện tại đây với ID <code>vieneu_custom:&lt;id&gt;</code>.</div>
          ) : (
            <div className="grid gap-3 md:grid-cols-2">
              {models.map((m) => (
                <div key={m.id} className="subcard flex flex-col gap-2 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <div>
                      <div className="font-semibold">{m.name}</div>
                      <div className="font-mono text-[11px] text-fg-muted">{m.voice_id}</div>
                    </div>
                    <span className="tag tag-warning text-[10px]">PyTorch/GPU only</span>
                  </div>
                  <div className="flex flex-wrap gap-1.5 text-[11px]">
                    {m.metrics?.eval_loss !== undefined && <span className="tag tag-muted">eval_loss {m.metrics.eval_loss}</span>}
                    {m.metrics?.acc_cb0 !== undefined && <span className="tag tag-success">acc_cb0 {m.metrics.acc_cb0}</span>}
                    <span className="tag tag-muted">{m.created_at}</span>
                  </div>
                  <div className="flex gap-2 pt-1">
                    <button className="btn-primary btn-sm" type="button" onClick={() => runCompareBenchmark(m.id)} disabled={!compareProfileId}>
                      <BarChart3 size={13} /> Benchmark vs Zero-shot
                    </button>
                    <button className="btn-ghost btn-sm ml-auto text-danger" type="button" onClick={() => api.deleteLoraModel(m.id).then(refreshModels).catch((e) => toastError(e))}>
                      <Trash2 size={13} /> Xóa
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>
    </div>
  )
}
