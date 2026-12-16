import type { Assistant, Citation } from './types'

export type Delivery =
  | { kind: 'complete'; id: string; content: string; citations: Citation[] }
  | { kind: 'failed' | 'interrupted' | 'streaming'; id: string; code: string | null }

function replay(message: Assistant): Delivery {
  if (message.status === 'complete' && typeof message.content === 'string') {
    return { kind: 'complete', id: message.id, content: message.content, citations: message.citations }
  }
  if (message.status === 'failed' || message.status === 'interrupted' || message.status === 'streaming') {
    return { kind: message.status, id: message.id, code: message.error_code }
  }
  throw new Error('Invalid chat replay')
}

export async function readDelivery(response: Response, onDelta: (text: string) => void): Promise<Delivery> {
  const type = response.headers.get('content-type')?.split(';')[0].trim()
  if (type === 'application/json') return replay(await response.json())
  if (type !== 'text/event-stream' || !response.body) throw new Error('Unexpected chat response')

  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  let event = ''
  let data: string[] = []
  let id = ''
  let content = ''
  let citations: Citation[] | undefined

  function dispatch(): Delivery | undefined {
    const name = event
    const payload = data.join('\n')
    event = ''
    data = []
    if (!payload || !['start', 'delta', 'citations', 'error', 'done'].includes(name)) return
    const frame = JSON.parse(payload)
    if (name === 'start' && !id && typeof frame.message_id === 'string' && frame.message_id) {
      id = frame.message_id
    } else if (name === 'delta' && id && typeof frame.text === 'string') {
      content += frame.text
      onDelta(content)
    } else if (name === 'citations' && id && Array.isArray(frame.items)) {
      citations = frame.items
    } else if (name === 'error' && id && frame.message_id === id) {
      return { kind: 'failed', id, code: typeof frame.code === 'string' ? frame.code : null }
    } else if (name === 'done' && id && frame.message_id === id && frame.status === 'complete' && citations) {
      return { kind: 'complete', id, content, citations }
    } else {
      throw new Error('Invalid chat event')
    }
  }

  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) throw new Error('Chat response ended before completion')
      buffer += value
      let newline = buffer.indexOf('\n')
      while (newline !== -1) {
        const line = buffer.slice(0, newline).replace(/\r$/, '')
        buffer = buffer.slice(newline + 1)
        if (!line) {
          const result = dispatch()
          if (result) return result
        } else if (line.startsWith('event:')) {
          event = line.slice(6).trimStart()
        } else if (line.startsWith('data:')) {
          data.push(line.slice(5).replace(/^ /, ''))
        }
        newline = buffer.indexOf('\n')
      }
    }
  } finally {
    await reader.cancel().catch(() => undefined)
    reader.releaseLock()
  }
}
