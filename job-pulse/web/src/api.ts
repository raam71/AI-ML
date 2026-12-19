export interface JobItem {
  job_id: string
  title: string
  company: string
  location: string
  job_url: string
  posted_date: string
  source: string
  description_available: boolean
  enrich_attempts: number
  last_enrich_error: string | null
  skills: string | null
  seniority: string | null
  experience_required: string | null
  work_mode: string | null
  ai_model: string | null
  ai_prompt_version: string | null
  ai_enriched_at: string | null
}

export interface JobDetail extends Omit<JobItem, 'description_available'> {
  description: string | null
}

export interface JobStats {
  total_jobs: number
  enriched_jobs: number
  pending_enrichment: number
  top_companies: { company: string; count: number }[]
}

export interface PipelineResult {
  runs: {
    source: string
    status: 'success' | 'partial' | 'failed'
    raw_records: number
    jobs_upserted: number
    error_message: string | null
  }[]
}

export interface PipelineRunItem {
  id: number
  source: string
  keywords: string
  status: string
  raw_records: number
  jobs_upserted: number
  error_message: string | null
  started_at: string
  finished_at: string | null
}

export interface EnrichmentResult {
  requested_jobs: number
  descriptions_saved: number
  skipped_or_failed: number
  errors: Record<string, number>
}

export interface AiEnrichmentResult {
  requested: number
  processed: number
  failed: number
  total_tokens: number
  model: string
  prompt_version: string
  errors: string[]
}

export interface TopSkill {
  skill: string
  count: number
}

export interface AuthUser {
  id: number
  email: string
  role: 'admin' | 'user'
  resume_text: string | null
}

export interface AuthResponse {
  access_token: string
  token_type: string
  user: AuthUser
}

export interface TailoredResume {
  id: number
  job_id: string
  match_score: number
  created_at: string
  cached: boolean
}

const API_BASE = import.meta.env.VITE_API_BASE ?? 'http://127.0.0.1:8000'

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers)
  const token = localStorage.getItem('jobpulse_token')
  if (token) headers.set('Authorization', `Bearer ${token}`)
  if (init?.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
  const response = await fetch(`${API_BASE}${path}`, { ...init, headers })
  if (!response.ok) {
    let detail = `Request failed (${response.status})`
    try {
      const body = (await response.json()) as { detail?: string }
      if (body.detail) detail = body.detail
    } catch {
      // Keep the useful HTTP status message when the server response isn't JSON.
    }
    throw new Error(detail)
  }
  return response.json() as Promise<T>
}

export function authenticate(email: string, password: string, register = false): Promise<AuthResponse> {
  return request<AuthResponse>(register ? '/auth/register' : '/auth/login', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  })
}

export function fetchCurrentUser(): Promise<AuthUser> {
  return request<AuthUser>('/users/me')
}

export function saveBaseResume(resume_text: string): Promise<AuthUser> {
  return request<AuthUser>('/users/me/resume', { method: 'PUT', body: JSON.stringify({ resume_text }) })
}

export function fetchStats(): Promise<JobStats> {
  return request<JobStats>('/jobs/stats')
}

export function fetchTopSkills(limit = 8): Promise<TopSkill[]> {
  return request<TopSkill[]>(`/jobs/top-skills?limit=${limit}`)
}

export function fetchJobRoles(days = 17, source = ''): Promise<string[]> {
  const params = new URLSearchParams({ days: String(days) })
  if (source) params.set('source', source)
  return request<string[]>(`/jobs/roles?${params.toString()}`)
}

export function fetchJobs(
  days = 17,
  company = '',
  source = '',
  role = '',
  location = '',
  descriptionStatus = '',
  keywords = '',
  experience = '',
  workMode = '',
  limit = 10,
): Promise<JobItem[]> {
  const params = new URLSearchParams({ days: String(days), limit: String(limit) })
  if (company.trim()) params.set('company', company.trim())
  if (source) params.set('source', source)
  if (role.trim()) params.set('role', role.trim())
  if (location.trim()) params.set('location', location.trim())
  if (descriptionStatus) params.set('description_status', descriptionStatus)
  if (keywords.trim()) params.set('keywords', keywords.trim())
  if (experience) params.set('experience', experience)
  if (workMode) params.set('work_mode', workMode)
  return request<JobItem[]>(`/jobs?${params.toString()}`)
}

export function tailorResume(jobId: string): Promise<TailoredResume> {
  return request<TailoredResume>(`/resumes/tailor/${encodeURIComponent(jobId)}`, { method: 'POST' })
}

export async function downloadResume(resumeId: number): Promise<void> {
  const headers = new Headers()
  const token = localStorage.getItem('jobpulse_token')
  if (token) headers.set('Authorization', `Bearer ${token}`)
  const response = await fetch(`${API_BASE}/resumes/${resumeId}/download`, { headers })
  if (!response.ok) {
    let detail = `Download failed (${response.status})`
    try {
      const body = (await response.json()) as { detail?: string }
      if (body.detail) detail = body.detail
    } catch { /* Preserve the status message for non-JSON responses. */ }
    throw new Error(detail)
  }
  const blob = await response.blob()
  const disposition = response.headers.get('Content-Disposition') ?? ''
  const filename = disposition.match(/filename="?([^";]+)"?/i)?.[1] ?? 'tailored-resume.pdf'
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  document.body.append(anchor)
  anchor.click()
  anchor.remove()
  URL.revokeObjectURL(url)
}

export function fetchPipelineRuns(limit = 8): Promise<PipelineRunItem[]> {
  return request<PipelineRunItem[]>(`/pipelines/runs?limit=${limit}`)
}

export function fetchJobDetail(jobId: string): Promise<JobDetail> {
  return request<JobDetail>(`/jobs/${encodeURIComponent(jobId)}`)
}

export function triggerPipeline(
  keywords: string,
  location: string,
  days = 17,
): Promise<PipelineResult> {
  const params = new URLSearchParams({
    keywords,
    location,
    days: String(days),
    max_pages: '2',
  })
  return request<PipelineResult>(`/pipelines/run-all?${params.toString()}`, { method: 'POST' })
}

export function triggerEnrich(limit = 15): Promise<EnrichmentResult> {
  const params = new URLSearchParams({ limit: String(limit), max_concurrency: '2' })
  return request<EnrichmentResult>(`/pipelines/enrich?${params.toString()}`, { method: 'POST' })
}

export function triggerAiEnrichment(limit = 15): Promise<AiEnrichmentResult> {
  const params = new URLSearchParams({ limit: String(limit), max_concurrency: '3' })
  return request<AiEnrichmentResult>(`/pipelines/ai-enrich?${params.toString()}`, { method: 'POST' })
}
