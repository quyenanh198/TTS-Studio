import { useEffect, useRef, useState } from 'react'
import { Cpu, Download, Link2, Loader2, Mic, Mic2, Play, Plus, RefreshCw, Smile, Square, Trash2, Upload, Users } from 'lucide-react'
import { api, type CloneStatus, type EmotionSample, type F5Status, type Job, type VieneuStatus, type VoiceProfile, type YoutubeClipResult, type YoutubeStatus } from '../lib/api'
import { useJobs, selectJobsByKind } from '../store/jobs'
import { toastError, toastOk } from '../store/ui'
import { Alert, Card, EmptyState, Field, LangBadge, PageHeader, ProgressBar, Segmented, VoiceAvatar, fmtBytes } from '../components/ui'

const PREVIEW_LANGS: [string, string][] = [['vi', 'Việt'], ['en', 'English'], ['zh', 'Trung'], ['ja', 'Nhật'], ['ko', 'Hàn'], ['fr', 'Pháp'], ['de', 'Đức'], ['es', 'T. Ban Nha']]
const VIENEU_PREVIEW_LANGS: [string, string][] = [['vi', 'Tiếng Việt'], ['en', 'English']]
const EMOTIONS: [string, string][] = [['neutral', 'Kể chuyện'], ['sad', 'Buồn'], ['happy', 'Vui'], ['angry', 'Giận'], ['fear', 'Sợ / hồi hộp'], ['calm', 'Nhẹ nhàng']]
const emotionLabel = (id: string) => EMOTIONS.find(([e]) => e === id)?.[1] ?? id
/** Suggested lines to read when recording a sample — F5 needs the exact transcript of the clip. */
const SCRIPTS: Record<string, string> = {
  neutral: 'Xin chào, tôi là người kể chuyện của bạn. Hôm nay chúng ta sẽ cùng nhau bước vào một câu chuyện mới, và tôi hy vọng bạn sẽ thích nó.',
  sad: 'Tôi đứng lặng nhìn theo bóng người khuất dần cuối con đường, lòng nặng trĩu một nỗi buồn không tên.',
  happy: 'Tuyệt vời quá! Cuối cùng chúng ta cũng làm được rồi, tôi vui không thể tả nổi!',
  angry: 'Đủ rồi! Tôi không thể chịu đựng thêm một lời dối trá nào nữa, đừng nói thêm gì cả!',
  fear: 'Có tiếng bước chân sau lưng... tôi nín thở, tim đập thình thịch trong bóng tối.',
  calm: 'Nhẹ nhàng thôi, hít một hơi thật sâu, mọi chuyện rồi sẽ ổn cả, tôi hứa với bạn.',
}
type Engine = 'seedvc' | 'f5vi' | 'vieneu'

export default function ClonePage() {
  const [status, setStatus] = useState<CloneStatus | null>(null)
  const [f5, setF5] = useState<F5Status | null>(null)
  const [vieneu, setVieneu] = useState<VieneuStatus | null>(null)
  const [profiles, setProfiles] = useState<VoiceProfile[] | null>(null)
  const installJob = useJobs(selectJobsByKind('clone_install'))[0]
  const f5Job = useJobs(selectJobsByKind('f5_install'))[0]
  const vieneuJob = useJobs(selectJobsByKind('vieneu_install'))[0]
  const installing = !!installJob && (installJob.status === 'running' || installJob.status === 'queued')
  const f5Installing = !!f5Job && (f5Job.status === 'running' || f5Job.status === 'queued')
  const vieneuInstalling = !!vieneuJob && (vieneuJob.status === 'running' || vieneuJob.status === 'queued')

  const refresh = async () => {
    const [s, f, vn, p] = await Promise.all([
      api.cloneStatus(),
      api.f5Status().catch(() => null),
      api.vieneuStatus().catch(() => null),
      api.profiles(),
    ])
    setStatus(s)
    setF5(f)
    setVieneu(vn)
    setProfiles(p)
    window.dispatchEvent(new Event('profiles-changed')) // VoicePicker on the TTS page refreshes its clone list
  }
  useEffect(() => { refresh().catch((e) => toastError(e)) }, [])
  const prevInstall = useRef<string | undefined>(undefined)
  const prevF5 = useRef<string | undefined>(undefined)
  const prevVieneu = useRef<string | undefined>(undefined)
  useEffect(() => {
    if (prevInstall.current && prevInstall.current !== 'done' && installJob?.status === 'done') refresh().catch(() => undefined)
    prevInstall.current = installJob?.status
  }, [installJob?.status])
  useEffect(() => {
    if (prevF5.current && prevF5.current !== 'done' && f5Job?.status === 'done') refresh().catch(() => undefined)
    prevF5.current = f5Job?.status
  }, [f5Job?.status])
  useEffect(() => {
    if (prevVieneu.current && prevVieneu.current !== 'done' && vieneuJob?.status === 'done') refresh().catch(() => undefined)
    prevVieneu.current = vieneuJob?.status
  }, [vieneuJob?.status])

  return (
    <div className="mx-auto max-w-[1440px] p-6">
      <PageHeader title="Clone giọng" subtitle="Mẫu 10–25 giây cho mọi ngôn ngữ (Seed-VC), giọng Việt cảm xúc (F5-TTS Việt), hoặc clone nhanh 3–8 giây Việt–Anh 48 kHz (VieNeu-TTS v3 Turbo)" />
      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
        <div className="flex flex-col gap-4">
          <Card title="Engine 1 · Seed-VC (đa ngôn ngữ)" icon={<Cpu size={14} />}>
            {status ? (
              <>
                <Alert kind={status.installed ? (status.device === 'cuda' ? 'success' : 'warning') : 'warning'}>{status.message}</Alert>
                <div className="mt-2 text-xs text-fg-muted">
                  PyTorch: {status.torch.installed ? `${status.torch.version} · ${status.torch.cuda ? `CUDA (${status.torch.device_name})` : 'CPU'}` : 'chưa cài'} · Model Seed-VC: {status.models_ready ? 'đã tải' : 'tải khi dùng lần đầu (~1 GB)'}
                </div>
                {!status.installed && (
                  <button className="btn-primary mt-3" disabled={installing} onClick={() => api.installClone().catch((e) => toastError(e))}>
                    {installing ? <Loader2 size={15} className="animate-spin" /> : <Download size={15} />} Cài đặt Clone giọng (~2–3 GB)
                  </button>
                )}
                {installJob && installJob.status !== 'done' && <div className="mt-3"><ProgressBar value={installJob.progress} label={installJob.message} status={installJob.status} /></div>}
              </>
            ) : <div className="text-sm text-fg-muted">Đang kiểm tra…</div>}
            <div className="subcard mt-3 text-xs leading-relaxed text-fg-muted">
              <b className="text-fg">Cách hoạt động.</b> Văn bản → giọng Edge cùng ngôn ngữ &amp; giới tính → chuyển đổi chất giọng (voice conversion, zero-shot) → file cuối mang âm sắc của mẫu. Không phụ thuộc ngôn ngữ.
            </div>
          </Card>

          <Card title="Engine 2 · F5-TTS Việt (offline, có cảm xúc)" icon={<Smile size={14} />}>
            {f5 ? (
              <>
                <Alert kind={f5.installed && f5.models_ready ? (f5.device === 'cuda' ? 'success' : 'warning') : 'warning'}>{f5.message}</Alert>
                <div className="mt-2 text-xs text-fg-muted">
                  Model: {f5.models_ready ? 'đã tải' : 'chưa tải (~1.3 GB)'} · Thiết bị: {f5.device === 'cuda' ? `GPU (${f5.torch.device_name})` : 'CPU (chậm)'}
                </div>
                {!(f5.installed && f5.models_ready) && (
                  <button className="btn-primary mt-3" disabled={f5Installing} onClick={() => api.installF5().catch((e) => toastError(e))}>
                    {f5Installing ? <Loader2 size={15} className="animate-spin" /> : <Download size={15} />} Cài đặt F5-TTS Việt {f5.torch.installed ? '(~1.5 GB)' : '(kèm PyTorch, ~3–4 GB)'}
                  </button>
                )}
                {f5Job && f5Job.status !== 'done' && <div className="mt-3"><ProgressBar value={f5Job.progress} label={f5Job.message} status={f5Job.status} /></div>}
                <div className="subcard mt-3 text-xs leading-relaxed text-fg-muted">
                  <b className="text-fg">Cách hoạt động.</b> Đọc thẳng tiếng Việt bằng giọng của mẫu (zero-shot). Cảm xúc lấy từ chính mẫu tham chiếu: thêm mẫu <i>Buồn / Vui / Giận / Sợ / Nhẹ nhàng</i> cho profile, app tự chọn mẫu phù hợp cho từng câu theo ngữ cảnh.
                  <br /><b className="text-fg">Lưu ý.</b> {f5.license}
                </div>
              </>
            ) : <div className="text-sm text-fg-muted">Đang kiểm tra…</div>}
          </Card>

          <Card title="Engine 3 · VieNeu-TTS v3 Turbo (offline, 48 kHz, Việt–Anh)" icon={<Mic2 size={14} />}>
            {vieneu ? (
              <>
                <Alert kind={vieneu.installed && vieneu.models_ready ? 'success' : 'warning'}>{vieneu.message}</Alert>
                <div className="mt-2 text-xs text-fg-muted">
                  Model: {vieneu.models_ready ? 'đã tải' : 'chưa tải'} · Backend: <b>{vieneu.backend === 'pytorch' ? 'PyTorch (CUDA)' : `ONNX CPU (${vieneu.precision.toUpperCase()})`}</b>
                  {vieneu.nvidia.present && (
                    <> · GPU: {vieneu.nvidia.name ?? 'NVIDIA'}{vieneu.nvidia.cuda_driver ? ` (CUDA ${vieneu.nvidia.cuda_driver})` : ''}{vieneu.configured_backend === 'auto' && vieneu.recommended_backend === 'pytorch' ? ' → tự chọn PyTorch' : ''}</>
                  )}
                </div>
                {!(vieneu.installed && vieneu.models_ready) && (
                  <button className="btn-primary mt-3" disabled={vieneuInstalling} onClick={() => api.installVieneu().catch((e) => toastError(e))}>
                    {vieneuInstalling ? <Loader2 size={15} className="animate-spin" /> : <Download size={15} />} Cài đặt VieNeu-TTS v3 Turbo ({vieneu.recommended_backend === 'pytorch' && !vieneu.torch.cuda ? '~2.5–3 GB' : '~600–900 MB'})
                  </button>
                )}
                {vieneuJob && vieneuJob.status !== 'done' && <div className="mt-3"><ProgressBar value={vieneuJob.progress} label={vieneuJob.message} status={vieneuJob.status} /></div>}
                <div className="subcard mt-3 text-xs leading-relaxed text-fg-muted">
                  <b className="text-fg">Cách hoạt động.</b> Clone tức thì từ clip 3–8 giây, tự khử nhiễu, không cần lời thoại mẫu hay Whisper. Đồng thời mở khóa 25 giọng preset Việt offline (48 kHz) trong trang Tạo giọng nói.
                  <br /><b className="text-fg">Lưu ý.</b> {vieneu.license}
                </div>
              </>
            ) : <div className="text-sm text-fg-muted">Đang kiểm tra…</div>}
          </Card>

          <NewProfile onCreated={() => refresh()} />
        </div>

        <div className="flex flex-col gap-3">
          <div className="flex items-center gap-2 text-[15px] font-bold tracking-tight"><Users size={16} className="text-secondary-fg" /> Voice profiles {profiles && <span className="tag tag-muted">{profiles.length}</span>}</div>
          {profiles === null && <div className="card"><div className="skeleton h-4 w-40" /></div>}
          {profiles && profiles.length === 0 && (
            <EmptyState icon={<Mic2 size={20} />} title="Chưa có giọng clone" hint='Tạo profile ở bên trái, sau đó chọn "Giọng clone" trong trang Tạo giọng nói.' />
          )}
          {profiles?.map((p) => (
            <ProfileCard
              key={p.id}
              p={p}
              installed={
                p.engine === 'f5vi'
                  ? !!(f5?.installed && f5?.models_ready)
                  : p.engine === 'vieneu'
                    ? !!(vieneu?.installed && vieneu?.models_ready)
                    : !!status?.installed
              }
              onChanged={() => refresh()}
            />
          ))}
        </div>
      </div>
    </div>
  )
}

/** Shared mic recorder + file picker (used for the profile reference and for emotion samples). */
function useAudioInput(maxSecs: number) {
  const [file, setFile] = useState<File | null>(null)
  const [recording, setRecording] = useState(false)
  const [secs, setSecs] = useState(0)
  const recRef = useRef<MediaRecorder | null>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const chunksRef = useRef<Blob[]>([])
  const timerRef = useRef<number | null>(null)

  useEffect(() => () => {
    if (recRef.current && recRef.current.state !== 'inactive') recRef.current.stop()
    streamRef.current?.getTracks().forEach((t) => t.stop())
    if (timerRef.current) window.clearInterval(timerRef.current)
  }, [])

  const startRec = async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } })
      streamRef.current = stream
      const rec = new MediaRecorder(stream)
      chunksRef.current = []
      rec.ondataavailable = (e) => { if (e.data.size) chunksRef.current.push(e.data) }
      rec.onstop = () => {
        const blob = new Blob(chunksRef.current, { type: rec.mimeType || 'audio/webm' })
        setFile(new File([blob], `ghi-am.${(rec.mimeType || 'audio/webm').includes('ogg') ? 'ogg' : 'webm'}`, { type: blob.type }))
        stream.getTracks().forEach((t) => t.stop())
        streamRef.current = null
      }
      rec.start()
      recRef.current = rec
      setRecording(true)
      setSecs(0)
      timerRef.current = window.setInterval(() => setSecs((s) => s + 1), 1000)
    } catch (e) { toastError(e, 'Không truy cập được micro') }
  }
  const stopRec = () => { recRef.current?.stop(); setRecording(false); if (timerRef.current) window.clearInterval(timerRef.current) }
  useEffect(() => { if (recording && secs >= maxSecs) stopRec() }, [secs, recording]) // eslint-disable-line react-hooks/exhaustive-deps
  return { file, setFile, recording, secs, startRec, stopRec }
}

function AudioInput({ a, maxSecs, disabled }: { a: ReturnType<typeof useAudioInput>; maxSecs: number; disabled?: boolean }) {
  const fileRef = useRef<HTMLInputElement>(null)
  return (
    <div className="flex flex-wrap items-center gap-2">
      <button className="btn-outline" onClick={() => fileRef.current?.click()} disabled={a.recording || disabled}><Upload size={15} /> Tải file</button>
      <input ref={fileRef} type="file" accept="audio/*,video/*" className="hidden" onChange={(e) => a.setFile(e.target.files?.[0] ?? null)} />
      {!a.recording
        ? <button className="btn-outline" onClick={a.startRec} disabled={disabled}><Mic size={15} /> Ghi âm</button>
        : <button className="btn-danger" onClick={a.stopRec}><Square size={14} /> Dừng ({a.secs}s / {maxSecs}s)</button>}
      {a.file && <span className="truncate text-xs text-fg-muted">{a.file.name} · {fmtBytes(a.file.size)}</span>}
    </div>
  )
}

function formatMmSs(totalSec: number): string {
  const s = Math.max(0, Math.floor(totalSec))
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  const sec = s % 60
  if (h > 0) return `${h}:${String(m).padStart(2, '0')}:${String(sec).padStart(2, '0')}`
  return `${m}:${String(sec).padStart(2, '0')}`
}

function extractStartFromYoutubeUrl(raw: string): string | null {
  try {
    const u = new URL(raw.trim())
    const t = u.searchParams.get('t') || u.searchParams.get('start')
    if (!t) return null
    if (/^\d+(?:\.\d+)?$/.test(t)) return formatMmSs(Number(t))
    const m = /^(?:(\d+)h)?(?:(\d+)m)?(?:(\d+(?:\.\d+)?)s)?$/i.exec(t)
    if (!m || (!m[1] && !m[2] && !m[3])) return null
    const secs = Number(m[1] || 0) * 3600 + Number(m[2] || 0) * 60 + Number(m[3] || 0)
    return formatMmSs(secs)
  } catch {
    return null
  }
}

function NewProfile({ onCreated }: { onCreated: () => void }) {
  const [name, setName] = useState('')
  const [gender, setGender] = useState<'female' | 'male'>('female')
  const [language, setLanguage] = useState('vi')
  const [engine, setEngine] = useState<Engine>('seedvc')
  const [refText, setRefText] = useState('')
  const [busy, setBusy] = useState(false)
  const audio = useAudioInput(25)
  const file = audio.file

  const [source, setSource] = useState<'upload' | 'youtube'>('upload')
  const [offlineOnly, setOfflineOnly] = useState(false)
  const [ytStatus, setYtStatus] = useState<YoutubeStatus | null>(null)
  const [ytUrl, setYtUrl] = useState('')
  const [ytStart, setYtStart] = useState('0:00')
  const [ytDur, setYtDur] = useState(15)
  const [ytDurTouched, setYtDurTouched] = useState(false)
  const [ytSeparate, setYtSeparate] = useState(false)
  const [ytClip, setYtClip] = useState<YoutubeClipResult | null>(null)
  const [ytPlaying, setYtPlaying] = useState(false)
  const ytAudioRef = useRef<HTMLAudioElement | null>(null)

  const ytInstallJob = useJobs(selectJobsByKind('ytdlp_install'))[0]
  const ytExtractJob = useJobs(selectJobsByKind('youtube_extract'))[0]
  const ytInstalling = !!ytInstallJob && (ytInstallJob.status === 'running' || ytInstallJob.status === 'queued')
  const ytExtracting = !!ytExtractJob && (ytExtractJob.status === 'running' || ytExtractJob.status === 'queued')

  const refreshYt = () => { api.youtubeStatus().then(setYtStatus).catch(() => undefined) }
  useEffect(() => {
    const syncOffline = () => {
      api.settings().then((s) => {
        const off = !!s.offline_only
        setOfflineOnly(off)
        if (off) setSource('upload')
      }).catch(() => undefined)
    }
    refreshYt()
    syncOffline()
    window.addEventListener('settings-changed', syncOffline)
    return () => window.removeEventListener('settings-changed', syncOffline)
  }, [])
  useEffect(() => () => { ytAudioRef.current?.pause(); ytAudioRef.current = null }, [])

  const prevYtInstall = useRef<string | undefined>(undefined)
  useEffect(() => {
    if (prevYtInstall.current && prevYtInstall.current !== 'done' && ytInstallJob?.status === 'done') {
      refreshYt()
      toastOk('yt-dlp sẵn sàng')
    }
    prevYtInstall.current = ytInstallJob?.status
  }, [ytInstallJob?.status])

  const prevYtExtractId = useRef<string | undefined>(undefined)
  const prevYtExtractStatus = useRef<string | undefined>(undefined)
  useEffect(() => {
    const id = ytExtractJob?.id
    const st = ytExtractJob?.status
    if (
      id &&
      st === 'done' &&
      ytExtractJob?.result &&
      (prevYtExtractId.current !== id || prevYtExtractStatus.current !== 'done')
    ) {
      const clip = ytExtractJob.result as YoutubeClipResult
      ytAudioRef.current?.pause()
      setYtPlaying(false)
      setYtClip(clip)
      toastOk('Đã lấy đoạn mẫu từ YouTube', `${clip.duration.toFixed(1)}s`)
    }
    prevYtExtractId.current = id
    prevYtExtractStatus.current = st
  }, [ytExtractJob?.id, ytExtractJob?.status, ytExtractJob?.result])

  const changeEngine = (next: Engine) => {
    setEngine(next)
    if (!ytDurTouched) {
      setYtDur(next === 'vieneu' ? 8 : next === 'f5vi' ? 10 : 15)
    }
  }

  const onYtUrlChange = (val: string) => {
    setYtUrl(val)
    setYtClip(null)
    ytAudioRef.current?.pause()
    setYtPlaying(false)
    const parsedStart = extractStartFromYoutubeUrl(val)
    if (parsedStart !== null) setYtStart(parsedStart)
  }

  const toggleYtPreview = async () => {
    if (!ytClip) return
    if (ytPlaying) {
      ytAudioRef.current?.pause()
      setYtPlaying(false)
      return
    }
    ytAudioRef.current?.pause()
    const a = new Audio(ytClip.url)
    ytAudioRef.current = a
    a.onended = () => setYtPlaying(false)
    try {
      await a.play()
      setYtPlaying(true)
    } catch (e) {
      setYtPlaying(false)
      toastError(e, 'Không phát được đoạn mẫu')
    }
  }

  const extractYt = async () => {
    if (!ytUrl.trim() || ytExtracting) return
    setYtClip(null)
    ytAudioRef.current?.pause()
    setYtPlaying(false)
    try {
      await api.extractYoutube({
        url: ytUrl.trim(),
        start: ytStart.trim() || '0:00',
        duration: ytDur,
        separate_vocals: ytSeparate,
      })
    } catch (e) {
      toastError(e, 'Không lấy được đoạn mẫu YouTube')
    }
  }

  const hasSample = source === 'youtube' ? !!ytClip : !!file

  const submit = async () => {
    if (!hasSample || !name.trim()) return
    setBusy(true)
    try {
      const fd = new FormData()
      const langOut = engine === 'f5vi' ? 'vi' : engine === 'vieneu' && language !== 'en' ? 'vi' : language
      fd.append('name', name.trim()); fd.append('gender', gender); fd.append('language', langOut)
      fd.append('engine', engine); fd.append('ref_text', engine === 'f5vi' ? refText.trim() : '')
      if (source === 'youtube' && ytClip) {
        fd.append('youtube_clip_id', ytClip.clip_id)
      } else if (file) {
        fd.append('file', file)
      }
      await api.createProfile(fd)
      toastOk('Đã tạo voice profile', name.trim())
      ytAudioRef.current?.pause()
      setYtPlaying(false)
      setName(''); audio.setFile(null); setRefText(''); setYtClip(null); setYtUrl(''); onCreated()
    } catch (e) { toastError(e, 'Không tạo được profile') } finally { setBusy(false) }
  }

  return (
    <Card title="Tạo voice profile" icon={<Plus size={14} />}>
      <div className="grid gap-3.5">
        <Field label="Engine">
          <Segmented
            ariaLabel="Engine"
            value={engine}
            onChange={changeEngine}
            options={[
              { value: 'seedvc', label: 'Seed-VC · đa ngôn ngữ' },
              { value: 'f5vi', label: 'F5-TTS Việt · cảm xúc' },
              { value: 'vieneu', label: 'VieNeu v3 · offline' },
            ]}
          />
        </Field>
        <Field label="Tên giọng"><input className="input" placeholder="vd: Giọng của tôi" value={name} onChange={(e) => setName(e.target.value)} /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Giới tính">
            <Segmented ariaLabel="Giới tính" value={gender} onChange={setGender} options={[{ value: 'female', label: 'Nữ' }, { value: 'male', label: 'Nam' }]} />
          </Field>
          <Field label="Ngôn ngữ chính">
            {engine === 'f5vi'
              ? <div className="input flex items-center text-fg-muted">Tiếng Việt</div>
              : engine === 'vieneu'
                ? <select className="input" value={language === 'en' ? 'en' : 'vi'} onChange={(e) => setLanguage(e.target.value)} aria-label="Ngôn ngữ chính">{VIENEU_PREVIEW_LANGS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
                : <select className="input" value={language} onChange={(e) => setLanguage(e.target.value)} aria-label="Ngôn ngữ chính">{PREVIEW_LANGS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>}
          </Field>
        </div>
        <Field
          label={engine === 'f5vi' ? 'Mẫu giọng kể chuyện (3–12 giây)' : engine === 'vieneu' ? 'Mẫu giọng (3–8 giây)' : 'Mẫu giọng (10–25 giây)'}
          help={
            source === 'youtube'
              ? 'Dán link từ nút Share YouTube (tự điền mốc thời gian ?t=). Chỉ dùng cho video của bạn hoặc nguồn có phép sử dụng.'
              : engine === 'f5vi'
                ? 'Nói tiếng Việt rõ ràng, giọng trung tính. Mẫu dài sẽ tự cắt còn 12 giây.'
                : engine === 'vieneu'
                  ? 'Chỉ cần 3–8 giây nói rõ, không cần nhập lời thoại mẫu — tự động khử nhiễu.'
                  : 'Một người nói, không nhạc nền. File dài sẽ tự cắt còn 25 giây đầu.'
          }
        >
          <div className="mb-2.5">
            <Segmented
              ariaLabel="Nguồn mẫu giọng"
              value={offlineOnly ? 'upload' : source}
              onChange={(v) => { if (!offlineOnly || v === 'upload') setSource(v) }}
              options={[
                { value: 'upload', label: 'Tải file / Ghi âm' },
                { value: 'youtube', label: offlineOnly ? 'Link YouTube (Offline)' : 'Link YouTube' },
              ]}
            />
          </div>
          {offlineOnly && (
            <div className="mb-2.5">
              <Alert kind="info">Đang bật chế độ <b>Offline-only</b> — lấy mẫu từ Link YouTube tạm khóa. Tắt trong Cài đặt nếu cần.</Alert>
            </div>
          )}

          {(offlineOnly || source === 'upload') ? (
            <>
              {engine === 'f5vi' && (
                <div className="subcard mb-2 text-xs leading-relaxed">
                  <span className="text-fg-muted">Bấm Ghi âm và đọc câu này:</span>
                  <div className="mt-1 font-medium text-fg">“{SCRIPTS.neutral}”</div>
                  <button className="chip mt-1.5" onClick={() => setRefText(SCRIPTS.neutral)}>Dùng câu này làm lời thoại</button>
                </div>
              )}
              <AudioInput a={audio} maxSecs={engine === 'f5vi' ? 12 : engine === 'vieneu' ? 10 : 25} />
            </>
          ) : (
            <div className="subcard flex flex-col gap-2.5">
              {ytStatus && !ytStatus.installed && (
                <Alert kind="warning">
                  <div className="flex flex-col gap-2">
                    <span>{ytStatus.message}</span>
                    <div>
                      <button className="btn-primary btn-sm" disabled={ytInstalling} onClick={() => api.installYtdlp().catch((e) => toastError(e))}>
                        {ytInstalling ? <Loader2 size={13} className="animate-spin" /> : <Download size={13} />} Cài đặt yt-dlp (~3 MB)
                      </button>
                    </div>
                  </div>
                </Alert>
              )}
              {ytInstallJob && ytInstallJob.status !== 'done' && (
                <ProgressBar value={ytInstallJob.progress} label={ytInstallJob.message} status={ytInstallJob.status} />
              )}
              <input
                className="input"
                type="url"
                placeholder="Dán link Share YouTube (vd: https://youtu.be/...?t=30)"
                aria-label="Link YouTube"
                value={ytUrl}
                onChange={(e) => onYtUrlChange(e.target.value)}
              />
              <div className="grid grid-cols-2 gap-2.5">
                <Field label="Bắt đầu (mm:ss hoặc giây)">
                  <input className="input" value={ytStart} onChange={(e) => setYtStart(e.target.value)} placeholder="0:00" aria-label="Mốc bắt đầu" />
                </Field>
                <Field label="Độ dài (3–30 giây)">
                  <input
                    className="input"
                    type="number"
                    min={3}
                    max={30}
                    step={1}
                    value={ytDur}
                    aria-label="Độ dài mẫu"
                    onChange={(e) => { setYtDurTouched(true); setYtDur(Number(e.target.value)) }}
                  />
                </Field>
              </div>
              <label className={`flex items-center gap-2 text-xs ${ytStatus?.demucs ? '' : 'text-fg-muted'}`} title={ytStatus?.demucs ? '' : 'Cần cài demucs'}>
                <input type="checkbox" checked={ytSeparate} disabled={!ytStatus?.demucs} onChange={(e) => setYtSeparate(e.target.checked)} />
                Tách nhạc nền (demucs)
                {ytStatus && !ytStatus.demucs && <span className="tag tag-muted">chưa cài demucs</span>}
              </label>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  className="btn-outline"
                  disabled={!ytUrl.trim() || ytExtracting || !ytStatus?.installed}
                  onClick={extractYt}
                >
                  {ytExtracting ? <Loader2 size={14} className="animate-spin" /> : <Link2 size={14} />} Lấy đoạn mẫu
                </button>
                {ytStatus?.installed && (
                  <button
                    className="btn-ghost btn-sm"
                    disabled={ytInstalling}
                    onClick={() => api.installYtdlp().catch((e) => toastError(e))}
                    title={ytStatus.version ? `yt-dlp ${ytStatus.version}` : 'Cập nhật yt-dlp'}
                  >
                    <RefreshCw size={12} className={ytInstalling ? 'animate-spin' : ''} /> Cập nhật yt-dlp
                  </button>
                )}
              </div>
              {ytExtractJob && (ytExtractJob.status === 'running' || ytExtractJob.status === 'queued') && (
                <ProgressBar value={ytExtractJob.progress} label={ytExtractJob.message} status={ytExtractJob.status} />
              )}
              {ytExtractJob && ytExtractJob.status === 'error' && (
                <Alert kind="danger">{ytExtractJob.message || ytExtractJob.error}</Alert>
              )}
              {ytClip && (
                <div className="flex flex-wrap items-center gap-2 rounded-[var(--radius-md)] border border-line bg-surface p-2.5 text-xs">
                  <button className="chip chip-primary" onClick={toggleYtPreview} aria-pressed={ytPlaying}>
                    {ytPlaying ? <Square size={11} /> : <Play size={11} />} {ytPlaying ? 'Dừng' : 'Nghe thử'}
                  </button>
                  <span className="min-w-0 flex-1 truncate font-medium text-fg" title={ytClip.title || ytClip.video_id}>
                    {ytClip.title || ytClip.video_id}
                  </span>
                  <span className="text-fg-muted tabular-nums">{ytClip.duration.toFixed(1)}s</span>
                  {!name.trim() && ytClip.title && (
                    <button className="chip" onClick={() => setName(ytClip.title.slice(0, 40))}>Dùng tên video</button>
                  )}
                </div>
              )}
            </div>
          )}
        </Field>
        {engine === 'f5vi' && (
          <Field label="Lời thoại trong mẫu (nên nhập chính xác)" help="F5-TTS cần đúng lời của đoạn ghi âm. Nếu tải file hoặc lấy clip YouTube, hãy gõ lại lời; để trống thì app tự nhận dạng bằng Whisper (tải ~460 MB lần đầu, có thể sai vài từ).">
            <textarea className="input min-h-[64px]" placeholder="vd: xin chào, hôm nay tôi sẽ kể cho các bạn nghe một câu chuyện." value={refText} onChange={(e) => setRefText(e.target.value)} />
          </Field>
        )}
        <button className="btn-primary" onClick={submit} disabled={busy || !hasSample || !name.trim()}>
          {busy ? <Loader2 size={15} className="animate-spin" /> : <Plus size={15} />} Tạo profile
        </button>
      </div>
    </Card>
  )
}

function ProfileCard({ p, installed, onChanged }: { p: VoiceProfile; installed: boolean; onChanged: () => void }) {
  const previews = useJobs(selectJobsByKind('clone_preview')).filter((j) => j.params?.profile === p.id)
  const [playing, setPlaying] = useState<string | null>(null)
  const audioRef = useRef<HTMLAudioElement | null>(null)
  const isF5 = p.engine === 'f5vi'
  const isVieneu = p.engine === 'vieneu'
  const jobFor = (key: string): Job | undefined => previews.find((j) => j.params?.lang === key)

  useEffect(() => () => { audioRef.current?.pause(); audioRef.current = null }, [])
  const play = async (url: string, key: string) => {
    audioRef.current?.pause()
    if (playing === key) { setPlaying(null); return }
    const a = new Audio(url)
    audioRef.current = a
    a.onended = () => setPlaying(null)
    try {
      await a.play()
      setPlaying(key)
    } catch (e) {
      setPlaying(null)
      toastError(e, 'Không phát được audio')
    }
  }
  const preview = async (key: string) => {
    const j = jobFor(key)
    if (j?.status === 'done' && j.result) return play((j.result as { url: string }).url, key)
    try {
      if (isF5) await api.previewProfile(p.id, 'vi', key.replace(/^emo:/, ''))
      else await api.previewProfile(p.id, key)
    } catch (e) { toastError(e) }
  }
  const remove = async () => {
    if (!confirm(`Xóa voice profile "${p.name}"?`)) return
    try { await api.deleteProfile(p.id); toastOk('Đã xóa profile', p.name); onChanged() } catch (e) { toastError(e) }
  }

  const chips: [string, string][] = isF5 ? EMOTIONS.map(([e, l]) => [`emo:${e}`, l]) : isVieneu ? VIENEU_PREVIEW_LANGS : PREVIEW_LANGS
  const have = new Set((p.samples ?? []).map((s) => s.emotion))

  return (
    <div className="card">
      <div className="flex items-start gap-3">
        <VoiceAvatar gender={p.gender} provider="clone" name={p.name} size={40} />
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <span className="truncate font-semibold">{p.name}</span>
            <span className="tag tag-muted">{p.gender === 'female' ? 'Nữ' : 'Nam'}</span>
            <LangBadge lang={p.language} />
            <span className={`tag ${isF5 || isVieneu ? 'tag-primary' : 'tag-muted'}`}>{isF5 ? 'F5-TTS Việt' : isVieneu ? 'VieNeu v3' : 'Seed-VC'}</span>
            <button className="chip ml-auto" onClick={() => play(`/api/system/file?path=${encodeURIComponent(p.ref_path)}`, 'ref')} aria-pressed={playing === 'ref'}>
              {playing === 'ref' ? <Square size={12} /> : <Play size={12} />} Mẫu gốc
            </button>
            <button className="btn-icon btn-icon-sm hover:text-danger" aria-label={`Xóa ${p.name}`} onClick={remove}><Trash2 size={15} /></button>
          </div>
          <div className="mt-0.5 font-mono text-[11px] text-fg-subtle">clone:{p.id} · {new Date(p.created_at).toLocaleString('vi-VN')}</div>
          <div className="mt-2.5 flex flex-wrap gap-1.5" role="group" aria-label={isF5 ? 'Nghe thử theo cảm xúc' : 'Nghe thử theo ngôn ngữ'}>
            {chips.map(([key, label]) => {
              const j = jobFor(key)
              const busy = !!j && (j.status === 'running' || j.status === 'queued')
              const done = j?.status === 'done'
              const emo = key.replace(/^emo:/, '')
              const fallback = isF5 && !have.has(emo)
              return (
                <button key={key} className={`chip ${done ? 'chip-primary' : ''}`} disabled={!installed || busy}
                  title={!installed ? 'Cần cài engine' : fallback ? `Chưa có mẫu "${label}" — sẽ dùng mẫu kể chuyện` : `Nghe thử ${label}`}
                  aria-pressed={playing === key} onClick={() => preview(key)}>
                  {busy ? <Loader2 size={12} className="animate-spin" /> : playing === key ? <Square size={12} /> : <Play size={12} />}
                  {label}{fallback && <span className="text-fg-subtle">*</span>}
                </button>
              )
            })}
          </div>
          {previews.filter((j) => j.status === 'running').map((j) => <div key={j.id} className="mt-2"><ProgressBar value={j.progress} label={j.message} status={j.status} /></div>)}
          {previews.filter((j) => j.status === 'error').slice(0, 1).map((j) => <div key={j.id} className="mt-2"><Alert kind="danger">{j.message}</Alert></div>)}
          {isF5 && <SampleManager p={p} onChanged={onChanged} onPlay={play} playing={playing} />}
        </div>
      </div>
    </div>
  )
}

function SampleManager({ p, onChanged, onPlay, playing }: { p: VoiceProfile; onChanged: () => void; onPlay: (url: string, key: string) => void; playing: string | null }) {
  const [open, setOpen] = useState(false)
  const [emotion, setEmotion] = useState('sad')
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const audio = useAudioInput(12)
  const samples: EmotionSample[] = p.samples ?? []

  const add = async () => {
    if (!audio.file) return
    setBusy(true)
    try {
      const fd = new FormData()
      fd.append('emotion', emotion); fd.append('text', text.trim()); fd.append('file', audio.file)
      await api.addSample(p.id, fd)
      toastOk('Đã thêm mẫu cảm xúc', emotionLabel(emotion))
      audio.setFile(null); setText(''); onChanged()
    } catch (e) { toastError(e, 'Không thêm được mẫu') } finally { setBusy(false) }
  }
  const remove = async (emo: string) => {
    try { await api.deleteSample(p.id, emo); onChanged() } catch (e) { toastError(e) }
  }

  return (
    <div className="subcard mt-3">
      <div className="flex items-center gap-2 text-xs font-semibold"><Smile size={13} className="text-secondary-fg" /> Bộ mẫu cảm xúc <span className="tag tag-muted">{samples.length}/{EMOTIONS.length}</span>
        <button className="chip ml-auto" onClick={() => setOpen((o) => !o)} aria-expanded={open}><Plus size={12} /> Thêm mẫu</button>
      </div>
      {samples.length > 0 && (
        <ul className="mt-2 grid gap-1">
          {samples.map((s) => (
            <li key={s.emotion} className="flex items-center gap-2 text-xs">
              <button className="chip" onClick={() => onPlay(`/api/system/file?path=${encodeURIComponent(s.wav)}`, `s:${s.emotion}`)} aria-pressed={playing === `s:${s.emotion}`}>
                {playing === `s:${s.emotion}` ? <Square size={11} /> : <Play size={11} />} {emotionLabel(s.emotion)}
              </button>
              <span className="text-fg-subtle">{s.duration.toFixed(1)}s</span>
              <span className="min-w-0 flex-1 truncate text-fg-muted" title={s.text}>“{s.text}”</span>
              {s.emotion !== 'neutral' && <button className="btn-icon btn-icon-sm hover:text-danger" aria-label={`Xóa mẫu ${emotionLabel(s.emotion)}`} onClick={() => remove(s.emotion)}><Trash2 size={13} /></button>}
            </li>
          ))}
        </ul>
      )}
      {open && (
        <div className="mt-3 grid gap-2.5">
          <Field label="Cảm xúc">
            <select className="input" value={emotion} onChange={(e) => setEmotion(e.target.value)} aria-label="Cảm xúc">{EMOTIONS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
          </Field>
          <Field label="Mẫu 3–12 giây" help="Đọc đúng cảm xúc đó (buồn thì chậm, trầm; giận thì gằn, mạnh…). Câu ngắn, rõ, không nhạc nền.">
            <div className="subcard mb-2 text-xs leading-relaxed">
              <span className="text-fg-muted">Gợi ý câu để đọc ({emotionLabel(emotion)}):</span>
              <div className="mt-1 font-medium text-fg">“{SCRIPTS[emotion]}”</div>
              <button className="chip mt-1.5" onClick={() => setText(SCRIPTS[emotion])}>Dùng câu này làm lời thoại</button>
            </div>
            <AudioInput a={audio} maxSecs={12} />
          </Field>
          <Field label="Lời thoại trong mẫu (nên nhập chính xác)" help="Để trống thì app tự nhận dạng bằng Whisper.">
            <input className="input" value={text} onChange={(e) => setText(e.target.value)} placeholder="vd: sao lại thế này, tôi không tin nổi nữa..." />
          </Field>
          <div className="flex gap-2">
            <button className="btn-primary" onClick={add} disabled={busy || !audio.file}>{busy ? <Loader2 size={15} className="animate-spin" /> : <Plus size={15} />} Lưu mẫu</button>
            <button className="btn-outline" onClick={() => setOpen(false)}>Đóng</button>
          </div>
        </div>
      )}
    </div>
  )
}
