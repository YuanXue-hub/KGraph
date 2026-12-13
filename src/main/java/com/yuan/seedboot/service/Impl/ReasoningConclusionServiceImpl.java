package com.yuan.seedboot.service.Impl;

import cn.hutool.core.util.StrUtil;
import cn.hutool.json.JSONObject;
import cn.hutool.json.JSONUtil;
import com.baomidou.mybatisplus.core.conditions.query.QueryWrapper;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import com.yuan.seedboot.exception.ErrorCode;
import com.yuan.seedboot.exception.ThrowUtils;
import com.yuan.seedboot.mapper.ReasoningConclusionMapper;
import com.yuan.seedboot.model.entity.ReasoningConclusion;
import com.yuan.seedboot.service.Neo4jService;
import com.yuan.seedboot.service.ReasoningConclusionService;
import jakarta.annotation.Resource;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.Date;
import java.util.List;

@Slf4j
@Service
public class ReasoningConclusionServiceImpl extends ServiceImpl<ReasoningConclusionMapper, ReasoningConclusion>
        implements ReasoningConclusionService {

    @Resource
    private Neo4jService neo4jService;

    @Override
    public List<ReasoningConclusion> listByModelId(Long modelId, String status) {
        ThrowUtils.throwIf(modelId == null, ErrorCode.PARAMS_ERROR);
        QueryWrapper<ReasoningConclusion> qw = new QueryWrapper<>();
        qw.eq("modelId", modelId);
        if (StrUtil.isNotBlank(status)) {
            qw.eq("status", status);
        }
        qw.orderByDesc("id");
        return this.list(qw);
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public boolean approve(Long id, Long reviewerId) {
        ReasoningConclusion c = this.getById(id);
        ThrowUtils.throwIf(c == null, ErrorCode.NOT_FOUND_ERROR, "结论不存在");
        ThrowUtils.throwIf(!"pending".equals(c.getStatus()), ErrorCode.PARAMS_ERROR, "该结论已处理，无法重复审核");

        JSONObject facts = JSONUtil.parseObj(c.getFactsJson());
        String head = facts.getStr("head");
        String predicate = facts.getStr("predicate");
        String tail = facts.getStr("tail");
        ThrowUtils.throwIf(StrUtil.isBlank(head) || StrUtil.isBlank(predicate) || StrUtil.isBlank(tail),
                ErrorCode.PARAMS_ERROR, "结论缺少 head/predicate/tail，无法写回图谱");

        // 写 :DERIVED 边（带 derivedFromRule 标记）
        neo4jService.createDerivedRelation(c.getModelId(), head, predicate, tail, c.getRuleId());

        c.setStatus("approved");
        c.setReviewerId(reviewerId);
        c.setReviewTime(new Date());
        return this.updateById(c);
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public boolean reject(Long id, Long reviewerId) {
        ReasoningConclusion c = this.getById(id);
        ThrowUtils.throwIf(c == null, ErrorCode.NOT_FOUND_ERROR, "结论不存在");
        ThrowUtils.throwIf(!"pending".equals(c.getStatus()), ErrorCode.PARAMS_ERROR, "该结论已处理，无法重复审核");

        c.setStatus("rejected");
        c.setReviewerId(reviewerId);
        c.setReviewTime(new Date());
        return this.updateById(c);
    }
}
