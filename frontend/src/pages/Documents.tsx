import { useQueryClient } from '@tanstack/react-query'
import { FolderOpenIcon, PlusIcon, RefreshCwIcon } from 'lucide-react'
import { useRef, useState } from 'react'
import { errorText } from '@/api/client'
import { DocumentFileForm } from '@/component/DocumentFileForm'
import { DocumentRow, JobStatus } from '@/component/DocumentRow'
import { SourceViewer } from '@/component/SourceViewer'
import { jobsKey, useDocumentActions, useDocuments } from '@/hooks/documents'
import { useSourceViewer } from '@/hooks/useSourceViewer'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from '@/components/ui/empty'
import { Skeleton } from '@/components/ui/skeleton'

export function Documents() {
  const client = useQueryClient()
  const docs = useDocuments()
  const items = docs.data?.pages.flatMap((page) => page.items) ?? []
  const sourceViewer = useSourceViewer()
  const [adding, setAdding] = useState(false)
  const addButton = useRef<HTMLButtonElement>(null)
  const { action, deletions, submit } = useDocumentActions()

  function closeUpload() {
    setAdding(false)
    addButton.current?.focus()
  }

  return (
    <div className="documents-screen">
      <div className="screen-heading">
        <div><h1>Dokumen</h1><p>Kelola sumber yang dapat dicari dari chat.</p></div>
        <Button ref={addButton} size="lg" aria-expanded={adding} aria-controls={adding ? 'upload-panel' : undefined} onClick={() => setAdding((value) => !value)}>
          <PlusIcon data-icon="inline-start" aria-hidden="true" />Tambah dokumen
        </Button>
      </div>
      {adding && (
        <section id="upload-panel" className="upload-panel" aria-labelledby="upload-title">
          <h2 id="upload-title" className="font-semibold">Unggah file</h2>
          <DocumentFileForm busy={action.isPending}
            submit={(file, ocr) => submit({ kind: 'upload', path: '/documents', file, ocr, key: crypto.randomUUID() }, closeUpload)} />
        </section>
      )}
      {action.isPending && <p role="status" className="text-sm text-muted-foreground">Mengirim perubahan…</p>}
      {action.isSuccess && <p role="status" className="sr-only">Perubahan diterima.</p>}
      {action.isError && (
        <Alert variant="destructive">
          <AlertDescription>{errorText(action.error)}</AlertDescription>
          <Button variant="outline" size="sm" className="w-fit" onClick={() => action.variables && submit(action.variables, action.variables.kind === 'upload' ? closeUpload : undefined)}>
            Ulangi permintaan
          </Button>
        </Alert>
      )}
      <section className="flex flex-col gap-2" aria-labelledby="documents-title">
        <div className="document-section-header">
          <h2 id="documents-title" className="font-semibold">Daftar dokumen</h2>
          <Button variant="ghost" size="sm" onClick={() => {
            void docs.refetch()
            void client.invalidateQueries({ queryKey: jobsKey })
          }} disabled={docs.isFetching}><RefreshCwIcon data-icon="inline-start" aria-hidden="true" />Muat ulang daftar</Button>
        </div>
        {docs.isPending && <div role="status"><span className="sr-only">Memuat dokumen…</span><Skeleton className="h-20 w-full" /></div>}
        {docs.isError && <Alert variant="destructive"><AlertDescription>{errorText(docs.error)}</AlertDescription></Alert>}
        {docs.isSuccess && !items.length && (
          <Empty className="rounded-xl border border-dashed border-border bg-card">
            <EmptyHeader>
              <EmptyMedia variant="icon"><FolderOpenIcon /></EmptyMedia>
              <EmptyTitle>Belum ada dokumen.</EmptyTitle>
              <EmptyDescription>Tambahkan PDF, DOCX, atau PPTX untuk mulai mencari jawaban.</EmptyDescription>
            </EmptyHeader>
          </Empty>
        )}
        {!!items.length && (
          <div className="documents-list">
            {items.map((doc) => (
              <DocumentRow key={doc.id} doc={doc} busy={action.isPending} submit={submit} showSource={sourceViewer.open} />
            ))}
          </div>
        )}
        {Object.entries(deletions).filter(([id]) => !items.some((doc) => doc.id === id)).map(([id, job]) => (
          <div key={id} className="rounded-lg border border-border bg-card p-3">
            <h3 className="text-sm font-medium">Pembersihan dokumen</h3>
            <JobStatus id={job} busy={action.isPending} submit={submit} />
          </div>
        ))}
        {docs.hasNextPage && <Button variant="outline" className="w-fit" disabled={docs.isFetching} onClick={() => void docs.fetchNextPage()}>Muat dokumen berikutnya</Button>}
      </section>
      <SourceViewer {...sourceViewer.viewer} />
    </div>
  )
}
