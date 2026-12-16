import { useEffect, useRef, useState } from 'react'
import { ArrowUpRightIcon, DownloadIcon, FileTextIcon } from 'lucide-react'
import { ApiError, documentPath, errorText } from '@/api/client'
import { useWorkspace } from '@/auth/AuthBoundary'
import type { Source, useSourceViewer } from '@/hooks/useSourceViewer'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button, buttonVariants } from '@/components/ui/button'
import { Sheet, SheetClose, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/components/ui/sheet'

const sourceTypes: Record<string, string> = {
  'application/pdf': '.pdf',
  'application/vnd.openxmlformats-officedocument.wordprocessingml.document': '.docx',
  'application/vnd.openxmlformats-officedocument.presentationml.presentation': '.pptx',
}

function SourceFile({ source }: { source: Source }) {
  const { api } = useWorkspace()
  const [result, setResult] = useState<{ url: string; extension: string } | { error: string }>()

  useEffect(() => {
    const abort = new AbortController()
    let url: string | undefined

    async function open() {
      try {
        const response = await api.request(
          `${documentPath(source.document_id)}/versions/${encodeURIComponent(source.version_id)}/source`,
          { signal: abort.signal },
        )
        const blob = await response.blob()
        abort.signal.throwIfAborted()
        if (!Object.hasOwn(sourceTypes, blob.type)) throw new Error('Invalid source type')
        const extension = sourceTypes[blob.type]
        url = URL.createObjectURL(blob)
        setResult({ url, extension })
      } catch (error) {
        if (abort.signal.aborted) return
        const unavailable = error instanceof ApiError && [403, 404, 410].includes(error.status)
        setResult({ error: unavailable ? 'Sumber tidak tersedia.' : errorText(error) })
      }
    }

    void open()
    return () => {
      abort.abort()
      if (url) URL.revokeObjectURL(url)
    }
  }, [api, source])

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-6 overflow-y-auto px-5 py-6 sm:px-6">
      <div className="flex items-start gap-3">
        <span className="document-mark" aria-hidden="true"><FileTextIcon /></span>
        <h3 className="min-w-0 pt-1 text-lg font-semibold wrap-anywhere">{source.file_name}</h3>
      </div>
      {(!!source.heading_path?.length || source.page_numbers !== undefined) && (
        <dl className="source-sheet-facts">
          {!!source.heading_path?.length && <div><dt>Bagian</dt><dd>{source.heading_path.join(' › ')}</dd></div>}
          {source.page_numbers !== undefined && <div><dt>Halaman</dt><dd>{source.page_numbers?.join(', ') || 'Tidak tersedia'}</dd></div>}
        </dl>
      )}
      {!result ? <p role="status" className="text-sm text-muted-foreground">Memeriksa akses sumber…</p> : 'error' in result ? (
        <Alert variant="destructive"><AlertDescription>{result.error}</AlertDescription></Alert>
      ) : (
        <div className="flex flex-wrap gap-2">
          {result.extension === '.pdf' && (
            <a className={buttonVariants({ variant: 'outline' })} href={result.url} target="_blank" rel="noopener noreferrer">
              <ArrowUpRightIcon data-icon="inline-start" aria-hidden="true" />Buka PDF (tab baru)
            </a>
          )}
          <a className={buttonVariants()} href={result.url} download={`sumber${result.extension}`}>
            <DownloadIcon data-icon="inline-start" aria-hidden="true" />Unduh sumber
          </a>
        </div>
      )}
    </div>
  )
}

export function SourceViewer({ source, trigger, close }: ReturnType<typeof useSourceViewer>['viewer']) {
  const closeButton = useRef<HTMLButtonElement>(null)
  return (
    <Sheet open={!!source} onOpenChange={(open) => { if (!open) close() }}>
      <SheetContent className="source-sheet" showCloseButton={false} initialFocus={closeButton} finalFocus={trigger}>
        <SheetHeader className="flex-row items-center justify-between gap-3 border-b border-border">
          <SheetTitle>Sumber dokumen</SheetTitle>
          <SheetDescription className="sr-only">Informasi halaman dan akses file sumber.</SheetDescription>
          <SheetClose render={<Button ref={closeButton} type="button" variant="outline" size="sm" />}>Tutup</SheetClose>
        </SheetHeader>
        {source && <SourceFile key={`${source.document_id}/${source.version_id}`} source={source} />}
      </SheetContent>
    </Sheet>
  )
}
