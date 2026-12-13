package com.yuan.seedboot.service;

import com.baomidou.mybatisplus.extension.service.IService;
import com.yuan.seedboot.model.entity.ReasoningConclusion;

import java.util.List;

/**
 * 推理结论审核服务
 */
public interface ReasoningConclusionService extends IService<ReasoningConclusion> {

    /** 按 modelId 与状态查结论列表（status 为空则查全部） */
    List<ReasoningConclusion> listByModelId(Long modelId, String status);

    /** 审核通过：写 :DERIVED 边 + 更新状态 approved */
    boolean approve(Long id, Long reviewerId);

    /** 审核驳回：更新状态 rejected 留痕 */
    boolean reject(Long id, Long reviewerId);
}
