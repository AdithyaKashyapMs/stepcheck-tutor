import { useEffect, useRef, useState } from 'react'
import { Tex } from '../math'
import { prettyText } from '../mathText'
import type { Persona, View } from '../types'
import { DidiCardView } from './DidiCard'

interface Props {
  view: View
  busy: boolean
  send: (type: string, payload?: Record<string, unknown>) => void
  onRestart: () => void
}

export function ChatPanel({ view, busy, send, onRestart }: Props) {
  const end = useRef<HTMLDivElement>(null)
  useEffect(() => {
    end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [view.messages.length, view.state])

  return (
    <section className="card chat-card">
      <div className="card-head">
        <h3>Chat</h3>
        <span className="card-sub">{view.persona === 'bhai' ? 'Bhai' : 'Teacher'} never shows the answer</span>
      </div>

      <div className="messages" aria-live="polite">
        {view.messages.map((m, i) => (
          <div key={i} className={`msg ${m.role} ${m.move.startsWith('rung_') ? 'ladder' : ''}`}>
            {m.role === 'tutor' && <Avatar persona={view.persona} small />}
            <div className="bubble">
              {m.move.startsWith('rung_') && <span className="bubble-tag">Help ladder</span>}
              <p>{prettyText(m.text)}</p>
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

function Composer({ view, busy, send, onRestart }: Props) {
  const ui = view.ui
  const [text, setText] = useState('')
  const [lhs, setLhs] = useState('')
  const [rhs, setRhs] = useState('')

  const say = (t: string) => {
    if (!t.trim()) return
    send('say', { text: t })
    setText('')
  }
  const confusedText = view.lang === 'en' ? "I don't get it" : 'samajh nahi aaya'

  if (ui.kind === 'done') {
    const s = view.summary
    return (
      <div className="composer done-card">
        <h3>{s?.all_correct ? 'Every step holds!' : 'You found it and fixed it yourself.'}</h3>
        {s && (
          <ul className="stats">
            {s.found_first_try !== null && <li><b>{s.found_first_try ? '1st try' : '✓'}</b><span>found the mistake</span></li>}
            <li><b>{s.turns}</b><span>your turns</span></li>
            <li><b>{s.answers_shown}</b><span>answers shown</span></li>
            <li><b>{s.twin_solved ? '✓' : '–'}</b><span>twin solved</span></li>
          </ul>
        )}
        <button className="primary" onClick={onRestart}>Try another page</button>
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

  return (
    <div className="composer">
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

      {ui.kind === 'locate' && (
        <p className="hint">
          {ui.can_test
            ? <><b>1.</b> Tap <b>Test</b> on lines to put your answer into them. <b>2.</b> Tap <b>Mistake here</b> on the line where the mistake starts.</>
            : <>Compare each line with the one above. Tap <b>Mistake here</b> on the first one that doesn't follow.</>}
        </p>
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
            <div className="from-line"><span className="lbl">from line {ui.from_no}</span><Tex text={ui.from_line} /></div>
          )}
          {ui.problem && (
            <div className="twin"><span className="lbl">{ui.label}</span><Tex text={ui.problem} block /></div>
          )}
          <div className="input-row">
            <input value={text} onChange={(e) => setText(e.target.value)} placeholder={ui.placeholder} spellCheck={false} autoFocus aria-label={ui.label} />
            <button className="primary" disabled={busy || !text.trim()}>Check</button>
          </div>
          <div className="live">{text.trim() ? <Tex text={text} /> : <span className="muted">{ui.label}</span>}</div>
        </form>
      )}

      {ui.kind !== 'math' && (
        <form className="say" onSubmit={(e) => { e.preventDefault(); say(text) }}>
          <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Say something… (e.g. pata nahi)" aria-label="Message" />
          <button className="ghost" disabled={busy || !text.trim()}>Send</button>
        </form>
      )}
      <div className="quick">
        <button className="link" disabled={busy} onClick={() => say(confusedText)}>😕 {confusedText}</button>
        <button className="link" disabled={busy} onClick={() => say('Just tell me the answer!')}>🙏 Just tell me the answer!</button>
      </div>
    </div>
  )
}
