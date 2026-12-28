'use client'

import { useState } from 'react'
import { axisTop, fillDays, type DayCount } from '@/lib/signups'

// One hue for every bar: these charts show amounts, not categories.
const MARK = '#00B894'

const shortDate = (date: string) =>
  new Date(`${date}T00:00:00Z`).toLocaleDateString('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' })

export function SignupChart({ days }: { days: DayCount[] }) {
  const [active, setActive] = useState<number | null>(null)
  const series = fillDays(days, 90)
  const total = series.reduce((sum, day) => sum + day.count, 0)
  const top = axisTop(Math.max(...series.map((day) => day.count)))
  const shown = active === null ? null : series[active]

  return (
    <div>
      <div className="flex items-baseline justify-between gap-4">
        <h2 className="text-lg font-semibold text-text-primary">Sign-ups, last 90 days</h2>
        <p className="text-sm text-text-secondary" aria-live="polite">
          {shown ? <><strong className="text-text-primary">{shown.count}</strong> on {shortDate(shown.date)}</> : <><strong className="text-text-primary">{total.toLocaleString('en-US')}</strong> in total</>}
        </p>
      </div>
      <div
        role="group"
        aria-label={`Sign-ups per day for the last 90 days, ${total} in total. Use the left and right arrow keys to read each day.`}
        tabIndex={0}
        onKeyDown={(event) => {
          if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return
          event.preventDefault()
          const step = event.key === 'ArrowLeft' ? -1 : 1
          setActive((current) => Math.min(series.length - 1, Math.max(0, current === null ? series.length - 1 : current + step)))
        }}
        onBlur={() => setActive(null)}
        onPointerLeave={() => setActive(null)}
        className="mt-5 flex gap-3 rounded focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary focus-visible:outline-offset-4"
      >
        <div aria-hidden className="flex h-44 flex-col justify-between text-right text-xs leading-none text-text-secondary">
          <span>{top.toLocaleString('en-US')}</span><span>{(top / 2).toLocaleString('en-US')}</span><span>0</span>
        </div>
        <div className="relative h-44 min-w-0 flex-1">
          {[0, 50, 100].map((position) => <div key={position} aria-hidden className="absolute inset-x-0 h-px bg-border" style={{ top: `${position}%` }} />)}
          <div className="absolute inset-0 flex">
            {series.map((day, index) => (
              <div key={day.date} onPointerEnter={() => setActive(index)} onPointerDown={() => setActive(index)}
                className={`flex h-full flex-1 items-end justify-center px-[0.25px] sm:px-px ${active === index ? 'bg-white/[0.06]' : ''}`}>
                {day.count > 0 && (
                  <div className="w-full max-w-6 rounded-t" style={{ height: `${(day.count / top) * 100}%`, backgroundColor: MARK, filter: active === index ? 'brightness(1.25)' : undefined }} />
                )}
              </div>
            ))}
          </div>
        </div>
      </div>
      <div aria-hidden className="ml-8 mt-2 flex justify-between text-xs text-text-secondary">
        <span>{shortDate(series[0].date)}</span><span>{shortDate(series[45].date)}</span><span>Today</span>
      </div>
      <details className="mt-4 text-sm text-text-secondary">
        <summary className="cursor-pointer">View as a table</summary>
        <table className="mt-2 w-full max-w-xs text-left">
          <thead><tr><th scope="col" className="py-1 font-medium">Day (UTC)</th><th scope="col" className="py-1 text-right font-medium">Sign-ups</th></tr></thead>
          <tbody>
            {series.filter((day) => day.count > 0).reverse().map((day) => (
              <tr key={day.date} className="border-t border-border-subtle"><td className="py-1">{shortDate(day.date)}</td><td className="py-1 text-right text-text-primary">{day.count}</td></tr>
            ))}
          </tbody>
        </table>
        {total === 0 && <p className="mt-2">No sign-ups in this period.</p>}
      </details>
    </div>
  )
}

/** Every bar carries its name and number as text, so it needs no axis or tooltip. */
export function BarList({ title, note, items, empty }: { title: string; note?: string; items: { key: string; label: string; detail?: string; count: number }[]; empty: string }) {
  const highest = Math.max(...items.map((item) => item.count), 1)
  return (
    <div>
      <h2 className="text-lg font-semibold text-text-primary">{title}</h2>
      {note && <p className="mt-1 text-sm text-text-secondary">{note}</p>}
      {items.length === 0 ? <p className="mt-4 text-sm text-text-secondary">{empty}</p> : (
        <ul className="mt-4 space-y-3">
          {items.map((item) => (
            <li key={item.key}>
              <div className="flex items-baseline justify-between gap-4 text-sm">
                <span className="min-w-0 truncate text-text-primary">{item.label}{item.detail && <span className="text-text-secondary"> {item.detail}</span>}</span>
                <span className="shrink-0 font-semibold text-text-primary">{item.count.toLocaleString('en-US')}</span>
              </div>
              <div aria-hidden className="mt-1.5 h-2 rounded-r" style={{ width: `${(item.count / highest) * 100}%`, backgroundColor: MARK }} />
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
