import { useState, useRef } from 'react'
import { FileSearch, X } from 'lucide-react'
import Recovery from './Recovery'

type Pair = {
  trace_id: string
  reference_jpeg: string
  observed_jpeg: string
  sharpness: number
  reference: number
}
type Evidence = { id: string; pairs?: Pair[] }
type Outcome = {
  name: string
  cause: string
  ms: number
  tokens: number
  usd: number
  correct: number | null
  faults: number | null
}
type Case = {
  report: {
    incident_id: string
    snapshot_hash: string
    cutoff: string
    cause: string
    status: string
    finding: string
    timeline: string
    proposed_action: string | null
    alternative_checked: string
    next_question: string
    evidence_ids: string[]
  }
  evidence: Evidence[]
  comparison: Outcome[]
}
const titles: Record<string, string> = {
  get_station_metrics: 'Station metrics',
  compare_image_samples: 'Image samples',
  get_config_history: 'Configuration',
  simulate_threshold: 'Threshold replay',
  trace_inspection: 'Request trace',
}
const methods: Record<string, string> = {
  rules: 'Rules',
  summary: 'Summary',
  rag: 'Fixed RAG',
  graph: 'LangGraph',
}
function title(s: string) {
  return s.charAt(0).toUpperCase() + s.slice(1).replaceAll('_', ' ')
}

export default function Investigation({
  run,
  offline,
  pause,
}: {
  run: string
  offline: boolean
  pause: () => void
}) {
  const box = useRef<HTMLDialogElement>(null)
  const [item, setItem] = useState<Case | null>(null)
  const [error, setError] = useState(false)
  const [recorded, setRecorded] = useState(false)
  async function open() {
    pause()
    box.current?.showModal()
    setError(false)
    try {
      const res = await fetch('/investigations.json')
      if (!res.ok) throw Error()
      const data = await res.json()
      const result: Case = data.runs[run]
      if (
        result.report.incident_id !== run ||
        !result.report.evidence_ids.every(
          (id) =>
            id.startsWith(result.report.snapshot_hash.slice(0, 24) + '-') &&
            result.evidence.some((e) => e.id === id),
        )
      )
        throw Error()
      setRecorded(data.mode === 'recorded')
      setItem(result)
    } catch {
      setError(true)
    }
  }
  const r = item?.report
  return (
    <>
      <button className="reportButton" onClick={open}>
        <FileSearch size={16} /> Investigation report
      </button>
      <dialog
        ref={box}
        className="investigation"
        aria-label="Investigation report"
        onClose={() => setItem(null)}
      >
        <div className="heading">
          <h2>Investigation report</h2>
          <button
            aria-label="Close report"
            onClick={() => box.current?.close()}
          >
            <X size={20} />
          </button>
        </div>
        {error ? (
          <p>
            No verified report is available for this shift. Check the seed and reload.
          </p>
        ) : r && item ? (
          <>
            <p>
              {run} · Recorded LangGraph review · Through{' '}
              {r.cutoff.slice(11, 19)} UTC
            </p>
            <h3>
              {title(r.cause)} <small>At cutoff · {title(r.status)}</small>
            </h3>
            <ol className="milestones">
              <li>{r.timeline}</li>
              <li>{r.finding}</li>
              <li>{r.alternative_checked}</li>
            </ol>
            <p>
              <strong>
                {r.proposed_action
                  ? 'Proposal · ' + title(r.proposed_action)
                  : r.next_question || 'No intervention proposed.'}
              </strong>{' '}
              {offline && 'Read only.'}
            </p>
            {!offline &&
              r.status === 'awaiting_approval' &&
              r.proposed_action && (
                <Recovery
                  run={run}
                  hash={r.snapshot_hash}
                  action={r.proposed_action}
                />
              )}
            <h4>Cited observations</h4>
            {r.evidence_ids.map((id) => {
              const e = item.evidence.find((rec) => rec.id === id)!
              return (
                <details key={id}>
                  <summary>{titles[id.split('-')[1]]}</summary>
                  {e.pairs ? (
                    e.pairs.map((pair) => (
                      <div key={pair.trace_id} className="pair">
                        <figure>
                          <img
                            alt="Reference crop"
                            src={
                              'data:image/jpeg;base64,' + pair.reference_jpeg
                            }
                          />
                          <figcaption>Reference · {pair.reference}</figcaption>
                        </figure>
                        <figure>
                          <img
                            alt="Observed crop"
                            src={'data:image/jpeg;base64,' + pair.observed_jpeg}
                          />
                          <figcaption>
                            {pair.trace_id} · {pair.sharpness}
                          </figcaption>
                        </figure>
                      </div>
                    ))
                  ) : (
                    <pre>{JSON.stringify(e, null, 2)}</pre>
                  )}
                </details>
              )
            })}
            <h4>Method comparison</h4>
            <div className="scroll">
              <table>
                <thead>
                  <tr>
                    {[
                      'Method',
                      'Finding',
                      'Faults correct',
                      'Time',
                      'Tokens',
                      'API cost',
                    ].map((t) => (
                      <th key={t}>{t}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {item.comparison.map((m) => (
                    <tr key={m.name}>
                      <td>{methods[m.name]}</td>
                      <td>{title(m.cause)}</td>
                      <td>
                        {m.correct === null
                          ? '—'
                          : m.correct + ' / ' + m.faults}
                      </td>
                      <td>{Math.round(m.ms)} ms</td>
                      <td>{m.tokens}</td>
                      <td>${m.usd.toFixed(2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p>
              Fault counts cover the held-out benchmark. Timing shows this
              shift’s {recorded ? 'local inference run' : 'cached replay'}.
              Tokens count model inputs.
            </p>
          </>
        ) : (
          <p>Loading the recorded report…</p>
        )}
      </dialog>
    </>
  )
}
