import { useQuery } from '@tanstack/react-query'
import { apiClient, USE_MOCK } from '@/api/client'
import { filing13fMock } from '@/api/mocks/lab'
import { getUserId } from '@/lib/userId'
import type { Filing13f, LabProgressItem } from '@/types/lab'

/**
 * 분석 자료 탭의 13F 실제 공시 보기: GET /api/lab/13f (docs/modules/lab_api.md).
 * VITE_USE_MOCK 이 'false' 가 아니면 목 데이터.
 */
const fetchFiling13f = async (): Promise<Filing13f> => {
  if (USE_MOCK) return filing13fMock
  const { data } = await apiClient.get<Filing13f>('/api/lab/13f')
  return data
}

export const useFiling13f = () => {
  return useQuery({ queryKey: ['lab', '13f'], queryFn: fetchFiling13f })
}

/**
 * 분석 자료 탭의 진행 기록 (자료마다 시작함 / 다 풀었음): GET·PUT /api/lab/progress (docs/modules/lab_api.md).
 * 서버에 두어 로그인한 계정이면 어느 기기에서든 보인다. 목 모드에서는 서버를 부르지 않는다 (기기 저장만 쓴다).
 */
const fetchLabProgress = async (): Promise<LabProgressItem[]> => {
  if (USE_MOCK) return []
  const { data } = await apiClient.get<{ items: LabProgressItem[] }>('/api/lab/progress', {
    params: { userId: getUserId() },
  })
  return data.items
}

export const LAB_PROGRESS_KEY = ['lab', 'progress'] as const

export const useLabProgressServer = () => {
  return useQuery({ queryKey: LAB_PROGRESS_KEY, queryFn: fetchLabProgress, retry: false })
}

/** 자료 하나의 진행 기록을 서버에 남긴다. 실패해도 화면은 기기 저장으로 계속 간다 (true = 서버에 남겼다) */
export const pushLabProgress = async (item: LabProgressItem): Promise<boolean> => {
  if (USE_MOCK) return false
  try {
    await apiClient.put('/api/lab/progress', { userId: getUserId(), ...item })
    return true
  } catch {
    return false
  }
}
