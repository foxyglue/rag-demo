import { useQuery } from '@tanstack/react-query'

export function Health() {
  const health = useQuery({
    queryKey: ['health'],
    queryFn: async () => {
      const response = await fetch('/healthz', { signal: AbortSignal.timeout(5000) })
      if (!response.ok) throw new Error('API unavailable')
      const data: unknown = await response.json()
      if (
        typeof data !== 'object' || data === null ||
        !('status' in data) || data.status !== 'ok' ||
        !('service' in data) || data.service !== 'api' ||
        !('mode' in data) || data.mode !== 'mock'
      ) throw new Error('Unexpected health response')
      return 'API healthy · mock mode'
    },
    retry: false,
    refetchOnWindowFocus: false,
  })

  return (
    <main className="mx-auto max-w-2xl px-6 py-16">
      <p className="text-sm font-semibold uppercase tracking-widest text-teal-700">rag-demo / Phase 1</p>
      <h1 className="mt-4 text-4xl font-semibold tracking-tight">A foundation for grounded answers.</h1>
      <p className="mt-6 text-slate-600">Project initialization: API, CPU worker, and frontend. Document upload and chat arrive in later phases.</p>
      <div className="mt-8 rounded-xl border border-slate-200 bg-white p-6">
        <p role="status" aria-live="polite">
          {health.isPending ? 'Checking API…' : health.isError ? 'API unavailable. Start the API and try again.' : health.data}
        </p>
        <button
          className="mt-4 rounded-md bg-teal-800 px-4 py-2 font-medium text-white focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-teal-800 disabled:opacity-50"
          disabled={health.isFetching}
          onClick={() => void health.refetch()}
        >Check again</button>
      </div>
      <p className="mt-6 text-sm text-slate-500">Local mock mode. No AI provider calls or document processing.</p>
    </main>
  )
}
