import { apiDelete, apiGet, apiPost, apiPut } from './http'
import type { Mode } from './reports'

export interface Me {
  email: string
  is_admin: boolean
}

export const getMe = () => apiGet<Me>('/api/me')

export const getHealth = () => apiGet<{ status: string; version?: string }>('/api/health')

export const logout = () => apiPost<void>('/auth/logout')

export interface TokenUsage {
  model: string
  calls: number
  input_tokens: number
  cache_write_tokens: number
  cache_read_tokens: number
  output_tokens: number
  /** A list-price estimate; null where the agent has no price for the model. */
  cost_usd: number | null
}

export interface UsageReport {
  id: string
  kind: 'weekly' | 'ticker'
  symbol: string | null
  mode: Mode
  shortlist: number | null
  team: boolean | null
  as_of: string | null
  completed_at: string
  mine: boolean
  /** Null where nothing was counted, as for reports made before counting. */
  usage: TokenUsage | null
}

export const getTokenUsage = () => apiGet<{ reports: UsageReport[] }>('/api/token-usage')

export interface AllowedUser {
  email: string
  is_admin: boolean
}

export interface AuditEntry {
  id: number
  actor: string
  action: 'add' | 'remove' | 'grant_admin' | 'revoke_admin'
  target: string
  at: string
}

export const getAdminUsers = () => apiGet<{ users: AllowedUser[] }>('/api/admin/users')

export const addAdminUser = (email: string, is_admin: boolean) =>
  apiPost<AllowedUser>('/api/admin/users', { email, is_admin })

export const removeAdminUser = (email: string) =>
  apiDelete<{ email: string }>(`/api/admin/users/${encodeURIComponent(email)}`)

export const setUserAdmin = (email: string, is_admin: boolean) =>
  apiPut<AllowedUser>(`/api/admin/users/${encodeURIComponent(email)}/admin`, { is_admin })

export const getAudit = () => apiGet<{ entries: AuditEntry[] }>('/api/admin/audit')
