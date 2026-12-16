import { useId, useState } from 'react'
import { ChevronDownIcon, FilesIcon } from 'lucide-react'
import { errorText } from '@/api/client'
import type { Session } from '@/api/types'
import { useDocuments } from '@/hooks/documents'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { Field, FieldGroup, FieldLabel, FieldLegend, FieldSet } from '@/components/ui/field'
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group'

export function DocumentSelection({ session, save, busy }: {
  session: Session; save: (selection: string[] | null) => void; busy: boolean
}) {
  const docs = useDocuments()
  const [draft, setDraft] = useState(session.selected_document_ids)
  const id = useId()
  const items = docs.data?.pages.flatMap((page) => page.items)
    .filter((doc) => doc.lifecycle_state === 'ACTIVE') ?? []
  const missing = draft?.filter((docId) => !items.some((doc) => doc.id === docId)) ?? []

  return (
    <Collapsible className="flex flex-col gap-2">
      <CollapsibleTrigger render={<Button variant="ghost" size="sm" className="w-fit" />}>
        <FilesIcon data-icon="inline-start" aria-hidden="true" />
        {session.selected_document_ids === null ? 'Semua dokumen' : `${session.selected_document_ids.length} dokumen dipilih`}
        <ChevronDownIcon data-icon="inline-end" aria-hidden="true" />
      </CollapsibleTrigger>
      <CollapsibleContent className="scope-options">
        <form onSubmit={(event) => { event.preventDefault(); if (!busy) save(draft) }}>
          <FieldSet disabled={busy} className="gap-3">
            <FieldLegend variant="label">Cakupan pencarian</FieldLegend>
            <RadioGroup
              value={draft === null ? 'all' : 'selected'}
              onValueChange={(value) => setDraft(value === 'all' ? null : session.selected_document_ids ?? [])}
              aria-label="Cakupan pencarian"
            >
              <Field orientation="horizontal">
                <RadioGroupItem value="all" id={`${id}-all`} />
                <FieldLabel htmlFor={`${id}-all`}>Semua dokumen siap</FieldLabel>
              </Field>
              <Field orientation="horizontal">
                <RadioGroupItem value="selected" id={`${id}-selected`} />
                <FieldLabel htmlFor={`${id}-selected`}>Pilih dokumen (maksimal 20)</FieldLabel>
              </Field>
            </RadioGroup>
            {draft !== null && (
              <FieldGroup className="gap-2">
                {docs.isError && <Alert variant="destructive"><AlertDescription>{errorText(docs.error)}</AlertDescription></Alert>}
                {docs.isPending && <p role="status" className="text-sm">Memuat dokumen…</p>}
                {docs.isSuccess && !items.length && <p className="text-sm">Belum ada dokumen.</p>}
                {items.map((doc) => (
                  <Field key={doc.id} orientation="horizontal" data-disabled={!draft.includes(doc.id) && draft.length === 20}>
                    <Checkbox id={`${id}-${doc.id}`} checked={draft.includes(doc.id)}
                      disabled={!draft.includes(doc.id) && draft.length === 20}
                      onCheckedChange={(checked) => setDraft(checked === true ? [...draft, doc.id] : draft.filter((docId) => docId !== doc.id))}
                    />
                    <FieldLabel className="wrap-anywhere" htmlFor={`${id}-${doc.id}`}>
                      {doc.display_name}{doc.active_version_id ? '' : ' (belum siap)'}
                    </FieldLabel>
                  </Field>
                ))}
                {missing.length > 0 && <Button variant="outline" size="sm" type="button" className="w-fit" onClick={() => setDraft(draft.filter((docId) => !missing.includes(docId)))}>Hapus pilihan yang belum terlihat ({missing.length})</Button>}
                {docs.hasNextPage && <Button variant="outline" size="sm" type="button" className="w-fit" disabled={docs.isFetching} onClick={() => void docs.fetchNextPage()}>Muat dokumen berikutnya</Button>}
                {!draft.length && <p className="text-sm text-muted-foreground">Pilihan kosong tidak mencari dokumen.</p>}
              </FieldGroup>
            )}
            <Button type="submit" size="sm" className="w-fit" disabled={busy}>Simpan pilihan</Button>
          </FieldSet>
        </form>
      </CollapsibleContent>
    </Collapsible>
  )
}
