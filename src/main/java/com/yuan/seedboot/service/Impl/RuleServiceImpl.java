package com.yuan.seedboot.service.Impl;

import cn.hutool.core.collection.CollUtil;
import cn.hutool.core.util.ObjUtil;
import cn.hutool.core.util.StrUtil;
import cn.hutool.json.JSONObject;
import cn.hutool.json.JSONUtil;
import com.baomidou.mybatisplus.core.conditions.query.QueryWrapper;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import com.yuan.seedboot.exception.ErrorCode;
import com.yuan.seedboot.exception.ThrowUtils;
import com.yuan.seedboot.mapper.RuleActionMapper;
import com.yuan.seedboot.mapper.RuleConditionMapper;
import com.yuan.seedboot.mapper.RuleMapper;
import com.yuan.seedboot.model.entity.Rule;
import com.yuan.seedboot.model.entity.RuleAction;
import com.yuan.seedboot.model.entity.RuleCondition;
import com.yuan.seedboot.model.request.RuleActionRequest;
import com.yuan.seedboot.model.request.RuleAddRequest;
import com.yuan.seedboot.model.request.RuleConditionRequest;
import com.yuan.seedboot.model.request.RuleUpdateRequest;
import com.yuan.seedboot.service.RuleService;
import jakarta.annotation.Resource;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

@Slf4j
@Service
public class RuleServiceImpl extends ServiceImpl<RuleMapper, Rule> implements RuleService {

    /** 动作中的变量占位符（?t / ?asset），与 rule_engine._PLACEHOLDER_RE 保持一致 */
    private static final Pattern PLACEHOLDER_PATTERN = Pattern.compile("\\?[A-Za-z_]\\w*");

    @Resource
    private RuleConditionMapper ruleConditionMapper;

    @Resource
    private RuleActionMapper ruleActionMapper;

    @Override
    @Transactional(rollbackFor = Exception.class)
    public Rule addRule(RuleAddRequest request) {
        ThrowUtils.throwIf(request == null, ErrorCode.PARAMS_ERROR);
        ThrowUtils.throwIf(request.getModelId() == null, ErrorCode.PARAMS_ERROR, "模型 id 为空");
        ThrowUtils.throwIf(StrUtil.isBlank(request.getName()), ErrorCode.PARAMS_ERROR, "规则名称为空");
        // 前置校验：写库前先校验子表数据合法性，避免校验失败时残留脏规则
        validateConditions(request.getConditions());
        Set<String> conditionVars = collectVariables(request.getConditions());
        validateActions(request.getActions(), conditionVars);

        Rule rule = new Rule();
        rule.setModelId(request.getModelId());
        rule.setName(request.getName());
        rule.setDescription(request.getDescription());
        rule.setPriority(ObjUtil.defaultIfNull(request.getPriority(), 0));
        rule.setEnabled(ObjUtil.defaultIfNull(request.getEnabled(), 1));
        boolean saved = this.save(rule);
        ThrowUtils.throwIf(!saved, ErrorCode.OPERATION_ERROR, "新增规则失败");

        saveConditions(rule.getId(), request.getConditions());
        saveActions(rule.getId(), request.getActions());
        return rule;
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public boolean updateRule(RuleUpdateRequest request) {
        ThrowUtils.throwIf(request == null || request.getId() == null, ErrorCode.PARAMS_ERROR);
        Rule rule = this.getById(request.getId());
        ThrowUtils.throwIf(rule == null, ErrorCode.NOT_FOUND_ERROR, "规则不存在");

        if (request.getName() != null) {
            rule.setName(request.getName());
        }
        if (request.getDescription() != null) {
            rule.setDescription(request.getDescription());
        }
        if (request.getPriority() != null) {
            rule.setPriority(request.getPriority());
        }
        if (request.getEnabled() != null) {
            rule.setEnabled(request.getEnabled());
        }
        // 前置校验：写库前先校验子表数据合法性，避免校验失败时残留脏数据
        validateConditions(request.getConditions());
        // conditions 为 null 表示不修改条件，用库中现有条件收集变量；否则用请求中的条件
        Set<String> conditionVars = request.getConditions() != null
                ? collectVariables(request.getConditions())
                : collectVariablesFromDb(request.getId());
        validateActions(request.getActions(), conditionVars);
        this.updateById(rule);

        // conditions/actions 为 null 表示不修改子表，否则全量替换
        if (request.getConditions() != null) {
            deleteConditions(request.getId());
            saveConditions(request.getId(), request.getConditions());
        }
        if (request.getActions() != null) {
            deleteActions(request.getId());
            saveActions(request.getId(), request.getActions());
        }
        return true;
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public boolean deleteRule(Long id) {
        ThrowUtils.throwIf(id == null || id <= 0, ErrorCode.PARAMS_ERROR);
        deleteConditions(id);
        deleteActions(id);
        return this.removeById(id);
    }

    @Override
    public List<Rule> listByModelId(Long modelId) {
        ThrowUtils.throwIf(modelId == null, ErrorCode.PARAMS_ERROR);
        QueryWrapper<Rule> qw = new QueryWrapper<>();
        qw.eq("modelId", modelId);
        qw.orderByDesc("priority");
        return this.list(qw);
    }

    @Override
    public Map<String, Object> getDetail(Long id) {
        Rule rule = this.getById(id);
        Map<String, Object> result = new HashMap<>();
        if (rule == null) {
            return result;
        }
        QueryWrapper<RuleCondition> cw = new QueryWrapper<>();
        cw.eq("ruleId", id).orderByAsc("sortOrder");
        QueryWrapper<RuleAction> aw = new QueryWrapper<>();
        aw.eq("ruleId", id).orderByAsc("id");
        result.put("rule", rule);
        result.put("conditions", ruleConditionMapper.selectList(cw));
        result.put("actions", ruleActionMapper.selectList(aw));
        return result;
    }

    private void saveConditions(Long ruleId, List<RuleConditionRequest> conditions) {
        if (CollUtil.isEmpty(conditions)) {
            return;
        }
        int order = 1;
        for (RuleConditionRequest c : conditions) {
            RuleCondition rc = new RuleCondition();
            rc.setRuleId(ruleId);
            rc.setKind(c.getKind());
            rc.setVarName(c.getVarName() == null ? "" : c.getVarName());
            rc.setParams(c.getParams());
            rc.setSortOrder(ObjUtil.defaultIfNull(c.getSortOrder(), order));
            ruleConditionMapper.insert(rc);
            order++;
        }
    }

    private void saveActions(Long ruleId, List<RuleActionRequest> actions) {
        if (CollUtil.isEmpty(actions)) {
            return;
        }
        for (RuleActionRequest a : actions) {
            RuleAction ra = new RuleAction();
            ra.setRuleId(ruleId);
            ra.setKind(a.getKind());
            ra.setContent(a.getContent());
            ra.setConfidence(ObjUtil.defaultIfNull(a.getConfidence(), 1.0));
            ra.setHead(a.getHead());
            ra.setPredicate(a.getPredicate());
            ra.setTail(a.getTail());
            ruleActionMapper.insert(ra);
        }
    }

    private void validateConditions(List<RuleConditionRequest> conditions) {
        if (CollUtil.isEmpty(conditions)) {
            return;
        }
        for (RuleConditionRequest c : conditions) {
            ThrowUtils.throwIf(!isValidJson(c.getParams()), ErrorCode.PARAMS_ERROR,
                    "条件参数 JSON 非法: " + c.getParams());
        }
    }

    private void validateActions(List<RuleActionRequest> actions, Set<String> conditionVars) {
        if (CollUtil.isEmpty(actions)) {
            return;
        }
        for (RuleActionRequest a : actions) {
            if (a == null) {
                continue;
            }
            ThrowUtils.throwIf(a.getConfidence() != null
                            && (a.getConfidence() < 0 || a.getConfidence() > 1),
                    ErrorCode.PARAMS_ERROR, "置信度必须在 0~1 之间");
            if ("recommend".equals(a.getKind())) {
                validatePlaceholders(a.getContent(), conditionVars, "建议文案");
            } else if ("derive_relation".equals(a.getKind())) {
                validatePlaceholders(a.getHead(), conditionVars, "关系头");
                validatePlaceholders(a.getTail(), conditionVars, "关系尾");
            }
        }
    }

    /**
     * 收集条件里声明/引入的所有变量（entity_type/property/temporal 的 varName，
     * 以及 relation 条件 params 里的 head/tail），用于校验动作占位符引用。
     */
    private Set<String> collectVariables(List<RuleConditionRequest> conditions) {
        Set<String> vars = new HashSet<>();
        if (CollUtil.isEmpty(conditions)) {
            return vars;
        }
        for (RuleConditionRequest c : conditions) {
            if (c == null) {
                continue;
            }
            if (StrUtil.isNotBlank(c.getVarName())) {
                vars.add(c.getVarName().trim());
            }
            collectRelationVars(c.getKind(), c.getParams(), vars);
        }
        return vars;
    }

    /** 更新规则但未提交条件时，从库中现有条件收集变量。 */
    private Set<String> collectVariablesFromDb(Long ruleId) {
        Set<String> vars = new HashSet<>();
        QueryWrapper<RuleCondition> cw = new QueryWrapper<>();
        cw.eq("ruleId", ruleId).orderByAsc("sortOrder");
        for (RuleCondition c : ruleConditionMapper.selectList(cw)) {
            if (StrUtil.isNotBlank(c.getVarName())) {
                vars.add(c.getVarName().trim());
            }
            collectRelationVars(c.getKind(), c.getParams(), vars);
        }
        return vars;
    }

    private void collectRelationVars(String kind, String params, Set<String> vars) {
        if (!"relation".equals(kind) || StrUtil.isBlank(params)) {
            return;
        }
        JSONObject p = JSONUtil.parseObj(params);
        String head = p.getStr("head");
        String tail = p.getStr("tail");
        if (StrUtil.isNotBlank(head)) {
            vars.add(head.trim());
        }
        if (StrUtil.isNotBlank(tail)) {
            vars.add(tail.trim());
        }
    }

    /** 校验文本中出现的每个 ?var 占位符都已在条件里声明，避免运行时成为未绑定的“哑弹”。 */
    private void validatePlaceholders(String text, Set<String> conditionVars, String label) {
        if (StrUtil.isBlank(text)) {
            return;
        }
        Matcher m = PLACEHOLDER_PATTERN.matcher(text);
        while (m.find()) {
            String ph = m.group();
            ThrowUtils.throwIf(!conditionVars.contains(ph), ErrorCode.PARAMS_ERROR,
                    label + "引用了未声明的变量 " + ph);
        }
    }

    private boolean isValidJson(String params) {
        if (StrUtil.isBlank(params)) {
            return true;
        }
        try {
            JSONUtil.parse(params);
            return true;
        } catch (Exception e) {
            return false;
        }
    }

    private void deleteConditions(Long ruleId) {
        QueryWrapper<RuleCondition> cw = new QueryWrapper<>();
        cw.eq("ruleId", ruleId);
        ruleConditionMapper.delete(cw);
    }

    private void deleteActions(Long ruleId) {
        QueryWrapper<RuleAction> aw = new QueryWrapper<>();
        aw.eq("ruleId", ruleId);
        ruleActionMapper.delete(aw);
    }
}
