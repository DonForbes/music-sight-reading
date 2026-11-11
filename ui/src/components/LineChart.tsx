import { useState, type KeyboardEvent, type PointerEvent } from 'react'
import { useElementWidth } from '../useElementWidth'

export interface Point {
  x: Date
  y: number
}

interface Props {
  title: string
  points: Point[]
  formatY: (value: number) => string
  /** Axis tick format; defaults to formatY. Ticks may need more precision than readouts. */
  formatTick?: (value: number) => string
  /** Fixed y-axis maximum (e.g. 1 for a percentage); otherwise derived from the data. */
  yMax?: number
}

const HEIGHT = 200
const MARGIN = { top: 12, right: 16, bottom: 28, left: 48 }

function niceMax(value: number): number {
  if (value <= 0) return 1
  const magnitude = 10 ** Math.floor(Math.log10(value))
  const step = [1, 2, 2.5, 5, 10].find((s) => s * magnitude >= value) ?? 10
  return step * magnitude
}

const formatDate = (d: Date) => d.toLocaleDateString(undefined, { day: 'numeric', month: 'short' })

/** A single-series line chart with a snapping crosshair; keyboard arrows move the readout. */
export function LineChart({ title, points, formatY, formatTick = formatY, yMax }: Props) {
  const [ref, width] = useElementWidth<HTMLDivElement>()
  const [active, setActive] = useState<number | null>(null)

  const plotWidth = Math.max(width - MARGIN.left - MARGIN.right, 1)
  const plotHeight = HEIGHT - MARGIN.top - MARGIN.bottom
  const times = points.map((p) => p.x.getTime())
  const minT = Math.min(...times)
  const maxT = Math.max(...times)
  const top = yMax ?? niceMax(Math.max(...points.map((p) => p.y)))

  const xOf = (t: number) => MARGIN.left + (maxT === minT ? plotWidth / 2 : ((t - minT) / (maxT - minT)) * plotWidth)
  const yOf = (v: number) => MARGIN.top + plotHeight - (v / top) * plotHeight
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => f * top)
  const path = points.map((p, i) => `${i ? 'L' : 'M'}${xOf(p.x.getTime())},${yOf(p.y)}`).join('')

  function nearest(event: PointerEvent<SVGSVGElement>) {
    const x = event.clientX - event.currentTarget.getBoundingClientRect().left
    let best = 0
    points.forEach((p, i) => {
      const bestPoint = points[best]
      if (bestPoint && Math.abs(xOf(p.x.getTime()) - x) < Math.abs(xOf(bestPoint.x.getTime()) - x)) best = i
    })
    setActive(best)
  }

  function onKey(event: KeyboardEvent) {
    if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return
    event.preventDefault()
    const step = event.key === 'ArrowLeft' ? -1 : 1
    setActive((i) => Math.min(points.length - 1, Math.max(0, (i ?? points.length - 1) + step)))
  }

  const activePoint = active === null ? undefined : points[active]
  const last = points[points.length - 1]

  return (
    <figure className="chart">
      <figcaption>{title}</figcaption>
      <div ref={ref} className="chart-body">
        {width > 0 && (
          <svg
            width={width}
            height={HEIGHT}
            tabIndex={0}
            role="img"
            aria-label={`${title}, ${points.length} points`}
            onPointerMove={nearest}
            onPointerDown={nearest}
            onPointerLeave={() => setActive(null)}
            onKeyDown={onKey}
            onBlur={() => setActive(null)}
          >
            {ticks.map((t) => (
              <g key={t}>
                <line className="grid" x1={MARGIN.left} x2={width - MARGIN.right} y1={yOf(t)} y2={yOf(t)} />
                <text className="tick" x={MARGIN.left - 8} y={yOf(t)} dy="0.32em" textAnchor="end">
                  {formatTick(t)}
                </text>
              </g>
            ))}
            <line className="axis" x1={MARGIN.left} x2={width - MARGIN.right} y1={yOf(0)} y2={yOf(0)} />
            <text className="tick" x={MARGIN.left} y={HEIGHT - 8} textAnchor="start">
              {formatDate(new Date(minT))}
            </text>
            {maxT !== minT && (
              <text className="tick" x={width - MARGIN.right} y={HEIGHT - 8} textAnchor="end">
                {formatDate(new Date(maxT))}
              </text>
            )}

            <path className="series-line" d={path} />
            {points.map((p, i) => (
              <circle key={i} className="series-dot" cx={xOf(p.x.getTime())} cy={yOf(p.y)} r={4} />
            ))}

            {last && activePoint === undefined && (
              <text className="end-label" x={xOf(last.x.getTime())} y={yOf(last.y) - 10} textAnchor="end">
                {formatY(last.y)}
              </text>
            )}
            {activePoint && (
              <line
                className="crosshair"
                x1={xOf(activePoint.x.getTime())}
                x2={xOf(activePoint.x.getTime())}
                y1={MARGIN.top}
                y2={yOf(0)}
              />
            )}
          </svg>
        )}
        {activePoint && (
          <div
            className="tooltip"
            style={{
              left: Math.min(Math.max(xOf(activePoint.x.getTime()), 70), width - 70),
              top: Math.max(yOf(activePoint.y) - 56, 0),
            }}
          >
            <strong>{formatY(activePoint.y)}</strong>
            <span>{activePoint.x.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })}</span>
          </div>
        )}
      </div>
    </figure>
  )
}
