// 숙제와 진도 목표에 쓰는 계산
import { addDays, isoDay } from './date'

export const MAX_COUNT = 50           // 한 숙제의 진도 문제 수. 서버의 MAX_PROGRESS와 같다
export const MISSED_COUNT = 2   // 시험에서 틀린 유형에 내는 보충 문제 수(하 1, 중 1). app/quiz/teaching.py의 SUPPORT_LEVELS와 개수가 같다
export const CLASS_DAYS = [2, 6]   // 수업하는 요일(일요일이 0): 화, 토. 숙제도 이날 낸다
export const CLASS_DAY_NAMES = '화·토'

export const LEVELS = ['하', '중', '상']

/** 난이도를 고르면 섞는 비율(%). 매쓰플랫과 같은 회사의 3단계 비율을 따랐다 */
export const DEFAULT_RATIOS = {
  하: { 하: 50, 중: 40, 상: 10 },
  중: { 하: 30, 중: 50, 상: 20 },
  상: { 하: 10, 중: 40, 상: 50 },
}
export const ratioSum = (ratio) => LEVELS.reduce((sum, d) => sum + ratio[d], 0)

const RATIO_KEY = 'mathcoach.ratios'

/** 선생님이 이 기기에서 바꿔 둔 비율. 없거나 잘못된 것은 기본 비율을 쓴다 */
export function loadRatios() {
  let saved = {}
  try {
    saved = JSON.parse(localStorage.getItem(RATIO_KEY)) || {}
  } catch { /* 저장된 것이 없는 것과 같다 */ }
  return Object.fromEntries(LEVELS.map((level) => {
    const ratio = saved[level]
    const good = ratio && LEVELS.every((d) => Number.isInteger(ratio[d]) && ratio[d] >= 0) && ratioSum(ratio) === 100
    return [level, { ...(good ? ratio : DEFAULT_RATIOS[level]) }]
  }))
}

export function saveRatios(ratios) {
  try {
    localStorage.setItem(RATIO_KEY, JSON.stringify(ratios))
  } catch { /* 저장하지 못해도 이번 숙제에는 쓸 수 있다 */ }
}

/** 아직 한 문제도 내지 않은 유형 */
export const newSubtypes = (unit) => unit.subtypes.filter((s) => !s.given)

const isClassDay = (day) => CLASS_DAYS.includes(new Date(`${day}T00:00:00`).getDay())

/** 그날 다음에 오는 수업일. 숙제는 수업일에 내고 다음 수업일까지 풀어 온다 */
export function nextClassDay(day = isoDay()) {
  do day = addDays(day, 1)
  while (!isClassDay(day))
  return day
}

/** 오늘부터 숙제를 낼 수업일 중, until까지 풀어 올 수 있는 날. 이미 숙제를 낸 날은 뺀다.
 *  그날 냈거나 마감이 그다음 수업일이면(재출제한 것도) 그날 숙제를 낸 것으로 본다. */
export function homeworkDays(until, homeworks = []) {
  const days = []
  for (let day = isClassDay(isoDay()) ? isoDay() : nextClassDay(); nextClassDay(day) <= until; day = nextClassDay(day)) {
    if (!homeworks.some((h) => h.due_date === nextClassDay(day) || isoDay(0, h.created_at) === day)) days.push(day)
  }
  return days
}

/** 목표 날짜에 맞추려면 다음 숙제에 새 유형을 몇 개 내야 하는지. 안 낸 유형이 남은 목표가 없으면 null.
 *  날짜가 이른 목표부터 남은 유형을 더해 가며 낼 수 있는 숙제 수로 나누고, 그중 가장 큰 수에 맞춘다.
 *  late는 날짜에 맞추려면 이미 다 냈어야 하는 목표이고, picks는 소단원마다 낼 유형 수이다. */
export function goalPlan(goals, units, homeworks) {
  const active = goals.filter((g) => !g.finished_on && g.due_date).sort((a, b) => a.due_date.localeCompare(b.due_date))
    .map((g) => ({ ...g, unit: units.find((u) => u.chapter_major === g.chapter_major && u.chapter_middle === g.chapter_middle) }))
    .filter((g) => g.unit && newSubtypes(g.unit).length)
    .map((g) => ({ ...g, left: newSubtypes(g.unit).length, times: homeworkDays(g.due_date, homeworks).length }))
  if (!active.length) return null
  let sum = 0
  const need = Math.max(...active.map((g) => Math.ceil((sum += g.left) / Math.max(1, g.times))))
  let rest = Math.min(need, MAX_COUNT)
  const picks = active.map((g) => {
    const count = Math.min(g.left, rest)
    rest -= count
    return { unit: g.unit, count }
  }).filter((p) => p.count)
  return { need, picks, late: active.filter((g) => !g.times), last: active.at(-1) }
}

/** 소단원들을 until까지 마치도록 남은 유형 수에 맞춰 수업일에 나눈다. 낼 수 있는 숙제가 없으면 빈 목록 */
export function spreadGoals(units, until, homeworks) {
  const days = homeworkDays(until, homeworks)
  if (!days.length) return []
  const total = units.reduce((sum, u) => sum + newSubtypes(u).length, 0)
  let sum = 0
  return units.map((unit) => {
    sum += newSubtypes(unit).length
    const last = days[Math.ceil((sum * days.length) / total) - 1]   // 이 소단원의 마지막 유형을 내는 날
    return { unit, chapter_major: unit.chapter_major, chapter_middle: unit.chapter_middle, due_date: nextClassDay(last) }
  })
}

/** 새 숙제 알림의 결과. 알림을 보냈어도 학생이 봤는지는 알 수 없다 */
export const NOTICE = {
  sent:   '숙제 알림을 보냈어요.',
  failed: '숙제 알림을 보내지 못했어요. 카톡으로 알려 주세요.',
  off:    '학생이 숙제 알림을 켜지 않았어요. 카톡으로 알려 주세요.',
}

/** 틀린 문제를 다시 푼 결과 */
export const RETRY_LABEL = { wrong: '아직 틀림', none: '안 풀어 봄', solved: '다시 맞힘' }
export const retryState = (p) => (p.retry ? (p.retry.solved ? 'solved' : 'wrong') : 'none')

/** 제출한 숙제의 유형을 선생님이 할 일로 나눈 것. 위에 있는 것부터 본다 */
export const TYPE_GROUPS = [
  { key: 'wrong',  title: '수업에서 같이 볼 유형',   hint: '다시 풀어도 틀렸어요. 혼자 해결하지 못한 유형이에요.' },
  { key: 'none',   title: '다시 풀게 할 유형',       hint: '설명하기 전에 오답 노트에서 먼저 다시 풀게 해 주세요.' },
  { key: 'solved', title: '새 문제로 확인할 유형',   hint: '같은 문제를 맞힌 거라 답을 외웠을 수도 있어요.' },
  { key: 'done',   title: '보충까지 끝난 유형',      hint: '틀린 뒤에 새 문제로 보충해서 맞혔어요.' },
]

/** 숙제의 문제를 유형으로 묶는다. group은 TYPE_GROUPS의 key이고, 틀린 문제가 없으면 'right'.
 *  틀린 문제가 여럿이면 가장 급한 것을 따르고, 많이 틀린 유형이 먼저 나온다. */
export function groupByType(homework) {
  return homework.subtypes.map((s) => {
    const problems = homework.problems.filter(
      (p) => p.chapter_middle === s.chapter_middle && p.problem_subtype === s.problem_subtype)
    const states = problems.filter((p) => p.is_correct === false).map(retryState)
    const group = !states.length ? 'right' : s.state === 'done' ? 'done' : ['wrong', 'none', 'solved'].find((g) => states.includes(g))
    return { ...s, key: `${s.chapter_middle}/${s.problem_subtype}`, problems, group }
  }).sort((a, b) => b.wrong - a.wrong)
}
