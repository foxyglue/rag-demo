import type { ReactNode } from 'react'
import { ChevronRightIcon } from 'lucide-react'
import type { Citation } from '@/api/types'
import { Bubble, BubbleContent } from '@/components/ui/bubble'
import { Button } from '@/components/ui/button'
import { Message, MessageContent, MessageHeader } from '@/components/ui/message'
import { Trace, TraceDescription, TraceLine, TraceTitle } from '@/components/ui/trace'
import type { useSourceViewer } from '@/hooks/useSourceViewer'

export function ChatMessage({ author, children, provisional = false }: {
  author: 'user' | 'assistant'; children: ReactNode; provisional?: boolean
}) {
  const byUser = author === 'user'
  const align = byUser ? 'end' : 'start'
  return (
    <Message align={align}>
      <MessageContent className="min-w-0">
        <MessageHeader className="message-label">{byUser ? 'Anda' : 'Asisten'}</MessageHeader>
        <Bubble align={align} variant={provisional ? 'outline' : byUser ? 'tinted' : 'ghost'}>
          <BubbleContent>{children}</BubbleContent>
        </Bubble>
      </MessageContent>
    </Message>
  )
}

export function CitedAnswer({ content, citations, open }: {
  content: string; citations: Citation[]; open: ReturnType<typeof useSourceViewer>['open']
}) {
  return (
    <>
      <p className="message-text">{content}</p>
      {citations.length > 0 && (
        <Trace className="citation-rail gap-0 *:has-[>[data-slot=trace-line]]:w-full" role="group" aria-label="Sitasi">
          {citations.map((citation) => (
            <Button key={citation.source_id} variant="ghost" onClick={(event) => open(citation, event.currentTarget)} aria-haspopup="dialog">
              <TraceLine className="w-full min-w-0 text-citation">
                <span className="citation-number">{citation.source_id}</span>
                <TraceTitle className="citation-label min-w-0 flex-1 overflow-visible text-clip whitespace-normal">
                  <span className="citation-name">{citation.file_name}</span>
                  {!!citation.page_numbers?.length && (
                    <TraceDescription className="citation-page text-citation">Halaman {citation.page_numbers.join(', ')}</TraceDescription>
                  )}
                </TraceTitle>
                <ChevronRightIcon aria-hidden="true" data-icon="inline-end" />
              </TraceLine>
            </Button>
          ))}
        </Trace>
      )}
    </>
  )
}
