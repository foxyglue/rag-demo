import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { cursorPath, jobPath, jsonBody } from '@/api/client'
import type { Document, Job, JobReceipt, OCR, Page } from '@/api/types'
import { useWorkspace } from '@/auth/AuthBoundary'

export const jobsKey = ['jobs']
const jobKey = (id: string) => [...jobsKey, id]
const jobPollLimit = 40
const terminal = (job: Job) => ['SUCCEEDED', 'FAILED', 'CANCELLED'].includes(job.state)

export const documentKey = ['documents']

export function useDocuments() {
  const { api } = useWorkspace()
  return useInfiniteQuery({
    queryKey: documentKey,
    initialPageParam: null as string | null,
    queryFn: ({ pageParam, signal }) => api.json<Page<Document>>(cursorPath('/documents', pageParam), { signal }),
    getNextPageParam: (page) => page.next_cursor ?? undefined,
  })
}

type DocumentAction = (
  | { kind: 'upload' | 'replace'; path: string; file: File; ocr: OCR }
  | { kind: 'delete' | 'retry' | 'reindex'; path: string }
  | { kind: 'rename'; path: string; name: string }
) & { key: string }

export type SubmitDocumentAction = (action: DocumentAction, onAccepted?: () => void) => void

export function useDocumentActions() {
  const { api, abort } = useWorkspace()
  const client = useQueryClient()
  const [deletions, setDeletions] = useState<Record<string, string>>({})
  const action = useMutation({
    mutationFn: async (intent: DocumentAction) => {
      if (intent.kind === 'rename') return api.json<Document>(intent.path, jsonBody('PATCH', { display_name: intent.name }))
      const body = 'file' in intent ? new FormData() : undefined
      if (body && 'file' in intent) {
        body.append('file', intent.file)
        body.append('ocr_mode', intent.ocr)
      }
      return api.json<JobReceipt>(intent.path, {
        method: intent.kind === 'delete' ? 'DELETE' : 'POST',
        headers: { 'Idempotency-Key': intent.key },
        body,
      })
    },
    onSuccess: async (result, intent) => {
      if (abort.signal.aborted) return
      if ('job_id' in result) {
        if (intent.kind === 'delete') setDeletions((current) => ({ ...current, [result.document_id]: result.job_id }))
        await client.resetQueries({ queryKey: jobKey(result.job_id), exact: true })
      }
    },
    onSettled: () => {
      if (!abort.signal.aborted) return client.invalidateQueries({ queryKey: documentKey })
    },
  })

  const submit: SubmitDocumentAction = (intent, onAccepted) => action.mutate(intent, { onSuccess: onAccepted })

  return { action, deletions, submit }
}

export function useJobStatus(id: string) {
  const { api } = useWorkspace()
  const client = useQueryClient()
  const key = jobKey(id)
  const job = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => api.json<Job>(jobPath(id), { signal }),
    staleTime: Infinity,
    refetchInterval: ({ state }) => {
      if (!state.data || terminal(state.data) || state.status === 'error' || state.dataUpdateCount >= jobPollLimit) return false
      return Math.min(750 * 2 ** Math.floor((state.dataUpdateCount - 1) / 3), 5000)
    },
  })
  const state = job.data?.state
  const exhausted = (client.getQueryState(key)?.dataUpdateCount ?? 0) >= jobPollLimit
  const complete = !!job.data && terminal(job.data)
  useEffect(() => {
    if (complete) void client.invalidateQueries({ queryKey: documentKey })
  }, [client, complete, id, state])

  return { job, exhausted, complete, refresh: () => void client.resetQueries({ queryKey: key }) }
}
