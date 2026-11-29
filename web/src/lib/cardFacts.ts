import type { Slide } from '@/types/card'

type Fact = NonNullable<Slide['facts']>[number]

const EOK = 100_000_000
/** 앞면 큰 글씨 한 줄에 들어가는 길이. 이보다 긴 값(날짜 범위, 설명형 값)은 뒷면으로 보낸다 */
const KEY_MAX_LENGTH = 13

/**
 * 원 단위 금액을 "13조 3,858억 원"처럼 억 단위로 반올림해 읽기 쉽게 바꾼다.
 * "13,385,814,890,020원" 모양이 아니거나 1억 원보다 작으면 받은 글자를 그대로 돌려준다.
 */
export const formatWon = (value: string): string => {
  const match = /^([\d,]+)원$/.exec(value.trim())
  if (!match) return value
  const won = Number(match[1].replace(/,/g, ''))
  if (!Number.isSafeInteger(won) || won < EOK) return value

  const eokTotal = Math.round(won / EOK)
  const jo = Math.floor(eokTotal / 10_000)
  const eok = eokTotal % 10_000
  const parts: string[] = []
  if (jo) parts.push(`${jo.toLocaleString('ko-KR')}조`)
  if (eok) parts.push(`${eok.toLocaleString('ko-KR')}억`)
  return `${parts.join(' ')} 원`
}

/**
 * 카드뉴스 한 장의 숫자 칸을 앞면용 핵심 숫자 하나(key)와 뒷면용 목록(back)으로 나눈다.
 * 핵심 숫자는 금액을 바꾼 뒤 길이가 짧은 값 중 첫 번째이고, 그런 값이 없으면 key 는 없다.
 * 뒷면 목록은 숫자가 둘 이상이면 전부(짝을 이루는 숫자가 떨어지지 않게), 핵심 숫자 하나뿐이면 비운다.
 */
export const splitFacts = (facts: Fact[] | undefined): { key?: Fact; back: Fact[] } => {
  const shown = (facts ?? []).map((fact) => ({ ...fact, value: formatWon(fact.value) }))
  const key = shown.find((fact) => fact.value.length <= KEY_MAX_LENGTH)
  return { key, back: key && shown.length === 1 ? [] : shown }
}
