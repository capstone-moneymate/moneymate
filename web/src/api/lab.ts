import { useQuery } from '@tanstack/react-query'
import { apiClient, USE_MOCK } from '@/api/client'
import { filing13fMock } from '@/api/mocks/lab'
import type { Filing13f } from '@/types/lab'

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
