import { useEffect, useRef, useState } from 'react'
import { api } from '../api'
import { Tex } from '../math'
import { prettyText } from '../mathText'
import { canListen, canSpeak, speak, spokenToMath, useListen } from '../speech'
import type { Persona, View } from '../types'
import { DidiCardView } from './DidiCard'

const HINT_STATES = new Set(['NEXT', 'LOCATE', 'EXPLAIN', 'CONFLICT', 'FIX', 'FINISH', 'TWIN'])
const UPLOAD_STATES = new Set(['CONFIDENCE', 'NEXT', 'LOCATE', 'EXPLAIN', 'CONFLICT', 'FIX', 'FINISH', 'REDO', 'TWIN', 'DONE'])

interface Props {
  view: View
  busy: boolean
  send: (type: string, payload?: Record<string, unknown>) => void
  onRestart: () => void
}

export function ChatPanel({ view, busy, send, onRestart }: Props) {
  const end = useRef<HTMLDivElement>(null)
  const [voice, setVoice] = useState(() => localStorage.getItem('stepcheck.voice') === '1')
  const spoken = useRef(view.messages.length)

  useEffect(() => {
    end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [view.messages.length, view.state])

  // read new tutor messages aloud when the speaker is on
  useEffect(() => {
    const fresh = view.messages.slice(spoken.current).filter((m) => m.role === 'tutor')
    spoken.current = view.messages.length
    if (voice && fresh.length) speak(fresh.map((m) => m.text).join(' '))
  }, [view.messages, voice])

  function toggleVoice() {
    const v = !voice
    setVoice(v)
    localStorage.setItem('stepcheck.voice', v ? '1' : '0')
    if (!v) window.speechSynthesis?.cancel()
  }

  return (
    <section className="card chat-card">
      <div className="card-head">
        <h3>Chat</h3>
        <span className="card-sub">{view.persona === 'bhai' ? 'Bhai' : 'Teacher'} never shows the answer</span>
        {canSpeak && (
          <button className={`icon-btn ${voice ? 'on' : ''}`} onClick={toggleVoice} title={voice ? 'Stop reading messages aloud' : 'Read messages aloud'}
            aria-pressed={voice}>{voice ? '🔊' : '🔈'}</button>
        )}
      </div>

      <div className="messages" aria-live="polite">
        {view.messages.map((m, i) => (
          <div key={i} className={`msg ${m.role} ${m.move.startsWith('rung_') ? 'ladder' : ''} ${m.move.startsWith('hint_') || m.move === 'fix_hint' ? 'is-hint' : ''}`}>
            {m.role === 'tutor' && <Avatar persona={view.persona} small />}
            <div className="bubble">
              {m.move.startsWith('rung_') && <span className="bubble-tag">Help ladder</span>}
              <p>{prettyText(m.text)}</p>
              {m.role === 'tutor' && canSpeak && (
                <button className="say-again" onClick={() => speak(m.text)} title="Read aloud" aria-label="Read this message aloud">🔈</button>
              )}
            </div>
          </div>
        ))}
        {busy && (
          <div className="msg tutor typing">
            <Avatar persona={view.persona} small />
            <div className="bubble"><p><i /><i /><i /></p></div>
          </div>
        )}
        <div ref={end} />
      </div>

      <Composer key={view.state} view={view} busy={busy} send={send} onRestart={onRestart} />
    </section>
  )
}

function Avatar({ persona, small }: { persona: Persona; small?: boolean }) {
  return <span className={`avatar ${persona} ${small ? 'sm' : ''}`} aria-hidden>{persona === 'bhai' ? 'B' : 'T'}</span>
}

/** 🎤 button: speak instead of typing. For maths boxes, spoken words become maths ("x squared" -> x^2). */
function Mic({ onText, math = false }: { onText: (t: string) => void; math?: boolean }) {
  const { on, toggle } = useListen((t) => onText(math ? spokenToMath(t) : t))
  if (!canListen) return null
  return (
    <button type="button" className={`mic ${on ? 'on' : ''}`} onClick={toggle} title={on ? 'Listening… tap to stop' : 'Speak instead of typing'}
      aria-pressed={on} aria-label="Speak instead of typing">🎤</button>
  )
}

/** 📷 upload a new photo of the working, right inside the chat. */
function useUpload(send: Props['send']) {
  const input = useRef<HTMLInputElement>(null)
  const [uploading, setUploading] = useState(false)
  const [note, setNote] = useState('')
  async function upload(file: File | undefined) {
    if (!file) return
    setUploading(true)
    setNote('')
    try {
      const d = await api.upload(file)
      if (d.lines.length) send('new_attempt', { lines: d.lines, image_id: d.image_id })
      else setNote(d.warning ? `${d.warning} You can type your steps below instead.` : "Couldn't read that photo. Type your steps below instead.")
    } catch (e) {
      setNote((e as Error).message)
    } finally {
      setUploading(false)
      if (input.current) input.current.value = ''
    }
  }
  const picker = <input ref={input} type="file" accept="image/*" capture="environment" hidden onChange={(e) => upload(e.target.files?.[0])} />
  return { open: () => input.current?.click(), uploading, note, picker }
}

function Composer({ view, busy, send, onRestart }: Props) {
  const ui = view.ui
  const [text, setText] = useState('')
  const [lhs, setLhs] = useState('')
  const [rhs, setRhs] = useState('')
  const up = useUpload(send)

  const say = (t: string) => {
    if (!t.trim()) return
    send('say', { text: t })
    setText('')
  }
  const confusedText = view.lang === 'en' ? "I don't get it" : 'samajh nahi aaya'
  const uploadBtn = UPLOAD_STATES.has(view.state) && (
    <button className="link" disabled={busy || up.uploading} onClick={up.open} title="Upload a new photo of your working">
      📷 {up.uploading ? 'Reading…' : 'Upload'}
    </button>
  )

  if (ui.kind === 'done') {
    const s = view.summary
    return (
      <div className="composer done-card">
        {up.picker}
        <h3>{s?.all_correct ? 'Every step holds!' : 'You found it and fixed it yourself.'}</h3>
        {s?.takeaway && (
          <p className="takeaway"><span>Your rule to remember</span>“{s.takeaway}”</p>
        )}
        {s && (
          <ul className="stats">
            {s.found_first_try !== null && <li><b>{s.found_first_try ? '1st try' : '✓'}</b><span>found the mistake</span></li>}
            <li><b>{s.turns}</b><span>your turns</span></li>
            <li><b>{s.answers_shown}</b><span>answers shown</span></li>
            <li><b>{s.twin_solved ? '✓' : '–'}</b><span>twin solved</span></li>
          </ul>
        )}
        <div className="row center">
          <button className="ghost" onClick={up.open} disabled={up.uploading}>📷 {up.uploading ? 'Reading…' : 'Upload another attempt'}</button>
          <button className="primary" onClick={onRestart}>Try another page</button>
        </div>
        {up.note && <p className="error">{up.note}</p>}
      </div>
    )
  }
  if (ui.kind === 'handoff' && view.didi_card) {
    return (
      <div className="composer">
        <DidiCardView card={view.didi_card} />
        <div className="row">
          <button className="ghost" onClick={() => send('continue')}>Keep trying with me</button>
          <button className="primary" onClick={() => window.print()}>Print card for Didi</button>
        </div>
      </div>
    )
  }
  if (ui.kind === 'redo') {
    const lines = text.split('\n').map((l) => l.trim()).filter(Boolean)
    return (
      <div className="composer redo">
        {up.picker}
        <button className="upload-card" onClick={up.open} disabled={busy || up.uploading}>
          <span className="up-icon" aria-hidden>{up.uploading ? <span className="spinner" /> : '📷'}</span>
          <span><b>{up.uploading ? 'Reading your page…' : 'Upload your new solution'}</b><small>Write it all again on paper, then take a photo</small></span>
        </button>
        {up.note && <p className="error">{up.note}</p>}
        <div className="or"><span>or type it, one step per line</span></div>
        <div className="input-row">
          <textarea rows={3} value={text} onChange={(e) => setText(e.target.value)} placeholder={'x^2 - 5x + 6 = 0\n…\nx = …'} spellCheck={false} aria-label="Your new solution" />
          <Mic math onText={(t) => setText((cur) => (cur ? cur + '\n' : '') + t)} />
        </div>
        <div className="row">
          <button className="link" onClick={() => send('skip_redo')} disabled={busy}>Skip for now</button>
          <button className="primary" disabled={busy || lines.length < 2} onClick={() => send('new_attempt', { lines })}>Check my solution</button>
        </div>
      </div>
    )
  }

  return (
    <div className="composer">
      {up.picker}
      {ui.kind === 'chips' && (
        <div className="chips">
          {ui.chips.map((c) => (
            <button key={c.id} className="chip" disabled={busy}
              onClick={() => (view.state === 'CONFIDENCE' ? send('confidence', { sure: c.id === 'sure' }) : send('pick_rule', { rule_id: c.id }))}>
              {prettyText(c.label)}
            </button>
          ))}
        </div>
      )}

      {ui.kind === 'explain' && (
        <form className="explain" onSubmit={(e) => { e.preventDefault(); say(text) }}>
          <label className="ask" htmlFor="explain-input">What is the mistake? Tell me in your own words{canListen ? ', or tap 🎤 and say it' : ''}.</label>
          <div className="input-row">
            <textarea id="explain-input" rows={2} value={text} onChange={(e) => setText(e.target.value)} autoFocus
              placeholder="What went wrong? e.g. which sign, bracket or number"
              onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); say(text) } }} />
            <Mic onText={setText} />
          </div>
          <button className="primary" disabled={busy || !text.trim()}>Check my answer</button>
        </form>
      )}

      {ui.kind === 'mcq' && (
        <div className="mcq">
          <p className="ask">{ui.question}</p>
          {ui.line && <div className="mcq-line">{prettyText(ui.line)}</div>}
          <div className="chips">
            {ui.options.map((o) => (
              <button key={o.id} className={`chip ${o.off ? 'off' : ''}`} disabled={busy || o.off} onClick={() => send('mcq', { id: o.id })}>
                {prettyText(o.label)}
              </button>
            ))}
          </div>
        </div>
      )}

      {(ui.kind === 'why' || ui.kind === 'reflect') && (
        <form className="explain" onSubmit={(e) => { e.preventDefault(); say(text) }}>
          <label className="ask" htmlFor="own-words">
            {ui.kind === 'why' ? 'Why is it wrong? One line, your own words.' : 'What will you check next time? One line.'}
          </label>
          <div className="input-row">
            <textarea id="own-words" rows={2} value={text} onChange={(e) => setText(e.target.value)} autoFocus
              placeholder={ui.kind === 'why' ? 'Because…' : 'Next time I will check…'}
              onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); say(text) } }} />
            <Mic onText={setText} />
          </div>
          <div className="row">
            <button type="button" className="link" disabled={busy} onClick={() => send('skip')}>Skip</button>
            <button className="primary" disabled={busy || !text.trim()}>{ui.kind === 'why' ? 'Tell' : 'Save my rule'}</button>
          </div>
        </form>
      )}

      {ui.kind === 'conflict' && (
        <form className="conflict" onSubmit={(e) => { e.preventDefault(); send('conflict_answer', { lhs, rhs }) }}>
          <p className="muted">Your rule says these are equal. Work out each side:</p>
          <div className="conflict-row">
            <label><Tex text={ui.lhs} /><input inputMode="decimal" value={lhs} onChange={(e) => setLhs(e.target.value)} placeholder="= ?" aria-label="left side value" /></label>
            <span className="vs">vs</span>
            <label><Tex text={ui.rhs} /><input inputMode="decimal" value={rhs} onChange={(e) => setRhs(e.target.value)} placeholder="= ?" aria-label="right side value" /></label>
          </div>
          <button className="primary" disabled={busy || !lhs.trim() || !rhs.trim()}>Check</button>
        </form>
      )}

      {ui.kind === 'math' && (
        <form className="math-input" onSubmit={(e) => { e.preventDefault(); say(text) }}>
          {ui.from_line && (
            <div className="from-line"><span className="lbl">start from</span><Tex text={ui.from_line} /></div>
          )}
          {ui.problem && (
            <div className="twin"><span className="lbl">{ui.label}</span><Tex text={ui.problem} block /></div>
          )}
          <div className="input-row">
            <input value={text} onChange={(e) => setText(e.target.value)} placeholder={ui.placeholder} spellCheck={false} autoFocus aria-label={ui.label} />
            <Mic math onText={setText} />
            <button className="primary" disabled={busy || !text.trim()}>Check</button>
          </div>
          {ui.skip && <button type="button" className="link" disabled={busy} onClick={() => send('skip')}>Skip this line (not maths)</button>}
          <div className="live">{text.trim() ? <Tex text={text} /> : <span className="muted">{ui.label}</span>}</div>
        </form>
      )}

      {ui.kind !== 'math' && ui.kind !== 'explain' && ui.kind !== 'why' && ui.kind !== 'reflect' && (
        <form className="say" onSubmit={(e) => { e.preventDefault(); say(text) }}>
          <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Say something… (e.g. pata nahi)" aria-label="Message" />
          <Mic onText={setText} />
          <button className="ghost" disabled={busy || !text.trim()}>Send</button>
        </form>
      )}
      {up.note && <p className="error small-note">{up.note}</p>}
      <div className="quick">
        {HINT_STATES.has(view.state) && (
          <button className="hint-btn" disabled={busy} onClick={() => send('hint')}>💡 Hint</button>
        )}
        {uploadBtn}
        <button className="link" disabled={busy} onClick={() => say(confusedText)}>😕 {confusedText}</button>
        <button className="link" disabled={busy} onClick={() => say('Just tell me the answer!')}>🙏 Just tell me the answer!</button>
      </div>
    </div>
  )
}
