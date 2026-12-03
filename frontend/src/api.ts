import type { Draft, InLine, Meta, Persona, Lang, Sample, View } from './types'

const BASE = import.meta.env.VITE_API_BASE ?? ''

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(BASE + path, init)
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`
    try {
      const body = await res.json()
      if (body?.detail) msg = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail)
    } catch {
      /* not json */
    }
    throw new Error(msg)
  }
  return res.json() as Promise<T>
}

const json = (body: unknown): RequestInit => ({
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
})

export const api = {
  meta: () => req<Meta>('/api/meta'),
  samples: () => req<Sample[]>('/api/samples'),
  upload: async (file: File): Promise<Draft> => {
    const fd = new FormData()
    fd.append('file', file)
    const r = await req<{ image_id: string; width: number; height: number; lines: InLine[]; source: string; warning?: string }>(
      '/api/upload',
      { method: 'POST', body: fd },
    )
    return {
      lines: r.lines,
      image_id: r.image_id,
      image_size: [r.width, r.height],
      source: 'photo',
      warning: r.warning,
    }
  },
  parse: (lines: string[]) =>
    req<{ lines: { ok: boolean; kind: string; error: string }[]; mode: string }>('/api/parse', json({ lines })),
  createSession: (body: { lines: InLine[]; persona: Persona; lang: Lang; image_id: string | null; source: string }) =>
    req<View>('/api/sessions', json(body)),
  event: (id: string, type: string, payload: Record<string, unknown> = {}) =>
    req<View>(`/api/sessions/${id}/events`, json({ type, payload })),
  imageUrl: (id: string) => `${BASE}/api/images/${id}`,
  overlayUrl: (sid: string) => `${BASE}/api/sessions/${sid}/overlay.png`,
}
