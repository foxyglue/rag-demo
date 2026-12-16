import { useRef, useState } from 'react'
import type { Citation } from '@/api/types'

export type Source = Pick<Citation, 'document_id' | 'version_id' | 'file_name'>
  & Partial<Pick<Citation, 'heading_path' | 'page_numbers'>>

export function useSourceViewer() {
  const [source, setSource] = useState<Source>()
  const trigger = useRef<HTMLElement>(null)
  return {
    open: (item: Source, element: HTMLElement) => { trigger.current = element; setSource(item) },
    viewer: { source, trigger, close: () => setSource(undefined) },
  }
}
