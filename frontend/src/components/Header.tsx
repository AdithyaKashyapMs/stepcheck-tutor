import type { Lang, Meta, Persona, Struggle } from '../types'

interface Props {
  meta: Meta | null
  persona: Persona
  lang: Lang
  onPersona: (p: Persona) => void
  onLang: (l: Lang) => void
  struggle?: Struggle
  answersShown?: number
  onHome: () => void
}

export function Header({ meta, persona, lang, onPersona, onLang, struggle, answersShown, onHome }: Props) {
  return (
    <header className="topbar">
      <button className="brand" onClick={onHome} title="Start again">
        <span className="brand-mark" aria-hidden>
          <svg viewBox="0 0 64 64"><path d="M14 34l10 10 26-26" /></svg>
        </span>
        <span className="brand-text">
          <strong>StepCheck</strong>
          <small>your own answer shows where you broke</small>
        </span>
      </button>

      <div className="topbar-controls">
        <div className="seg" role="radiogroup" aria-label="Tutor persona">
          {(['bhai', 'teacher'] as Persona[]).map((p) => (
            <button key={p} role="radio" aria-checked={persona === p} className={persona === p ? 'on' : ''} onClick={() => onPersona(p)}>
              <span className={`avatar-dot ${p}`}>{p === 'bhai' ? 'B' : 'T'}</span>
              {meta?.personas[p]?.name ?? p}
            </button>
          ))}
        </div>

        <label className="lang">
          <span className="sr-only">Language</span>
          <select value={lang} onChange={(e) => onLang(e.target.value as Lang)}>
            {(['en', 'hi', 'kn'] as Lang[]).map((l) => (
              <option key={l} value={l} disabled={meta ? !meta.langs[l]?.available : l === 'kn'}>
                {meta?.langs[l]?.name ?? l}
                {meta && !meta.langs[l]?.available ? ' (needs Gemini key)' : ''}
              </option>
            ))}
          </select>
        </label>

        {struggle && <StruggleMeter s={struggle} />}

        {answersShown !== undefined && (
          <div className="shield" title="Every tutor message passes the leak guard before you see it">
            <svg viewBox="0 0 24 24" aria-hidden>
              <path d="M12 2l8 3v6c0 5-3.4 9.4-8 11-4.6-1.6-8-6-8-11V5l8-3z" />
              <path d="M8 12l3 3 5-6" className="tick" />
            </svg>
            <span>
              answers shown: <b>{answersShown}</b>
            </span>
          </div>
        )}
      </div>
    </header>
  )
}

function StruggleMeter({ s }: { s: Struggle }) {
  return (
    <div className="meter" title={`Help ladder: ${s.rung_label}`}>
      <div className="meter-label">
        <span>help ladder</span>
        <b>{s.rung_label}</b>
      </div>
      <div className="meter-rungs">
        {s.rungs.slice(1).map((r, i) => (
          <span key={r} className={`meter-rung ${i < s.rung ? 'on' : ''}`} title={r} />
        ))}
      </div>
      <div className="meter-score" aria-label={`struggle ${s.score} of ${s.threshold}`}>
        {Array.from({ length: s.threshold }).map((_, i) => (
          <span key={i} className={i < s.score ? 'on' : ''} />
        ))}
      </div>
    </div>
  )
}
