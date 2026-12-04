export type LineStatus = 'unknown' | 'fits' | 'misses' | 'ok' | 'broken' | 'after' | 'fixed'

export interface InLine {
  id?: number
  latex: string
  box_2d: number[]
  confidence?: number | null
}

export interface ViewLine {
  id: number
  text: string
  box_2d: number[]
  confidence: number | null
  status: LineStatus
  fixed_text?: string | null
  test?: { status: string; lhs: string; rhs: string } | null
}

export interface Msg {
  role: 'tutor' | 'student' | 'system'
  text: string
  move: string
  source: string
}

export type UI =
  | { kind: 'chips'; chips: { id: string; label: string }[] }
  | { kind: 'explain' }
  | { kind: 'conflict'; lhs: string; rhs: string }
  | { kind: 'math'; label: string; placeholder: string; from_line?: string; from_no?: number; problem?: string; skip?: boolean }
  | { kind: 'handoff' }
  | { kind: 'redo' }
  | { kind: 'why' }
  | { kind: 'mcq'; question: string; line: string | null; options: { id: string; label: string; off: boolean }[] }
  | { kind: 'reflect' }
  | { kind: 'done' }
  | { kind: 'confirm' }

export interface Struggle {
  score: number
  threshold: number
  rung: number
  rung_id: string
  rung_label: string
  rungs: string[]
}

export interface DidiCard {
  title: string
  problem: string
  student_lines: string[]
  stuck_at: string
  broken_line: number | null
  student_found_line: boolean
  suspected_rule: string
  true_rule: string
  try_this: string
  attempts: string[]
  signals: Record<string, number>
  minutes: number
  note: string
}

export interface Summary {
  all_correct: boolean
  found_first_try: boolean | null
  turns: number
  answers_shown: number
  max_rung: number
  twin_solved: boolean
  minutes: number
  takeaway?: string | null
}

export type Persona = 'bhai' | 'teacher'
export type Lang = 'en' | 'hi' | 'kn'

export interface View {
  id: string
  state: string
  states: string[]
  persona: Persona
  lang: Lang
  mode: string
  source: string
  image_id: string | null
  image_size: [number, number] | null
  lines: ViewLine[]
  parse_errors: Record<string, string>
  messages: Msg[]
  ui: UI
  focus?: number[]
  focus_span?: [number, number] | null
  struggle: Struggle
  answers_shown: number
  guard_blocks: number
  didi_card: DidiCard | null
  summary: Summary | null
  gemini: boolean
}

export interface Sample {
  id: string
  title: string
  demo: string
  width: number
  height: number
  synthetic: boolean
  image_id: string
  lines: InLine[]
}

export interface Meta {
  personas: Record<Persona, { name: string; tagline: string; default_lang: Lang }>
  langs: Record<Lang, { name: string; available: boolean }>
  gemini: boolean
}

export interface Draft {
  lines: InLine[]
  image_id: string | null
  image_size: [number, number] | null
  source: 'sample' | 'photo' | 'typed'
  warning?: string
}
