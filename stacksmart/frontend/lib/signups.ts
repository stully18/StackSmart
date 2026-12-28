export interface DayCount {
  date: string // YYYY-MM-DD, UTC
  count: number
}

/** The API lists only days with sign-ups. Add the empty days so gaps show as gaps. */
export function fillDays(days: DayCount[], length: number, today = new Date()): DayCount[] {
  const counts = new Map(days.map((day) => [day.date, day.count]))
  const end = Date.UTC(today.getUTCFullYear(), today.getUTCMonth(), today.getUTCDate())
  return Array.from({ length }, (_, index) => {
    const date = new Date(end - (length - 1 - index) * 86_400_000).toISOString().slice(0, 10)
    return { date, count: counts.get(date) ?? 0 }
  })
}

/** Top of the axis: an even whole number, so the middle line is whole too. */
export function axisTop(highest: number): number {
  if (highest <= 2) return 2
  const size = 10 ** Math.floor(Math.log10(highest))
  const top = [1, 2, 4, 5, 6, 8, 10].map((step) => step * size).find((step) => step >= highest)!
  return top % 2 === 0 ? top : top + 1
}
