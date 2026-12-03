// Voice in and out, using the browser's built-in Web Speech API (Chrome, Edge, Safari). No key, no server.
import { useCallback, useEffect, useRef, useState } from 'react'

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type AnyRecognition = any

function Recognition(): AnyRecognition | null {
  const w = window as unknown as Record<string, unknown>
  const C = (w.SpeechRecognition || w.webkitSpeechRecognition) as (new () => AnyRecognition) | undefined
  return C ? new C() : null
}

export const canListen = typeof window !== 'undefined' &&
  !!((window as unknown as Record<string, unknown>).SpeechRecognition || (window as unknown as Record<string, unknown>).webkitSpeechRecognition)
export const canSpeak = typeof window !== 'undefined' && 'speechSynthesis' in window

/** Spoken maths -> typed maths: "x squared minus five x plus six equals zero" -> "x^2 - 5x + 6 = 0". */
export function spokenToMath(t: string): string {
  const nums: Record<string, string> = {
    zero: '0', one: '1', two: '2', three: '3', four: '4', five: '5', six: '6', seven: '7', eight: '8', nine: '9', ten: '10',
    eleven: '11', twelve: '12', thirteen: '13', fourteen: '14', fifteen: '15', sixteen: '16', seventeen: '17',
    eighteen: '18', nineteen: '19', twenty: '20', thirty: '30', forty: '40', fifty: '50', hundred: '100',
  }
  let s = ` ${t.toLowerCase()} `
  const rules: [RegExp, string][] = [
    [/\b(open|opening) (bracket|brackets|parenthesis)\b/g, ' ( '], [/\b(close|closing) (bracket|brackets|parenthesis)\b/g, ' ) '],
    [/\b(whole )?squared?\b/g, '^2'], [/\bcubed?\b/g, '^3'], [/\b(to the )?power (of )?/g, '^'],
    [/\bsquare root of\b/g, 'sqrt '], [/\broot\b/g, 'sqrt '],
    [/\b(is )?equals?( to)?\b/g, ' = '], [/\bis equal to\b/g, ' = '],
    [/\bplus minus\b/g, ' ± '], [/\bplus\b/g, ' + '], [/\bminus\b/g, ' - '], [/\bnegative\b/g, ' -'],
    [/\b(times|into|multiplied by)\b/g, ' * '], [/\b(divided by|over|by)\b/g, ' / '],
    [/\b(or|ya)\b/g, ' or '], [/\band\b/g, ' , '], [/\bex\b/g, 'x'], [/\bwhy\b/g, 'y'],
  ]
  for (const [re, rep] of rules) s = s.replace(re, rep)
  s = s.replace(/\b([a-z]+)\b/g, (w) => nums[w] ?? w)
  s = s.replace(/(\d)\s+([a-z])\b/g, '$1$2')     // "5 x" -> "5x"
  s = s.replace(/\s*\^\s*/g, '^')
  return s.replace(/\s+/g, ' ').replace(/\(\s+/g, '(').replace(/\s+\)/g, ')').trim()
}

/** Hold-free mic: tap to start, it stops by itself after a pause. Calls onText with the words heard so far. */
export function useListen(onText: (t: string) => void) {
  const [on, setOn] = useState(false)
  const rec = useRef<AnyRecognition | null>(null)
  const cb = useRef(onText)
  useEffect(() => {
    cb.current = onText
  }, [onText])
  useEffect(() => () => rec.current?.abort?.(), [])

  const toggle = useCallback(() => {
    if (on) {
      rec.current?.stop()
      return
    }
    const r = Recognition()
    if (!r) return
    r.lang = 'en-IN'               // Indian English also catches Hinglish words in Latin script
    r.interimResults = true
    r.continuous = false
    r.onresult = (e: AnyRecognition) => {
      let t = ''
      for (let i = 0; i < e.results.length; i++) t += e.results[i][0].transcript
      cb.current(t)
    }
    r.onend = () => setOn(false)
    r.onerror = () => setOn(false)
    rec.current = r
    r.start()
    setOn(true)
  }, [on])
  return { on, toggle }
}

/** Read a tutor message aloud. Maths symbols are said as words. */
export function speak(text: string) {
  if (!canSpeak) return
  const said = text
    .replace(/\^2/g, ' squared').replace(/²/g, ' squared').replace(/\^3/g, ' cubed')
    .replace(/\s-\s/g, ' minus ').replace(/−/g, ' minus ').replace(/\s\+\s/g, ' plus ')
    .replace(/=/g, ' equals ').replace(/sqrt/g, 'square root of ').replace(/\*/g, ' times ')
  const u = new SpeechSynthesisUtterance(said)
  u.lang = 'en-IN'
  u.rate = 0.95
  window.speechSynthesis.cancel()
  window.speechSynthesis.speak(u)
}
