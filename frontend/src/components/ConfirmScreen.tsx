import { useEffect, useMemo, useState } from 'react'
import { api } from '../api'
import { Tex } from '../math'
import type { Draft, InLine } from '../types'
import { PhotoOverlay } from './PhotoPanel'

interface Props {
  draft: Draft
  busy: boolean
  serverErrors: Record<string, string>
  onBack: () => void
  onConfirm: (lines: InLine[], mode: string) => void
}

export function ConfirmScreen({ draft, busy, serverErrors, onBack, onConfirm }: Props) {
  const [lines, setLines] = useState<InLine[]>(draft.lines)
  const [mode, setMode] = useState('auto')
  const [checks, setChecks] = useState<{ ok: boolean; kind: string; error: string }[]>([])
  const [detected, setDetected] = useState('equation')
  const [focus, setFocus] = useState<number | null>(null)

  const texts = useMemo(() => lines.map((l) => l.latex), [lines])
  useEffect(() => {
    const t = setTimeout(() => {
      api.parse(texts).then((r) => {
        setChecks(r.lines)
        setDetected(r.mode)
      }).catch(() => {})
    }, 250)
    return () => clearTimeout(t)
  }, [texts])

  const filled = lines.filter((l) => l.latex.trim())
  const isNote = (i: number) => checks[i]?.kind === 'text'
  const bad = checks.some((c, i) => lines[i]?.latex.trim() && !c.ok && c.kind !== 'text')
  const mathCount = lines.filter((l, i) => l.latex.trim() && !isNote(i)).length
  const canGo = mathCount >= 2 && !bad && !busy
  const nBad = lines.filter((l, i) => serverErrors[String(i)] || (l.latex.trim() && checks[i] && !checks[i].ok && !isNote(i))).length

  const set = (i: number, latex: string) => setLines((ls) => ls.map((l, j) => (j === i ? { ...l, latex } : l)))

  return (
    <main className="confirm">
      <div className="confirm-head">
        <button className="ghost" onClick={onBack}>← Back</button>
        <div>
          <p className="eyebrow">{draft.source === 'typed' ? 'Type your working' : 'Check the reading'}</p>
          <h2>{draft.source === 'typed' ? 'Write one step per line' : nBad ? `${nBad} line${nBad > 1 ? 's' : ''} need${nBad > 1 ? '' : 's'} a quick fix` : 'Is this what you wrote?'}</h2>
          <p className="muted">
            {draft.source === 'typed'
              ? 'The question first, then each step, then your answer.'
              : <>Fix only what was misread. Keep your mistakes in: we check <em>your</em> working.</>}
          </p>
        </div>
      </div>

      {draft.warning && <div className="notice">{draft.warning}</div>}

      <div className={`confirm-body ${draft.image_id ? 'with-photo' : ''}`}>
        {draft.image_id && (
          <div className="card photo-card">
            <PhotoOverlay imageId={draft.image_id} size={draft.image_size}
              lines={lines.map((l, i) => ({ box_2d: l.box_2d, status: focus === i ? 'focus' : 'unknown' }))}
              onPick={(i) => setFocus(i)} />
          </div>
        )}

        <div className="card lines-edit">
          <ol>
            {lines.map((l, i) => {
              const c = checks[i]
              const note = l.latex.trim() && c?.kind === 'text'
              const err = serverErrors[String(i)] || (l.latex.trim() && c && !c.ok && !note ? c.error : '')
              const lowConf = typeof l.confidence === 'number' && l.confidence < 0.7
              return (
                <li key={i} className={`edit-row ${focus === i ? 'focus' : ''} ${err ? 'has-error' : ''} ${note ? 'note' : ''}`}>
                  <span className="line-no">{i === 0 ? 'Q' : i + 1}</span>
                  <div className="edit-main">
                    <input
                      value={l.latex}
                      placeholder={i === 0 ? 'The question, e.g. x^2 - 5x + 6 = 0' : 'Next line of your working'}
                      onChange={(e) => set(i, e.target.value)}
                      onFocus={() => setFocus(i)}
                      spellCheck={false}
                      aria-label={`Line ${i + 1}`}
                    />
                    <div className="edit-preview">
                      {l.latex.trim() ? (note ? <span className="note-text">{l.latex.replace(/\\text\{([^}]*)\}/g, '$1')}</span> : <Tex text={l.latex} />) : <span className="muted">preview</span>}
                      {lowConf && <span className="pill warn">check this line</span>}
                      {note && <span className="pill after">words only · skipped</span>}
                      {err && <span className="pill bad">{err}</span>}
                    </div>
                  </div>
                  <button className="icon" title="Remove line" aria-label={`Remove line ${i + 1}`}
                    onClick={() => setLines((ls) => ls.filter((_, j) => j !== i))} disabled={lines.length <= 1}>
                    ×
                  </button>
                </li>
              )
            })}
          </ol>
          <button className="ghost add" onClick={() => setLines((ls) => [...ls, { latex: '', box_2d: [] }])}>+ Add a line</button>

          <div className="mode-row">
            <span className="muted">Kind of problem</span>
            <div className="seg small">
              {[['auto', `Auto (${detected === 'expression' ? 'simplify' : 'solve'})`], ['equation', 'Solve'], ['expression', 'Simplify']].map(([k, label]) => (
                <button key={k} className={mode === k ? 'on' : ''} onClick={() => setMode(k)}>{label}</button>
              ))}
            </div>
          </div>

          <div className="tips">
            <b>Writing tips:</b> <code>x^2</code> for x², <code>sqrt(x)</code> for √x, <code>x = 2 or x = 3</code> for two answers,
            <code>2x + y = 7, x + y = 4</code> for a pair of equations. Use <code>?</code> where you can't read a symbol.
          </div>

          <button className="primary big" disabled={!canGo} onClick={() => onConfirm(filled, mode)}>
            {busy ? 'Checking…' : bad ? 'Fix the red lines first' : 'Start →'}
          </button>
        </div>
      </div>
    </main>
  )
}
