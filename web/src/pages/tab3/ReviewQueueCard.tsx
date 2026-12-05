import { Link } from 'react-router'
import { Mate } from '@/components/Mate'
import type { ReviewItem, ReviewQueue } from '@/types/learner'

const percent = (x: number) => `${Math.round(x * 100)}%`

/**
 * 마이페이지 "오늘의 복습" (추가 구현 2-7). 서버가 정한 순서 그대로 보여 준다:
 * 확실해요라고 했는데 틀린 개념 먼저, 나머지는 지금 기억 확률이 낮은 순, 하루 상한까지.
 * 기억 확률·순서·개수는 모두 서버 값이고 화면은 % 로 바꿔 표기만 한다.
 * 위: 파란 배너(복습할 개수 · [복습 시작]), 아래: 복습 순서 목록 (탭1 "지난 카드뉴스"와 같은 칸 모양).
 * [복습 시작]을 누르면 이 순서대로 개념마다 새 문제를 하나씩 푼다 (ReviewPage).
 */
export const ReviewQueueCard = ({ queue }: { queue: ReviewQueue }) => {
  if (queue.items.length === 0) return <EmptyBox queue={queue} />

  return (
    <section>
      <div className="mm-banner">
        <Mate mood="hi" />
        <div className="min-w-0 flex-1">
          <small>오늘의 복습 · 개념마다 1문제</small>
          <strong className="tracking-[-0.02em] break-keep">
            다시 볼 개념이 {queue.items.length}개 있어요
          </strong>
          <Link to="/mypage/review" className="mm-btn butter">
            복습 시작
          </Link>
        </div>
      </div>

      <div className="mm-h-sec mt-5">
        <h2>복습 순서</h2>
        <small aria-hidden>기억 확률</small>
      </div>
      <ol className="mm-plist">
        {queue.items.map((item, i) => (
          <li key={item.nodeId} className="mm-box active:transform-none">
            <ReviewRow item={item} order={i + 1} />
          </li>
        ))}
      </ol>

      <p className="text-faint mt-3.5 text-center text-[13px] font-semibold">
        하루 {queue.limit}개까지 나와요
        {queue.doneToday > 0 && ` · 오늘 ${queue.doneToday}개 복습했어요`}
      </p>
    </section>
  )
}

const ReviewRow = ({ item, order }: { item: ReviewItem; order: number }) => (
  <>
    <span className="dt">{order}</span>
    <div className="tt">
      <p className="truncate tracking-[-0.02em]">{item.concept}</p>
      {item.reason === 'sure_wrong' && (
        <p className="text-no-ink mt-0.5 text-[12.5px] font-bold">확신했는데 틀렸어요</p>
      )}
    </div>
    <p className="text-blue-ink font-display shrink-0 text-[19px] leading-none tabular-nums">
      <span className="sr-only">기억 확률 </span>
      {percent(item.retrievability)}
    </p>
  </>
)

/** 목록이 비었을 때: 오늘 복습한 것이 있거나 상한 때문에 남은 것이 있으면 "끝", 둘 다 아니면 "복습할 개념이 없어요" */
const EmptyBox = ({ queue }: { queue: ReviewQueue }) => {
  const doneForToday = queue.doneToday > 0 || queue.dueTotal > 0

  return (
    <section className="mm-box rounded-[22px] px-4 pt-[18px] pb-[18px]">
      <div className="flex items-center gap-2 px-1">
        <h2 className="text-xl font-extrabold tracking-[-0.02em]">오늘의 복습</h2>
        {doneForToday && <span className="mm-chip ok">완료</span>}
      </div>
      <div className="px-4 pt-[22px] pb-5 text-center">
        <Mate mood={doneForToday ? 'happy' : 'think'} className="mx-auto size-[104px]" />
        {doneForToday ? (
          <>
            <p className="font-display mt-1.5 text-[26px] leading-tight">오늘 복습 끝!</p>
            {queue.doneToday > 0 && (
              <p className="text-sub mt-1.5 text-[15px] font-semibold">
                {queue.doneToday}개를 다시 풀었어요
              </p>
            )}
          </>
        ) : (
          <>
            <p className="mt-2 text-[17px] font-extrabold tracking-[-0.01em]">
              오늘은 복습할 개념이 없어요
            </p>
            <p className="text-sub mt-1.5 text-sm font-semibold break-keep">
              문제를 풀면 여기에 다시 나와요
            </p>
          </>
        )}
      </div>
    </section>
  )
}
