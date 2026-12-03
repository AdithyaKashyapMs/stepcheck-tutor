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

  return (
    <main className="start">
      <section className="hero">
        <p className="eyebrow">Class 10 maths · Bhai mode &amp; Teacher mode</p>
        <h1>
          Your own wrong answer <span className="hand">shows you where you broke.</span>
        </h1>
        <p className="lede">
          Snap your working. We read it exactly as written, then you put your answer back into each line and watch where the
          thread snaps. You find the step, you fix it. The tutor never shows the answer.
        </p>
        <ol className="how">
          <li><b>Read</b> your lines exactly, mistakes included</li>
          <li><b>Test</b> your answer on each line: the Truth Thread</li>
          <li><b>Break</b> the rule you used with a counterexample</li>
          <li><b>Fix</b> the line yourself, then beat a twin problem</li>
        </ol>
      </section>

      <section className="start-grid">
        <div
          className={`card drop ${drag ? 'drag' : ''} ${busy ? 'busy' : ''}`}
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
          <div className="drop-icon" aria-hidden>
            <svg viewBox="0 0 24 24"><path d="M4 7h3l2-3h6l2 3h3v13H4z" /><circle cx="12" cy="13" r="4" /></svg>
          </div>
          <h3>{busy ? 'Reading your page…' : 'Upload a photo of your working'}</h3>
          <p>{gemini ? 'Gemini reads each line exactly as written. You confirm it next.' : 'No Gemini key set: the photo is shown, and you type the lines on the next screen.'}</p>
          {error && <p className="error">{error}</p>}
        </div>

        <div className="card typed" role="button" tabIndex={0}
          onClick={() => onDraft({ lines: [{ latex: '', box_2d: [] }, { latex: '', box_2d: [] }], image_id: null, image_size: null, source: 'typed' })}
          onKeyDown={(e) => e.key === 'Enter' && onDraft({ lines: [{ latex: '', box_2d: [] }, { latex: '', box_2d: [] }], image_id: null, image_size: null, source: 'typed' })}
        >
          <div className="drop-icon" aria-hidden>
            <svg viewBox="0 0 24 24"><path d="M4 20h4L19 9l-4-4L4 16z" /><path d="M13 7l4 4" /></svg>
          </div>
          <h3>Type your lines</h3>
          <p>One line per step: the question first, then your working, then your answer.</p>
        </div>
      </section>

      {samples.length > 0 && (
        <section className="samples">
          <div className="section-head">
            <h2>Or try a sample page</h2>
            <span className="muted">Synthetic handwriting, with transcriptions included so they work without a key</span>
          </div>
          <div className="sample-grid">
            {samples.map((s) => (
              <button key={s.id} className="sample"
                onClick={() => onDraft({ lines: s.lines, image_id: s.image_id, image_size: [s.width, s.height], source: 'sample' })}>
                <img src={api.imageUrl(s.image_id)} alt={s.title} loading="lazy" />
                <span className="sample-meta">
                  <b>{s.title}</b>
                  <small>{s.demo}</small>
                </span>
              </button>
            ))}
          </div>
        </section>
      )}
    </main>
  )
}
