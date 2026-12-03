import { Tex } from '../math'
import { prettyText } from '../mathText'
import type { DidiCard } from '../types'

export function DidiCardView({ card }: { card: DidiCard }) {
  return (
    <article className="didi">
      <header>
        <span className="didi-badge">Didi card</span>
        <small>{card.minutes} min · handed over by the tutor</small>
      </header>
      <dl>
        <dt>Problem</dt>
        <dd><Tex text={card.problem} /></dd>
        <dt>Student's lines</dt>
        <dd className="didi-lines">
          {card.student_lines.map((l, i) => (
            <div key={i} className={card.broken_line === i + 1 ? 'hl' : ''}>
              <span className="num">{i + 1}</span> <Tex text={l} />
            </div>
          ))}
        </dd>
        <dt>Stuck at</dt>
        <dd>{card.stuck_at}{card.student_found_line ? ' (found the broken line themselves)' : ''}</dd>
        <dt>Likely misconception</dt>
        <dd>{prettyText(card.suspected_rule)}</dd>
        <dt>Try this</dt>
        <dd>{card.try_this}</dd>
        <dt>Signals</dt>
        <dd className="signals">
          {Object.entries(card.signals).map(([k, v]) => (
            <span key={k}>{k.replace(/_/g, ' ')}: <b>{v}</b></span>
          ))}
        </dd>
      </dl>
      <footer>{card.note}</footer>
    </article>
  )
}
