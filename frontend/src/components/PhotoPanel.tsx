import { api } from '../api'
import { Tex } from '../math'
import type { LineStatus, ViewLine } from '../types'

const STATUS: Record<LineStatus, { label: string; cls: string }> = {
  unknown: { label: '', cls: 'unknown' },
  fits: { label: '', cls: 'fits' },
  misses: { label: '', cls: 'misses' },
  ok: { label: 'Correct step', cls: 'ok' },
  broken: { label: 'Mistake is here', cls: 'broken' },
  after: { label: 'Built on the mistake', cls: 'after' },
  fixed: { label: 'fixed by you', cls: 'fixed' },
}

export function PhotoOverlay({ imageId, size, lines, onPick }: {
  imageId: string
  size: [number, number] | null
  lines: { box_2d: number[]; status: string }[]
  onPick?: (i: number) => void
}) {
  const [w, h] = size ?? [1000, 1000]
  return (
    <div className="photo">
      <img src={api.imageUrl(imageId)} alt="Your handwritten working" />
      <svg viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" aria-hidden>
        {lines.map((l, i) => {
          if (!l.box_2d || l.box_2d.length !== 4) return null
          const [y0, x0, y1, x1] = l.box_2d
          const x = (x0 / 1000) * w, y = (y0 / 1000) * h
          const bw = ((x1 - x0) / 1000) * w, bh = ((y1 - y0) / 1000) * h
          return (
            <g key={i} className={`box ${l.status}`} onClick={() => onPick?.(i)}>
              <rect x={x - 6} y={y - 4} width={bw + 12} height={bh + 8} rx={10} />
              <text x={x - 2} y={Math.max(14, y - 10)}>{i + 1}</text>
            </g>
          )
        })}
      </svg>
    </div>
  )
}


interface Props {
  lines: ViewLine[]
  imageId: string | null
  size: [number, number] | null
  onEdit?: () => void
}

export function PhotoPanel({ lines, imageId, size, onEdit }: Props) {
  return (
    <section className="card page-card">
      <div className="card-head">
        <h3>Your page</h3>
        {onEdit && <button className="link" onClick={onEdit} title="Fix a line that was read wrongly">Edit lines</button>}
      </div>
      {imageId ? (
        <PhotoOverlay imageId={imageId} size={size} lines={lines.map((l) => ({ box_2d: l.box_2d, status: l.status }))} />
      ) : (
        <ol className="line-list">
          {lines.map((l, i) => {
            const st = STATUS[l.status] ?? STATUS.unknown
            return (
              <li key={l.id} className={`line-row ${st.cls}`}>
                <span className="line-no">{i + 1}</span>
                <div className="line-body">
                  <div className={l.status === 'fixed' ? 'struck' : ''}><Tex text={l.text} /></div>
                  {l.fixed_text && <div className="fixed-text"><span className="arrow">↳</span> <Tex text={l.fixed_text} /></div>}
                  {st.label && <span className={`pill ${st.cls}`}>{st.label}</span>}
                </div>
              </li>
            )
          })}
        </ol>
      )}
    </section>
  )
}
