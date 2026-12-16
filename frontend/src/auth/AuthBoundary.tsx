import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { createApi, type Api } from '@/api/client'
import type { AuthAdapter } from './firebase'
import { SignIn } from '@/pages/SignIn'

type Workspace = {
	uid: string
	name: string
	client: QueryClient
	api: Api
	abort: AbortController
	logout: () => void
}

const WorkspaceContext = createContext<Workspace | null>(null)

export function useWorkspace() {
	const scope = useContext(WorkspaceContext)
	if (!scope) throw new Error('Workspace unavailable')
	return scope
}

export function AuthBoundary({ auth, children }: { auth: AuthAdapter | null; children: ReactNode }) {
	const current = useRef<Workspace | null>(null)
	const [scope, setScope] = useState<Workspace | null>()
	const [busy, setBusy] = useState(false)
	const [notice, setNotice] = useState('')

	useEffect(() => {
		if (!auth) return

		function clear() {
			const previous = current.current
			current.current = null
			if (!previous) return
			previous.abort.abort()
			previous.client.clear()
		}

		const unsubscribe = auth.subscribe((user) => {
			if (user && current.current?.uid === user.uid) return
			clear()
			if (!user) {
				setScope(null)
				return
			}
			const abort = new AbortController()
			const client = new QueryClient({
				defaultOptions: { queries: { retry: false, refetchOnWindowFocus: false } },
			})
			const logout = (message = '') => {
				if (abort.signal.aborted) return
				clear()
				setScope(null)
				setNotice(message)
				setBusy(true)
				void auth.logout().catch(() => setNotice('Gagal mengakhiri sesi Firebase. Masuk kembali untuk mencoba lagi.'))
					.finally(() => setBusy(false))
			}
			const api = createApi((force) => user.getIdToken(force), () => {
				logout('Sesi masuk berakhir. Silakan masuk kembali.')
			}, abort.signal)
			const next = { uid: user.uid, name: user.displayName || 'Akun Google', abort, client, api, logout }
			current.current = next
			setScope(next)
		})
		return () => {
			unsubscribe()
			clear()
		}
	}, [auth])

	if (scope) {
		return (
			<WorkspaceContext.Provider key={scope.uid} value={scope}>
				<QueryClientProvider client={scope.client}>{children}</QueryClientProvider>
			</WorkspaceContext.Provider>
		)
	}

	function login() {
		if (!auth || busy) return
		setBusy(true)
		setNotice('')
		void auth.login().catch(() => setNotice('Gagal masuk dengan Google. Periksa konfigurasi atau izin popup.'))
			.finally(() => setBusy(false))
	}

	return <SignIn configured={!!auth} checking={scope === undefined} busy={busy} notice={notice} login={login} />
}
