package com.yuan.seedboot.service;

import com.baomidou.mybatisplus.extension.service.IService;
import com.yuan.seedboot.model.entity.Rule;
import com.yuan.seedboot.model.request.RuleAddRequest;
import com.yuan.seedboot.model.request.RuleUpdateRequest;

import java.util.List;
import java.util.Map;

/**
 * 规则服务
 */
public interface RuleService extends IService<Rule> {

    /** 新增规则（含条件/动作） */
    Rule addRule(RuleAddRequest request);

    /** 更新规则（重插条件/动作） */
    boolean updateRule(RuleUpdateRequest request);

    /** 删除规则（级联逻辑删条件/动作） */
    boolean deleteRule(Long id);

    /** 按 modelId 查规则列表 */
    List<Rule> listByModelId(Long modelId);

    /** 查规则详情（含条件/动作） */
    Map<String, Object> getDetail(Long id);
}
