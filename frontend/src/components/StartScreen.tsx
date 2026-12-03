import { useEffect, useRef, useState } from 'react'
import { api } from '../api'
import type { Draft, Sample } from '../types'

interface Props {
  gemini: boolean
  onDraft: (d: Draft) => void
}

export function StartScreen({ gemini, onDraft }: Props) {
  const [samples, setSamples] = useState<Sample[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [drag, setDrag] = useState(false)
  const input = useRef<HTMLInputElement>(null)

  useEffect(() => {
    api.samples().then(setSamples).catch(() => setSamples([]))
  }, [])

  async function upload(file: File | undefined) {
    if (!file) return
    setBusy(true)
    setError('')
    try {
      const d = await api.upload(file)
      if (!d.lines.length) d.lines = [{ latex: '', box_2d: [] }, { latex: '', box_2d: [] }]
      onDraft(d)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const typed = () => onDraft({ lines: [{ latex: '', box_2d: [] }, { latex: '', box_2d: [] }], image_id: null, image_size: null, source: 'typed' })

  return (
    <main className="start">
      <section className="hero card">
        <div className="hero-text">
          <span className="eyebrow">Class 10 Maths · Bhai &amp; Teacher mode</span>
          <h1>Your own wrong answer <span className="accent">shows you where you broke.</span></h1>
          <p className="lede">
            Snap your working. We read it exactly as written. You put your answer back into each line and see where it stops fitting.
            You find the mistake, you fix it. <b>The tutor never shows the answer.</b>
          </p>
        </div>
        <ol className="how">
          <li><span>1</span><div><b>Read</b><small>your lines, mistakes included</small></div></li>
          <li><span>2</span><div><b>Test</b><small>your answer on each line</small></div></li>
          <li><span>3</span><div><b>Break</b><small>the rule you used</small></div></li>
          <li><span>4</span><div><b>Fix</b><small>it yourself, then a twin</small></div></li>
        </ol>
      </section>

      <section className="start-grid">
        <div
          className={`card action drop ${drag ? 'drag' : ''} ${busy ? 'busy' : ''}`}
          onDragOver={(e) => {
            e.preventDefault()
            setDrag(true)
          }}
          onDragLeave={() => setDrag(false)}
          onDrop={(e) => {
            e.preventDefault()
            setDrag(false)
            upload(e.dataTransfer.files[0])
          }}
          onClick={() => input.current?.click()}
          role="button"
          tabIndex={0}
          onKeyDown={(e) => e.key === 'Enter' && input.current?.click()}
        >
          <input ref={input} type="file" accept="image/*" capture="environment" hidden onChange={(e) => upload(e.target.files?.[0])} />
          <div className="action-icon green" aria-hidden>
            {busy ? <span className="spinner" /> : <svg viewBox="0 0 24 24"><path d="M4 7h3l2-3h6l2 3h3v13H4z" /><circle cx="12" cy="13" r="4" /></svg>}
          </div>
          <div className="action-text">
            <h3>{busy ? 'Reading your page…' : 'Upload a photo'}</h3>
            <p>{gemini ? 'Gemini reads each line exactly as written. You check it next.' : 'No Gemini key: the photo is shown and you type the lines next.'}</p>
            {error && <p className="error">{error}</p>}
          </div>
          <span className="chev" aria-hidden>›</span>
        </div>

        <div className="card action" role="button" tabIndex={0} onClick={typed} onKeyDown={(e) => e.key === 'Enter' && typed()}>
          <div className="action-icon" aria-hidden>
            <svg viewBox="0 0 24 24"><path d="M4 20h4L19 9l-4-4L4 16z" /><path d="M13 7l4 4" /></svg>
          </div>
          <div className="action-text">
            <h3>Type your lines</h3>
            <p>Question first, then each step, then your answer.</p>
          </div>
          <span className="chev" aria-hidden>›</span>
        </div>
      </section>

      {samples.length > 0 && (
        <section className="card samples">
          <div className="list-head">
            <span className="list-icon" aria-hidden>
              <svg viewBox="0 0 24 24"><path d="M6 3h9l4 4v14H6z" /><path d="M9 11h7M9 15h7" /></svg>
            </span>
            <h2>Sample pages</h2>
            <span className="count">{samples.length}</span>
            <span className="list-note">synthetic handwriting · work without a key</span>
          </div>
          <div className="sample-list">
            {samples.map((s) => (
              <button key={s.id} className="sample"
                onClick={() => onDraft({ lines: s.lines, image_id: s.image_id, image_size: [s.width, s.height], source: 'sample' })}>
                <img src={api.imageUrl(s.image_id)} alt="" loading="lazy" />
                <span className="sample-meta">
                  <b>{s.title}</b>
                  <small>{s.demo}</small>
                </span>
                <span className="chev" aria-hidden>›</span>
              </button>
            ))}
          </div>
        </section>
      )}
    </main>
  )
}
