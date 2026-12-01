package com.moneymate.lab;

import java.util.List;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

/** 분석 자료 탭 DB 읽기와 진행 기록 쓰기 (MyBatis). SQL 은 resources/mapper/lab/LabRepository.xml */
@Mapper
public interface LabRepository {

    /** 그 큰손의 가장 최근 분기 13F 에서 보유 주식 수가 많은 순서로 limit 건. 기록이 없으면 빈 목록. */
    List<Filing13fRow> findTopHoldings(@Param("filerKey") String filerKey, @Param("limit") int limit);

    /** 그 사용자의 자료별 진행 기록 (자료 id 순). 기록이 없으면 빈 목록. */
    List<LabProgressRow> findProgress(@Param("userId") String userId);

    /** users 에 그 사용자가 없으면 만든다 (lab_progress 가 users 를 가리킨다). */
    void ensureUser(@Param("userId") String userId);

    /** 자료 하나의 진행 기록을 넣거나 덮어쓴다. 이미 done 인 줄은 started 로 되돌리지 않는다. */
    void upsertProgress(@Param("userId") String userId, @Param("topicId") String topicId,
                        @Param("status") String status, @Param("right") Integer right, @Param("total") Integer total);
}
