import type { Lang, Meta, Persona } from '../types'

interface Props {
  meta: Meta | null
  persona: Persona
  lang: Lang
  onPersona: (p: Persona) => void
  onLang: (l: Lang) => void
  onHome: () => void
}

export function Header({ meta, persona, lang, onPersona, onLang, onHome }: Props) {
  return (
    <header className="topbar">
      <div className="topbar-inner">
        <button className="brand" onClick={onHome} title="Start again">
          <span className="brand-mark" aria-hidden>
            <svg viewBox="0 0 64 64"><path d="M14 34l10 10 26-26" /></svg>
          </span>
          <span className="brand-name">StepCheck</span>
          <span className="brand-tag">Class 10 Maths</span>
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
            <svg viewBox="0 0 24 24" aria-hidden><circle cx="12" cy="12" r="9" /><path d="M3 12h18M12 3c2.5 2.7 2.5 15.3 0 18M12 3c-2.5 2.7-2.5 15.3 0 18" /></svg>
            <select value={lang} onChange={(e) => onLang(e.target.value as Lang)}>
              {(['en', 'hi', 'kn'] as Lang[]).map((l) => (
                <option key={l} value={l} disabled={meta ? !meta.langs[l]?.available : l === 'kn'}>
                  {meta?.langs[l]?.name ?? l}
                  {meta && !meta.langs[l]?.available ? ' (needs Gemini key)' : ''}
                </option>
              ))}
            </select>
          </label>
        </div>
      </div>
    </header>
  )
}
