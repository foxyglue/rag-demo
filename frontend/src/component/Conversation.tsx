import { useMutation, useQueryClient } from '@tanstack/react-query'
import { SendIcon, Trash2Icon } from 'lucide-react'
import { useRef, useState, type FormEvent } from 'react'
import { errorText, jsonBody, sessionPath } from '@/api/client'
import type { Session } from '@/api/types'
import { useWorkspace } from '@/auth/AuthBoundary'
import { sessionsKey, useChatDelivery, useChatHistory } from '@/hooks/useChatDelivery'
import { useSourceViewer } from '@/hooks/useSourceViewer'
import { ChatMessage, CitedAnswer } from './ChatMessage'
import { ConfirmAction } from './ConfirmAction'
import { DocumentSelection } from './DocumentSelection'
import { SourceViewer } from './SourceViewer'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from '@/components/ui/empty'
import { Field, FieldDescription, FieldGroup, FieldLabel } from '@/components/ui/field'
import {
  MessageScroller, MessageScrollerButton, MessageScrollerContent,
  MessageScrollerItem, MessageScrollerProvider, MessageScrollerViewport,
} from '@/components/ui/message-scroller'
import { Skeleton } from '@/components/ui/skeleton'
import { Textarea } from '@/components/ui/textarea'

export function Conversation({ session, remove, deleting, onSelectionSaved }: {
  session: Session; remove: () => void; deleting: boolean; onSelectionSaved: (session: Session) => void
}) {
  const { api, abort } = useWorkspace()
  const client = useQueryClient()
  const sourceViewer = useSourceViewer()
  const [confirming, setConfirming] = useState(false)
  const deleteTrigger = useRef<HTMLButtonElement>(null)
  const [draft, setDraft] = useState('')
  const { attempt, provisional, send, submitting } = useChatDelivery(session.id, deleting)
  const history = useChatHistory(session.id)
  const path = sessionPath(session.id)
  const messages = history.data?.pages.flatMap((page) => page.items) ?? []
  const select = useMutation({
    mutationFn: (selection: string[] | null) => api.json<Session>(path, jsonBody('PATCH', { selected_document_ids: selection })),
    onSuccess: (updated) => {
      if (abort.signal.aborted) return
      onSelectionSaved(updated)
      return client.invalidateQueries({ queryKey: sessionsKey })
    },
  })

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const content = draft.trim()
    if (select.isPending || !content || new TextEncoder().encode(content).length > 1800) return
    if (send({ content, client_request_id: crypto.randomUUID() })) setDraft('')
  }

  function retry(content: string, id: string) {
    void send({ content, client_request_id: crypto.randomUUID(), retry_of: id })
  }

  const result = attempt?.result
  const confirmedOutsideHistory = result?.kind === 'complete' && !messages.some((message) => message.id === result.id)
  const lastAttempts = new Map(messages.flatMap((message) =>
    message.role === 'assistant' ? [[message.user_message_id, message.id]] : [],
  ))
  const overLimit = new TextEncoder().encode(draft.trim()).length > 1800

  const showPendingQuestion = submitting && attempt && !attempt.payload.retry_of && !messages.some(
    (message) => message.role === 'assistant' && message.client_request_id === attempt.payload.client_request_id,
  )

  return (
    <section className="conversation" aria-label="Percakapan">
      <div className="conversation-heading">
        <h2 title={session.title}>{session.title}</h2>
        <Button ref={deleteTrigger} variant="ghost" size="sm" disabled={deleting} onClick={() => setConfirming(true)}>
          <Trash2Icon data-icon="inline-start" aria-hidden="true" />Hapus sesi
        </Button>
      </div>
      <MessageScrollerProvider autoScroll>
        <MessageScroller className="min-h-0 flex-1">
          <MessageScrollerViewport aria-label="Riwayat pesan">
            <MessageScrollerContent className="transcript-inner gap-4" aria-busy={submitting}>
              {history.isPending && (
                <MessageScrollerItem messageId="loading">
                  <div role="status" className="flex flex-col gap-2">
                    <span className="sr-only">Memuat riwayat…</span>
                    <Skeleton className="h-5 w-2/3" /><Skeleton className="h-5 w-1/2" />
                  </div>
                </MessageScrollerItem>
              )}
              {history.isError && (
                <MessageScrollerItem messageId="history-error">
                  <Alert variant="destructive">
                    <AlertDescription>{errorText(history.error)}</AlertDescription>
                    <Button variant="outline" size="sm" onClick={() => void history.refetch()}>Muat ulang riwayat</Button>
                  </Alert>
                </MessageScrollerItem>
              )}
              {history.isSuccess && !messages.length && !submitting && (
                <MessageScrollerItem messageId="empty">
                  <Empty className="min-h-44">
                    <EmptyHeader>
                      <EmptyTitle>Belum ada pesan</EmptyTitle>
                      <EmptyDescription>Ajukan pertanyaan tentang dokumen Anda.</EmptyDescription>
                    </EmptyHeader>
                  </Empty>
                </MessageScrollerItem>
              )}
              {messages.map((message) => {
                const original = message.role === 'assistant' && messages.find((item) => item.id === message.user_message_id)
                const canRetry = message.role === 'assistant' && (message.status === 'failed' || message.status === 'interrupted')
                  && lastAttempts.get(message.user_message_id) === message.id && !history.hasNextPage
                  && message.id !== result?.id && original && original.role === 'user'
                return (
                  <MessageScrollerItem key={message.id} messageId={message.id} scrollAnchor={message.role === 'user'}>
                    <ChatMessage author={message.role}>
                      {message.role === 'user' ? <p className="message-text">{message.content}</p> : message.status === 'complete' ? (
                        <CitedAnswer content={message.content ?? ''} citations={message.citations} open={sourceViewer.open} />
                      ) : (
                        <p className="text-sm text-muted-foreground">{message.status === 'streaming' ? 'Jawaban sedang diproses.' : `Jawaban gagal atau terputus (${message.error_code ?? message.status}).`}</p>
                      )}
                      {canRetry && original && <Button variant="outline" size="sm" disabled={submitting || select.isPending || deleting} onClick={() => retry(original.content, message.id)}>Coba ulang pesan</Button>}
                      {message.role === 'assistant' && message.status === 'streaming' && (
                        <Button variant="outline" size="sm" disabled={submitting || history.isFetching} onClick={() => void history.refetch()}>Periksa riwayat</Button>
                      )}
                    </ChatMessage>
                  </MessageScrollerItem>
                )
              })}
              {history.hasNextPage && (
                <MessageScrollerItem messageId="pagination">
                  <Button variant="outline" size="sm" disabled={history.isFetching} onClick={() => void history.fetchNextPage()}>Muat pesan berikutnya</Button>
                </MessageScrollerItem>
              )}
              {confirmedOutsideHistory && (
                <MessageScrollerItem messageId={result.id}>
                  <ChatMessage author="assistant"><CitedAnswer content={result.content} citations={result.citations} open={sourceViewer.open} /></ChatMessage>
                </MessageScrollerItem>
              )}
              {showPendingQuestion && (
                <MessageScrollerItem messageId={`question-${attempt.payload.client_request_id}`} scrollAnchor>
                  <ChatMessage author="user"><p className="message-text">{attempt.payload.content}</p></ChatMessage>
                </MessageScrollerItem>
              )}
              {submitting && (
                <MessageScrollerItem messageId="provisional">
                  <ChatMessage author="assistant" provisional>
                    <p role="status" className="text-sm font-medium text-muted-foreground">Jawaban sementara</p>
                    <p className="message-text" data-testid="provisional-answer">{provisional}</p>
                  </ChatMessage>
                </MessageScrollerItem>
              )}
              {!submitting && attempt && (attempt.error || (result && result.kind !== 'complete')) && (
                <MessageScrollerItem messageId="attempt-status">
                  <Alert variant={result?.kind === 'streaming' ? 'default' : 'destructive'} role={result?.kind === 'streaming' ? 'status' : 'alert'}>
                    {attempt.error && <AlertDescription>{attempt.error}</AlertDescription>}
                    {result?.kind === 'streaming' && <AlertDescription>Permintaan masih diproses. Periksa kembali setelah beberapa saat.</AlertDescription>}
                    {(result?.kind === 'failed' || result?.kind === 'interrupted') && <AlertDescription>Jawaban gagal atau terputus ({result.code ?? result.kind}).</AlertDescription>}
                    {(attempt.error || result?.kind === 'streaming') && (
                      <Button variant="outline" size="sm" disabled={deleting || select.isPending} onClick={() => void send(attempt.payload)}>Periksa permintaan</Button>
                    )}
                    {(result?.kind === 'failed' || result?.kind === 'interrupted') && (
                      <Button variant="outline" size="sm" disabled={deleting || select.isPending} onClick={() => retry(attempt.payload.content, result.id)}>Coba ulang jawaban</Button>
                    )}
                  </Alert>
                </MessageScrollerItem>
              )}
            </MessageScrollerContent>
          </MessageScrollerViewport>
          <MessageScrollerButton aria-label="Ke pesan terbaru" />
        </MessageScroller>
      </MessageScrollerProvider>
      {result?.kind === 'complete' && <p role="status" className="sr-only">Jawaban selesai.</p>}
      <div className="composer-shell">
        <div className="composer-inner">
          <DocumentSelection key={JSON.stringify(session.selected_document_ids)} session={session}
            busy={select.isPending || submitting || deleting} save={select.mutate} />
          {select.isError && <Alert variant="destructive"><AlertDescription>{errorText(select.error)}</AlertDescription></Alert>}
          {select.isPending && <p role="status" className="text-sm text-muted-foreground">Menyimpan pilihan…</p>}
          <form className="composer-editor" onSubmit={onSubmit}>
            <FieldGroup className="min-w-0 flex-1">
              <Field data-invalid={overLimit}>
                <FieldLabel htmlFor="question" className="sr-only">Pertanyaan</FieldLabel>
                <Textarea id="question" value={draft} onChange={(event) => setDraft(event.target.value)} rows={1}
                  placeholder="Tanyakan isi dokumen Anda" aria-invalid={overLimit || undefined} aria-describedby={overLimit ? 'question-limit' : undefined} />
                {overLimit && <FieldDescription id="question-limit">Pertanyaan maksimal 1.800 byte UTF-8.</FieldDescription>}
              </Field>
            </FieldGroup>
            <Button type="submit" size="lg" disabled={!draft.trim() || overLimit || submitting || select.isPending || deleting}>
              <SendIcon data-icon="inline-start" aria-hidden="true" />Kirim
            </Button>
          </form>
        </div>
      </div>
      <SourceViewer {...sourceViewer.viewer} />
      <ConfirmAction open={confirming} setOpen={setConfirming} heading="Hapus sesi ini?"
        description={`Riwayat “${session.title}” akan dihapus.`} action="Hapus sesi" confirm={remove} trigger={deleteTrigger} />
    </section>
  )
}
