package com.moneymate.lab;

import java.util.List;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

/** 분석 자료 탭 DB 읽기 (MyBatis). SQL 은 resources/mapper/lab/LabRepository.xml */
@Mapper
public interface LabRepository {

    /** 그 큰손의 가장 최근 분기 13F 에서 보유 주식 수가 많은 순서로 limit 건. 기록이 없으면 빈 목록. */
    List<Filing13fRow> findTopHoldings(@Param("filerKey") String filerKey, @Param("limit") int limit);
}
