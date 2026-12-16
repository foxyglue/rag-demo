import { expect, it, vi } from 'vitest'
import { readDelivery } from './stream'

const event = (name: string, data: object) => `event: ${name}\r\ndata: ${JSON.stringify(data)}\r\n\r\n`
const start = event('start', { message_id: 'answer-1' })
const delta = event('delta', { text: 'Café' })
const done = event('done', { message_id: 'answer-1', status: 'complete' })

function response(input: string) {
  const bytes = new TextEncoder().encode(input)
  let offset = 0
  const stream = new ReadableStream<Uint8Array>({
    pull(controller) {
      if (offset === bytes.length) controller.close()
      else controller.enqueue(bytes.slice(offset, ++offset))
    },
  })
  return new Response(stream, { headers: { 'Content-Type': 'text/event-stream; charset=utf-8' } })
}

it('reassembles split SSE delimiters and UTF-8 and accepts completion only after citations', async () => {
  const onDelta = vi.fn()
  await expect(readDelivery(response(`:keepalive\r\n\r\n${start}${delta}${event('citations', { items: [] })}${done}`), onDelta))
    .resolves.toEqual({ kind: 'complete', id: 'answer-1', content: 'Café', citations: [] })
  expect(onDelta).toHaveBeenCalledExactlyOnceWith('Café')
})

it('rejects EOF with provisional output and rejects a done without citations', async () => {
  const onDelta = vi.fn()
  await expect(readDelivery(response(start + delta), onDelta)).rejects.toThrow(/before completion/)
  expect(onDelta).toHaveBeenCalledExactlyOnceWith('Café')
  await expect(readDelivery(response(start + delta + done), vi.fn())).rejects.toThrow(/Invalid chat event/)
})

it('reports terminal error without treating deltas as a committed answer', async () => {
  const failure = event('error', { code: 'EVIDENCE_CHANGED', message_id: 'answer-1' })
  await expect(readDelivery(response(start + delta + failure), vi.fn()))
    .resolves.toEqual({ kind: 'failed', id: 'answer-1', code: 'EVIDENCE_CHANGED' })
})

it('accepts JSON replays with no extra delta', async () => {
  const onDelta = vi.fn()
  const replay = Response.json({ id: 'answer-1', status: 'complete', content: 'Stored', citations: [] })
  await expect(readDelivery(replay, onDelta)).resolves.toEqual({
    kind: 'complete', id: 'answer-1', content: 'Stored', citations: [],
  })
  expect(onDelta).not.toHaveBeenCalled()
})
