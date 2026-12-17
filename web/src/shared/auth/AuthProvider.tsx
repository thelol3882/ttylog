'use client';

import {createContext, type ReactNode, useContext} from 'react';

import type {SessionUser} from './auth.config';

export type {SessionUser};

interface AuthContextValue {
    user: SessionUser | null;
}

const AuthContext = createContext<AuthContextValue>({user: null});

/**
 * Client hook to read the server-seeded initial user. If you also sync the
 * live session into a store (Redux/Zustand via the AuthSync pattern in
 * integration.example.ts), prefer that store for anything that can change
 * after login (e.g. role checks), since this context only holds the SSR seed.
 */
export function useUser(): SessionUser | null {
    return useContext(AuthContext).user;
}

interface AuthProviderProps {
    children: ReactNode;
    initialUser: SessionUser | null;
}

/**
 * Seeds client components with the SSR-resolved user so there is no
 * authenticated→unauthenticated flash on first render. Feed `initialUser`
 * from `getCurrentUser()` (dal.ts) in your root layout.
 */
export function AuthProvider({children, initialUser}: AuthProviderProps) {
    return (
        <AuthContext.Provider value={{user: initialUser}}>
            {children}
        </AuthContext.Provider>
    );
}
