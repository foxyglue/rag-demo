import { useId, type FormEvent } from 'react'
import { CircleAlertIcon, MessageSquareTextIcon, PlusIcon } from 'lucide-react'
import type { Session } from '@/api/types'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Empty, EmptyHeader, EmptyTitle } from '@/components/ui/empty'
import { Field, FieldGroup, FieldLabel } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'

export function SessionList({ sessions, selectedId, select, create, creating, loading, error, reload, more, fetching }: {
  sessions: Session[]
  selectedId?: string
  select: (session: Session) => void
  create: (event: FormEvent<HTMLFormElement>) => void
  creating: boolean
  loading: boolean
  error?: string
  reload?: () => void
  more?: () => void
  fetching: boolean
}) {
  const title = useId()
  return (
    <div className="session-list">
      <form onSubmit={create}>
        <FieldGroup className="gap-2">
          <Field>
            <FieldLabel htmlFor={title}>Nama sesi (opsional)</FieldLabel>
            <Input id={title} name="title" maxLength={180} />
          </Field>
          <Button type="submit" disabled={creating} className="w-full">
            <PlusIcon data-icon="inline-start" aria-hidden="true" />Buat sesi
          </Button>
        </FieldGroup>
      </form>
      {creating && <p role="status" className="text-sm text-muted-foreground">Membuat sesi…</p>}
      {error && (
        <Alert variant="destructive">
          <CircleAlertIcon />
          <AlertDescription>{error}</AlertDescription>
          {reload && <Button variant="outline" size="sm" onClick={reload}>Muat ulang sesi</Button>}
        </Alert>
      )}
      {loading && <div role="status"><span className="sr-only">Memuat sesi…</span><Skeleton className="h-9 w-full" /></div>}
      {!loading && !error && sessions.length === 0 && (
        <Empty className="gap-2 px-2 py-5 md:p-3">
          <EmptyHeader><EmptyTitle className="text-sm">Belum ada sesi chat.</EmptyTitle></EmptyHeader>
        </Empty>
      )}
      <ul aria-label="Sesi tersimpan">
        {sessions.map((session) => (
          <li key={session.id}>
            <Button type="button" variant="ghost" className="w-full justify-start" aria-current={session.id === selectedId} onClick={() => select(session)}>
              <MessageSquareTextIcon data-icon="inline-start" aria-hidden="true" />
              <span className="min-w-0 truncate" title={session.title}>{session.title}</span>
            </Button>
          </li>
        ))}
      </ul>
      {more && <Button variant="outline" disabled={fetching} onClick={more}>Muat sesi berikutnya</Button>}
    </div>
  )
}
