import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { CSSProperties } from 'react'
import {
  fetchJobDetail,
  fetchJobs,
  fetchJobRoles,
  fetchCurrentUser,
  fetchPipelineRuns,
  fetchStats,
  fetchTopSkills,
  type JobDetail,
  type JobItem,
  type PipelineRunItem,
  type JobStats,
  type TopSkill,
  type AuthUser,
  authenticate,
  downloadResume,
  saveBaseResume,
  tailorResume,
  triggerEnrich,
  triggerAiEnrichment,
  triggerPipeline,
} from './api'
import './App.css'

function formatDate(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime())
    ? 'Date unavailable'
    : new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric', year: 'numeric' }).format(date)
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : 'Something went wrong. Please try again.'
}

function App() {
  const [authUser, setAuthUser] = useState<AuthUser | null>(null)
  const [authChecking, setAuthChecking] = useState(() => Boolean(localStorage.getItem('jobpulse_token')))
  const [authMode, setAuthMode] = useState<'login' | 'register'>('login')
  const [authEmail, setAuthEmail] = useState('')
  const [authPassword, setAuthPassword] = useState('')
  const [showAuthPassword, setShowAuthPassword] = useState(false)
  const [authError, setAuthError] = useState('')
  const [authBusy, setAuthBusy] = useState(false)
  const [baseResume, setBaseResume] = useState('')
  const [searchKeywords, setSearchKeywords] = useState('')
  const [experienceFilter, setExperienceFilter] = useState('')
  const [workModeFilter, setWorkModeFilter] = useState('')
  const [tailoringJobId, setTailoringJobId] = useState<string | null>(null)
  const [matchScores, setMatchScores] = useState<Record<string, number>>({})
  const [stats, setStats] = useState<JobStats | null>(null)
  const [jobs, setJobs] = useState<JobItem[]>([])
  const [availableRoles, setAvailableRoles] = useState<string[]>([])
  const [pipelineRuns, setPipelineRuns] = useState<PipelineRunItem[]>([])
  const [topSkills, setTopSkills] = useState<TopSkill[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [selectedJob, setSelectedJob] = useState<JobDetail | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [keywords, setKeywords] = useState('Data Engineer')
  const [location, setLocation] = useState('Bengaluru')
  const [companyFilter, setCompanyFilter] = useState('')
  const [sourceFilter, setSourceFilter] = useState('')
  const [roleFilter, setRoleFilter] = useState('')
  const [locationFilter, setLocationFilter] = useState('')
  const [descriptionFilter, setDescriptionFilter] = useState('')
  const [days, setDays] = useState(17)
  const [statusMsg, setStatusMsg] = useState('')
  const [loadError, setLoadError] = useState('')
  const [busy, setBusy] = useState(false)
  const [loading, setLoading] = useState(true)
  const detailRequest = useRef(0)

  useEffect(() => {
    if (!localStorage.getItem('jobpulse_token')) {
      return
    }
    fetchCurrentUser()
      .then((user) => {
        setAuthUser(user)
        setBaseResume(user.resume_text ?? '')
      })
      .catch(() => localStorage.removeItem('jobpulse_token'))
      .finally(() => setAuthChecking(false))
  }, [])

  const refreshData = useCallback(async () => {
    try {
      const [nextStats, nextJobs, nextRuns, nextRoles, nextSkills] = await Promise.all([
        fetchStats(),
        fetchJobs(days, companyFilter, sourceFilter, roleFilter, locationFilter, descriptionFilter, searchKeywords, experienceFilter, workModeFilter),
        authUser?.role === 'admin' ? fetchPipelineRuns() : Promise.resolve([]),
        fetchJobRoles(days, sourceFilter),
        fetchTopSkills(),
      ])
      setStats(nextStats)
      setJobs(nextJobs)
      setPipelineRuns(nextRuns)
      setAvailableRoles(nextRoles)
      setTopSkills(nextSkills)
      setLoadError('')
    } catch (error: unknown) {
      setLoadError(errorMessage(error))
    } finally {
      setLoading(false)
    }
  }, [authUser, companyFilter, days, descriptionFilter, experienceFilter, locationFilter, roleFilter, searchKeywords, sourceFilter, workModeFilter])

  useEffect(() => {
    if (!authUser) {
      return
    }
    let cancelled = false
    Promise.all([
      fetchStats(),
      fetchJobs(days, companyFilter, sourceFilter, roleFilter, locationFilter, descriptionFilter, searchKeywords, experienceFilter, workModeFilter),
      authUser.role === 'admin' ? fetchPipelineRuns() : Promise.resolve([]),
      fetchJobRoles(days, sourceFilter),
      fetchTopSkills(),
    ])
      .then(([nextStats, nextJobs, nextRuns, nextRoles, nextSkills]) => {
        if (cancelled) return
        setStats(nextStats)
        setJobs(nextJobs)
        setPipelineRuns(nextRuns)
        setAvailableRoles(nextRoles)
        setTopSkills(nextSkills)
        setLoadError('')
      })
      .catch((error: unknown) => {
        if (!cancelled) setLoadError(errorMessage(error))
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [authUser, companyFilter, days, descriptionFilter, experienceFilter, locationFilter, roleFilter, searchKeywords, sourceFilter, workModeFilter])

  async function handleAuth(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setAuthBusy(true)
    setAuthError('')
    try {
      const result = await authenticate(authEmail, authPassword, authMode === 'register')
      localStorage.setItem('jobpulse_token', result.access_token)
      setAuthUser(result.user)
      setBaseResume(result.user.resume_text ?? '')
      setAuthPassword('')
      setShowAuthPassword(false)
    } catch (error: unknown) {
      setAuthError(errorMessage(error))
    } finally {
      setAuthBusy(false)
    }
  }

  function handleLogout() {
    localStorage.removeItem('jobpulse_token')
    setAuthUser(null)
    setAuthPassword('')
    setShowAuthPassword(false)
    setJobs([])
    setPipelineRuns([])
    setLoading(false)
  }

  async function handleSaveResume() {
    setBusy(true)
    try {
      const updated = await saveBaseResume(baseResume)
      setAuthUser(updated)
      setStatusMsg('Base resume saved. Tailored resumes are cached separately for each job.')
    } catch (error: unknown) {
      setStatusMsg(`Could not save resume · ${errorMessage(error)}`)
    } finally {
      setBusy(false)
    }
  }

  async function handleTailor(job: JobItem | JobDetail) {
    if (!baseResume.trim()) {
      setStatusMsg('Save your base resume before tailoring a job application.')
      return
    }
    const descriptionAvailable = 'description_available' in job
      ? job.description_available
      : Boolean(job.description)
    if (!descriptionAvailable) {
      setStatusMsg('This job has no full description yet. Enrich it before tailoring.')
      return
    }
    setTailoringJobId(job.job_id)
    try {
      const resume = await tailorResume(job.job_id)
      setMatchScores((current) => ({ ...current, [job.job_id]: resume.match_score }))
      await downloadResume(resume.id)
      setStatusMsg(`${resume.cached ? 'Cached' : 'Generated'} resume downloaded · ${resume.match_score}% match for ${job.title}.`)
    } catch (error: unknown) {
      setStatusMsg(`Could not tailor resume · ${errorMessage(error)}`)
    } finally {
      setTailoringJobId(null)
    }
  }

  function openJob(jobId: string) {
    detailRequest.current += 1
    const requestId = detailRequest.current
    setSelectedId(jobId)
    setSelectedJob(null)
    setDetailLoading(true)
    fetchJobDetail(jobId)
      .then((job) => {
        if (requestId === detailRequest.current) setSelectedJob(job)
      })
      .catch((error: unknown) => {
        if (requestId === detailRequest.current) setStatusMsg(`Could not load description: ${errorMessage(error)}`)
      })
      .finally(() => {
        if (requestId === detailRequest.current) setDetailLoading(false)
      })
  }

  function closeJob() {
    detailRequest.current += 1
    setSelectedId(null)
    setSelectedJob(null)
    setDetailLoading(false)
  }

  const coverage = useMemo(() => {
    if (!stats || stats.total_jobs === 0) return 0
    return Math.round((stats.enriched_jobs / stats.total_jobs) * 100)
  }, [stats])

  async function handleIngest() {
    if (!keywords.trim()) {
      setStatusMsg('Enter a search keyword before starting a pipeline run.')
      return
    }
    setBusy(true)
    setStatusMsg('Collecting recent job listings…')
    try {
      const result = await triggerPipeline(keywords.trim(), location.trim(), days)
      const summary = result.runs.map((run) => `${run.source}: ${run.status}, ${run.jobs_upserted} upserted${run.error_message ? ` (${run.error_message})` : ''}`).join(' · ')
      setStatusMsg(`Multi-source ingestion complete · ${summary}`)
      await refreshData()
    } catch (error: unknown) {
      setStatusMsg(`Ingestion failed · ${errorMessage(error)}`)
    } finally {
      setBusy(false)
    }
  }

  async function handleEnrich() {
    setBusy(true)
    setStatusMsg('Fetching descriptions for pending jobs…')
    try {
      const result = await triggerEnrich(15)
      const outcomes = Object.entries(result.errors)
        .map(([reason, count]) => `${reason} × ${count}`)
        .join(' · ')
      setStatusMsg(
        `Enrichment complete · ${result.descriptions_saved} descriptions saved · ${result.skipped_or_failed} skipped or failed.${outcomes ? ` Upstream outcomes: ${outcomes}` : ''}`,
      )
      await refreshData()
    } catch (error: unknown) {
      setStatusMsg(`Enrichment failed · ${errorMessage(error)}`)
    } finally {
      setBusy(false)
    }
  }

  async function handleAiEnrich() {
    setBusy(true)
    setStatusMsg('Extracting skills, seniority, and work mode with the configured Groq model…')
    try {
      const result = await triggerAiEnrichment(15)
      const errors = result.errors.length ? ` · ${result.errors.slice(0, 3).join(' · ')}` : ''
      setStatusMsg(`AI extraction complete · ${result.processed}/${result.requested} processed · ${result.total_tokens.toLocaleString()} tokens · ${result.model} (${result.prompt_version})${errors}`)
      await refreshData()
    } catch (error: unknown) {
      setStatusMsg(`AI extraction failed · ${errorMessage(error)}`)
    } finally {
      setBusy(false)
    }
  }

  const topCompany = stats?.top_companies[0]

  if (authChecking) {
    return <main className="auth-shell"><div className="loading-state"><span className="spinner" />Checking your session…</div></main>
  }

  if (!authUser) {
    return (
      <main className="auth-shell">
        <form className="auth-card" onSubmit={(event) => void handleAuth(event)}>
          <a className="brand auth-brand" href="#top"><span className="brand-mark" aria-hidden="true"><span /></span><span>job<span className="brand-accent">pulse</span></span></a>
          <p className="eyebrow">SECURE WORKSPACE</p>
          <h1>{authMode === 'login' ? 'Welcome back.' : 'Create your account.'}</h1>
          <p className="auth-copy">Sign in to search jobs and create tailored applications.</p>
          <label className="field"><span>Email</span><input type="email" autoComplete="email" required value={authEmail} onChange={(event) => setAuthEmail(event.target.value)} /></label>
          <label className="password-field"><span>Password</span><div className="password-input-wrap"><input type={showAuthPassword ? 'text' : 'password'} autoComplete={authMode === 'login' ? 'current-password' : 'new-password'} minLength={8} required value={authPassword} onChange={(event) => setAuthPassword(event.target.value)} /><button type="button" className="password-toggle" onClick={() => setShowAuthPassword((current) => !current)} aria-label={showAuthPassword ? 'Hide password' : 'Show password'} aria-pressed={showAuthPassword}>{showAuthPassword ? 'Hide' : 'Show'}</button></div></label>
          {authError && <p className="auth-error" role="alert">{authError}</p>}
          <button className="button button-primary auth-submit" type="submit" disabled={authBusy}>{authBusy ? 'Please wait…' : authMode === 'login' ? 'Sign in' : 'Create account'}</button>
          <p className="auth-switch">{authMode === 'login' ? 'New to Job Pulse?' : 'Already registered?'} <button type="button" onClick={() => { setAuthMode(authMode === 'login' ? 'register' : 'login'); setAuthPassword(''); setShowAuthPassword(false); setAuthError('') }}>{authMode === 'login' ? 'Create account' : 'Sign in'}</button></p>
        </form>
      </main>
    )
  }

  return (
    <main className="app-shell">
      <header className="topbar">
        <a className="brand" href="#top" aria-label="Job Pulse home">
          <span className="brand-mark" aria-hidden="true"><span /></span>
          <span>job<span className="brand-accent">pulse</span></span>
        </a>
        <div className="topbar-right">
          <span className={`role-badge role-${authUser.role}`}><i /> {authUser.role === 'admin' ? 'Administrator' : 'Job Seeker'} <small>{authUser.email}</small></span>
          <button className="icon-button refresh-button" type="button" onClick={() => void refreshData()} disabled={loading} aria-label="Refresh data" title="Refresh data">↻</button>
          <button className="logout-button" type="button" onClick={handleLogout}>Sign out</button>
        </div>
      </header>

      <section className="intro" id="top">
        <div>
          <p className="eyebrow">{authUser.role === 'admin' ? 'ADMIN PIPELINE CONTROL' : 'USER JOB WORKSPACE'} <span>·</span> LAST {days} DAYS</p>
          <h1>{authUser.role === 'admin' ? <>Manage the signal.<br /><span>Keep every source fresh.</span></> : <>Find the right role.<br /><span>Tailor every application.</span></>}</h1>
          <p className="intro-copy">{authUser.role === 'admin' ? 'Run ingestion and enrichment, monitor source activity, and review pipeline health.' : 'Search matching postings, save your base resume, and download a distinct resume for each job.'}</p>
        </div>
        <div className="intro-decoration" aria-hidden="true">
          <div className="orbit orbit-one" /><div className="orbit orbit-two" />
          <div className="orbit-core"><span>JP</span></div>
          <i className="orbit-dot dot-one" /><i className="orbit-dot dot-two" /><i className="orbit-dot dot-three" />
        </div>
      </section>

      {loadError && (
        <div className="notice notice-error" role="alert">
          <span className="notice-symbol">!</span>
          <span><strong>Couldn’t reach the API.</strong> {loadError} Make sure FastAPI is running on port 8000.</span>
          <button type="button" className="notice-action" onClick={() => void refreshData()}>Retry</button>
        </div>
      )}
      {statusMsg && (
        <div className="notice notice-status" role="status">
          <span className="notice-symbol">↗</span><span>{statusMsg}</span>
          <button type="button" className="notice-dismiss" onClick={() => setStatusMsg('')} aria-label="Dismiss message">×</button>
        </div>
      )}

      <section className="overview-grid" aria-label="Pipeline overview">
        <article className="metric-card metric-primary">
          <div className="metric-top"><span className="metric-label">TRACKED JOBS</span><span className="metric-icon">▤</span></div>
          <div className="metric-value">{stats ? stats.total_jobs.toLocaleString() : '—'}</div>
          <div className="metric-foot">Across all collection windows</div>
          <div className="metric-spark spark-primary" aria-hidden="true"><i /><i /><i /><i /><i /><i /><i /><i /></div>
        </article>
        <article className="metric-card">
          <div className="metric-top"><span className="metric-label">ENRICHED</span><span className="metric-icon metric-icon-green">✳</span></div>
          <div className="metric-value">{stats ? stats.enriched_jobs.toLocaleString() : '—'}</div>
          <div className="metric-foot"><span className="tiny-dot green-dot" />Descriptions ready to review</div>
          <div className="metric-spark spark-green" aria-hidden="true"><i /><i /><i /><i /><i /><i /><i /><i /></div>
        </article>
        <article className="metric-card">
          <div className="metric-top"><span className="metric-label">NEEDS ENRICHMENT</span><span className="metric-icon metric-icon-amber">◷</span></div>
          <div className="metric-value">{stats ? stats.pending_enrichment.toLocaleString() : '—'}</div>
          <div className="metric-foot"><span className="tiny-dot amber-dot" />Waiting for a full description</div>
          <div className="metric-spark spark-amber" aria-hidden="true"><i /><i /><i /><i /><i /><i /><i /><i /></div>
        </article>
        <article className="coverage-card">
          <div className="coverage-heading"><div><span className="metric-label">ENRICHMENT COVERAGE</span><div className="coverage-percent">{stats ? `${coverage}%` : '—'}</div></div><div className="coverage-ring" style={{ '--coverage': `${coverage}%` } as CSSProperties}><span>{coverage}%</span></div></div>
          <div className="coverage-track"><span style={{ width: `${coverage}%` }} /></div>
          <div className="coverage-caption"><span>Descriptions collected</span><strong>{stats ? `${stats.enriched_jobs} / ${stats.total_jobs}` : 'Loading…'}</strong></div>
        </article>
      </section>

      <section className="workspace-grid">
        <div className="main-column">
          {authUser.role === 'admin' && <section className="panel run-panel">
            <div className="panel-heading">
              <div><p className="eyebrow">TAKE ACTION</p><h2>Pipeline runs</h2></div>
              <span className="panel-step">01 <span>—</span> 02</span>
            </div>
            <div className="run-controls">
              <label className="field field-keywords"><span>Search roles</span><input value={keywords} onChange={(event) => setKeywords(event.target.value)} placeholder="e.g. Data Engineer" /></label>
              <label className="field field-location"><span>Location</span><input value={location} onChange={(event) => setLocation(event.target.value)} placeholder="e.g. Bengaluru" /></label>
              <label className="field field-days"><span>Lookback</span><select value={days} onChange={(event) => setDays(Number(event.target.value))}><option value={7}>7 days</option><option value={17}>17 days</option><option value={30}>30 days</option><option value={60}>60 days</option></select></label>
            </div>
            <div className="run-actions">
              <button className="button button-primary" type="button" onClick={() => void handleIngest()} disabled={busy}>
                <span className="button-icon">{busy ? '◌' : '↓'}</span>Run ingestion
              </button>
              <button className="button button-secondary" type="button" onClick={() => void handleEnrich()} disabled={busy || (stats?.pending_enrichment ?? 0) === 0}>
                <span className="button-icon">✳</span>Enrich descriptions
                {stats && stats.pending_enrichment > 0 && <span className="button-count">{stats.pending_enrichment}</span>}
              </button>
              <button className="button button-ai" type="button" onClick={() => void handleAiEnrich()} disabled={busy || (stats?.enriched_jobs ?? 0) === 0}>
                <span className="button-icon">✧</span>Extract job metadata
              </button>
              <span className="run-hint">Enrichment runs a batch of up to 15 jobs.</span>
            </div>
          </section>}

          {authUser.role === 'user' && <section className="panel resume-panel">
            <div className="panel-heading"><div><p className="eyebrow">YOUR APPLICATION PROFILE</p><h2>Base resume</h2></div><span className="panel-step">PRIVATE</span></div>
            <p className="resume-help">Paste your resume text. Tailoring preserves your experience and generates a separate cached version for each job.</p>
            <textarea value={baseResume} onChange={(event) => setBaseResume(event.target.value)} maxLength={50000} placeholder="Paste your resume, including experience, skills, education, and achievements…" />
            <div className="resume-actions"><span>{baseResume.length.toLocaleString()} / 50,000 characters</span><button className="button button-primary" type="button" onClick={() => void handleSaveResume()} disabled={busy}>{busy ? 'Saving…' : 'Save base resume'}</button></div>
          </section>}

          <section className="panel jobs-panel">
            <div className="panel-heading jobs-heading">
              <div><p className="eyebrow">THE PIPELINE OUTPUT</p><h2>Recent jobs <span className="heading-count">{jobs.length}</span></h2></div>
              <div className="job-filters">
                <label className="source-select"><span className="sr-only">Filter by work mode</span><select value={workModeFilter} onChange={(event) => setWorkModeFilter(event.target.value)}><option value="">All modes</option><option value="Remote">Remote</option><option value="Hybrid">Hybrid</option><option value="Onsite">Onsite</option><option value="Unknown">Unknown</option></select></label>
                <label className="source-select"><span className="sr-only">Filter by experience</span><select value={experienceFilter} onChange={(event) => setExperienceFilter(event.target.value)}><option value="">All experience</option><option value="Unknown">Not specified</option><option value="0-1">0–1 years</option><option value="1-3">1–3 years</option><option value="3-5">3–5 years</option><option value="5-8">5–8 years</option><option value="8+">8+ years</option></select></label>
                <label className="source-select"><span className="sr-only">Filter by source</span><select value={sourceFilter} onChange={(event) => { setSourceFilter(event.target.value); setRoleFilter('') }}><option value="">All sources</option><option value="linkedin">LinkedIn</option><option value="remotive">Remotive</option><option value="arbeitnow">Arbeitnow</option></select></label>
              </div>
            </div>
            <div className="search-filter-row"><label className="field"><span>Search title, company, description, or skills</span><input value={searchKeywords} onChange={(event) => setSearchKeywords(event.target.value)} placeholder="e.g. data engineer, Python, analytics" /></label></div>
            <div className="jobs-meta"><span>Jobs posted in the last {days} days</span><span className="table-status"><i />{loading ? 'Updating' : 'Synced'}</span></div>
            <div className="table-wrap">
              <table className="jobs-table">
                <thead>
                  <tr><th>ROLE</th><th>COMPANY</th><th>LOCATION</th><th>EXPERIENCE</th><th>POSTED</th><th>DESCRIPTION</th><th aria-label="Actions" /></tr>
                  <tr className="column-filters">
                    <th><select aria-label="Filter role" value={roleFilter} onChange={(event) => setRoleFilter(event.target.value)}><option value="">All roles</option>{availableRoles.map((role) => <option value={role} key={role}>{role}</option>)}</select></th>
                    <th><input aria-label="Filter company" value={companyFilter} onChange={(event) => setCompanyFilter(event.target.value)} placeholder="Filter company…" /></th>
                    <th><input aria-label="Filter location" value={locationFilter} onChange={(event) => setLocationFilter(event.target.value)} placeholder="Filter location…" /></th>
                    <th><span className="experience-cell-filter">From search</span></th>
                    <th><select aria-label="Filter posted date" value={days} onChange={(event) => setDays(Number(event.target.value))}><option value={7}>7 days</option><option value={17}>17 days</option><option value={30}>30 days</option><option value={60}>60 days</option></select></th>
                    <th><select aria-label="Filter description status" value={descriptionFilter} onChange={(event) => setDescriptionFilter(event.target.value)}><option value="">Any status</option><option value="ready">Ready</option><option value="pending">Pending</option><option value="dead_letter">Dead letter</option></select></th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {jobs.map((job) => (
                    <tr key={job.job_id}>
                      <td><button className="job-title-button" type="button" onClick={() => openJob(job.job_id)}>{job.title}</button><span className="job-source">{job.source}</span></td>
                      <td><span className="company-name">{job.company}</span></td>
                      <td className="muted-cell">{job.location || '—'}</td>
                      <td className="muted-cell">{job.experience_required || 'Unknown'}</td>
                      <td className="muted-cell date-cell">{formatDate(job.posted_date)}</td>
                      <td><span className={`description-status ${job.description_available ? 'is-ready' : job.enrich_attempts >= 3 ? 'is-dead' : 'is-pending'}`} title={job.last_enrich_error ?? undefined}><i />{job.description_available ? 'Ready' : job.enrich_attempts >= 3 ? 'Dead letter' : 'Pending'}</span></td>
                      <td className="job-row-actions">{authUser.role === 'user' && <>{matchScores[job.job_id] !== undefined && <span className="match-score">{matchScores[job.job_id]}% match</span>}<button className="tailor-button" type="button" onClick={() => void handleTailor(job)} disabled={tailoringJobId !== null} title="Generate and download a tailored PDF">{tailoringJobId === job.job_id ? 'Working…' : 'Tailor & Download PDF'}</button></>}<button className="row-open" type="button" onClick={() => openJob(job.job_id)} aria-label={`View ${job.title} details`}>↗</button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {!loading && jobs.length === 0 && (
                <div className="empty-state"><span className="empty-icon">⌕</span><h3>{companyFilter || roleFilter || locationFilter || sourceFilter || descriptionFilter || searchKeywords || experienceFilter || workModeFilter ? 'No matching jobs' : 'No jobs in this window yet'}</h3><p>{companyFilter || roleFilter || locationFilter || sourceFilter || descriptionFilter || searchKeywords || experienceFilter || workModeFilter ? 'Adjust or clear the active filters to see more results.' : 'Run an ingestion to bring recent roles into your pipeline.'}</p>{(companyFilter || roleFilter || locationFilter || sourceFilter || descriptionFilter || searchKeywords || experienceFilter || workModeFilter) ? <button className="text-button" type="button" onClick={() => { setCompanyFilter(''); setRoleFilter(''); setLocationFilter(''); setSourceFilter(''); setDescriptionFilter(''); setSearchKeywords(''); setExperienceFilter(''); setWorkModeFilter('') }}>Clear all filters</button> : null}</div>
              )}
              {loading && jobs.length === 0 && <div className="loading-state"><span className="spinner" />Loading recent jobs…</div>}
            </div>
            <footer className="table-footer"><span>Showing <strong>{jobs.length}</strong> recent {jobs.length === 1 ? 'role' : 'roles'}</span><span>Click a role to inspect its description <b>→</b></span></footer>
          </section>
        </div>

        <aside className="side-column">
          <section className="panel companies-panel">
            <div className="panel-heading compact-heading"><div><p className="eyebrow">WHERE THE ACTIVITY IS</p><h2>Top companies</h2></div><span className="mini-icon">⌁</span></div>
            {topCompany ? (
              <div className="company-list">
                {stats?.top_companies.map((item, index) => {
                  const maxCount = Math.max(...(stats.top_companies.map((company) => company.count)), 1)
                  return <button className="company-row" type="button" key={item.company} onClick={() => setCompanyFilter(item.company)} title={`Filter jobs by ${item.company}`}><span className={`company-rank rank-${index + 1}`}>{String(index + 1).padStart(2, '0')}</span><span className="company-info"><span className="company-info-name">{item.company || 'Unknown company'}</span><span className="company-bar"><i style={{ width: `${Math.max((item.count / maxCount) * 100, 8)}%` }} /></span></span><strong>{item.count}</strong></button>
                })}
              </div>
            ) : <div className="side-empty">Company rankings will appear once jobs are collected.</div>}
            {topCompany && <button className="text-button companies-filter" type="button" onClick={() => setCompanyFilter('')}>View all companies <span>→</span></button>}
          </section>
          {authUser.role === 'admin' && <section className="panel runs-panel">
            <div className="panel-heading compact-heading"><div><p className="eyebrow">PIPELINE OBSERVABILITY</p><h2>Recent runs</h2></div><span className="mini-icon">◷</span></div>
            {pipelineRuns.length ? <div className="runs-list">{pipelineRuns.slice(0, 6).map((run) => <div className="run-row" key={run.id}><span className={`run-state state-${run.status}`} title={run.status}><i /></span><span className="run-details"><strong>{run.source.replace('_', ' ')}</strong><small>{formatDate(run.started_at)} · {run.jobs_upserted} updated</small>{run.error_message && <small className="run-error" title={run.error_message}>{run.error_message}</small>}</span><span className={`run-badge state-${run.status}`}>{run.status}</span></div>)}</div> : <div className="side-empty">Run history will appear after the next ingestion or enrichment batch.</div>}
          </section>}
          <section className="panel skills-panel">
            <div className="panel-heading compact-heading"><div><p className="eyebrow">AI EXTRACTION</p><h2>Top skills</h2></div><span className="mini-icon">✧</span></div>
            {topSkills.length ? <div className="skills-list">{topSkills.map((item, index) => <div className="skill-row" key={item.skill}><span className="skill-name"><i>{String(index + 1).padStart(2, '0')}</i>{item.skill}</span><span className="skill-count">{item.count}</span></div>)}</div> : <div className="side-empty">Extracted skill trends appear after AI enrichment runs.</div>}
          </section>
          <section className="pipeline-note">
            <div className="note-orb">✳</div><p className="eyebrow">A QUICK READ</p><h3>Good data makes<br />better decisions.</h3><p>Descriptions are fetched in small batches. If a listing is unavailable or throttled, the run summary reports outcomes like <code>not_found_404</code> or <code>rate_limited_429</code>.</p>
          </section>
          <div className="source-note"><span className="source-mark">in</span><span>Source: LinkedIn public job listings<br /><small>Recent window · {days} days</small></span></div>
        </aside>
      </section>

      {selectedId && (
        <div className="drawer-backdrop" role="presentation" onClick={closeJob}>
          <aside className="description-drawer" role="dialog" aria-modal="true" aria-label="Job description" onClick={(event) => event.stopPropagation()}>
            <div className="drawer-topline"><span className="eyebrow">JOB DETAIL</span><button className="icon-button drawer-close" type="button" onClick={closeJob} aria-label="Close description">×</button></div>
            {detailLoading && <div className="drawer-loading"><span className="spinner" />Loading full description…</div>}
            {selectedJob && <>
              <span className="drawer-company-tag">{selectedJob.company}</span>
              <h2 className="drawer-title">{selectedJob.title}</h2>
              <div className="drawer-meta"><span>⌖ {selectedJob.location || 'Location not listed'}</span><span>◷ {formatDate(selectedJob.posted_date)}</span></div>
              <a className="external-link" href={selectedJob.job_url} target="_blank" rel="noreferrer">Open original listing <span>↗</span></a>
              <div className="drawer-divider" />
              <div className="description-heading"><h3>Full description</h3><span className={`description-status ${selectedJob.description ? 'is-ready' : 'is-pending'}`}><i />{selectedJob.description ? 'Enriched' : 'Pending'}</span></div>
              <div className="description-body">{selectedJob.description || 'No full description has been collected for this listing yet. Run “Enrich descriptions” to try fetching it.'}</div>
              {selectedJob.ai_enriched_at && <section className="ai-detail"><div className="description-heading"><h3>AI profile</h3><span>{selectedJob.ai_model} · {selectedJob.ai_prompt_version}</span></div><div className="ai-tags">{selectedJob.seniority && <span>{selectedJob.seniority}</span>}{selectedJob.work_mode && <span>{selectedJob.work_mode}</span>}{(() => { try { return (JSON.parse(selectedJob.skills ?? '[]') as string[]).map((skill) => <span key={skill}>{skill}</span>) } catch { return null } })()}</div></section>}
            </>}
            {selectedJob && authUser.role === 'user' && <div className="drawer-resume-actions"><div><strong>Tailored PDF resume</strong>{matchScores[selectedJob.job_id] !== undefined && <span className="match-score">{matchScores[selectedJob.job_id]}% match</span>}</div><button className="tailor-button drawer-tailor-button" type="button" onClick={() => void handleTailor(selectedJob)} disabled={tailoringJobId !== null}>{tailoringJobId === selectedJob.job_id ? 'Working…' : 'Tailor & Download PDF'}</button></div>}
          </aside>
        </div>
      )}
    </main>
  )
}

export default App
