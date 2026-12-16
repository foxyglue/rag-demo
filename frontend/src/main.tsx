import React from 'react'
import ReactDOM from 'react-dom/client'
import {
  createRootRoute, createRoute, createRouter, lazyRouteComponent, Outlet, RouterProvider, useLocation,
} from '@tanstack/react-router'
import { useEffect, useRef } from 'react'
import { AuthBoundary, useWorkspace } from '@/auth/AuthBoundary'
import { connectAuth } from '@/auth/firebase'
import { WorkspaceHeader } from '@/component/WorkspaceHeader'
import '@fontsource/ibm-plex-sans/latin-400.css'
import '@fontsource/ibm-plex-sans/latin-500.css'
import '@fontsource/ibm-plex-sans/latin-600.css'
import './style.css'

const auth = connectAuth()

function WorkspaceLayout() {
  const { name, logout } = useWorkspace()
  const pathname = useLocation({ select: (location) => location.pathname })
  const main = useRef<HTMLElement>(null)

  useEffect(() => { main.current?.focus() }, [pathname])

  return (
    <div className="workspace-frame">
      <a className="skip-link" href="#konten">Langsung ke konten</a>
      <WorkspaceHeader name={name} logout={logout} />
      <main id="konten" ref={main} tabIndex={-1} className="workspace-shell workspace-main"><Outlet /></main>
    </div>
  )
}

const rootRoute = createRootRoute({
  component: () => <AuthBoundary auth={auth}><WorkspaceLayout /></AuthBoundary>,
})
const chatRoute = createRoute({
  getParentRoute: () => rootRoute, path: '/', component: lazyRouteComponent(() => import('./pages/Chat'), 'Chat'),
})
const documentsRoute = createRoute({
  getParentRoute: () => rootRoute, path: '/documents', component: lazyRouteComponent(() => import('./pages/Documents'), 'Documents'),
})
const router = createRouter({ routeTree: rootRoute.addChildren([chatRoute, documentsRoute]) })

declare module '@tanstack/react-router' {
  interface Register {
    router: typeof router
  }
}

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode><RouterProvider router={router} /></React.StrictMode>,
)
