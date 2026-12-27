import { useEffect, useRef, useState } from 'react'
import { ArrowLeftRight, BookMarked, Dices, FlaskConical, Loader2, Play, Plus, Save, Sparkles, Square, Trash2 } from 'lucide-react'
import { api, type G2pResult, type LabSynthResult, type PronunciationDict, type Voice, type VoiceProfile } from '../lib/api'
import { toastError, toastOk } from '../store/ui'
import { Alert, Card, Field, PageHeader, Segmented, Slider } from '../components/ui'
import BenchmarkStudio from '../components/BenchmarkStudio'

interface LabSlot {
  label: string
  res: LabSynthResult
  temp: number
  topK: number
  topP: number
  rep: number
  denoise: boolean
  useRefCodes: boolean
}

const SAMPLE_TEXTS = [
  { label: 'Viết tắt & tên riêng', text: 'Xin chào BTC, tôi là Nguyễn Minh Anh đến từ TP.HCM.' },
  { label: 'Toán học', text: 'Kết quả của phép tính 2 + 2 = 4 và x^2 + 1 = 10.' },
  { label: 'Việt–Anh', text: 'Hệ thống TTS local dùng GPU để chạy model ONNX nhanh hơn.' },
]

const SAMPLING_PRESETS = [
  { id: 'stable', label: 'Ổn định', temperature: 0.5, topK: 15, topP: 0.85, rep: 1.25 },
  { id: 'natural', label: 'Tự nhiên', temperature: 0.8, topK: 25, topP: 0.95, rep: 1.2 },
  { id: 'expressive', label: 'Biểu cảm', temperature: 1.05, topK: 50, topP: 0.97, rep: 1.15 },
]

function WaveformSvg({ peaks, active }: { peaks: number[]; active: boolean }) {
  const bars = peaks.length ? peaks : [0]
  return (
    <svg viewBox={`0 0 ${bars.length * 3} 48`} className="h-12 w-full overflow-hidden rounded-[var(--radius-sm)] bg-surface-2 p-1" preserveAspectRatio="none" aria-label="Biểu đồ sóng âm">
      {bars.map((p, i) => {
        const h = Math.max(2, Math.round(p * 42))
        const y = Math.round((48 - h) / 2)
        return (
          <rect
            key={i}
            x={i * 3}
            y={y}
            width={2}
            height={h}
            rx={1}
            className={active ? 'fill-primary' : 'fill-fg-subtle/70'}
          />
        )
      })}
    </svg>
  )
}

function DictEditor({
  title,
  hint,
  dict,
  onChange,
}: {
  title: string
  hint: string
  dict: Record<string, string>
  onChange: (next: Record<string, string>) => void
}) {
  const [newKey, setNewKey] = useState('')
  const [newVal, setNewVal] = useState('')
  const entries = Object.entries(dict)

  const add = () => {
    const k = newKey.trim()
    const v = newVal.trim()
    if (!k || !v) return
    onChange({ ...dict, [k]: v })
    setNewKey('')
    setNewVal('')
  }
  const remove = (k: string) => {
    const next = { ...dict }
    delete next[k]
    onChange(next)
  }

  return (
    <div className="subcard flex flex-col gap-2">
      <div>
        <div className="text-xs font-semibold">{title}</div>
        <div className="text-[11px] text-fg-muted">{hint}</div>
      </div>
      <div className="flex gap-1.5">
        <input className="input h-8! flex-1 text-xs" placeholder="Từ gốc (vd: BTC)" value={newKey} onChange={(e) => setNewKey(e.target.value)} />
        <input className="input h-8! flex-1 text-xs" placeholder="Đọc thành / IPA" value={newVal} onChange={(e) => setNewVal(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && add()} />
        <button className="btn-ghost btn-sm" type="button" onClick={add} disabled={!newKey.trim() || !newVal.trim()} aria-label="Thêm mục"><Plus size={14} /></button>
      </div>
      {entries.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {entries.map(([k, v]) => (
            <span key={k} className="tag tag-muted inline-flex items-center gap-1.5 text-[11px]">
              <b className="text-fg">{k}</b> → <span>{v}</span>
              <button type="button" className="text-fg-subtle hover:text-danger" onClick={() => remove(k)} aria-label={`Xóa ${k}`}><Trash2 size={11} /></button>
            </span>
          ))}
        </div>
      )}
    </div>
  )
}

export default function LabPage() {
  const [labTab, setLabTab] = useState<'g2p' | 'benchmark'>('g2p')
  const [text, setText] = useState(SAMPLE_TEXTS[0].text)
  const [mathMode, setMathMode] = useState(false)
  const [g2p, setG2p] = useState<G2pResult | null>(null)
  const [g2pBusy, setG2pBusy] = useState(false)

  const [dict, setDict] = useState<PronunciationDict>({ text_overrides: {}, phoneme_dict: {} })
  const [dictBusy, setDictBusy] = useState(false)
  const [showDict, setShowDict] = useState(false)

  const [voices, setVoices] = useState<Voice[]>([])
  const [allProfiles, setAllProfiles] = useState<VoiceProfile[]>([])
  const profiles = allProfiles.filter((p) => p.engine === 'vieneu')
  const [selectedVoice, setSelectedVoice] = useState('vieneu:ngoc-huyen')

  const [temperature, setTemperature] = useState(0.8)
  const [topK, setTopK] = useState(25)
  const [topP, setTopP] = useState(0.95)
  const [rep, setRep] = useState(1.2)
  const [seedInput, setSeedInput] = useState('')
  const [denoise, setDenoise] = useState(true)
  const [useRefCodes, setUseRefCodes] = useState(true)

  const [targetSlot, setTargetSlot] = useState<'A' | 'B'>('A')
  const [slotA, setSlotA] = useState<LabSlot | null>(null)
  const [slotB, setSlotB] = useState<LabSlot | null>(null)
  const [synthBusy, setSynthBusy] = useState(false)

  const [playingSlot, setPlayingSlot] = useState<'A' | 'B' | null>(null)
  const audioRef = useRef<HTMLAudioElement | null>(null)

  useEffect(() => {
    const loadCatalog = () => {
      api.voices().then((vs) => setVoices(vs.filter((v) => v.provider === 'vieneu'))).catch(() => undefined)
      api.profiles().then(setAllProfiles).catch(() => undefined)
    }
    loadCatalog()
    api.getPronunciationDict().then(setDict).catch(() => undefined)
    window.addEventListener('profiles-changed', loadCatalog)
    window.addEventListener('settings-changed', loadCatalog)
    return () => {
      audioRef.current?.pause()
      window.removeEventListener('profiles-changed', loadCatalog)
      window.removeEventListener('settings-changed', loadCatalog)
    }
  }, [])

  const inspect = async () => {
    if (!text.trim()) return
    setG2pBusy(true)
    try {
      const res = await api.labG2p({
        text: text.trim(),
        text_overrides: dict.text_overrides,
        phoneme_dict: dict.phoneme_dict,
        math_mode: mathMode,
        use_saved_dict: false,
      })
      setG2p(res)
    } catch (e) {
      toastError(e, 'Không phân tích được G2P')
    } finally {
      setG2pBusy(false)
    }
  }

  const saveDict = async () => {
    setDictBusy(true)
    try {
      const saved = await api.savePronunciationDict(dict)
      setDict(saved)
      toastOk('Đã lưu từ điển phát âm cá nhân')
    } catch (e) {
      toastError(e, 'Không lưu được từ điển')
    } finally {
      setDictBusy(false)
    }
  }

  const applyPreset = (id: string) => {
    const p = SAMPLING_PRESETS.find((x) => x.id === id)
    if (!p) return
    setTemperature(p.temperature)
    setTopK(p.topK)
    setTopP(p.topP)
    setRep(p.rep)
  }

  const runSynth = async (slot: 'A' | 'B') => {
    if (!text.trim() || synthBusy) return
    setSynthBusy(true)
    try {
      const parsedSeed = seedInput.trim() !== '' ? Number(seedInput) : null
      const isClone = selectedVoice.startsWith('clone:')
      const res = await api.labSynth({
        text: text.trim(),
        voice_id: isClone ? null : selectedVoice,
        profile_id: isClone ? selectedVoice.slice('clone:'.length) : null,
        temperature,
        top_k: topK,
        top_p: topP,
        repetition_penalty: rep,
        seed: parsedSeed !== null && Number.isFinite(parsedSeed) ? Math.max(0, Math.round(parsedSeed)) : null,
        denoise,
        use_ref_codes: useRefCodes,
        math_mode: mathMode,
        text_overrides: dict.text_overrides,
        phoneme_dict: dict.phoneme_dict,
        use_saved_dict: false,
      })
      const entry: LabSlot = {
        label: isClone ? (profiles.find((p) => `clone:${p.id}` === selectedVoice)?.name ?? selectedVoice) : (voices.find((v) => v.id === selectedVoice)?.name ?? selectedVoice),
        res,
        temp: temperature,
        topK,
        topP,
        rep,
        denoise,
        useRefCodes,
      }
      if (slot === 'A') {
        setSlotA(entry)
        setTargetSlot('B')
      } else {
        setSlotB(entry)
        setTargetSlot('A')
      }
      toastOk(`Đã tổng hợp Slot ${slot}`, `RTF ${res.rtf.toFixed(2)}× · seed ${res.seed_used}`)
    } catch (e) {
      toastError(e, 'Không tổng hợp thử được')
    } finally {
      setSynthBusy(false)
    }
  }

  const togglePlay = async (slot: 'A' | 'B', url: string) => {
    if (playingSlot === slot) {
      audioRef.current?.pause()
      setPlayingSlot(null)
      return
    }
    audioRef.current?.pause()
    const a = new Audio(url)
    audioRef.current = a
    a.onended = () => setPlayingSlot(null)
    try {
      await a.play()
      setPlayingSlot(slot)
    } catch (e) {
      setPlayingSlot(null)
      toastError(e, 'Không phát được audio')
    }
  }

  const swapSlots = () => {
    audioRef.current?.pause()
    setPlayingSlot(null)
    setSlotA(slotB)
    setSlotB(slotA)
  }

  const renderSlot = (slotKey: 'A' | 'B', data: LabSlot | null) => (
    <div className={`subcard flex flex-col gap-2.5 ${playingSlot === slotKey ? 'border-primary/60' : ''}`}>
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-bold">Slot {slotKey}{data ? ` · ${data.label}` : ''}</span>
        {data && (
          <button className="btn-primary btn-sm" type="button" onClick={() => togglePlay(slotKey, data.res.audio_url)}>
            {playingSlot === slotKey ? <><Square size={12} /> Dừng</> : <><Play size={12} /> Nghe</>}
          </button>
        )}
      </div>
      {data ? (
        <>
          <WaveformSvg peaks={data.res.peaks} active={playingSlot === slotKey} />
          <div className="flex flex-wrap gap-1.5 text-[11px]">
            <span className="tag tag-success">RTF {data.res.rtf.toFixed(2)}×</span>
            <span className="tag tag-muted">{data.res.duration_sec.toFixed(2)}s ({data.res.elapsed_ms} ms)</span>
            <span className="tag tag-muted">seed {data.res.seed_used}</span>
            <span className="tag tag-muted">{data.res.backend_used}</span>
            <span className="tag tag-muted">T={data.temp} · k={data.topK} · p={data.topP} · rep={data.rep}</span>
          </div>
        </>
      ) : (
        <div className="grid h-20 place-items-center text-xs text-fg-muted">Chưa có audio mẫu ở Slot {slotKey}</div>
      )}
    </div>
  )

  return (
    <div className="mx-auto max-w-[1440px] p-6">
      <PageHeader
        title="Voice Lab"
        subtitle="Soi phiên âm sea-g2p, tinh chỉnh sampling/seed, so sánh waveform A/B và chấm điểm benchmark clone (100% offline)"
        right={
          <div className="w-80 shrink-0">
            <Segmented
              ariaLabel="Chế độ Voice Lab"
              value={labTab}
              onChange={setLabTab}
              options={[
                { value: 'g2p', label: 'G2P & Sampling' },
                { value: 'benchmark', label: 'Clone Benchmark' },
              ]}
            />
          </div>
        }
      />

      <div hidden={labTab !== 'benchmark'}>
        <BenchmarkStudio voices={voices} profiles={allProfiles} />
      </div>

      <div hidden={labTab !== 'g2p'} className="grid gap-5 xl:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
        {/* LEFT: G2P Inspector & Dictionary */}
        <div className="flex flex-col gap-4">
          <Card title="1. G2P & Phoneme Inspector (sea-g2p)" icon={<FlaskConical size={14} />}>
            <div className="flex flex-col gap-3">
              <div className="flex flex-wrap gap-1.5">
                {SAMPLE_TEXTS.map((s) => (
                  <button key={s.label} type="button" className="chip" onClick={() => setText(s.text)}>{s.label}</button>
                ))}
              </div>
              <textarea
                className="input min-h-[96px] resize-y text-sm"
                value={text}
                onChange={(e) => setText(e.target.value)}
                placeholder="Nhập câu tiếng Việt / Anh cần soi phiên âm và tổng hợp thử…"
              />
              <div className="flex flex-wrap items-center gap-2">
                <button className="btn-primary btn-sm" type="button" onClick={inspect} disabled={g2pBusy || !text.trim()}>
                  {g2pBusy ? <Loader2 size={13} className="animate-spin" /> : <Sparkles size={13} />}
                  Soi phiên âm (G2P)
                </button>
                <label className="inline-flex cursor-pointer items-center gap-1.5 text-xs text-fg-muted">
                  <input type="checkbox" checked={mathMode} onChange={(e) => setMathMode(e.target.checked)} />
                  math_mode (công thức toán)
                </label>
                <button className="btn-ghost btn-sm ml-auto" type="button" onClick={() => setShowDict((v) => !v)}>
                  <BookMarked size={13} /> {showDict ? 'Ẩn từ điển' : `Từ điển cá nhân (${Object.keys(dict.text_overrides).length + Object.keys(dict.phoneme_dict).length})`}
                </button>
              </div>

              {showDict && (
                <div className="flex flex-col gap-2.5 border-t border-line pt-3">
                  <DictEditor
                    title="text_overrides (Đổi cách đọc trước khi phiên âm)"
                    hint="Ví dụ: BTC → ban tổ chức, TP.HCM → thành phố Hồ Chí Minh"
                    dict={dict.text_overrides}
                    onChange={(next) => setDict((d) => ({ ...d, text_overrides: next }))}
                  />
                  <DictEditor
                    title="phoneme_dict (Ép chuỗi IPA theo từ)"
                    hint="Ví dụ: GPU → dʒˈiː pˈiː jˈuː"
                    dict={dict.phoneme_dict}
                    onChange={(next) => setDict((d) => ({ ...d, phoneme_dict: next }))}
                  />
                  <div>
                    <button className="btn-primary btn-sm" type="button" onClick={saveDict} disabled={dictBusy}>
                      <Save size={13} /> Lưu từ điển cá nhân
                    </button>
                  </div>
                </div>
              )}

              {g2p && (
                <div className="flex flex-col gap-2.5 border-t border-line pt-3">
                  <div className="grid gap-2 md:grid-cols-2">
                    <div className="subcard">
                      <div className="mb-1 text-[11px] font-semibold text-fg-muted">Văn bản chuẩn hóa</div>
                      <div className="text-xs leading-relaxed">{g2p.normalized_text}</div>
                    </div>
                    <div className="subcard">
                      <div className="mb-1 text-[11px] font-semibold text-fg-muted">Phoneme (sea-g2p)</div>
                      <div className="font-mono text-xs leading-relaxed text-fg">{g2p.phonemes}</div>
                    </div>
                  </div>
                  {g2p.warnings.length > 0 && (
                    <Alert kind="warning">
                      {g2p.warnings.map((w, i) => <div key={i}>{w}</div>)}
                    </Alert>
                  )}
                  <div className="flex flex-wrap gap-1.5">
                    {g2p.tokens.map((t, i) => (
                      <div
                        key={`${t.word}-${i}`}
                        className={`rounded-[var(--radius-sm)] border px-2 py-1 text-[11px] ${
                          t.overridden
                            ? 'border-success/50 bg-success/10'
                            : t.warning
                              ? 'border-warning/60 bg-warning/10'
                              : 'border-line bg-surface-2'
                        }`}
                        title={t.warning ?? (t.overridden ? 'Đã override' : undefined)}
                      >
                        <div className="font-semibold">{t.word}</div>
                        <div className="font-mono text-[10px] text-fg-muted">{t.phoneme}</div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </Card>

          <Card
            title="3. So sánh Waveform A / B"
            icon={<ArrowLeftRight size={14} />}
            right={
              (slotA || slotB) ? (
                <button className="btn-ghost btn-sm" type="button" onClick={swapSlots}>
                  <ArrowLeftRight size={13} /> Hoán đổi A ↔ B
                </button>
              ) : undefined
            }
          >
            <div className="grid gap-3 md:grid-cols-2">
              {renderSlot('A', slotA)}
              {renderSlot('B', slotB)}
            </div>
          </Card>
        </div>

        {/* RIGHT: Voice & Sampling Controls */}
        <div className="flex flex-col gap-4">
          <Card title="2. Giọng đọc, Sampling & Seed" icon={<Sparkles size={14} />}>
            <div className="flex flex-col gap-3.5">
              <Field label="Giọng VieNeu v3 (Preset / Clone)">
                <select className="input" value={selectedVoice} onChange={(e) => setSelectedVoice(e.target.value)}>
                  {profiles.length > 0 && (
                    <optgroup label="Giọng clone VieNeu">
                      {profiles.map((p) => <option key={p.id} value={`clone:${p.id}`}>{p.name} (Clone)</option>)}
                    </optgroup>
                  )}
                  <optgroup label="25 giọng preset VieNeu v3">
                    {voices.map((v) => <option key={v.id} value={v.id}>{v.name} · {v.description ?? v.locale}</option>)}
                  </optgroup>
                </select>
              </Field>

              <Field label="Preset nhanh">
                <div className="flex flex-wrap gap-1.5">
                  {SAMPLING_PRESETS.map((p) => (
                    <button key={p.id} type="button" className="chip" onClick={() => applyPreset(p.id)}>{p.label}</button>
                  ))}
                </div>
              </Field>

              <Slider label="Temperature (độ sáng tạo)" value={temperature} min={0.1} max={1.5} step={0.05} format={(v) => v.toFixed(2)} onChange={setTemperature} />
              <Slider label="Top-K" value={topK} min={1} max={200} step={1} format={(v) => String(Math.round(v))} onChange={(v) => setTopK(Math.round(v))} />
              <Slider label="Top-P (nucleus)" value={topP} min={0.1} max={1.0} step={0.01} format={(v) => v.toFixed(2)} onChange={setTopP} />
              <Slider label="Repetition penalty" value={rep} min={1.0} max={2.0} step={0.05} format={(v) => v.toFixed(2)} onChange={setRep} />

              <Field label="Seed (để trống = ngẫu nhiên)">
                <div className="flex gap-2">
                  <input className="input flex-1 font-mono" type="number" min={0} max={2147483647} placeholder="vd: 42" value={seedInput} onChange={(e) => setSeedInput(e.target.value)} />
                  <button className="btn-ghost btn-sm" type="button" onClick={() => setSeedInput(String(Math.floor(Math.random() * 1000000)))} title="Sinh seed ngẫu nhiên">
                    <Dices size={14} /> Ngẫu nhiên
                  </button>
                </div>
              </Field>

              <div className="flex flex-wrap gap-4 text-xs text-fg-muted">
                <label className="inline-flex cursor-pointer items-center gap-1.5">
                  <input type="checkbox" checked={denoise} onChange={(e) => setDenoise(e.target.checked)} />
                  denoise (khử nhiễu ref)
                </label>
                <label className="inline-flex cursor-pointer items-center gap-1.5">
                  <input type="checkbox" checked={useRefCodes} onChange={(e) => setUseRefCodes(e.target.checked)} />
                  use_ref_codes (bám nhịp điệu)
                </label>
              </div>

              <Field label="Gán kết quả vào Slot">
                <Segmented
                  ariaLabel="Chọn slot đích"
                  value={targetSlot}
                  onChange={setTargetSlot}
                  options={[{ value: 'A', label: 'Slot A' }, { value: 'B', label: 'Slot B' }]}
                />
              </Field>

              <div className="flex gap-2">
                <button className="btn-primary flex-1 justify-center" type="button" disabled={synthBusy || !text.trim()} onClick={() => runSynth(targetSlot)}>
                  {synthBusy ? <Loader2 size={15} className="animate-spin" /> : <Play size={15} />}
                  {synthBusy ? 'Đang tổng hợp…' : `Tổng hợp thử vào Slot ${targetSlot}`}
                </button>
              </div>
              <p className="text-[11px] text-fg-muted">
                Mỗi lần chạy tự lưu tối đa 100 clip tạm (FIFO) trong <code>cache/lab/</code>. Cùng seed và backend cho kết quả tái lập ổn định để đối chiếu.
              </p>
            </div>
          </Card>
        </div>
      </div>
    </div>
  )
}
