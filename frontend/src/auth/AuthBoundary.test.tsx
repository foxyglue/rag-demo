import { act, cleanup, render, screen } from '@testing-library/react'
import type { QueryClient } from '@tanstack/react-query'
import { afterEach, expect, it, vi } from 'vitest'
import { AuthBoundary, useWorkspace } from './AuthBoundary'
import type { AuthAdapter, Identity } from './firebase'

afterEach(cleanup)

it('clears the previous account query cache and aborts its requests before showing the next workspace', async () => {
  let identify: (user: Identity | null) => void = () => undefined
  const auth: AuthAdapter = {
    subscribe(listener) {
      identify = listener
      return () => undefined
    },
    login: vi.fn(async () => undefined),
    logout: vi.fn(async () => undefined),
  }
  let previous: { client: QueryClient; signal: AbortSignal } | undefined

  function Probe() {
    const { name, client, abort } = useWorkspace()
    return <button onClick={() => {
      client.setQueryData(['private'], 'private fixture')
      previous = { client, signal: abort.signal }
    }}>{name}</button>
  }

  render(<AuthBoundary auth={auth}><Probe /></AuthBoundary>)
  const identity = (uid: string): Identity => ({ uid, displayName: uid, getIdToken: async () => uid })
  act(() => identify(identity('Alice')))
  screen.getByRole('button', { name: 'Alice' }).click()
  expect(previous?.client.getQueryData(['private'])).toBe('private fixture')

  act(() => identify(identity('Bob')))
  expect(previous?.signal.aborted).toBe(true)
  expect(previous?.client.getQueryData(['private'])).toBeUndefined()
  expect(screen.getByRole('button', { name: 'Bob' })).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Alice' })).toBeNull()
})
