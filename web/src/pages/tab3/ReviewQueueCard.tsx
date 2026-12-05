import { Link } from 'react-router'
import type { ReviewItem, ReviewQueue } from '@/types/learner'

const percent = (x: number) => `${Math.round(x * 100)}%`

/**
 * 마이페이지 "오늘의 복습" (추가 구현 2-7). 서버가 정한 순서 그대로 보여 준다:
 * 확실해요라고 했는데 틀린 개념 먼저, 나머지는 지금 기억 확률이 낮은 순, 하루 상한까지.
 * 기억 확률·순서·개수는 모두 서버 값이고 화면은 % 와 막대 길이로 바꿔 표기만 한다.
 * [복습 시작]을 누르면 이 순서대로 개념마다 새 문제를 하나씩 푼다 (ReviewPage).
 */
export const ReviewQueueCard = ({ queue }: { queue: ReviewQueue }) => {
  const hasItems = queue.items.length > 0
  // 목록은 비었지만 오늘 복습한 것이 있거나 상한 때문에 남은 것이 있으면 "다 했어요", 둘 다 아니면 "복습할 개념이 없어요"
  const doneForToday = queue.doneToday > 0 || queue.dueTotal > 0

  return (
    <section className="mm-box rounded-[22px] px-5 pt-5 pb-[18px]">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-ink text-[19px] font-extrabold tracking-[-0.02em]">오늘의 복습</h2>
        <span className={`mm-chip ${hasItems ? '' : 'gray'}`}>
          {queue.items.length}개 · 하루 {queue.limit}개까지
        </span>
      </div>
      <p className="text-sub mt-1.5 text-[13px] leading-normal break-keep">
        잊을 때쯤 된 개념이에요. 확실하다고 했는데 틀린 개념이 맨 앞에 나와요
      </p>

      {hasItems ? (
        <>
          <div
            aria-hidden
            className="text-sub mt-[18px] flex justify-between pb-2 text-xs font-bold"
          >
            <span>복습 순서</span>
            <span>기억 확률</span>
          </div>
          <ol>
            {queue.items.map((item, i) => (
              <li key={item.nodeId} className="border-line border-t">
                <ReviewRow item={item} order={i + 1} />
              </li>
            ))}
          </ol>
          <Link to="/mypage/review" className="mm-btn mt-3 gap-2">
            복습 시작
            <span className="bg-blue-deep rounded-full px-[9px] py-[3px] text-[13px] font-bold">
              개념마다 1문제
            </span>
          </Link>
          {queue.doneToday > 0 && (
            <p className="text-sub mt-3.5 text-center text-xs font-medium">
              오늘 {queue.doneToday}개 복습했어요
            </p>
          )}
        </>
      ) : doneForToday ? (
        <div className="bg-mist mt-4 flex flex-col items-center gap-1.5 rounded-[18px] px-5 pt-[30px] pb-7 text-center">
          <span className="bg-ok-soft text-ok-ink mb-2 grid size-12 place-items-center rounded-full">
            <CheckIcon />
          </span>
          <p className="text-ink text-[17px] font-extrabold tracking-[-0.01em]">
            오늘 복습을 다 했어요
          </p>
          {queue.doneToday > 0 && (
            <p className="text-sub text-[13px] font-medium">오늘 {queue.doneToday}개 복습했어요</p>
          )}
        </div>
      ) : (
        <p className="bg-mist text-sub mt-4 rounded-[18px] px-5 py-7 text-center text-sm leading-relaxed break-keep">
          오늘은 복습할 개념이 없어요. 문제를 풀면 잊을 때쯤 여기에 다시 나와요
        </p>
      )}
    </section>
  )
}

const ReviewRow = ({ item, order }: { item: ReviewItem; order: number }) => {
  const sureWrong = item.reason === 'sure_wrong'
  const memory = percent(item.retrievability)
  return (
    <div className="flex items-center gap-3 py-3">
      <span className="bg-blue-soft text-blue-ink grid size-[26px] shrink-0 place-items-center rounded-full text-[13px] font-extrabold">
        {order}
      </span>
      <div className="min-w-0 flex-1">
        <p className="text-ink truncate font-bold tracking-[-0.01em]">{item.concept}</p>
        {sureWrong ? (
          <p className="bg-no-soft text-no-ink mt-1 inline-block rounded-full px-2 py-0.5 text-[11.5px] font-bold">
            확실하다고 했는데 틀렸어요
          </p>
        ) : (
          <p className="text-sub mt-[3px] text-xs font-medium">잊을 때가 됐어요</p>
        )}
      </div>
      <div className="w-12 shrink-0">
        <p className="text-ink text-right font-extrabold tabular-nums">
          <span className="sr-only">기억 확률 </span>
          {memory}
        </p>
        <div aria-hidden className="bg-line mt-[5px] h-1 overflow-hidden rounded-full">
          <div className="bg-blue h-1 rounded-full" style={{ width: memory }} />
        </div>
      </div>
    </div>
  )
}

const CheckIcon = () => (
  <svg
    viewBox="0 0 24 24"
    aria-hidden
    className="size-[26px] fill-none stroke-current stroke-[2.6]"
    strokeLinecap="round"
    strokeLinejoin="round"
  >
    <path d="m5 12.5 4.5 4.5L19 7.5" />
  </svg>
)
