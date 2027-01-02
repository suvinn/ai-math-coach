const WEEKDAYS = '일월화수목금토'

// 서버가 주는 '2027-01-07'이나 시각을 이 기기의 날짜로 읽는다.
function toDate(value) {
  return /^\d{4}-\d{2}-\d{2}$/.test(value) ? new Date(`${value}T00:00:00`) : new Date(value)
}

// '1월 7일 (목)'
export function shortDate(value, weekday = true) {
  const d = toDate(value)
  return `${d.getMonth() + 1}월 ${d.getDate()}일${weekday ? ` (${WEEKDAYS[d.getDay()]})` : ''}`
}

// 날짜 입력칸에 넣는 '2027-01-07'. days는 from(처음에는 지금)에서 며칠 뒤인지
export function isoDay(days = 0, from = new Date()) {
  const d = new Date(from)
  d.setDate(d.getDate() + days)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

// '2027-01-07'에서 며칠 뒤
export const addDays = (day, days) => isoDay(days, `${day}T00:00:00`)
