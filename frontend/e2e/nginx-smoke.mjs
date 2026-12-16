import assert from 'node:assert/strict'
import { createServer } from 'node:http'
import { setTimeout } from 'node:timers/promises'

const prefix = '/api/v1'
const token = 'Bearer proxy-fixture'

if (process.argv[2] === 'serve') {
  let pending
  const server = createServer(async (request, response) => {
    if (request.url === '/healthz') return response.end('ok')
    if (request.headers.authorization !== token) {
      response.writeHead(401).end()
      return
    }
    if (request.url === `${prefix}/release` && request.method === 'POST' && pending) {
      pending.end('event: done\ndata: {}\n\n')
      pending = undefined
      response.writeHead(204).end()
      return
    }
    if (request.url === `${prefix}/sessions` && request.method === 'GET') {
      response.writeHead(200, { 'Content-Type': 'application/json' }).end(JSON.stringify({ items: [] }))
      return
    }
    if (request.url === `${prefix}/sessions/fixture/messages` && request.method === 'POST') {
      const parts = []
      for await (const part of request) parts.push(part)
      if (Buffer.concat(parts).toString() !== '{"content":"synthetic"}') {
        response.writeHead(422).end()
        return
      }
      pending = response
      // The upstream deliberately omits X-Accel-Buffering to exercise the Nginx config.
      response.writeHead(200, { 'Content-Type': 'text/event-stream' })
      response.write('event: delta\ndata: {"text":"synthetic"}\n\n')
      return
    }
    response.writeHead(404).end()
  })
  server.listen(8000, '0.0.0.0')
} else {
  const origin = new URL(process.argv[2]).origin
  const headers = { Authorization: token }
  const signal = AbortSignal.timeout(12_000)
  const get = (path, init = {}) => fetch(origin + path, { ...init, signal })
  while (!(await get('/healthz').catch(() => null))?.ok) {
    signal.throwIfAborted()
    await setTimeout(200)
  }
  assert.match(await (await get('/documents')).text(), /Rag Demo/)
  assert.equal((await get(`${prefix}/sessions`)).status, 401)
  assert.deepEqual(await (await get(`${prefix}/sessions`, { headers })).json(), { items: [] })
  const streaming = await get(`${prefix}/sessions/fixture/messages`, {
    method: 'POST', headers: { ...headers, 'Content-Type': 'application/json' }, body: '{"content":"synthetic"}',
  })
  assert.match(streaming.headers.get('content-type'), /^text\/event-stream/)
  const reader = streaming.body.pipeThrough(new TextDecoderStream()).getReader()
  let initial = ''
  while (!initial.includes('\n\n')) {
    const { done, value } = await reader.read()
    assert.equal(done, false)
    initial += value
  }
  assert.match(initial, /^event: delta/)
  const released = await get(`${prefix}/release`, { headers, method: 'POST' })
  assert.equal(released.status, 204)
  let terminal = ''
  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    terminal += value
  }
  assert.match(terminal, /^event: done/)
  process.stdout.write('Nginx SPA, REST bearer forwarding, and gated incremental SSE passed.\n')
}
