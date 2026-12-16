import type { AuthAdapter, Identity } from '../src/auth/firebase'

export function connectAuth(): AuthAdapter {
  let current: Identity | null = null
  const subscribers = new Set<(user: Identity | null) => void>()
  let next = 0

  return {
    subscribe(listener) {
      subscribers.add(listener)
      queueMicrotask(() => { if (subscribers.has(listener)) listener(current) })
      return () => { subscribers.delete(listener) }
    },
    async login() {
      const uid = ['alice', 'bob'][next++ % 2]
      let refreshed = false
      current = {
        uid,
        displayName: uid === 'alice' ? 'Alice sintetis' : 'Bob sintetis',
        async getIdToken(force = false) {
          refreshed ||= force
          // First protected request exercises the browser's forced refresh after 401.
          return uid === 'alice' && !refreshed ? 'expired' : uid
        },
      }
      for (const listener of subscribers) listener(current)
    },
    async logout() {
      current = null
      for (const listener of subscribers) listener(null)
    },
  }
}
