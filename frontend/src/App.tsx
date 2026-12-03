import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from './api'
import { ChatPanel } from './components/ChatPanel'
import { ConfirmScreen } from './components/ConfirmScreen'
import { Header } from './components/Header'
import { MatchHeader } from './components/MatchHeader'
import { PhotoPanel } from './components/PhotoPanel'
import { StartScreen } from './components/StartScreen'
import type { Draft, InLine, Lang, Meta, Persona, View } from './types'

const IDLE_MS = 90_000
const ACTIVE = new Set(['CONFIDENCE', 'LOCATE', 'EXPLAIN', 'CONFLICT', 'FIX', 'FINISH', 'TWIN'])

export default function App() {
  const [meta, setMeta] = useState<Meta | null>(null)
  const [persona, setPersona] = useState<Persona>('bhai')
  const [lang, setLang] = useState<Lang>('hi')
  const [draft, setDraft] = useState<Draft | null>(null)
  const [view, setView] = useState<View | null>(null)
  const [busy, setBusy] = useState(false)
  const [starting, setStarting] = useState(false)
  const [error, setError] = useState('')
  const [confirmErrors, setConfirmErrors] = useState<Record<string, string>>({})

  useEffect(() => {
    api.meta().then(setMeta).catch(() => setError('Backend not reachable. Start it with: uvicorn server:app --port 8000'))
  }, [])

  const send = useCallback(async (type: string, payload: Record<string, unknown> = {}) => {
    if (!view) return
    setBusy(true)
    setError('')
    try {
      const v = await api.event(view.id, type, payload)
      setView(v)
      setLang(v.lang)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }, [view])

  // 90 s idle -> +1 struggle (the tutor nudges)
  const sendRef = useRef(send)
  useEffect(() => {
    sendRef.current = send
  }, [send])
  useEffect(() => {
    if (!view || !ACTIVE.has(view.state)) return
    const t = setTimeout(() => sendRef.current('idle'), IDLE_MS)
    return () => clearTimeout(t)
  }, [view])

  async function confirm(lines: InLine[], mode: string, d: Draft | null = draft) {
    if (!d) return
    setBusy(true)
    setError('')
    try {
      const s = await api.createSession({ lines, persona, lang, image_id: d.image_id, source: d.source })
      const v = await api.event(s.id, 'confirm', { lines: lines.map((l) => l.latex), mode })
      if (v.state === 'CONFIRM') setConfirmErrors(v.parse_errors)
      else {
        setConfirmErrors({})
        setView(v)
      }
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  // Photo or sample: if every line reads cleanly, skip the check screen and start tutoring.
  // The check screen only appears when a line needs fixing (or the student is typing).
  async function openDraft(d: Draft) {
    setConfirmErrors({})
    setDraft(d)
    const filled = d.lines.filter((l) => l.latex.trim())
    if (d.source === 'typed' || filled.length < 2) return
    setStarting(true)
    try {
      const r = await api.parse(filled.map((l) => l.latex))
      if (r.lines.every((c) => c.ok || c.kind === 'text')) await confirm(filled, 'auto', d)
    } catch {
      /* stay on the check screen */
    } finally {
      setStarting(false)
    }
  }

  function changePersona(p: Persona) {
    setPersona(p)
    const l = meta?.personas[p]?.default_lang ?? (p === 'bhai' ? 'hi' : 'en')
    setLang(l)
    if (view) send('set_persona', { persona: p, lang: l })
  }
  function changeLang(l: Lang) {
    setLang(l)
    if (view) send('set_lang', { lang: l })
  }
  function home() {
    setView(null)
    setDraft(null)
    setConfirmErrors({})
  }

  return (
    <div className={`app persona-${persona}`}>
      <Header meta={meta} persona={view?.persona ?? persona} lang={view?.lang ?? lang} onPersona={changePersona} onLang={changeLang} onHome={home} />
      {error && <div className="banner error" role="alert">{error}<button className="link" onClick={() => setError('')}>dismiss</button></div>}

      {!draft && !view && <StartScreen gemini={!!meta?.gemini} onDraft={openDraft} />}

      {draft && !view && starting && (
        <main className="start"><div className="card loading"><span className="spinner" />Checking your lines…</div></main>
      )}

      {draft && !view && !starting && (
        <ConfirmScreen draft={draft} busy={busy} serverErrors={confirmErrors} onBack={() => setDraft(null)} onConfirm={confirm} />
      )}

      {view && (
        <main className="tutor-layout">
          <MatchHeader view={view} />
          <PhotoPanel lines={view.lines} imageId={view.image_id} size={view.image_size}
            locate={view.state === 'LOCATE'} canTest={view.ui.kind === 'locate' && view.ui.can_test} busy={busy}
            onTest={(i) => send('test_line', { index: i })} onPick={(i) => send('pick_line', { index: i })}
            onEdit={draft ? () => setView(null) : undefined} />
          <ChatPanel view={view} busy={busy} send={send} onRestart={home} />
        </main>
      )}

      <footer className="foot">
        <span>SymPy judges every step</span><span>Gemini only reads and words</span><span>Every message passes the leak guard</span>
        {meta && !meta.gemini && <span>Built-in templates (no Gemini key)</span>}
      </footer>
    </div>
  )
}
