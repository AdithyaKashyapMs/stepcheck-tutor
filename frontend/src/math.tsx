import katex from 'katex'
import { useMemo } from 'react'
import { toTex } from './mathText'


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
