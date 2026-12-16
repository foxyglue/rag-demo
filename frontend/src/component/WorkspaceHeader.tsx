import { Link } from '@tanstack/react-router'
import { BookOpenTextIcon, FilesIcon, LogOutIcon, MessageSquareTextIcon } from 'lucide-react'
import { Button } from '@/components/ui/button'

export function BrandMark() {
  return <span className="brand-mark" aria-hidden="true"><BookOpenTextIcon /></span>
}

export function WorkspaceHeader({ name, logout }: { name: string; logout: () => void }) {
  return (
    <header className="workspace-header">
      <div className="workspace-shell workspace-bar">
        <div className="workspace-brand"><BrandMark /><span>Rag Demo</span></div>
        <nav className="workspace-nav" aria-label="Navigasi utama">
          <Link to="/" activeOptions={{ exact: true }}><MessageSquareTextIcon aria-hidden="true" />Chat</Link>
          <Link to="/documents"><FilesIcon aria-hidden="true" />Dokumen</Link>
        </nav>
        <div className="workspace-account">
          <span className="workspace-account-name" title={name}>{name}</span>
          <Button variant="ghost" size="sm" onClick={() => logout()}>
            <LogOutIcon data-icon="inline-start" aria-hidden="true" />Keluar
          </Button>
        </div>
      </div>
    </header>
  )
}
