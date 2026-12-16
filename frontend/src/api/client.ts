export class ApiError extends Error {
  constructor(readonly status: number, readonly code: string, readonly retryable = false) {
    super(code)
  }
}

const problemMessages: Record<string, string> = {
  FILE_LIMIT: 'Ukuran file melebihi batas unggahan.',
  PAGE_LIMIT: 'Jumlah halaman atau slide melebihi batas.',
  UNSUPPORTED_FORMAT: 'Pilih file PDF, DOCX, atau PPTX.',
  MALFORMED_FILE: 'File tidak bisa dibaca. Periksa file lalu coba lagi.',
  PENDING_VERSION: 'Dokumen masih memiliki versi yang sedang diproses.',
  GENERATION_ACTIVE: 'Sesi ini masih memproses jawaban. Periksa riwayat atau coba lagi nanti.',
  QUERY_BUDGET: 'Pertanyaan melebihi kapasitas pemrosesan. Persingkat pertanyaan.',
  RETRY_NOT_ALLOWED: 'Percobaan ulang tidak tersedia untuk operasi ini.',
}

export function errorText(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 401) return 'Sesi masuk berakhir. Silakan masuk kembali.'
    if (error.status === 429) return 'Kuota tercapai. Silakan coba lagi nanti.'
    return problemMessages[error.code] ?? `Permintaan gagal (${error.code}).`
  }
  return 'Koneksi atau respons bermasalah. Silakan coba lagi.'
}

export function createApi(
  getToken: (forceRefresh: boolean) => Promise<string>,
  expire: () => void,
  scope: AbortSignal,
) {
  async function request(path: string, init: RequestInit = {}) {
    const signal = init.signal ? AbortSignal.any([scope, init.signal]) : scope
    async function send(forceRefresh: boolean) {
      signal.throwIfAborted()
      const token = await getToken(forceRefresh).catch((error: unknown) => {
        const code = error && typeof error === 'object' && 'code' in error ? error.code : null
        if (code === 'auth/user-token-expired' || code === 'auth/invalid-user-token' ||
            code === 'auth/user-disabled' || code === 'auth/user-signed-out') {
          if (!signal.aborted) expire()
          throw new ApiError(401, 'AUTH_EXPIRED')
        }
        throw error
      })
      signal.throwIfAborted()
      const headers = new Headers(init.headers)
      headers.set('Authorization', `Bearer ${token}`)
      return fetch(`/api/v1${path}`, {
        ...init, headers, signal, cache: 'no-store', redirect: 'error',
      })
    }

    let response = await send(false)
    if (response.status === 401) {
      await response.body?.cancel()
      response = await send(true)
    }
    if (!response.ok) {
      if (response.status === 401 && !signal.aborted) expire()
      const body = await response.json().catch(() => null)
      const code = body?.error?.code
      throw new ApiError(
        response.status,
        typeof code === 'string' && /^[A-Z0-9_]{1,80}$/.test(code) ? code : `HTTP_${response.status}`,
        body?.error?.retryable === true,
      )
    }
    return response
  }

  return {
    request,
    async json<T>(path: string, init?: RequestInit): Promise<T> {
      return (await request(path, init)).json()
    },
  }
}

export type Api = ReturnType<typeof createApi>

export function jsonBody(method: 'POST' | 'PATCH', body: unknown): RequestInit {
  return { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
}

export function cursorPath(path: string, cursor: string | null, limit = 20) {
  const query = new URLSearchParams({ limit: String(limit) })
  if (cursor !== null) query.set('cursor', cursor)
  return `${path}?${query}`
}

export const documentPath = (id: string) => `/documents/${encodeURIComponent(id)}`
export const sessionPath = (id: string) => `/sessions/${encodeURIComponent(id)}`

export const jobPath = (id: string) => `/jobs/${encodeURIComponent(id)}`
