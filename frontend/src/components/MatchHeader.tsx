import { Tex } from '../math'
import type { Persona, Struggle, View } from '../types'

const STEPS: [string, string][] = [
  ['CONFIDENCE', 'Confidence'], ['LOCATE', 'Find the mistake'], ['EXPLAIN', 'Why?'], ['CONFLICT', 'Test the rule'],
  ['FIX', 'Fix'], ['REDO', 'Redo'], ['TWIN', 'Twin'], ['DONE', 'Done'],
]

function stepIndex(state: string) {
  const s = ({ READ: 'CONFIDENCE', FINISH: 'FIX', NEXT: 'FIX', HANDOFF: 'LOCATE', WHY: 'EXPLAIN', REFLECT: 'TWIN' } as Record<string, string>)[state] ?? state
  return STEPS.findIndex(([k]) => k === s)
}

/** The help ladder is for mentors (?mentor=1), not the student: a visible struggle meter makes a stuck kid feel watched. */
const MENTOR = typeof window !== 'undefined' && new URLSearchParams(window.location.search).get('mentor') === '1'

const TUTOR: Record<Persona, { name: string; tag: string }> = {
  bhai: { name: 'Bhai', tag: 'Hinglish best friend' },
  teacher: { name: 'Teacher', tag: 'firm, never shaming' },
}

/** Scoreboard-style header: you vs the tutor, the current step in the middle, tabs below. */
export function MatchHeader({ view }: { view: View }) {
  const cur = stepIndex(view.state)
  const done = view.state === 'DONE'
  const handoff = view.state === 'HANDOFF'
  const answer = view.lines.length ? view.lines[view.lines.length - 1].text : ''
  const t = TUTOR[view.persona]

  return (
    <section className="match card">
      <div className="match-top">
        <div className="side">
          <span className="avatar you" aria-hidden>You</span>
          <div className="side-text">
            <b>Your working</b>
            <small>{view.lines.length} lines · {view.mode === 'expression' ? 'simplify' : 'solve'}</small>
          </div>
        </div>

        <div className="centre">
          <span className={`status ${done ? 'ft' : handoff ? 'ho' : 'live'}`}>
            {done ? 'Finished' : handoff ? 'Didi handoff' : <><i />In progress</>}
          </span>
          <div className="score">
            <div className="score-box"><b>{Math.max(cur + 1, 1)}</b><small>step</small></div>
            <span className="score-sep">/</span>
            <div className="score-box"><b>{STEPS.length}</b><small>total</small></div>
          </div>
          <span className="centre-label">{STEPS[Math.max(cur, 0)]?.[1]}</span>
        </div>

        <div className="side right">
          <div className="side-text">
            <b>{t.name}</b>
            <small>{t.tag}</small>
          </div>
          <span className={`avatar ${view.persona}`} aria-hidden>{view.persona === 'bhai' ? 'B' : 'T'}</span>
        </div>
      </div>

      <div className="match-stats">
        {answer && (
          <div className="stat">
            <span className="stat-k">Your answer</span>
            <span className="stat-v math-sm"><Tex text={answer} /></span>
          </div>
        )}
        {MENTOR && <Ladder s={view.struggle} />}
        <div className="stat shield" title="Every tutor message passes the leak guard before you see it">
          <span className="stat-k">Answers shown</span>
          <span className="stat-v">
            <svg viewBox="0 0 24 24" aria-hidden><path d="M12 2l8 3v6c0 5-3.4 9.4-8 11-4.6-1.6-8-6-8-11V5l8-3z" /><path d="M8 12l3 3 5-6" /></svg>
            <b>{view.answers_shown}</b>
          </span>
        </div>
      </div>

      <nav className="tabs" aria-label="Tutor steps">
        {STEPS.map(([k, label], i) => (
          <span key={k} className={`tab ${i < cur ? 'done' : ''} ${i === cur ? 'now' : ''}`}>
            {i < cur && <svg viewBox="0 0 24 24" aria-hidden><path d="M5 12l5 5 9-10" /></svg>}
            {label}
          </span>
        ))}
      </nav>
    </section>
  )
}

function Ladder({ s }: { s: Struggle }) {
  const rungs = s.rungs.slice(1)
  return (
    <div className="stat ladder-stat" title={`Help ladder: ${s.rung_label}`}>
      <span className="stat-k">Help ladder</span>
      <div className="ladder-bar" aria-label={`help rung ${s.rung} of ${rungs.length}`}>
        {rungs.map((r, i) => <span key={r} className={i < s.rung ? 'on' : ''} title={r} />)}
      </div>
      <span className="stat-sub">
        {s.rung_label}
        <span className="dots" aria-label={`struggle ${s.score} of ${s.threshold}`}>
          {Array.from({ length: s.threshold }).map((_, i) => <i key={i} className={i < s.score ? 'on' : ''} />)}
        </span>
      </span>
    </div>
  )
}
