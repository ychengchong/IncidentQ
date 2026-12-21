import { useEffect, useState } from 'react'

type WindowResult = {
  requests: number
  reviews: number
  timeouts: number
  healthy: boolean
}
type EventRow = {
  event: string
  version: number
  action_id: string
  proposal_hash: string
  body: {
    expires?: string
    parameters?: Record<string, string | number>
    report?: { snapshot_hash: string; proposed_action: string }
    snapshot_hash?: string
    treated?: WindowResult[]
    control?: WindowResult[]
    rolled_back?: boolean
    handoff?: string
    wait_seconds?: number
  }
}

export default function Recovery({
  run,
  hash,
  action,
}: {
  run: string
  hash: string
  action: string
}) {
  const url = '/v1/incidents/' + encodeURIComponent(run)
  const [entry, setEntry] = useState<EventRow>()
  const [key, setKey] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => {
    const stop = new AbortController()
    fetch(url + '/recovery', { signal: stop.signal, cache: 'no-store' })
      .then(async (r) => {
        if (!r.ok) throw Error()
        setEntry(await r.json())
      })
      .catch(() => {
        if (!stop.signal.aborted) setError('Sandbox status unavailable.')
      })
    return () => stop.abort()
  }, [url])
  useEffect(() => {
    if (entry?.event !== 'pending') return
    const stop = new AbortController()
    const timer = window.setInterval(async () => {
      try {
        const response = await fetch(url + '/recovery', {
          signal: stop.signal,
          cache: 'no-store',
        })
        if (!response.ok) return
        const current = await response.json()
        if (current.event === 'resolved' || current.event === 'escalated') {
          setEntry(current)
          setKey('')
        }
      } catch {
        if (!stop.signal.aborted)
          setError('Status unavailable. Reopen the report.')
      }
    }, 5000)
    return () => {
      stop.abort()
      window.clearInterval(timer)
    }
  }, [entry?.event, url])
  async function send(decision?: 'approve' | 'decline') {
    if (!entry || busy) return
    setBusy(true)
    setError('')
    try {
      const response = await fetch(
        url + (decision ? '/reviews' : '/proposals'),
        {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            Authorization: 'Bearer ' + key.trim(),
          },
          body: JSON.stringify(
            decision
              ? {
                  action_id: entry.action_id,
                  proposal_hash: entry.proposal_hash,
                  state_version: entry.version,
                  decision,
                }
              : { snapshot_hash: hash },
          ),
        },
      )
      const data = await response.json()
      if (response.status === 403) {
        setKey('')
        setError('Enter a valid local operator key.')
        return
      }
      if (!response.ok && !data.event) throw Error()
      if (data.event !== 'pending') setKey('')
      setEntry(data)
    } catch {
      setError(
        'Could not confirm the decision. Reopen the report to check its status.',
      )
    } finally {
      setBusy(false)
    }
  }
  if (!entry) return <p role="status">{error || 'Checking sandbox status…'}</p>
  if (entry.event === 'disabled') return <p>Operator access is disabled.</p>
  const pending = entry.event === 'pending'
  const b = entry.body
  if (
    (pending &&
      (b.report?.snapshot_hash !== hash ||
        b.report?.proposed_action !== action)) ||
    (b?.snapshot_hash && b.snapshot_hash !== hash)
  )
    return <p>Evidence changed. Rebuild the report before review.</p>
  const done = entry.event === 'resolved' || entry.event === 'escalated'
  return (
    <section className="recovery" aria-label="Sandbox recovery" aria-live="polite" aria-busy={busy}>
      <strong>
        {done
          ? entry.event === 'resolved'
            ? 'Recovery verified'
            : b.rolled_back
              ? 'Rolled back · Escalated'
              : 'Escalated'
          : 'Operator review · Simulator only'}
      </strong>
      {done ? (
        <>
          {b.treated && (
            <>
              <p>
                Three 10-second windows · {b.wait_seconds?.toFixed(1)} s
                operator wait
              </p>
              <div className="scroll">
                <table>
                  <thead>
                    <tr>
                      <th>Elapsed</th>
                      <th>Requests</th>
                      <th>Control reviews</th>
                      <th>Reviews</th>
                      <th>Timeouts</th>
                    </tr>
                  </thead>
                  <tbody>
                    {b.treated.map((w, i) => (
                      <tr key={i}>
                        <td>{10 * (i + 1)} s</td>
                        <td>{w.requests}</td>
                        <td>{b.control?.[i].reviews}</td>
                        <td>{w.reviews}</td>
                        <td>{w.timeouts}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
          {b.handoff && <p>{b.handoff}</p>}
        </>
      ) : (
        <>
          <p>
            {pending
              ? 'Check the setting before approving. Each window needs at least 10 requests, at most 5% reviews and zero timeouts.'
              : 'Open a five-minute review to inspect the exact change. This leaves the recorded shift intact.'}
          </p>
          {pending && (
            <p>
              {Object.entries(b.parameters ?? {})
                .map(([k, v]) => k + ' = ' + v)
                .join(', ')}{' '}
              · Expires {new Date(b.expires!).toLocaleTimeString()} · Version{' '}
              {entry.version}
            </p>
          )}
          <label>
            Operator key{' '}
            <input
              type="password"
              autoComplete="off"
              value={key}
              onChange={(e) => setKey(e.target.value)}
            />
          </label>
          <div className="choices">
            {pending ? (
              <>
                <button
                  disabled={busy || !key.trim()}
                  onClick={() => send('approve')}
                >
                  Approve and verify
                </button>
                <button
                  disabled={busy || !key.trim()}
                  onClick={() => send('decline')}
                >
                  Decline
                </button>
              </>
            ) : (
              <button disabled={busy || !key.trim()} onClick={() => send()}>
                Open review
              </button>
            )}
          </div>
          {busy && <p role="status">Checking the saved decision…</p>}
          {error && <p role="alert">{error}</p>}
        </>
      )}
    </section>
  )
}
