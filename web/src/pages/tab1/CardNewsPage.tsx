import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { useCard } from '@/api/cards'
import { prefetchTutor } from '@/api/tutor'
import { Mate, type MateMood } from '@/components/Mate'
import { splitFacts } from '@/lib/cardFacts'
import { reviewLabel, useReviewDate, withReview } from '@/lib/review'
import { LessonTop } from '@/pages/tab1/LessonTop'

const MOODS: MateMood[] = ['hi', 'think', 'smile']

/** 메이트 칸 높이(px). 화면 높이에 맞춰 이 사이에서 정한다 */
const STAGE_MAX = 290
const STAGE_BASE_MIN = 150
/** 뒷면 설명이 길 때 메이트 칸이 접히는 가장 작은 높이 */
const STAGE_FOLDED = 96
/** 카드 기본 높이(px). 화면 높이의 절반쯤으로 이 사이에서 정하고, 뒷면이 이보다 길 때만 늘어난다 */
const CARD_MIN = 240
const CARD_MAX = 360
/** 카드가 메이트 칸 위로 겹쳐 올라오는 높이 (design.css 의 .mm-flip margin-top 과 같아야 한다) */
const OVERLAP = 26
/** 카드 영역 위 여백(.mm-cn padding-top)과 카드 위아래 테두리(.mm-face border). 높이 계산에서 뺀다 */
const AREA_PAD = 4
const FACE_BORDER = 7
/** 앞면에서 제목과 핵심 숫자 사이 최소 간격, 카드 아래 여백 (.mm-face-key 의 margin 과 같아야 한다) */
const KEY_GAP = 18
const FACE_PAD_BOTTOM = 22
/** 카드 맨 위 "카드를 눌러 설명 보기" 안내 띠 높이 (.mm-face-strip 의 height 와 같아야 한다) */
const STRIP = 48

/** 안내 띠의 돌리기 화살표. flip 이면 좌우를 뒤집어 반대로 도는 모양이 된다 */
const TurnIcon = ({ flip = false }: { flip?: boolean }) => (
  <svg
    width="18"
    height="18"
    viewBox="0 0 24 24"
    aria-hidden
    style={flip ? { transform: 'scaleX(-1)' } : undefined}
  >
    <path
      d="M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7"
      fill="none"
      stroke="currentColor"
      strokeWidth="2.6"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  </svg>
)

/** 요소의 높이를 따라간다. 화면 크기나 내용이 바뀌면 다시 잰다 */
const useHeight = () => {
  const [el, setEl] = useState<HTMLElement | null>(null)
  const [height, setHeight] = useState(0)
  useEffect(() => {
    if (!el) return
    const observer = new ResizeObserver(() => setHeight(el.offsetHeight))
    observer.observe(el)
    return () => observer.disconnect()
  }, [el])
  return [setEl, height] as const
}

/**
 * 카드뉴스: 2~3장을 한 장씩 넘긴 뒤 단계형 학습으로 들어간다 (서비스흐름 2.1).
 * 한 장은 뒤집는 카드다. 앞면은 핵심 한 문장과 숫자 하나, 누르면 뒤집혀 뒷면에 설명과 숫자 목록이 나온다.
 * 카드 맨 위 띠가 "카드를 눌러 설명 보기"라고 알려 주고, 아직 뒤집어 보지 않은 장은 카드가 가끔 살짝 넘겨진다.
 * 카드는 기본 높이로 고정이고, 뒷면 설명이 그보다 길면 그만큼 카드가 커진다. 자리가 모자라면 메이트 칸이 접히고, 그래도 모자라면 카드 안에서 스크롤한다.
 * 위 진행 막대는 카드뉴스 장과 학습 단계를 합쳐 지금 어디인지 보여 준다 (학습 화면과 이어진다).
 * ?review=날짜(탭3 풀었던 내용 보기)면 학습 화면에도 그대로 넘겨 그날 낸 답을 보여 준다
 */
export const CardNewsPage = () => {
  const { cardId = '' } = useParams()
  const navigate = useNavigate()
  const { data: card, isPending, isError } = useCard(cardId)
  const [index, setIndex] = useState(0)
  const [flipped, setFlipped] = useState(false)
  // 한 번이라도 뒤집어 본 장. 여기 없는 장은 카드가 살짝 넘겨지는 움직임으로 뒤집을 수 있다고 알려 준다
  const [seen, setSeen] = useState<number[]>([])
  const [infoOpen, setInfoOpen] = useState(false)
  const [areaRef, areaHeight] = useHeight()
  const [backRef, backHeight] = useHeight()
  const [frontRef, frontHeight] = useHeight()
  const [keyRef, keyHeight] = useHeight()
  const review = useReviewDate()

  // 카드뉴스를 읽는 동안 튜터가 첫 문제를 골라 두게 한다 (개념 단계에 들어서면 바로 나온다).
  // 풀었던 내용 보기(review)와 개념 단계가 없는 카드는 튜터를 열지 않으므로 뺀다
  const startsWithConcept = card?.steps[0]?.kind === 'concept'
  const prefetchId = card && startsWithConcept && !review ? card.id : null
  useEffect(() => {
    if (prefetchId) prefetchTutor(prefetchId)
  }, [prefetchId])

  if (isPending) return <p className="text-sub p-5 text-sm font-semibold">불러오는 중…</p>
  if (isError) {
    return (
      <div className="text-sub p-5 text-sm font-semibold">
        카드를 찾을 수 없어요.{' '}
        <Link to="/" className="text-blue-ink underline">
          뉴스 홈으로
        </Link>
      </div>
    )
  }

  const slide = card.slides[index]
  const total = card.slides.length
  const isLast = index === total - 1
  const { key: keyFact, back: backFacts } = splitFacts(slide.facts)

  // 메이트 칸 기본 높이. 카드가 커져 자리가 모자랄 때만 접힌다
  const baseStage = Math.round(Math.min(Math.max(areaHeight * 0.4, STAGE_BASE_MIN), STAGE_MAX))
  // 카드와 메이트 칸이 나눠 쓰는 높이 (카드가 메이트 칸 위로 겹치는 만큼 더 쓴다)
  const room = areaHeight - AREA_PAD + OVERLAP
  const roomyCard = Math.min(
    Math.round(Math.min(Math.max(areaHeight * 0.5, CARD_MIN), CARD_MAX)),
    room - baseStage,
  )
  // 앞면(제목 + 핵심 숫자)이 다 들어가는 높이. 작은 화면에서 제목이 길면 기본 높이보다 커진다
  const frontNeeds =
    frontHeight + (keyFact ? KEY_GAP + keyHeight : 0) + FACE_PAD_BOTTOM + STRIP + FACE_BORDER
  const baseCard = Math.min(Math.max(roomyCard, frontNeeds), room - STAGE_FOLDED)
  // 카드 높이: 앞면은 기본 높이, 뒷면은 설명이 다 보일 만큼만 늘린다 (메이트 칸이 가장 작게 접힌 높이까지)
  const cardHeight = flipped
    ? Math.min(Math.max(baseCard, backHeight + STRIP + FACE_BORDER), room - STAGE_FOLDED)
    : baseCard
  const stage = Math.min(baseStage, room - cardHeight)
  const frontMood = MOODS[index % MOODS.length]
  const mood: MateMood = flipped ? (frontMood === 'think' ? 'smile' : 'think') : frontMood

  const goTo = (next: number) => {
    setIndex(next)
    setFlipped(false)
  }
  const flip = () => {
    setFlipped(!flipped)
    if (!seen.includes(index)) setSeen([...seen, index])
  }
  const flipClass = ['mm-flip-in', flipped && 'on', !seen.includes(index) && 'nudge']
    .filter(Boolean)
    .join(' ')

  return (
    <div className="relative flex h-full flex-col">
      <LessonTop
        progress={((index + 1) / (total + card.steps.length)) * 100}
        onBack={index > 0 ? () => goTo(index - 1) : undefined}
        backLabel="이전 카드"
        extra={
          <button
            type="button"
            className="mm-info-btn"
            aria-label="출처와 안내 보기"
            onClick={() => setInfoOpen(true)}
          >
            i
          </button>
        }
      />

      <div className="mm-cn" ref={areaRef}>
        <div
          className="mm-nstage"
          style={areaHeight ? { height: stage, ['--sh' as string]: `${stage}px` } : undefined}
        >
          <div className="mm-nstage-chips">
            <span className="mm-chip butter">
              {review ? `풀었던 내용 · ${reviewLabel(review)}` : '카드뉴스'} {index + 1} / {total}
            </span>
            {card.theme && <span className="mm-chip gray">{card.theme}</span>}
          </div>
          {/* key: 표정이 바뀔 때마다 한 번 통 튄다 */}
          <div className="mm-nstage-mate" key={`${index}-${mood}`} aria-hidden>
            <Mate mood={mood} />
          </div>
        </div>

        {/* key: 장이 바뀌면 카드가 옆에서 다시 들어온다 */}
        <div
          className="mm-flip"
          key={index}
          style={areaHeight ? { height: cardHeight } : undefined}
        >
          <div
            className={flipClass}
            role="button"
            tabIndex={0}
            aria-pressed={flipped}
            aria-label={flipped ? '카드 앞면 보기' : '카드 뒤집어 설명 보기'}
            onClick={flip}
            onKeyDown={(event) => {
              if (event.key !== 'Enter' && event.key !== ' ') return
              event.preventDefault()
              flip()
            }}
          >
            <div className="mm-face front" aria-hidden={flipped}>
              <span className="mm-face-strip">
                <TurnIcon />
                카드를 눌러 설명 보기
              </span>
              <div className="mm-face-top" ref={frontRef}>
                <p className="mm-face-label">{slide.label}</p>
                <h2>{slide.heading}</h2>
              </div>
              {keyFact && (
                <dl className="mm-face-key" ref={keyRef}>
                  <dt>{keyFact.label}</dt>
                  <dd>{keyFact.value}</dd>
                </dl>
              )}
            </div>

            <div className="mm-face back" aria-hidden={!flipped}>
              <span className="mm-face-strip">
                <TurnIcon flip />
                다시 눌러 앞면 보기
              </span>
              <div className="mm-face-scroll">
                <div className="mm-face-back" ref={backRef}>
                  <p className="mm-face-label">풀어서 보면</p>
                  <p className="mm-face-body">{slide.body}</p>
                  {backFacts.length > 0 && (
                    <dl className="mm-face-rest">
                      {backFacts.map((fact) => (
                        <div key={fact.label}>
                          <dt>{fact.label}</dt>
                          <dd>{fact.value}</dd>
                        </div>
                      ))}
                    </dl>
                  )}
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <div className="mm-l-foot">
        <button
          type="button"
          onClick={() =>
            isLast ? navigate(withReview(`/news/${card.id}/learn`, review)) : goTo(index + 1)
          }
          className="mm-btn"
        >
          {isLast ? (review ? '풀었던 퀴즈 보기' : '개념 배우러 가기') : '다음'}
        </button>
      </div>

      {infoOpen && (
        <>
          <div className="mm-scrim" onClick={() => setInfoOpen(false)} />
          <div
            className="mm-isheet"
            role="dialog"
            aria-modal="true"
            aria-label="이 카드뉴스 안내"
            onKeyDown={(event) => event.key === 'Escape' && setInfoOpen(false)}
          >
            <h3>이 카드뉴스는</h3>
            <dl>
              <div>
                <dt>출처</dt>
                <dd>
                  {card.sourceName}
                  <a href={card.sourceUrl} target="_blank" rel="noreferrer">
                    원문 보기 ›
                  </a>
                </dd>
              </div>
              <div>
                <dt>만든 방법</dt>
                <dd>문장은 AI가 쓰고, 숫자는 원자료로 계산했어요</dd>
              </div>
            </dl>
            <button type="button" autoFocus onClick={() => setInfoOpen(false)}>
              확인
            </button>
          </div>
        </>
      )}
    </div>
  )
}
