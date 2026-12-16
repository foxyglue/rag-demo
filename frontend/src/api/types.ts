export type Page<T> = { items: T[]; next_cursor: string | null }

export type Document = {
	id: string
	display_name: string
	active_version_id: string | null
	pending_version_id: string | null
	latest_job_id: string
	lifecycle_state: 'ACTIVE' | 'DELETING' | 'DELETED'
}

export type Job = {
	id: string
	state: 'QUEUED' | 'RUNNING' | 'SUCCEEDED' | 'FAILED' | 'CANCELLED'
	attempts: number
	last_error: string | null
	retryable: boolean
}

export type JobReceipt = { document_id: string; version_id: string | null; job_id: string }
export type OCR = 'auto' | 'off' | 'force'

export type Session = {
	id: string
	title: string
	selected_document_ids: string[] | null
}

export type Citation = {
	source_id: string
	document_id: string
	version_id: string
	file_name: string
	heading_path: string[]
	page_numbers: number[] | null
}

export type Turn = { id: string; sequence: number; created_at: string }
export type Assistant = Turn & {
	role: 'assistant'
	content: string | null
	status: 'streaming' | 'complete' | 'failed' | 'interrupted'
	user_message_id: string
	client_request_id: string
	citations: Citation[]
	error_code: string | null
}
export type Message = Assistant | (Turn & { role: 'user'; content: string })
export type Ask = { content: string; client_request_id: string; retry_of?: string }
