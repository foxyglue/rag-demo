import { useInfiniteQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { ApiError, cursorPath, errorText, jsonBody, sessionPath } from '@/api/client'
import { readDelivery, type Delivery } from '@/api/stream'
import type { Ask, Message, Page, Session } from '@/api/types'
import { useWorkspace } from '@/auth/AuthBoundary'

export const sessionsKey = ['sessions']
export const messageHistoryKey = (sessionId: string) => ['messages', sessionId]
const messagesPath = (sessionId: string) => `${sessionPath(sessionId)}/messages`

export function useChatSessions() {
  const { api } = useWorkspace()
  return useInfiniteQuery({
    queryKey: sessionsKey,
    initialPageParam: null as string | null,
    queryFn: ({ pageParam, signal }) => api.json<Page<Session>>(cursorPath('/sessions', pageParam), { signal }),
    getNextPageParam: (page) => page.next_cursor ?? undefined,
  })
}

export function useChatHistory(sessionId: string) {
  const { api } = useWorkspace()
  return useInfiniteQuery({
    queryKey: messageHistoryKey(sessionId),
    initialPageParam: null as string | null,
    queryFn: ({ signal, pageParam }) => api.json<Page<Message>>(cursorPath(messagesPath(sessionId), pageParam), { signal }),
    getNextPageParam: (page) => page.next_cursor ?? undefined,
  })
}

export function useChatDelivery(sessionId: string, deleting: boolean) {
  const { api, abort } = useWorkspace()
  const client = useQueryClient()
  const [provisional, setProvisional] = useState('')
  const [attempt, setAttempt] = useState<{ payload: Ask; result?: Delivery; error?: string }>()
  const [submitting, setSubmitting] = useState(false)
  const request = useRef<AbortController | null>(null)

  useEffect(() => () => request.current?.abort(), [])

  function send(payload: Ask) {
    if (request.current || deleting) return false
    const controller = new AbortController()
    request.current = controller
    setSubmitting(true)
    setAttempt({ payload })
    setProvisional('')
    void deliver(payload, controller)
    return true
  }

  async function deliver(payload: Ask, controller: AbortController) {
    try {
      const response = await api.request(messagesPath(sessionId), { ...jsonBody('POST', payload), signal: controller.signal })
      const result = await readDelivery(response, setProvisional)
      if (!controller.signal.aborted && !abort.signal.aborted) setAttempt({ payload, result })
    } catch (error) {
      if (!controller.signal.aborted && !abort.signal.aborted) {
        if (error instanceof ApiError && error.status < 500) {
          setAttempt({ payload, error: errorText(error) })
        } else {
          setAttempt({ payload, error: 'Koneksi terputus atau jawaban belum terkonfirmasi. Periksa permintaan untuk memulihkan hasilnya.' })
        }
      }
    } finally {
      request.current = null
      if (!controller.signal.aborted && !abort.signal.aborted) {
        setSubmitting(false)
        setProvisional('')
        void client.invalidateQueries({ queryKey: messageHistoryKey(sessionId) })
      }
    }
  }

  return { attempt, provisional, send, submitting }
}
