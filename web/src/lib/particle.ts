/**
 * 칩 빈칸 문장에서 빈칸 바로 뒤 조사 다루기.
 * 출제 문장은 정답 칩에 맞는 조사 하나만 적혀 온다 ("___을 사들여"). 그대로 보여 주면 받침이 다른 칩은 말이 어색하고,
 * 조사만 보고 정답을 좁힐 수도 있다. 그래서 빈칸이 비어 있으면 두 꼴을 다 보여 주고 ("을/를"),
 * 칩을 넣으면 그 칩의 받침에 맞는 꼴로 바꾼다. 받침을 알 수 없는 칩(숫자·영문으로 끝남)은 두 꼴을 그대로 둔다.
 */

/** [받침 있을 때, 받침 없을 때] */
const PAIRS: [string, string][] = [
  ['이', '가'],
  ['은', '는'],
  ['을', '를'],
  ['과', '와'],
  ['으로', '로'],
]

/** 조사 뒤에 올 수 있는 글자: 띄어쓰기·문장 부호·문장 끝. "___은행"의 '은' 같은 낱말 첫 글자는 조사로 보지 않는다 */
const AFTER = /^(으로|[이가은는을를과와로])(?=$|[\s.,!?·)"'”’])/

export interface AfterBlank {
  /** 조사 두 꼴 [받침 있을 때, 받침 없을 때]. 바꿀 조사가 없으면 null */
  pair: [string, string] | null
  /** 조사를 뗀 나머지 글 */
  rest: string
}

/** 빈칸 뒤 글에서 맨 앞 조사를 떼어 낸다 */
export const splitParticle = (after: string): AfterBlank => {
  const found = AFTER.exec(after)
  const pair = found && PAIRS.find((p) => p.includes(found[1]))
  if (!found || !pair) return { pair: null, rest: after }
  return { pair, rest: after.slice(found[1].length) }
}

/** 마지막 글자의 받침. 한글이 아니면 null, 받침이 없으면 0, 있으면 종성 번호(ㄹ = 8) */
const lastJong = (word: string): number | null => {
  const code = word.trim().charCodeAt(word.trim().length - 1)
  if (Number.isNaN(code) || code < 0xac00 || code > 0xd7a3) return null
  return (code - 0xac00) % 28
}

/** 빈칸에 넣은 말(word) 뒤에 보여 줄 조사. 비어 있거나 받침을 모르면 두 꼴 다 ("을/를", "(으)로") */
export const particleFor = (pair: [string, string], word: string | null): string => {
  const [withJong, without] = pair
  // 흔히 쓰는 순서대로: 이/가, 은/는, 을/를, 와/과, (으)로
  const both =
    withJong === '으로'
      ? '(으)로'
      : withJong === '과'
        ? `${without}/${withJong}`
        : `${withJong}/${without}`
  if (!word) return both
  const jong = lastJong(word)
  if (jong === null) return both
  // '로'는 받침이 없거나 ㄹ 받침일 때 ("금리로", "환율로"), 나머지 받침은 '으로'
  if (withJong === '으로') return jong === 0 || jong === 8 ? without : withJong
  return jong === 0 ? without : withJong
}
