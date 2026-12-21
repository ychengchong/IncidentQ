import { useEffect, useRef, useState } from 'react'
import {
  Activity,
  ArrowUpRight,
  ChevronRight,
  ChevronLeft,
  ScanLine,
  ScanEye,
  Clock3,
  TimerOff,
  SlidersHorizontal,
  Layers,
  Camera,
  Database,
  Play,
  Pause,
  X,
  Focus,
  ChartNoAxesCombined,
  Info,
} from 'lucide-react'
import '@fontsource-variable/inter'
import Investigation from './Investigation'

type Trace = {
  trace_id: string
  ts: string
  crop: string
  reference: string
  score: number | null
  route: string
  prediction: string | null
  status: string
  latency_ms: number
  sharpness: number
  reference_sharpness: number
  threshold: number
  config: number
}
type Slice = {
  bucket: number
  total: number
  reviews: number
  rate: number
  backlog: number
  records: Trace[]
  diagnosis: { title: string; reason: string; next: string; ref: string | null }
}
type Run = {
  alerts: number[]
  id: string
  start_at: string
  model: string
  windows: Slice[]
  stats: { throughput: number; rate: number; p95_ms: number }
}
type Images = Record<string, string>
type Data = { runs: Run[]; images: Images }
const modes = ['Clean', 'Image blur', 'Threshold change', 'Timeout']
const offline =
  location.pathname === '/replay' || new URLSearchParams(location.search).has('offline')
const time = (n: number) =>
  String(Math.floor(n / 60)).padStart(2, '0') +
  ':' +
  String(n % 60).padStart(2, '0')
const pct = (n: number, d = 0) => (n * 100).toFixed(d) + '%'
const source = (s: string) => 'data:image/jpeg;base64,' + s
const label = (s: string) => s.replace('1-5-Volt', '1.5 V').replaceAll('-', ' ')
async function get(url: string) {
  const res = await fetch(url)
  if (!res.ok) throw Error('Replay unavailable')
  return res.json()
}
async function load(): Promise<Data> {
  if (offline) return get('/replay.json')
  const ids: { id: string }[] = await get('/v1/incidents')
  const first =
    new URLSearchParams(location.search).get('batch') || (ids.some(({id})=>id==='R611')?'R61':ids[0]?.id.slice(0, -1))
  if (!first) throw Error('No shifts')
  const runs = await Promise.all(
    [1, 2, 3, 4].map((i) => get('/v1/incidents/' + encodeURIComponent(first + i))),
  )
  return { runs, images: Object.assign({}, ...runs.map((r) => r.images)) }
}

function Chart({
  run,
  index,
  select,
}: {
  run: Run
  index: number
  select: (n: number) => void
}) {
  const [queue, setQueue] = useState(false)
  const series = run.windows.map((w) => (queue ? w.backlog : w.rate * 100))
  const step = queue
    ? Math.max(5, Math.ceil(Math.max(...series) / 4))
    : Math.max(10, Math.ceil(Math.max(...series) / 4))
  const points = series.map((v, i) => [i * 20 + 10, 160 - (40 * v) / step])
  const path =
    'M0 ' +
    points[0][1] +
    points.map(([x, y]) => ' L' + x + ' ' + y).join('') +
    ' H720'
  const [x, y] = points[index]
  return (
    <section className="panel chart">
      <div className="heading">
        <h2>Queue timeline</h2>
        <select
          aria-label="Timeline metric"
          value={queue ? 'depth' : 'rate'}
          onChange={(e) => setQueue(e.target.value === 'depth')}
        >
          <option value="rate">Review rate</option>
          <option value="depth">Backlog</option>
        </select>
      </div>
      <div className="plot">
        {[4, 3, 2, 1, 0].map((n) => (
          <div key={n} className="grid" style={{ top: (4 - n) * 25 + '%' }}>
            <span>
              {step * n}
              {queue ? '' : '%'}
            </span>
          </div>
        ))}
        <svg viewBox="0 0 720 160" preserveAspectRatio="none" aria-hidden>
          <defs>
            <linearGradient id="area" x1="0" x2="0" y1="0" y2="1">
              <stop stopColor="#07877c" stopOpacity=".32" />
              <stop offset="1" stopColor="#07877c" stopOpacity=".025" />
            </linearGradient>
          </defs>
          {run.alerts.map((t) => (
            <line key={t} x1={t*2} x2={t*2} y1="0" y2="160" stroke="#b54223" strokeWidth="2" strokeDasharray="5 4" />
          ))}
          <path d={path + ' V160 H0Z'} fill="url(#area)" />
          <path
            d={path}
            stroke="#006d64"
            strokeWidth="3"
            fill="none"
            strokeLinejoin="round"
            vectorEffect="non-scaling-stroke"
          />
        </svg>
        <div className="marker" style={{ left: x / 7.2 + '%' }}>
          <i style={{ top: y / 1.6 + '%' }} />
        </div>
        <b
          className="tip"
          style={{
            left: Math.min(90, Math.max(10, x / 7.2)) + '%',
            top: y / 1.6 + '%',
          }}
        >
          {time(index * 10)} &nbsp;{' '}
          {queue ? series[index] : pct(run.windows[index].rate)}
        </b>
        <div className="hits">
          {series.map((_, i) => (
            <button
              key={i}
              aria-label={'Window ' + time(i * 10)}
              aria-pressed={index === i}
              onClick={() => select(i)}
            />
          ))}
        </div>
        {[0, 1, 2, 3, 4, 5, 6].map((n) => (
          <span key={n} className="tick" style={{ left: (n * 100) / 6 + '%' }}>
            {time(n * 60)}
          </span>
        ))}
      </div>
    </section>
  )
}

function Evidence({
  row,
  images,
  close,
}: {
  row: Trace
  images: Images
  close: () => void
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    ref.current?.showModal()
  }, [])
  return (
    <dialog ref={ref} onClose={close} aria-label="Inspection evidence">
      <div className="heading">
        <h2>Inspection {row.trace_id}</h2>
        <button aria-label="Close" onClick={close}>
          <X />
        </button>
      </div>
      <div className="pair">
        {[row.reference, row.crop].map((src, i) => (
          <figure key={i}>
            <img
              src={source(images[src])}
              alt={i ? 'Observed crop' : 'Reference crop'}
            />
            <figcaption>
              {i ? 'Observed' : 'Reference'} · Sharpness{' '}
              {(i ? row.sharpness : row.reference_sharpness).toFixed(1)}
            </figcaption>
          </figure>
        ))}
      </div>
      <dl>
        {Object.entries({
          'Model prediction': row.prediction ? label(row.prediction) : 'No prediction',
          Confidence: row.score === null ? 'Unavailable' : pct(row.score, 3),
          'Active cutoff': pct(row.threshold, 3) + ' · v' + row.config,
          Route: row.route,
          [row.status === 'timeout' ? 'Simulated delay' : 'Recorded latency']: row.latency_ms.toFixed(2) + ' ms',
          'Time (UTC)': row.ts.slice(11, 23).split('+')[0],
        }).map(([k, v]) => (
          <div key={k}>
            <dt>{k}</dt>
            <dd>{v}</dd>
          </div>
        ))}
      </dl>
      <p>
        {row.status === 'timeout'
          ? 'The request exceeded the 100 ms deadline and went to manual review.'
          : 'Paired crops from the same source. The prediction is a model output. Ground truth is withheld.'}
      </p>
    </dialog>
  )
}

function Dashboard({ runs, images }: Data) {
  const [mode, setMode] = useState(1)
  const run = runs[mode]
  const peak = (r: Run) =>
    r.windows.reduce((a, b) => (a.rate >= b.rate ? a : b)).bucket
  const [index, setIndex] = useState(() => peak(run))
  const [filter, setFilter] = useState('all')
  const [playing, setPlaying] = useState(false)
  const [row, setRow] = useState<Trace | null>(null)
  const win = run.windows[index],
    d = win.diagnosis
  const records = win.records.filter(
    (r) => filter === 'all' || r.route === filter,
  )
  const choose = (i: number) => {
    setPlaying(false)
    setIndex(i)
  }
  const open = (r: Trace) => {
    setPlaying(false)
    setRow(r)
  }
  useEffect(() => {
    if (!playing) return
    const timer = setTimeout(() => {
      if (index === 35) setPlaying(false)
      else setIndex(index + 1)
    }, 1200)
    return () => clearTimeout(timer)
  }, [index, playing])
  const stats = run.stats
  return (
    <>
      <header>
        <nav>
          <strong>
            <ScanLine size={30} strokeWidth={2.6} />
            IncidentQ
          </strong>
          <span className="station">
            <Layers size={16} /> Station 01
          </span>
          <span className="badge">
            <Database size={14} />
            {offline ? 'Offline replay' : 'SQL replay'}
          </span>
        </nav>
      </header>
      <main>
        <div className="intro">
          <div>
            <h1>Inspection shift</h1>
            <p>
              12 Jan 2026 &nbsp; · &nbsp; {run.start_at.slice(11, 16)} UTC
              &nbsp; · &nbsp; 6 minutes
            </p>
          </div>
          <div className="modes">
            {[Activity, Camera, SlidersHorizontal, TimerOff].map((Icon, i) => (
              <button
                key={i}
                aria-pressed={mode === i}
                onClick={() => {
                  setMode(i)
                  choose(peak(runs[i]))
                  setFilter('all')
                }}
              >
                <Icon size={16} />
                {modes[i]}
              </button>
            ))}
          </div>
        </div>
        <div className={'impact '+(run.alerts.length ? 'warn' : '')}>
          <strong>{run.alerts.length ? 'Review spike at '+time(run.alerts[0]) : 'No alert this shift'}</strong>
          <span>{run.alerts.length ? 'Two consecutive windows sent work to manual review. Check the recorded report before intervening.' : 'No sustained increase in manual review.'}</span>
          <a href="/demo/">Guided demo</a>
        </div>
        <section className="panel stats">
          {[
            [ScanEye, 'Inspections', stats.throughput],
            [
              Focus,
              'Manual reviews',
              run.windows.reduce((sum, w) => sum + w.reviews, 0),
            ],
            [ChartNoAxesCombined, 'Review rate', pct(stats.rate, 2)],
            [Clock3, 'P95 successful latency', stats.p95_ms.toFixed(1) + ' ms'],
          ].map(([Icon, title, value]) => {
            const Glyph = Icon as typeof Focus
            return (
              <div key={String(title)}>
                <span>
                  <Glyph size={17} />
                  {String(title)}
                </span>
                <strong>{String(value)}</strong>
              </div>
            )
          })}
        </section>
        <div className="middle">
          <div className="panel left">
            <Chart run={run} index={index} select={choose} />
            <div className="transport">
              <button
                aria-label="Previous window"
                disabled={!index}
                onClick={() => choose(index - 1)}
              >
                <ChevronLeft size={17} />
              </button>
              <button
                className="play"
                aria-label={playing ? 'Pause' : 'Play'}
                onClick={() => {
                  if (index === 35) setIndex(0)
                  setPlaying(!playing)
                }}
              >
                {playing ? (
                  <Pause size={15} />
                ) : (
                  <Play size={15} fill="currentColor" />
                )}
              </button>
              <button
                aria-label="Next window"
                disabled={index === 35}
                onClick={() => choose(index + 1)}
              >
                <ChevronRight size={17} />
              </button>
              <b>
                {time(index * 10)} – {time(index * 10 + 10)}
              </b>
              <span>
                {win.reviews} in review · {win.backlog} queued
              </span>
            </div>
          </div>
          <aside className="panel">
            <div className="heading">
              <h2>Window diagnosis</h2>
              <span className="subtle">
                {run.alerts.some((t) => t <= (index + 1) * 10)
                  ? 'First alert ' + time(run.alerts[0])
                  : 'Before confirmation'}
              </span>
            </div>
            <h3>
              <i className={d.title === 'Normal operation' ? 'good' : ''} />
              {d.title}
            </h3>
            <p>{d.reason}</p>
            <h4>Next check</h4>
            <p>{d.next}</p>
            <Investigation key={run.id} run={run.id} offline={offline} pause={() => setPlaying(false)} />
            {d.ref && (
              <button
                className="cite"
                onClick={() =>
                  open(win.records.find((r) => r.trace_id === d.ref)!)
                }
              >
                View evidence <ArrowUpRight size={16} />
              </button>
            )}
          </aside>
        </div>
        <section className="panel traces">
          <div className="heading">
            <h2>
              Inspection traces <small>{records.length}</small>
            </h2>
            <select
              aria-label="Filter route"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
            >
              <option value="all">All routes</option>
              <option value="review">Manual review</option>
              <option value="automatic">Automatic</option>
            </select>
          </div>
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  {[
                    'Predicted component',
                    'Trace ID',
                    'Confidence',
                    'Cutoff',
                    'Latency',
                    'Route',
                    '',
                  ].map((t) => (
                    <th key={t}>{t}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {records.map((r) => (
                  <tr key={r.trace_id} onClick={() => open(r)}>
                    <td>
                      <button>
                        <img src={source(images[r.crop])} alt="" />
                        {r.prediction ? label(r.prediction) : 'Timeout'}
                      </button>
                    </td>
                    <td>{r.trace_id}</td>
                    <td>{r.score === null ? 'Unavailable' : pct(r.score, 2)}</td>
                    <td>{pct(r.threshold, 2)}</td>
                    <td>{r.latency_ms.toFixed(1)} ms</td>
                    <td>
                      <span className={r.route}>
                        {r.route === 'review' ? 'Manual review' : 'Automatic'}
                      </span>
                    </td>
                    <td>
                      <ChevronRight size={16} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {!records.length && (
            <p className="empty">
              No inspections took this route in the selected window.
            </p>
          )}
        </section>
        <footer>
          <p>
            <Info size={15} /> Simulated shift · Recorded inference ·{' '}
            {run.model}
          </p>
          <p>
            Resized component crops from ElectroCom61 v2, Faiyaz et al. · DOI
            10.17632/6scy6h8sjz.2 · CC BY 4.0
          </p>
        </footer>
      </main>
      {row && <Evidence row={row} images={images} close={() => setRow(null)} />}
    </>
  )
}
export default function App() {
  const [data, setData] = useState<Data | null>(null)
  const [error, setError] = useState(false)
  useEffect(() => {
    load()
      .then(setData)
      .catch(() => setError(true))
  }, [])
  if (error)
    return (
      <main>
        <h1 role="alert">Replay unavailable</h1>
        <p>Check the local replay export and PostgreSQL connection.</p>
        <a href="/replay">Open offline replay</a> · <a href="/demo/">Try the guided demo</a>
      </main>
    )
  return data ? (
    <Dashboard {...data} />
  ) : (
    <main role="status">Loading inspection records…</main>
  )
}
