import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { Health } from './Health'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

function renderHealth() {
  render(<QueryClientProvider client={new QueryClient()}><Health /></QueryClientProvider>)
}

it('shows the API mock health response', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ status: 'ok', service: 'api', mode: 'mock' }))))
  renderHealth()
  expect(await screen.findByText('API healthy · mock mode')).toBeTruthy()
})

it.each([
  () => Promise.reject(new Error('offline')),
  () => Promise.resolve(new Response('', { status: 503 })),
  () => Promise.resolve(new Response(JSON.stringify({ status: 'ok', mode: 'real' }))),
])('shows an actionable failure for an unavailable or invalid API', async (fetchResult) => {
  vi.stubGlobal('fetch', vi.fn().mockImplementation(fetchResult))
  renderHealth()
  expect(await screen.findByText('API unavailable. Start the API and try again.')).toBeTruthy()
})
