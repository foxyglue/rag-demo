import { initializeApp } from 'firebase/app'
import {
  browserPopupRedirectResolver, browserSessionPersistence, GoogleAuthProvider, initializeAuth,
  onAuthStateChanged, signInWithPopup, signOut,
} from 'firebase/auth'

const config = {
  apiKey: import.meta.env.VITE_FIREBASE_API_KEY,
  authDomain: import.meta.env.VITE_FIREBASE_AUTH_DOMAIN,
  projectId: import.meta.env.VITE_FIREBASE_PROJECT_ID,
  appId: import.meta.env.VITE_FIREBASE_APP_ID,
}

export type Identity = {
  uid: string
  displayName: string | null
  getIdToken: (forceRefresh?: boolean) => Promise<string>
}

export type AuthAdapter = {
  subscribe: (listener: (user: Identity | null) => void) => () => void
  login: () => Promise<unknown>
  logout: () => Promise<void>
}

export function connectAuth(): AuthAdapter | null {
  if (Object.values(config).some((value) => !value?.trim())) return null
  const auth = initializeAuth(initializeApp(config), {
    persistence: browserSessionPersistence,
    popupRedirectResolver: browserPopupRedirectResolver,
  })
  return {
    subscribe: (listener) => onAuthStateChanged(auth, listener),
    login: () => signInWithPopup(auth, new GoogleAuthProvider()),
    logout: () => signOut(auth),
  }
}
