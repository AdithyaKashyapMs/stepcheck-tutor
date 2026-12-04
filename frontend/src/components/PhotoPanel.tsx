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


type Box = [number, number, number, number] // x, y, w, h in image pixels

function toBox(b: number[], w: number, h: number): Box | null {
  if (!b || b.length !== 4) return null
  const [y0, x0, y1, x1] = b
  return [(x0 / 1000) * w, (y0 / 1000) * h, ((x1 - x0) / 1000) * w, ((y1 - y0) / 1000) * h]
}

/** A pen-drawn loop around a box: slightly wobbly ellipse that overshoots its start, like a teacher's circle. */
function loopPath([x, y, bw, bh]: Box, padX: number, padY: number): string {
  const cx = x + bw / 2, cy = y + bh / 2
  const rx = bw / 2 + padX, ry = bh / 2 + padY
  const pts: string[] = []
  const start = -0.35, end = start + Math.PI * 2 + 0.45
  for (let t = start, i = 0; t <= end; t += 0.08, i++) {
    const wob = 1 + 0.025 * Math.sin(t * 3) + (t > Math.PI * 2 + start ? 0.04 : 0)
    pts.push(`${i ? 'L' : 'M'}${(cx + rx * wob * Math.cos(t)).toFixed(1)},${(cy + ry * wob * Math.sin(t)).toFixed(1)}`)
  }
  return pts.join(' ')
}

function union(boxes: Box[]): Box {
  const x0 = Math.min(...boxes.map((b) => b[0])), y0 = Math.min(...boxes.map((b) => b[1]))
  const x1 = Math.max(...boxes.map((b) => b[0] + b[2])), y1 = Math.max(...boxes.map((b) => b[1] + b[3]))
  return [x0, y0, x1 - x0, y1 - y0]
}

/** Tutor view of the photo: no box per line, just margin numbers and a circle around "somewhere here". */
export function PhotoCircle({ imageId, size, lines, focus, span = null }: {
  imageId: string
  size: [number, number] | null
  lines: ViewLine[]
  focus: number[]
  span?: [number, number] | null
}) {
  const [w, h] = size ?? [1000, 1000]
  const boxes = lines.map((l) => toBox(l.box_2d, w, h))
  const area = focus.map((i) => boxes[i]).filter((b): b is Box => !!b)
  // smaller circle, tighter loop, as the hints narrow down; one line + span = just the wrong piece
  let ring: Box | null = area.length ? union(area) : null
  if (ring && area.length === 1 && span) ring = [ring[0] + ring[2] * span[0], ring[1], ring[2] * (span[1] - span[0]), ring[3]]
  const tight = Math.min(area.length, 4) / 4
  const marked = lines.map((l, i) => ({ st: l.status, b: boxes[i] })).filter((m) => (m.st === 'broken' || m.st === 'fixed') && m.b)
  return (
    <div className="photo">
      <img src={api.imageUrl(imageId)} alt="Your handwritten working" />
      <svg viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" aria-hidden>

        {ring && (
          <path key={focus.join(',') + (span ?? '')} className="pen focus" pathLength={1}
            d={loopPath(ring, w * (0.015 + 0.045 * tight), h * (0.012 + 0.023 * tight))} />
        )}
        {marked.map((m, i) => (
          <path key={`m${i}${m.st}`} className={`pen ${m.st}`} pathLength={1} d={loopPath(m.b as Box, w * 0.035, h * 0.02)} />
        ))}
      </svg>
    </div>
  )
}


interface Props {
  lines: ViewLine[]
  imageId: string | null
  size: [number, number] | null
  focus: number[]
  span?: [number, number] | null
  onEdit?: () => void
}

export function PhotoPanel({ lines, imageId, size, focus, span = null, onEdit }: Props) {
  return (
    <section className="card page-card">
      <div className="card-head">
        <h3>Your page</h3>
        {onEdit && <button className="link" onClick={onEdit} title="Fix a line that was read wrongly">Edit lines</button>}
      </div>
      {imageId ? (
        <PhotoCircle imageId={imageId} size={size} lines={lines} focus={focus} span={span} />
      ) : (
        <ol className="line-list">
          {lines.map((l, i) => {
            const st = STATUS[l.status] ?? STATUS.unknown
            return (
              <li key={l.id} className={`line-row no-num ${st.cls} ${focus.includes(i) ? 'in-focus' : ''}`}>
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
