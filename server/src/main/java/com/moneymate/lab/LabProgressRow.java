package com.moneymate.lab;

/**
 * lab_progress 한 줄 (014). 자료 하나의 진행 기록.
 *
 * @param topicId 자료 id (web labData.ts 의 LAB_TOPICS[].id)
 * @param status  started 또는 done
 * @param right   done 일 때 맞힌 문제 수. started 면 null
 * @param total   done 일 때 푼 문제 수. started 면 null
 */
public record LabProgressRow(String topicId, String status, Integer right, Integer total) {
}
