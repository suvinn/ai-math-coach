// 숙제와 진도 목표에 쓰는 계산
import { isoDay } from './date'

export const MAX_COUNT = 50           // 한 숙제의 진도 문제 수. 서버의 MAX_PROGRESS와 같다
export const HOMEWORKS_PER_WEEK = 2   // 수업이 주 2회라 숙제도 주 2번 낸다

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

/** 지금 맞춰 나갈 목표: 아직 마치지 않았고 안 낸 유형이 남은 것 중 날짜가 가장 이른 것.
 *  남은 날에 내는 숙제 수로 나누어 숙제마다 유형을 몇 개씩 내면 되는지 센다. */
export function currentGoal(goals, units) {
  const [goal] = goals.filter((g) => !g.finished_on).sort((a, b) => a.due_date.localeCompare(b.due_date))
    .map((g) => ({ ...g, unit: units.find((u) => u.chapter_major === g.chapter_major && u.chapter_middle === g.chapter_middle) }))
    .filter((g) => g.unit && newSubtypes(g.unit).length)
  if (!goal) return null
  const days = Math.round((new Date(goal.due_date) - new Date(isoDay())) / 86400000)
  const homeworks = Math.max(1, Math.ceil((days * HOMEWORKS_PER_WEEK) / 7))
  return { ...goal, late: days < 0, homeworks, perHomework: Math.ceil(newSubtypes(goal.unit).length / homeworks) }
}
