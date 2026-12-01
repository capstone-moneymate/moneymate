import { useEffect, useMemo } from 'react'
import { pushLabProgress, useLabProgressServer } from '@/api/lab'
import { getUserId } from '@/lib/userId'
import type { LabProgressItem } from '@/types/lab'

/** 자료 하나의 진행: 시작함 / 다 풀었음(right = 맞힌 문제 수, total = 푼 문제 수) */
export interface LabRecord {
  st: 'started' | 'done'
  right?: number
  total?: number
}

export type LabProgress = Record<string, LabRecord>

/**
 * 분석 자료 탭의 진행 기록. 서버(lab_progress, 014)와 이 기기(localStorage, 사용자 ID 별) 두 곳에 둔다.
 * 서버가 원본이라 로그인한 계정이면 다른 기기에서도 보이고, 기기 저장은 서버를 못 부를 때와 화면을 바로 그릴 때 쓴다.
 * 저장을 못 하는 환경(사생활 보호 모드 등)에서는 서버 기록만 남는다.
 */
const keyOf = (userId: string) => `mm:lab:${userId}`

const read = (userId: string): LabProgress => {
  try {
    const parsed: unknown = JSON.parse(localStorage.getItem(keyOf(userId)) ?? '{}')
    return parsed && typeof parsed === 'object' ? (parsed as LabProgress) : {}
  } catch {
    return {}
  }
}

const write = (userId: string, progress: LabProgress): void => {
  try {
    localStorage.setItem(keyOf(userId), JSON.stringify(progress))
  } catch {
    // 저장 못 해도 화면에서는 진행된 상태로 보인다
  }
}

export const loadLab = (): LabProgress => read(getUserId())

const toItem = (id: string, record: LabRecord): LabProgressItem => ({
  topicId: id,
  status: record.st,
  right: record.st === 'done' ? (record.right ?? 0) : null,
  total: record.st === 'done' ? (record.total ?? 0) : null,
})

const toRecord = (item: LabProgressItem): LabRecord =>
  item.status === 'done'
    ? { st: 'done', right: item.right ?? 0, total: item.total ?? 0 }
    : { st: 'started' }

/** 한 건을 고쳐 기기와 서버에 저장하고, 고친 전체 기록을 돌려준다 (서버 저장은 기다리지 않는다) */
export const saveLab = (id: string, record: LabRecord): LabProgress => {
  const userId = getUserId()
  const next = { ...read(userId), [id]: record }
  write(userId, next)
  void pushLabProgress(toItem(id, record))
  return next
}

/**
 * 두 기록을 합친다. 자료마다 더 나아간 쪽을 고른다: 다 풀었음 > 시작함 > 없음.
 * 둘 다 다 풀었으면 first 를 쓴다 (화면은 방금 푼 이 기기의 기록을 first 로 넘긴다).
 */
export const mergeLab = (first: LabProgress, second: LabProgress): LabProgress => {
  const out: LabProgress = { ...second }
  for (const [id, record] of Object.entries(first)) {
    const other = second[id]
    if (!other || record.st === 'done' || other.st !== 'done') out[id] = record
  }
  return out
}

/**
 * 화면에서 쓰는 진행 기록: 이 기기의 기록(local)에 서버 기록을 합친 것.
 * 서버 기록을 받으면 합친 결과를 기기에 적어 두고, 서버에 없거나 서버보다 나아간 기기 기록은 서버로 올린다
 * (서버 저장이 생기기 전에 이 기기에서 푼 기록, 서버를 못 불렀을 때 푼 기록).
 */
export const useLabSync = (local: LabProgress): LabProgress => {
  const server = useLabProgressServer().data
  const fromServer = useMemo<LabProgress | null>(
    () =>
      server ? Object.fromEntries(server.map((item) => [item.topicId, toRecord(item)])) : null,
    [server],
  )
  const merged = useMemo(
    () => (fromServer ? mergeLab(local, fromServer) : local),
    [local, fromServer],
  )

  useEffect(() => {
    if (!fromServer) return
    write(getUserId(), merged)
    for (const [id, record] of Object.entries(merged)) {
      const known = fromServer[id]
      if (!known || (record.st === 'done' && known.st !== 'done'))
        void pushLabProgress(toItem(id, record))
    }
  }, [fromServer, merged])

  return merged
}

/**
 * 로그인하면 사용자 ID 가 계정 것으로 바뀐다. 그 전에(둘러보기) 이 기기에서 푼 기록을 계정 쪽으로 옮겨
 * 로그인한 뒤에도 보이게 한다. 다음에 분석 자료 탭을 열 때 서버로 올라간다 (useLabSync).
 */
export const adoptLab = (fromUserId: string, toUserId: string): void => {
  if (fromUserId === toUserId) return
  const before = read(fromUserId)
  if (Object.keys(before).length === 0) return
  write(toUserId, mergeLab(read(toUserId), before))
}

export const labStatus = (progress: LabProgress, id: string): 'new' | 'started' | 'done' =>
  progress[id]?.st ?? 'new'
