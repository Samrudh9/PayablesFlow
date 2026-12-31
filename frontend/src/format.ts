const MONTHS = [
  'Jan',
  'Feb',
  'Mar',
  'Apr',
  'May',
  'Jun',
  'Jul',
  'Aug',
  'Sep',
  'Oct',
  'Nov',
  'Dec',
]

function groupIndianDigits(digits: string): string {
  const trimmed = digits.replace(/^0+(?=\d)/, '')
  if (trimmed.length <= 3) {
    return trimmed
  }
  const lastThree = trimmed.slice(-3)
  const rest = trimmed.slice(0, -3)
  const groupedRest = rest.replace(/\B(?=(\d{2})+(?!\d))/g, ',')
  return `${groupedRest},${lastThree}`
}

export function formatINR(amount: string): string {
  const trimmed = amount.trim()
  const negative = trimmed.startsWith('-')
  const unsigned = negative ? trimmed.slice(1) : trimmed
  const [integerRaw = '0', fractionRaw = ''] = unsigned.split('.')
  const integerPart = /^\d+$/.test(integerRaw) ? integerRaw : '0'
  const fractionPart = (fractionRaw + '00').slice(0, 2)
  const formatted = groupIndianDigits(integerPart)
  return `${negative ? '-' : ''}\u20B9${formatted}.${fractionPart}`
}

export function formatDate(isoDate: string): string {
  const [year, month, day] = isoDate.split('-').map(Number)
  if (!year || !month || !day || month < 1 || month > 12) {
    return isoDate
  }
  return `${day} ${MONTHS[month - 1]} ${year}`
}

export function formatDateTime(timestamp: string): string {
  const date = new Date(timestamp)
  if (Number.isNaN(date.getTime())) {
    return timestamp
  }
  return date.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })
}

export function todayISO(): string {
  const now = new Date()
  const year = now.getFullYear()
  const month = String(now.getMonth() + 1).padStart(2, '0')
  const day = String(now.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

export function addDaysISO(isoDate: string, days: number): string {
  const [year, month, day] = isoDate.split('-').map(Number)
  const date = new Date(Date.UTC(year, month - 1, day))
  date.setUTCDate(date.getUTCDate() + days)
  return date.toISOString().slice(0, 10)
}

export function daysUntil(isoDate: string, referenceISO: string = todayISO()): number {
  const [y1, m1, d1] = isoDate.split('-').map(Number)
  const [y2, m2, d2] = referenceISO.split('-').map(Number)
  const target = Date.UTC(y1, m1 - 1, d1)
  const reference = Date.UTC(y2, m2 - 1, d2)
  return Math.round((target - reference) / 86_400_000)
}
