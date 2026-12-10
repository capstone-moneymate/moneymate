import { useState } from 'react'
import { useAnswerMeter } from '@/lib/answerMeter'
import { particleFor, splitParticle } from '@/lib/particle'
import type { Confidence } from '@/types/card'
import type {
  ChipBlankContent,
  MatchContent,
  SortContent,
  TutorChipKind,
  TutorAnswerMeta,
  TutorGradedEvent,
} from '@/types/tutor'
import { StepFrame } from '@/pages/tab1/steps/StepFrame'
import { tutorMastery, tutorResult } from '@/pages/tab1/steps/tutorResult'

type ChipQuizProps = {
  badge: string
  /** 이 퀴즈의 개념. 사례 분류는 제목에 보여 준다 (바구니가 "이 개념에 해당"이라 무엇이 기준인지 안 보여서, #258) */
  concept: string
  graded?: TutorGradedEvent
  /** 탭3 풀었던 내용 보기: 그때 칸 순서대로 넣은 칩 번호 (graded 와 함께 온다) */
  answered?: number[]
  pending: boolean
  error: string | null
  onSubmit: (answer: number[], meta: TutorAnswerMeta) => void
  onNext: () => void
} & (
  | { kind: '칩 빈칸'; content: ChipBlankContent }
  | { kind: '짝 맞추기'; content: MatchContent }
  | { kind: '사례 분류'; content: SortContent }
)

/** 칩 하나. value 는 서버에 보내는 번호 (짝 맞추기는 섞어 보여 줘도 원래 뜻 번호) */
interface Chip {
  text: string
  value: number
}

const BLANK = '___'

/**
 * 사례 분류 바구니 칩 크기. 두 칩을 양옆으로 두되 칸 안에서 글자가 꺾이지 않게 한다 ("등락률 개념에 해당 안 함"이 두 줄로 꺾였다).
 * 375px 화면에서 칸 하나에 굵은 글자가 15.5px 로 8자, 13.5px(좌우 여백 16→10px)로 10자쯤 (360px 화면까지) 들어간다 (띄어쓰기는 좁아서 빼고 센다).
 * 가장 긴 칩 기준으로: 8자까지 보통, 10자까지 작은 글씨, 그보다 길면 한 줄에 하나씩.
 */
type BasketSize = 'normal' | 'small' | 'stacked'
const basketSize = (texts: string[]): BasketSize => {
  const longest = Math.max(0, ...texts.map((t) => t.replace(/\s/g, '').length))
  if (longest <= 8) return 'normal'
  return longest <= 10 ? 'small' : 'stacked'
}

const HEADING: Record<TutorChipKind, string> = {
  '칩 빈칸': '빈칸에 알맞은 말을 넣어 주세요',
  '짝 맞추기': '용어마다 맞는 뜻을 넣어 주세요',
  '사례 분류': '사례를 알맞은 쪽에 넣어 주세요',
}

/** 짝 맞추기의 뜻은 용어 순서 그대로 오므로(정답이 늘 0,1,2) 화면에서 섞는다. 처음 한 번만 */
const shuffled = <T,>(xs: T[]): T[] => {
  const out = [...xs]
  for (let i = out.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1))
    ;[out[i], out[j]] = [out[j], out[i]]
  }
  return out
}

/**
 * 개념 단계 화면 B: 칩을 칸에 넣기 (칩 빈칸, 짝 맞추기, 사례 분류).
 * 칸을 누르면 고른 칸이 되고(처음엔 첫 빈칸), 아래 칩을 누르면 그 칸에 들어가고 다음 빈칸으로 넘어간다.
 * 채워진 칸을 다시 누르면 비운다. 칩 빈칸·짝 맞추기는 칩을 한 번만, 사례 분류는 바구니를 여러 번 쓴다.
 * 칸을 다 채우면 [헷갈려요]/[확실해요]로 낸다. 답은 칸 순서대로 칩 번호.
 * 사례 분류는 사례마다 확신을 받는다 (#331): 사례 옆 [헷갈려요]를 눌러 두고(안 누르면 확실) [정답 확인]으로 낸다.
 * 채점 뒤에는 사례마다 맞음·틀림과 "왜 이 바구니인지"(notes, 예전 문제는 없음)를 사례 아래에 보여 준다
 * 탭3 풀었던 내용 보기는 answered(그때 넣은 칩)와 graded 를 함께 넘겨 채점된 상태로 보여 준다.
 * 정답을 모르는 예전 문제(graded.key null)는 넣은 칩만 표시한다
 */
export const TutorChipQuiz = (props: ChipQuizProps) => {
  const { kind, badge, concept, graded, answered, pending, error, onSubmit, onNext } = props
  // 바구니는 모델이 정해서 "이 개념에 해당 / 안 함"일 때도, "주식 수가 줄어든다 / 그대로다"일 때도 있다. 둘 다 맞게 이름만 붙인다
  const heading =
    kind === '사례 분류' ? `'${concept}' 사례를 알맞은 쪽에 넣어 주세요` : HEADING[kind]
  const [chips] = useState<Chip[]>(() => {
    if (props.kind === '칩 빈칸') return props.content.chips.map((text, value) => ({ text, value }))
    if (props.kind === '짝 맞추기')
      return shuffled(props.content.meanings.map((text, value) => ({ text, value })))
    return props.content.baskets.map((text, value) => ({ text, value }))
  })
  const slotCount =
    props.kind === '칩 빈칸'
      ? props.content.sentence.split(BLANK).length - 1
      : props.kind === '짝 맞추기'
        ? props.content.terms.length
        : props.content.cases.length
  const reusable = kind === '사례 분류'

  const [filled, setFilled] = useState<(number | null)[]>(() =>
    answered?.length === slotCount ? answered : Array(slotCount).fill(null),
  )
  const [active, setActive] = useState<number | null>(answered ? null : 0)
  const [unsure, setUnsure] = useState<boolean[]>(() => Array(slotCount).fill(false))
  const meter = useAnswerMeter()
  const key = Array.isArray(graded?.key) ? graded.key : null
  const locked = !!graded || pending

  const textOf = (value: number | null) => chips.find((c) => c.value === value)?.text ?? ''
  const size = basketSize(chips.map((c) => c.text))

  const tapChip = (value: number) => {
    if (locked || active === null) return
    const next = [...filled]
    // 답 바꾸기로 센다: 다른 칸에 있던 칩을 옮기거나(칩을 한 번만 쓰는 종류), 이미 찬 칸을 다른 칩으로 바꿀 때.
    // 둘이 한 번에 일어나도 한 번만 센다. 빈칸에 처음 넣는 것은 세지 않는다 (#243 리뷰)
    const was = reusable ? -1 : next.indexOf(value)
    const moved = was !== -1 && was !== active
    const replaced = next[active] !== null && next[active] !== value
    if (moved || replaced) meter.changed()
    if (was !== -1) next[was] = null // 다른 칸에 있던 칩은 옮긴다
    next[active] = value
    setFilled(next)
    const after = [...next.keys()].find((i) => i > active && next[i] === null)
    const first = next.indexOf(null)
    setActive(after ?? (first === -1 ? null : first))
  }

  const tapSlot = (i: number) => {
    if (locked) return
    if (filled[i] !== null) {
      meter.changed()
      setFilled(filled.map((v, j) => (j === i ? null : v)))
    }
    setActive(i)
  }

  const ready = filled.every((v) => v !== null)
  const check = (confidence: Confidence) => {
    if (ready) onSubmit(filled as number[], meter.read(confidence))
  }
  // 사례 분류: 사례마다 확신. 문제 전체 확신은 하나라도 헷갈리면 헷갈려요 (서버는 사례별 확신을 묶어 다시 정한다)
  const checkSort = () => {
    if (!ready || pending) return
    const caseConfidence = unsure.map((u): Confidence => (u ? 1 : 2))
    onSubmit(filled as number[], {
      ...meter.read(unsure.some(Boolean) ? 1 : 2),
      caseConfidence,
    })
  }
  const toggleUnsure = (i: number) => {
    if (!locked) setUnsure(unsure.map((u, j) => (j === i ? !u : u)))
  }
  const notes = graded?.notes

  const slot = (i: number, placeholder: string, wide = false) => (
    <Slot
      key={i}
      text={filled[i] === null ? null : textOf(filled[i])}
      placeholder={placeholder}
      active={!locked && active === i}
      state={key ? (filled[i] === key[i] ? 'right' : 'wrong') : null}
      correctText={key && filled[i] !== key[i] ? textOf(key[i]) : null}
      disabled={locked}
      wide={wide}
      onClick={() => tapSlot(i)}
    />
  )

  return (
    <StepFrame
      badge={badge}
      heading={heading}
      buttonLabel={reusable && !graded ? '정답 확인' : '계속하기'}
      buttonDisabled={reusable && !graded && (!ready || pending)}
      onButton={reusable && !graded ? checkSort : onNext}
      confidence={graded || reusable ? undefined : { disabled: !ready || pending, onPick: check }}
      feedback={graded ? { result: tutorResult(graded), mastery: tutorMastery(graded) } : undefined}
    >
      {props.kind === '칩 빈칸' && (
        <p className="mm-box px-[18px] py-4 text-lg leading-[2.4] font-extrabold tracking-[-0.02em]">
          {props.content.sentence.split(BLANK).map((part, i, parts) => {
            // 빈칸 뒤 조사는 빈칸이 비면 두 꼴 다, 칩을 넣으면 그 칩에 맞는 꼴로 (lib/particle)
            const { pair, rest } = i > 0 ? splitParticle(part) : { pair: null, rest: part }
            const before = filled[i - 1] ?? null
            return (
              <span key={i}>
                {pair && particleFor(pair, before === null ? null : textOf(before))}
                {rest}
                {i < parts.length - 1 && slot(i, '빈칸')}
              </span>
            )
          })}
        </p>
      )}
      {props.kind === '짝 맞추기' && (
        <ul className="flex flex-col gap-3">
          {props.content.terms.map((term, i) => (
            <li key={term} className="bg-mist rounded-2xl px-4 py-3">
              <p className="mb-2 font-extrabold">{term}</p>
              {slot(i, '뜻 넣기', true)}
            </li>
          ))}
        </ul>
      )}
      {props.kind === '사례 분류' && (
        // 사례 3개와 칩이 한 화면(390×844)에 스크롤 없이 들어가게 짝 맞추기보다 촘촘하게 (#323)
        <ul className="flex flex-col gap-2">
          {props.content.cases.map((text, i) => (
            <li key={text} className="bg-mist rounded-2xl px-4 py-2.5">
              <p className="mb-1.5 text-[15px] leading-snug font-semibold">{text}</p>
              {/* 사례 옆 [헷갈려요]: 사례마다 확신 (#331). 칸과 한 줄이라 높이가 늘지 않는다 */}
              <div className="flex items-start gap-2">
                <div className="min-w-0 flex-1">{slot(i, '어느 쪽?', true)}</div>
                {!graded && (
                  <button
                    type="button"
                    disabled={locked}
                    onClick={() => toggleUnsure(i)}
                    aria-pressed={unsure[i]}
                    aria-label={`${i + 1}번 사례 헷갈려요 ${unsure[i] ? '표시함' : '표시 안 함'}`}
                    className={`min-h-10 shrink-0 rounded-[11px] border-2 px-2.5 text-[13px] font-extrabold transition ${
                      unsure[i]
                        ? 'border-blue bg-blue-soft text-blue-ink'
                        : 'border-line text-sub bg-white'
                    }`}
                  >
                    헷갈려요
                  </button>
                )}
              </div>
              {notes?.[i] && (
                <p className="text-sub mt-1.5 text-[13px] leading-snug font-semibold">{notes[i]}</p>
              )}
            </li>
          ))}
        </ul>
      )}

      {!graded && (
        <div
          className={
            reusable
              ? `mt-2.5 grid gap-2 ${size === 'stacked' ? 'grid-cols-1' : 'grid-cols-2'}`
              : 'mt-3.5 flex flex-wrap gap-2'
          }
          aria-label="넣을 칩"
        >
          {chips.map((c) => {
            const used = !reusable && filled.includes(c.value)
            return (
              <button
                key={c.value}
                type="button"
                disabled={locked || active === null}
                onClick={() => tapChip(c.value)}
                className={`border-line min-h-[46px] rounded-[14px] border-2 border-b-4 bg-white py-1.5 text-left font-extrabold transition ${
                  size === 'small' ? 'px-2.5 text-[13.5px]' : 'px-4 text-[15.5px]'
                } ${used ? 'opacity-40' : 'active:translate-y-0.5'}`}
              >
                {c.text}
              </button>
            )
          })}
        </div>
      )}

      {error && <p className="text-no-ink mt-3 text-sm font-bold">{error}</p>}
    </StepFrame>
  )
}

interface SlotProps {
  text: string | null
  placeholder: string
  active: boolean
  /** 채점 뒤: 맞은 칸 / 틀린 칸 */
  state: 'right' | 'wrong' | null
  /** 틀린 칸의 정답 */
  correctText: string | null
  disabled: boolean
  /** 칸이 한 줄을 다 쓴다 (짝 맞추기·사례 분류). 칩 빈칸은 문장 안에 들어간다 */
  wide: boolean
  onClick: () => void
}

const Slot = ({
  text,
  placeholder,
  active,
  state,
  correctText,
  disabled,
  wide,
  onClick,
}: SlotProps) => {
  const tone =
    state === 'right'
      ? 'border-blue bg-blue text-white'
      : state === 'wrong'
        ? 'bg-no-soft text-no-ink border-[#f7bfc8]'
        : active
          ? 'border-blue text-faint border-dashed bg-white'
          : text
            ? 'border-blue bg-blue-soft text-ink'
            : 'text-faint border-dashed border-[#c6ceda] bg-white'
  return (
    <span className={wide ? 'block' : 'mx-1 inline-block align-middle'}>
      <button
        type="button"
        disabled={disabled}
        onClick={onClick}
        aria-label={text ? `${text} (누르면 비워요)` : placeholder}
        className={`min-h-10 rounded-[11px] border-2 px-3 py-1 text-base leading-snug font-extrabold transition ${tone} ${
          wide ? 'w-full text-left' : 'min-w-20'
        }`}
      >
        {text ?? placeholder}
      </button>
      {correctText && (
        <span className="text-blue-ink mt-1 block text-sm leading-snug font-extrabold">
          정답: {correctText}
        </span>
      )}
    </span>
  )
}
