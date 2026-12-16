import { useId, useState, type FormEvent } from 'react'
import { UploadIcon } from 'lucide-react'
import type { OCR } from '@/api/types'
import { Button } from '@/components/ui/button'
import { Field, FieldGroup, FieldLabel } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'

export function DocumentFileForm({ replacement = false, submit, busy }: {
  replacement?: boolean
  submit: (file: File, ocr: OCR) => void
  busy: boolean
}) {
  const [file, setFile] = useState<File>()
  const [ocr, setOcr] = useState<OCR>('auto')
  const pdf = file?.name.toLowerCase().endsWith('.pdf')
  const id = useId()

  function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (file && !busy) submit(file, !pdf && ocr === 'force' ? 'auto' : ocr)
  }

  return (
    <form onSubmit={send}>
      <FieldGroup className="file-form">
        <Field className="min-w-0 flex-1" data-disabled={busy}>
          <FieldLabel htmlFor={`${id}-file`}>{replacement ? 'File pengganti' : 'File PDF, DOCX, atau PPTX'}</FieldLabel>
          <Input id={`${id}-file`} type="file" accept=".pdf,.docx,.pptx" disabled={busy} required onChange={(event) => {
            setFile(event.target.files?.[0])
            setOcr('auto')
          }} />
        </Field>
        <Field className="w-auto" data-disabled={busy}>
          <FieldLabel htmlFor={`${id}-ocr`}>OCR</FieldLabel>
          <NativeSelect id={`${id}-ocr`} value={ocr} disabled={busy} onChange={(event) => setOcr(event.target.value as OCR)}>
            <NativeSelectOption value="auto">Otomatis</NativeSelectOption>
            <NativeSelectOption value="off">Nonaktif</NativeSelectOption>
            {pdf && <NativeSelectOption value="force">Paksa OCR PDF</NativeSelectOption>}
          </NativeSelect>
        </Field>
        <Button type="submit" disabled={busy || !file}><UploadIcon data-icon="inline-start" aria-hidden="true" />{replacement ? 'Unggah versi pengganti' : 'Unggah dokumen'}</Button>
      </FieldGroup>
    </form>
  )
}
