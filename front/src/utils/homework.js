// 숙제와 진도 목표에 쓰는 계산
import { isoDay } from './date'

export const MAX_COUNT = 50           // 한 숙제의 진도 문제 수. 서버의 MAX_PROGRESS와 같다
export const HOMEWORKS_PER_WEEK = 2   // 수업이 주 2회라 숙제도 주 2번 낸다

export const LEVELS = ['하', '중', '상']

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
