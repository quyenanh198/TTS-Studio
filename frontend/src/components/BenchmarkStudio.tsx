import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { BarChart3, Download, Eye, EyeOff, Loader2, Play, Plus, RefreshCw, Square, Star, Trash2 } from 'lucide-react'
import {
  api,
  type BenchmarkConfig,
  type ExperimentDetail,
  type ExperimentListItem,
  type ExperimentRun,
  type Voice,
  type VoiceProfile,
} from '../lib/api'
import { selectJobsByKind, useJobs } from '../store/jobs'
import { toastError, toastOk } from '../store/ui'
import { Alert, Card, Field, ProgressBar } from './ui'

function seededShuffle<T>(items: T[], seed: number): T[] {
  const arr = [...items]
  let s = seed >>> 0
  for (let i = arr.length - 1; i > 0; i--) {
    s = (s * 1664525 + 1013904223) >>> 0
    const j = s % (i + 1)
    ;[arr[i], arr[j]] = [arr[j], arr[i]]
  }
  return arr
}

function fmtNumOpt(v: number | null | undefined, digits = 3, suffix = ''): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—'
  return `${v.toFixed(digits)}${suffix}`
}

export default function BenchmarkStudio({ voices, profiles }: { voices: Voice[]; profiles: VoiceProfile[] }) {
  const [name, setName] = useState('Thử nghiệm Clone #1')
  const [sentencesText, setSentencesText] = useState('')
  const [configs, setConfigs] = useState<BenchmarkConfig[]>([
    { label: 'Ngọc Huyền (T=0.6)', engine: 'vieneu', voice_ref_id: 'vieneu:ngoc-huyen', params: { temperature: 0.6 } },
    { label: 'Ngọc Huyền (T=0.9)', engine: 'vieneu', voice_ref_id: 'vieneu:ngoc-huyen', params: { temperature: 0.9 } },
  ])
  const [computeSim, setComputeSim] = useState(true)
  const [computeWer, setComputeWer] = useState(true)
  const [creating, setCreating] = useState(false)

  const [experiments, setExperiments] = useState<ExperimentListItem[]>([])
  const [activeId, setActiveId] = useState<string | null>(null)
  const [detail, setDetail] = useState<ExperimentDetail | null>(null)

  const [blindMode, setBlindMode] = useState(false)
  const [blindSeed, setBlindSeed] = useState(42)
  const [playingRun, setPlayingRun] = useState<string | null>(null)
  const audioRef = useRef<HTMLAudioElement | null>(null)

  const benchJobs = useJobs(selectJobsByKind('benchmark'))
  const latestJob = benchJobs[0]
  const jobBusy = !!latestJob && (latestJob.status === 'queued' || latestJob.status === 'running')

  const refreshList = useCallback(() => {
    api.listExperiments().then((list) => {
      setExperiments(list)
      setActiveId((prev) => prev ?? list[0]?.id ?? null)
    }).catch(() => undefined)
  }, [])

  const refreshDetail = useCallback((id: string) => {
    api.getExperiment(id).then(setDetail).catch((e) => toastError(e, 'Không tải được kết quả thí nghiệm'))
  }, [])

  useEffect(() => {
    api.benchmarkDefaults().then((d) => setSentencesText(d.sentences.join('\n'))).catch(() => undefined)
    refreshList()
    return () => { audioRef.current?.pause() }
  }, [refreshList])

  useEffect(() => {
    if (activeId) refreshDetail(activeId)
    else setDetail(null)
  }, [activeId, refreshDetail])

  const prevJobStatus = useRef<string | undefined>(undefined)
  useEffect(() => {
    if (prevJobStatus.current && prevJobStatus.current !== 'done' && latestJob?.status === 'done') {
      refreshList()
      if (activeId) refreshDetail(activeId)
      toastOk('Hoàn tất benchmark')
    }
    prevJobStatus.current = latestJob?.status
  }, [latestJob?.status, activeId, refreshList, refreshDetail])

  const addConfig = () => {
    const firstProfile = profiles.find((p) => p.engine === 'vieneu' || p.engine === 'f5vi')
    const next: BenchmarkConfig = firstProfile
      ? {
          label: `${firstProfile.name} (${firstProfile.engine})`,
          engine: firstProfile.engine === 'f5vi' ? 'f5vi' : 'vieneu',
          voice_ref_id: `clone:${firstProfile.id}`,
          params: { temperature: 0.8 },
        }
      : {
          label: `VieNeu #${configs.length + 1}`,
          engine: 'vieneu',
          voice_ref_id: voices[0]?.id ?? 'vieneu:ngoc-huyen',
          params: { temperature: 0.8 },
        }
    setConfigs((c) => [...c, next])
  }

  const updateConfig = (idx: number, patch: Partial<BenchmarkConfig>) => {
    setConfigs((c) => c.map((item, i) => (i === idx ? { ...item, ...patch } : item)))
  }

  const removeConfig = (idx: number) => {
    setConfigs((c) => c.filter((_, i) => i !== idx))
  }

  const startBenchmark = async () => {
    const sentences = sentencesText.split('\n').map((s) => s.trim()).filter(Boolean)
    if (!name.trim() || !sentences.length || !configs.length) return
    setCreating(true)
    try {
      const { experiment } = await api.createExperiment({
        name: name.trim(),
        sentences,
        configs,
        compute_sim: computeSim,
        compute_wer: computeWer,
      })
      refreshList()
      setActiveId(experiment.id)
      toastOk('Đã bắt đầu chạy Benchmark', `${sentences.length} câu × ${configs.length} cấu hình`)
    } catch (e) {
      toastError(e, 'Không khởi tạo được benchmark')
    } finally {
      setCreating(false)
    }
  }

  const removeExperiment = async (id: string) => {
    try {
      await api.deleteExperiment(id)
      if (activeId === id) setActiveId(null)
      refreshList()
      toastOk('Đã xóa thí nghiệm')
    } catch (e) {
      toastError(e, 'Không xóa được thí nghiệm')
    }
  }

  const togglePlay = async (runId: string, url: string) => {
    if (playingRun === runId) {
      audioRef.current?.pause()
      setPlayingRun(null)
      return
    }
    audioRef.current?.pause()
    const a = new Audio(url)
    audioRef.current = a
    a.onended = () => setPlayingRun(null)
    try {
      await a.play()
      setPlayingRun(runId)
    } catch (e) {
      setPlayingRun(null)
      toastError(e, 'Không phát được audio')
    }
  }

  const rateMos = async (run: ExperimentRun, score: number) => {
    try {
      await api.setRunMos(run.experiment_id, run.id, score)
      setDetail((prev) => {
        if (!prev) return prev
        const runs = prev.runs.map((r) => (r.id === run.id ? { ...r, mos_score: score } : r))
        return { ...prev, runs }
      })
      if (activeId) refreshDetail(activeId)
    } catch (e) {
      toastError(e, 'Không lưu được điểm MOS')
    }
  }

  const bestMetrics = useMemo(() => {
    const s = detail?.summary ?? []
    const maxVal = (vals: (number | null)[]) => {
      const f = vals.filter((x): x is number => x !== null)
      return f.length ? Math.max(...f) : null
    }
    const minVal = (vals: (number | null)[]) => {
      const f = vals.filter((x): x is number => x !== null)
      return f.length ? Math.min(...f) : null
    }
    return {
      sim: maxVal(s.map((x) => x.avg_cosine_sim)),
      wer: minVal(s.map((x) => x.avg_wer)),
      cer: minVal(s.map((x) => x.avg_cer)),
      rtf: minVal(s.map((x) => x.avg_rtf)),
      mos: maxVal(s.map((x) => x.avg_mos)),
    }
  }, [detail])

  const groupedRuns = useMemo(() => {
    const runs = detail?.runs ?? []
    const map = new Map<number, ExperimentRun[]>()
    for (const r of runs) {
      const list = map.get(r.sentence_idx) ?? []
      list.push(r)
      map.set(r.sentence_idx, list)
    }
    return Array.from(map.entries()).map(([idx, list]) => ({
      idx,
      sentence: list[0]?.sentence_text ?? '',
      runs: blindMode ? seededShuffle(list, blindSeed + idx * 31) : list,
    }))
  }, [detail, blindMode, blindSeed])

  return (
    <div className="flex flex-col gap-5">
      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
        {/* LEFT: Create Benchmark */}
        <Card title="Tạo ma trận Benchmark mới" icon={<BarChart3 size={14} />}>
          <div className="flex flex-col gap-3">
            <Field label="Tên thí nghiệm">
              <input className="input" value={name} onChange={(e) => setName(e.target.value)} />
            </Field>
            <Field label="Danh sách câu test (mỗi dòng 1 câu)">
              <textarea className="input min-h-[120px] resize-y text-xs leading-relaxed" value={sentencesText} onChange={(e) => setSentencesText(e.target.value)} />
            </Field>

            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold">Cấu hình so sánh ({configs.length})</span>
              <button className="btn-ghost btn-sm" type="button" onClick={addConfig} disabled={configs.length >= 12}>
                <Plus size={13} /> Thêm cấu hình
              </button>
            </div>
            <div className="flex flex-col gap-2">
              {configs.map((cfg, idx) => (
                <div key={idx} className="subcard flex flex-col gap-2">
                  <div className="flex items-center gap-2">
                    <input
                      className="input h-8! flex-1 text-xs"
                      value={cfg.label}
                      placeholder="Nhãn cấu hình"
                      onChange={(e) => updateConfig(idx, { label: e.target.value })}
                    />
                    <button className="btn-icon btn-icon-sm text-fg-subtle hover:text-danger" type="button" onClick={() => removeConfig(idx)} aria-label="Xóa cấu hình">
                      <Trash2 size={13} />
                    </button>
                  </div>
                  <div className="grid grid-cols-[1fr_92px] gap-2">
                    <select
                      className="input h-8! text-xs"
                      value={`${cfg.engine}|${cfg.voice_ref_id}`}
                      onChange={(e) => {
                        const [eng, refId] = e.target.value.split('|')
                        updateConfig(idx, { engine: eng as 'vieneu' | 'f5vi', voice_ref_id: refId })
                      }}
                    >
                      {profiles.filter((p) => p.engine === 'vieneu' || p.engine === 'f5vi').length > 0 && (
                        <optgroup label="Voice profiles (Clone)">
                          {profiles.filter((p) => p.engine === 'vieneu' || p.engine === 'f5vi').map((p) => (
                            <option key={p.id} value={`${p.engine}|clone:${p.id}`}>{p.name} ({p.engine})</option>
                          ))}
                        </optgroup>
                      )}
                      <optgroup label="VieNeu preset">
                        {voices.map((v) => (
                          <option key={v.id} value={`vieneu|${v.id}`}>{v.name}</option>
                        ))}
                      </optgroup>
                    </select>
                    <input
                      className="input h-8! text-xs font-mono"
                      type="number"
                      step={0.05}
                      min={0.1}
                      max={1.5}
                      title="Temperature"
                      disabled={cfg.engine !== 'vieneu'}
                      value={Number(cfg.params.temperature ?? 0.8)}
                      onChange={(e) => updateConfig(idx, { params: { ...cfg.params, temperature: Number(e.target.value) } })}
                    />
                  </div>
                </div>
              ))}
            </div>

            <div className="flex flex-wrap gap-4 text-xs text-fg-muted">
              <label className="inline-flex cursor-pointer items-center gap-1.5">
                <input type="checkbox" checked={computeSim} onChange={(e) => setComputeSim(e.target.checked)} />
                Cosine Sim (192-d ONNX)
              </label>
              <label className="inline-flex cursor-pointer items-center gap-1.5">
                <input type="checkbox" checked={computeWer} onChange={(e) => setComputeWer(e.target.checked)} />
                WER / CER (Whisper local)
              </label>
            </div>

            <button className="btn-primary justify-center" type="button" onClick={startBenchmark} disabled={creating || jobBusy || !configs.length}>
              {creating || jobBusy ? <Loader2 size={14} className="animate-spin" /> : <Play size={14} />}
              {jobBusy ? 'Đang chạy Benchmark…' : 'Chạy Benchmark'}
            </button>
            {latestJob && jobBusy && (
              <ProgressBar value={latestJob.progress} label={latestJob.message} status={latestJob.status} />
            )}
          </div>
        </Card>

        {/* RIGHT: Experiment list + Summary Matrix */}
        <div className="flex flex-col gap-4">
          <Card
            title="Lịch sử thí nghiệm"
            icon={<RefreshCw size={14} />}
            right={<button className="btn-ghost btn-sm" type="button" onClick={() => { refreshList(); if (activeId) refreshDetail(activeId) }}><RefreshCw size={13} /> Làm mới</button>}
          >
            {experiments.length === 0 ? (
              <div className="py-4 text-center text-xs text-fg-muted">Chưa có thí nghiệm nào. Tạo một ma trận ở bên trái để bắt đầu.</div>
            ) : (
              <div className="flex flex-col gap-1.5">
                {experiments.map((exp) => (
                  <div
                    key={exp.id}
                    className={`flex items-center justify-between gap-2 rounded-[var(--radius-sm)] border px-3 py-2 text-xs ${
                      exp.id === activeId ? 'border-primary bg-secondary-soft/40' : 'border-line bg-surface-2'
                    }`}
                  >
                    <button type="button" className="min-w-0 flex-1 text-left" onClick={() => setActiveId(exp.id)}>
                      <div className="truncate font-semibold">{exp.name}</div>
                      <div className="text-[11px] text-fg-muted">{exp.done_runs ?? 0}/{exp.total_runs ?? 0} mẫu · {exp.created_at}</div>
                    </button>
                    <button type="button" className="btn-icon btn-icon-sm text-fg-subtle hover:text-danger" onClick={() => removeExperiment(exp.id)} aria-label={`Xóa ${exp.name}`}>
                      <Trash2 size={13} />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </Card>

          {detail && (
            <Card
              title={`Bảng điểm: ${detail.name}`}
              icon={<BarChart3 size={14} />}
              right={
                <div className="flex flex-wrap gap-1.5">
                  <button
                    type="button"
                    className="btn-ghost btn-sm"
                    onClick={() => {
                      if (!blindMode) setBlindSeed(Math.floor(Math.random() * 100000))
                      setBlindMode((v) => !v)
                    }}
                  >
                    {blindMode ? <><Eye size={13} /> Tiết lộ cấu hình</> : <><EyeOff size={13} /> Chế độ Nghe mù</>}
                  </button>
                  <a className="btn-ghost btn-sm" href={api.exportExperimentUrl(detail.id, 'csv')} download><Download size={13} /> CSV</a>
                  <a className="btn-ghost btn-sm" href={api.exportExperimentUrl(detail.id, 'json')} download><Download size={13} /> JSON</a>
                </div>
              }
            >
              {blindMode ? (
                <Alert kind="info">Đang bật <b>Nghe mù (Blind A/B)</b> — bảng điểm và tên cấu hình bị ẩn. Hãy nghe từng mẫu phía dưới và chấm điểm MOS (1–5), sau đó bấm <b>Tiết lộ cấu hình</b>.</Alert>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[520px] border-collapse text-left text-xs">
                    <thead>
                      <tr className="border-b border-line text-fg-muted">
                        <th className="py-2 pr-3 font-semibold">Cấu hình</th>
                        <th className="px-2 py-2 font-semibold">Cosine Sim ↑</th>
                        <th className="px-2 py-2 font-semibold">WER ↓</th>
                        <th className="px-2 py-2 font-semibold">CER ↓</th>
                        <th className="px-2 py-2 font-semibold">RTF ↓</th>
                        <th className="px-2 py-2 font-semibold">MOS ↑</th>
                        <th className="py-2 pl-2 font-semibold">Mẫu</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-line">
                      {detail.summary.map((row) => (
                        <tr key={row.key}>
                          <td className="py-2 pr-3">
                            <div className="font-semibold">{row.config_label}</div>
                            <div className="text-[11px] text-fg-muted">{row.engine} · {row.voice_ref_id}</div>
                          </td>
                          <td className={`px-2 py-2 font-mono ${row.avg_cosine_sim !== null && row.avg_cosine_sim === bestMetrics.sim ? 'font-bold text-success' : ''}`}>{fmtNumOpt(row.avg_cosine_sim, 3)}</td>
                          <td className={`px-2 py-2 font-mono ${row.avg_wer !== null && row.avg_wer === bestMetrics.wer ? 'font-bold text-success' : ''}`}>{row.avg_wer !== null ? `${(row.avg_wer * 100).toFixed(1)}%` : '—'}</td>
                          <td className={`px-2 py-2 font-mono ${row.avg_cer !== null && row.avg_cer === bestMetrics.cer ? 'font-bold text-success' : ''}`}>{row.avg_cer !== null ? `${(row.avg_cer * 100).toFixed(1)}%` : '—'}</td>
                          <td className={`px-2 py-2 font-mono ${row.avg_rtf !== null && row.avg_rtf === bestMetrics.rtf ? 'font-bold text-success' : ''}`}>{fmtNumOpt(row.avg_rtf, 2, '×')}</td>
                          <td className={`px-2 py-2 font-mono ${row.avg_mos !== null && row.avg_mos === bestMetrics.mos ? 'font-bold text-success' : ''}`}>{fmtNumOpt(row.avg_mos, 2)}</td>
                          <td className="py-2 pl-2 text-fg-muted">{row.ok_count}/{row.total_count}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
          )}
        </div>
      </div>

      {/* Per-sentence listening & MOS rating */}
      {detail && groupedRuns.length > 0 && (
        <Card title="Nghe so sánh & Chấm MOS từng câu" icon={<Star size={14} />}>
          <div className="flex flex-col gap-4">
            {groupedRuns.map((g) => (
              <div key={g.idx} className="subcard flex flex-col gap-2.5">
                <div className="text-xs font-semibold">Câu {g.idx + 1}: <span className="font-normal text-fg-muted">“{g.sentence}”</span></div>
                <div className="grid gap-2 md:grid-cols-2 xl:grid-cols-3">
                  {g.runs.map((r, rIdx) => (
                    <div key={r.id} className="flex flex-col gap-2 rounded-[var(--radius-sm)] border border-line bg-surface p-2.5 text-xs">
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate font-semibold">{blindMode ? `Mẫu #${rIdx + 1}` : r.config_label}</span>
                        {r.audio_url && (
                          <button type="button" className="btn-primary btn-sm" onClick={() => togglePlay(r.id, r.audio_url!)}>
                            {playingRun === r.id ? <Square size={11} /> : <Play size={11} />}
                          </button>
                        )}
                      </div>
                      {r.status === 'error' ? (
                        <div className="text-[11px] text-danger">{r.error ?? 'Lỗi tổng hợp'}</div>
                      ) : (
                        <>
                          {!blindMode && (
                            <div className="flex flex-wrap gap-1 text-[10px]">
                              {r.cosine_sim !== null && <span className="tag tag-muted">Sim {r.cosine_sim.toFixed(3)}</span>}
                              {r.wer !== null && <span className="tag tag-muted">WER {(r.wer * 100).toFixed(0)}%</span>}
                              {r.rtf !== null && <span className="tag tag-muted">RTF {r.rtf.toFixed(2)}×</span>}
                            </div>
                          )}
                          <div className="flex items-center gap-1">
                            <span className="mr-1 text-[11px] text-fg-muted">MOS:</span>
                            {[1, 2, 3, 4, 5].map((score) => (
                              <button
                                key={score}
                                type="button"
                                onClick={() => rateMos(r, score)}
                                className={`rounded px-1.5 py-0.5 text-[11px] font-semibold transition-colors ${
                                  (r.mos_score ?? 0) >= score ? 'bg-primary text-primary-fg' : 'bg-surface-2 text-fg-muted hover:text-fg'
                                }`}
                                aria-label={`Chấm ${score} sao`}
                              >
                                {score}
                              </button>
                            ))}
                          </div>
                        </>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </Card>
      )}
    </div>
  )
}
