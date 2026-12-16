import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { BookOpenTextIcon, PanelLeftIcon } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { errorText, jsonBody, sessionPath } from '@/api/client'
import type { Session } from '@/api/types'
import { useWorkspace } from '@/auth/AuthBoundary'
import { Conversation } from '@/component/Conversation'
import { SessionList } from '@/component/SessionList'
import { messageHistoryKey, sessionsKey, useChatSessions } from '@/hooks/useChatDelivery'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button, buttonVariants } from '@/components/ui/button'
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from '@/components/ui/empty'
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle, SheetTrigger } from '@/components/ui/sheet'

export function Chat() {
  const { api, abort } = useWorkspace()
  const client = useQueryClient()
  const [selectedId, setSelectedId] = useState<string>()
  const [created, setCreated] = useState<Session>()
  const [mobileSessions, setMobileSessions] = useState(false)
  const sessions = useChatSessions()
  const items = sessions.data?.pages.flatMap((page) => page.items) ?? []
  const displayed = created && !items.some((item) => item.id === created.id) ? [created, ...items] : items
  const selected = displayed.find((session) => session.id === selectedId)
  const create = useMutation({
    mutationFn: (title: string) => api.json<Session>('/sessions', jsonBody('POST', title ? { title } : {})),
    onSuccess: (session) => {
      if (abort.signal.aborted) return
      setCreated(session)
      setSelectedId(session.id)
      setMobileSessions(false)
      return client.invalidateQueries({ queryKey: sessionsKey })
    },
  })
  const remove = useMutation({
    mutationFn: (id: string) => api.request(sessionPath(id), { method: 'DELETE' }),
    onSuccess: (_, id) => {
      if (abort.signal.aborted) return
      setSelectedId((current) => current === id ? undefined : current)
      setCreated((current) => current?.id === id ? undefined : current)
      client.removeQueries({ queryKey: messageHistoryKey(id) })
      return client.invalidateQueries({ queryKey: sessionsKey })
    },
  })

  function createSession(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (create.isPending) return
    const form = event.currentTarget
    create.mutate(String(new FormData(form).get('title') ?? '').trim(), { onSuccess: () => form.reset() })
  }

  const sessionList = {
    sessions: displayed,
    selectedId,
    select: (session: Session) => { setSelectedId(session.id); setMobileSessions(false) },
    create: createSession,
    creating: create.isPending,
    loading: sessions.isPending,
    error: create.isError ? errorText(create.error) : sessions.isError ? errorText(sessions.error) : undefined,
    reload: sessions.isError ? () => void sessions.refetch() : undefined,
    more: sessions.hasNextPage ? () => void sessions.fetchNextPage() : undefined,
    fetching: sessions.isFetching,
  }

  return (
    <>
      <div className="screen-heading">
        <h1>Chat</h1>
        <div className="md:hidden">
          <Sheet open={mobileSessions} onOpenChange={setMobileSessions}>
            <SheetTrigger render={<Button variant="outline" />}>
              <PanelLeftIcon data-icon="inline-start" aria-hidden="true" />Sesi chat
            </SheetTrigger>
            <SheetContent side="left" className="session-sheet">
              <SheetHeader className="border-b border-border">
                <SheetTitle>Sesi chat</SheetTitle>
                <SheetDescription>Pilih sesi tersimpan atau buat sesi baru.</SheetDescription>
              </SheetHeader>
              <SessionList {...sessionList} />
            </SheetContent>
          </Sheet>
        </div>
      </div>
      {remove.isError && <Alert variant="destructive"><AlertDescription>{errorText(remove.error)}</AlertDescription></Alert>}
      <div className="chat-layout">
        <aside className="session-rail" aria-label="Daftar sesi">
          <h2 className="session-rail-title">Sesi chat</h2>
          <SessionList {...sessionList} />
        </aside>
        {selected ? (
          <Conversation key={selected.id} session={selected} deleting={remove.isPending}
            onSelectionSaved={(updated) => setCreated((current) => current?.id === updated.id ? updated : current)}
            remove={() => remove.mutate(selected.id)} />
        ) : (
          <section className="conversation-empty" aria-label="Percakapan">
            <Empty>
              <EmptyHeader>
                <EmptyMedia variant="icon"><BookOpenTextIcon /></EmptyMedia>
                <EmptyTitle>Mulai dari dokumen Anda</EmptyTitle>
                <EmptyDescription>Pilih sesi chat atau buat sesi baru untuk mengajukan pertanyaan.</EmptyDescription>
              </EmptyHeader>
              <EmptyContent>
                <Link to="/documents" className={buttonVariants({ variant: 'outline' })}>Buka dokumen</Link>
              </EmptyContent>
            </Empty>
          </section>
        )}
      </div>
    </>
  )
}
