import { EllipsisIcon, FileTextIcon } from 'lucide-react'
import { useId, useRef, useState } from 'react'
import { documentPath, errorText, jobPath } from '@/api/client'
import type { Document, Job } from '@/api/types'
import { useJobStatus, type SubmitDocumentAction } from '@/hooks/documents'
import type { useSourceViewer } from '@/hooks/useSourceViewer'
import { ConfirmAction } from './ConfirmAction'
import { DocumentFileForm } from './DocumentFileForm'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { DropdownMenu, DropdownMenuContent, DropdownMenuGroup, DropdownMenuItem, DropdownMenuTrigger } from '@/components/ui/dropdown-menu'
import { Field, FieldGroup, FieldLabel } from '@/components/ui/field'
import { Input } from '@/components/ui/input'

const jobLabels: Record<Job['state'], string> = {
  QUEUED: 'Dalam antrean',
  RUNNING: 'Sedang diproses',
  SUCCEEDED: 'Selesai',
  FAILED: 'Gagal',
  CANCELLED: 'Dibatalkan',
}

export function JobStatus({ id, busy, submit, hideSuccess }: { id: string; busy: boolean; submit: SubmitDocumentAction; hideSuccess?: boolean }) {
  const { job, exhausted, complete, refresh } = useJobStatus(id)

  return (
    <div className="flex flex-col items-start gap-1.5 text-sm text-muted-foreground">
      {job.data && (!hideSuccess || job.data.state !== 'SUCCEEDED') && (
        <p role="status"><strong className="font-medium">{jobLabels[job.data.state]}</strong>
          {job.data.attempts > 0 && <span className="ml-2 text-xs">Percobaan {job.data.attempts}</span>}
          {job.data.last_error && <span className="block text-xs wrap-anywhere">{job.data.last_error}</span>}
        </p>
      )}
      {job.isPending && <p role="status">Memuat status job…</p>}
      {job.isError && <p role="alert" className="text-destructive">{errorText(job.error)}</p>}
      {exhausted && !complete && !job.isError && <p role="status">Pemantauan job dijeda.</p>}
      {(job.isError || (exhausted && !complete)) && (
        <Button variant="outline" size="sm" onClick={refresh}>Periksa status lagi</Button>
      )}
      {job.data?.state === 'FAILED' && job.data.retryable && (
        <Button variant="outline" size="sm" disabled={busy} onClick={() => submit({ kind: 'retry', path: `${jobPath(id)}/retry`, key: crypto.randomUUID() })}>Coba ulang job</Button>
      )}
    </div>
  )
}

export function DocumentRow({ doc, busy, submit, showSource }: {
  doc: Document; busy: boolean; submit: SubmitDocumentAction; showSource: ReturnType<typeof useSourceViewer>['open']
}) {
  const [editor, setEditor] = useState<'rename' | 'replace'>()
  const [confirming, setConfirming] = useState(false)
  const menuTrigger = useRef<HTMLButtonElement>(null)
  const nameId = useId()
  const active = doc.lifecycle_state === 'ACTIVE'
  const path = documentPath(doc.id)
  const activeVersion = active ? doc.active_version_id : null

  function closeEditor() {
    setEditor(undefined)
    menuTrigger.current?.focus()
  }

  return (
    <article className="document-row">
      <div className="document-info">
        <span className="document-mark" aria-hidden="true"><FileTextIcon /></span>
        <div className="min-w-0">
          <h3 className="font-semibold wrap-anywhere">{doc.display_name}</h3>
          {activeVersion && (
            <>
              <p className="document-version">Versi aktif <code title={activeVersion}>{activeVersion}</code></p>
              <Button variant="link" size="sm" className="-ml-2.5" aria-haspopup="dialog"
                onClick={(event) => showSource({ document_id: doc.id, version_id: activeVersion, file_name: doc.display_name }, event.currentTarget)}>Buka versi aktif</Button>
            </>
          )}
        </div>
      </div>
      <div className="document-status flex flex-col items-start gap-2">
        <div className="flex flex-wrap gap-1.5">
          {activeVersion ? (
            <Badge variant="secondary" className="bg-positive-surface text-positive">Siap</Badge>
          ) : <Badge variant="outline">{active ? 'Belum siap' : 'Menghapus'}</Badge>}
          {active && activeVersion && doc.pending_version_id && <Badge variant="outline">Versi pengganti</Badge>}
        </div>
        {active && doc.pending_version_id && <p className="document-version my-0">Versi menunggu <code title={doc.pending_version_id}>{doc.pending_version_id}</code></p>}
        <JobStatus id={doc.latest_job_id} busy={busy} submit={submit} hideSuccess={!!activeVersion && !doc.pending_version_id} />
      </div>
      {active && (
        <div className="document-actions">
          <DropdownMenu>
            <DropdownMenuTrigger render={<Button ref={menuTrigger} variant="outline" size="icon" disabled={busy} aria-label="Kelola dokumen" />}>
              <EllipsisIcon aria-hidden="true" />
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuGroup>
                <DropdownMenuItem onClick={() => setEditor('rename')}>Ubah nama</DropdownMenuItem>
                <DropdownMenuItem onClick={() => setEditor('replace')}>Ganti file</DropdownMenuItem>
                {activeVersion && <DropdownMenuItem onClick={() => submit({ kind: 'reindex', path: `${path}/reindex`, key: crypto.randomUUID() })}>Indeks ulang</DropdownMenuItem>}
                <DropdownMenuItem variant="destructive" onClick={() => setConfirming(true)}>Hapus dokumen</DropdownMenuItem>
              </DropdownMenuGroup>
            </DropdownMenuContent>
          </DropdownMenu>
          <ConfirmAction open={confirming} setOpen={setConfirming} heading="Hapus dokumen ini?"
            description={`“${doc.display_name}” dan versinya akan dihapus.`} action="Hapus dokumen" trigger={menuTrigger}
            confirm={() => submit({ kind: 'delete', path, key: crypto.randomUUID() })} />
        </div>
      )}
      {active && editor && (
        <section className="document-editor flex flex-col gap-3" aria-label={editor === 'rename' ? 'Ubah nama dokumen' : 'Ganti file dokumen'}>
          {editor === 'rename' ? (
            <form onSubmit={(event) => {
              event.preventDefault()
              if (busy) return
              const name = String(new FormData(event.currentTarget).get('name') ?? '').trim()
              if (name) submit({ kind: 'rename', path, name, key: crypto.randomUUID() }, closeEditor)
            }}>
              <FieldGroup className="file-form">
                <Field data-disabled={busy}>
                  <FieldLabel htmlFor={nameId}>Nama dokumen</FieldLabel>
                  <Input id={nameId} name="name" defaultValue={doc.display_name} maxLength={180} required disabled={busy} />
                </Field>
                <Button type="submit" disabled={busy}>Simpan nama</Button>
              </FieldGroup>
            </form>
          ) : (
            <DocumentFileForm replacement busy={busy}
              submit={(file, ocr) => submit({ kind: 'replace', path: `${path}/versions`, file, ocr, key: crypto.randomUUID() }, closeEditor)} />
          )}
          <Button variant="ghost" size="sm" className="w-fit" onClick={closeEditor}>Tutup formulir</Button>
        </section>
      )}
    </article>
  )
}
