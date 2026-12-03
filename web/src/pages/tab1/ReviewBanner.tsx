import { Link } from 'react-router'
import { useReviews } from '@/api/learner'

/**
 * 탭1 홈 맨 위 "오늘 복습할 문제" 한 줄 띠. 마이페이지 "오늘의 복습"(ReviewQueueCard)과 같은 서버 값을 쓴다:
 * 복습일이 된 개념 중 오늘 남은 것(하루 상한까지), 개념마다 1문제.
 * 누르면 마이페이지 "내 학습" 탭으로 가서 오늘의 복습 목록을 먼저 본다 (문제는 거기서 [복습 시작]).
 * 복습할 게 없거나(0개, 오늘 다 함) 불러오는 중·실패면 아무것도 보이지 않는다 (뉴스 자리를 차지하지 않게)
 */
export const ReviewBanner = () => {
  const { data } = useReviews()
  const count = data?.items.length ?? 0
  if (count === 0) return null

  return (
    <Link
      to="/mypage?view=learn"
      className="bg-blue-soft text-blue-ink mt-2.5 flex items-center gap-2 rounded-2xl px-3.5 py-[18px]"
    >
      <svg
        width="20"
        height="20"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2.2"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden
        className="shrink-0"
      >
        <path d="M20 11a8 8 0 1 0-2.3 5.7" />
        <path d="M20 5v6h-6" />
      </svg>
      <span className="min-w-0 flex-1 text-sm font-semibold break-keep">
        오늘 복습할 문제가 <b className="font-bold">{count}개</b> 있어요
      </span>
      <span className="shrink-0 text-sm font-bold">
        복습하러 가기 <span aria-hidden>›</span>
      </span>
    </Link>
  )
}
