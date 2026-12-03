import katex from 'katex'
import { useMemo } from 'react'

/** Replace f(...) with \cmd{...}, handling nested brackets. */
function replaceCall(s: string, name: string, cmd: string): string {
  let out = ''
  let i = 0
  while (i < s.length) {
    if (s.startsWith(name + '(', i)) {
      let depth = 0
      let j = i + name.length
      for (; j < s.length; j++) {
        if (s[j] === '(') depth++
        else if (s[j] === ')') {
          depth--
          if (depth === 0) break
        }
      }
      out += `${cmd}{${replaceCall(s.slice(i + name.length + 1, j), name, cmd)}}`
      i = j + 1
    } else {
      out += s[i]
      i++
    }
  }
  return out
}

/** Student text (plain or LaTeX) -> KaTeX source. Never changes the maths. */
export function toTex(text: string): string {
  let t = text.trim().replace(/^\$|\$$/g, '')
  if (/\\[a-zA-Z]/.test(t)) return t // already LaTeX from the vision model
  t = t.replace(/−/g, '-').replace(/±/g, '\\pm ').replace(/→/g, '\\to ')
  t = replaceCall(t, 'sqrt', '\\sqrt')
  t = t.replace(/\^\(([^()]*)\)/g, '^{$1}').replace(/\^(-?\d+)/g, '^{$1}')
  t = t.replace(/\*/g, '\\cdot ').replace(/×/g, '\\times ').replace(/·/g, '\\cdot ')
  t = t.replace(/\b(or|and)\b/g, '\\text{ $1 }')
  return t
}

export function Tex({ text, block = false, className = '' }: { text: string; block?: boolean; className?: string }) {
  const html = useMemo(() => {
    try {
      return katex.renderToString(toTex(text), { throwOnError: true, displayMode: block, strict: false })
    } catch {
      return null
    }
  }, [text, block])
  if (html === null) return <span className={`math-raw ${className}`}>{text}</span>
  return <span className={`math ${className}`} dangerouslySetInnerHTML={{ __html: html }} />
}

const SUP: Record<string, string> = {
  '0': '⁰', '1': '¹', '2': '²', '3': '³', '4': '⁴', '5': '⁵', '6': '⁶', '7': '⁷', '8': '⁸', '9': '⁹', '-': '⁻',
}

/** Chat text: x^2 -> x², sqrt -> √, * -> ·  (display only; the server text is unchanged). */
export function prettyText(text: string): string {
  return text
    .replace(/\^\((-?\d+)\)|\^(-?\d+)/g, (_m, a?: string, b?: string) =>
      [...(a ?? b ?? '')].map((c) => SUP[c] ?? c).join(''),
    )
    .replace(/sqrt/g, '√')
    .replace(/(\d|\))\s*\*\s*(?=[\d(a-z])/g, '$1·')
}
