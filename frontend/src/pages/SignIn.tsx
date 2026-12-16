import { AlertCircleIcon, LogInIcon } from 'lucide-react'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { BrandMark } from '@/component/WorkspaceHeader'

export function SignIn({ configured, checking, busy, notice, login }: {
  configured: boolean
  checking: boolean
  busy: boolean
  notice: string
  login: () => void
}) {
  return (
    <main className="login-layout">
      <div className="login-frame">
        <BrandMark />
        <div className="flex flex-col gap-3">
          <h1>Rag Demo</h1>
          <p className="text-muted-foreground">Unggah dokumen pribadi, ajukan pertanyaan, dan periksa sumber jawaban.</p>
        </div>
        {!configured ? (
          <Alert role="status"><AlertCircleIcon /><AlertDescription>Konfigurasi Firebase Web belum tersedia. Lihat README untuk pengaturan lokal.</AlertDescription></Alert>
        ) : checking ? (
          <div role="status" className="flex flex-col gap-2 text-sm text-muted-foreground">
            Memeriksa sesi masuk…
            <Skeleton className="h-9 w-40" />
          </div>
        ) : (
          <Button size="lg" className="w-fit" disabled={busy} onClick={login}>
            <LogInIcon data-icon="inline-start" aria-hidden="true" />
            {busy ? 'Memproses sesi…' : 'Masuk dengan Google'}
          </Button>
        )}
        {notice && <Alert variant="destructive"><AlertCircleIcon /><AlertDescription>{notice}</AlertDescription></Alert>}
      </div>
    </main>
  )
}
