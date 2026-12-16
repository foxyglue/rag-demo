import { afterEach, expect, it, vi } from 'vitest'
import { createApi, jsonBody } from './client'

afterEach(() => vi.unstubAllGlobals())

it('refreshes a rejected token once with the same mutation and key', async () => {
  const fetch = vi.fn().mockResolvedValueOnce(new Response(null, { status: 401 }))
    .mockResolvedValueOnce(Response.json({ job_id: 'job-1' }))
  vi.stubGlobal('fetch', fetch)
  const token = vi.fn(async (force: boolean) => force ? 'refreshed' : 'expired')
  const expire = vi.fn()
  const api = createApi(token, expire, new AbortController().signal)
  const init = jsonBody('POST', { ocr_mode: 'off' })
  const headers = new Headers(init.headers)
  headers.set('Idempotency-Key', 'fixed-key')
  await expect(api.json('/documents/doc/reindex', { ...init, headers })).resolves.toEqual({ job_id: 'job-1' })
  expect(token.mock.calls).toEqual([[false], [true]])
  expect(fetch.mock.calls.map(([, input]) => [input.headers.get('Authorization'), input.headers.get('Idempotency-Key'), input.body]))
    .toEqual([
      ['Bearer expired', 'fixed-key', init.body],
      ['Bearer refreshed', 'fixed-key', init.body],
    ])
  expect(expire).not.toHaveBeenCalled()
})

it('expires the workspace after a second 401 and never forwards a token after logout', async () => {
  const scope = new AbortController()
  const expire = vi.fn(() => scope.abort())
  const fetch = vi.fn(async () => new Response(null, { status: 401 }))
  vi.stubGlobal('fetch', fetch)
  const api = createApi(async () => 'invalid', expire, scope.signal)
  await expect(api.request('/sessions')).rejects.toMatchObject({ status: 401 })
  expect(expire).toHaveBeenCalledTimes(1)
  await expect(api.request('/documents')).rejects.toMatchObject({ name: 'AbortError' })
  expect(fetch).toHaveBeenCalledTimes(2)
})
