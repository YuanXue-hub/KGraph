package com.yuan.seedboot.controller;

import com.yuan.seedboot.common.BaseResponse;
import com.yuan.seedboot.common.DeleteRequest;
import com.yuan.seedboot.common.ResultUtils;
import com.yuan.seedboot.exception.ErrorCode;
import com.yuan.seedboot.exception.ThrowUtils;
import com.yuan.seedboot.model.entity.Rule;
import com.yuan.seedboot.model.request.RuleAddRequest;
import com.yuan.seedboot.model.request.RuleUpdateRequest;
import com.yuan.seedboot.service.RuleService;
import io.swagger.v3.oas.annotations.Operation;
import jakarta.annotation.Resource;
import org.springframework.web.bind.annotation.*;

import java.util.List;
import java.util.Map;

/**
 * 规则 Controller
 */
@RestController
@RequestMapping("/rule")
public class RuleController {

    @Resource
    private RuleService ruleService;

    @PostMapping("/add")
    @Operation(summary = "新增规则")
    public BaseResponse<Rule> addRule(@RequestBody RuleAddRequest request) {
        ThrowUtils.throwIf(request == null, ErrorCode.PARAMS_ERROR);
        Rule rule = ruleService.addRule(request);
        return ResultUtils.success(rule);
    }

    @PostMapping("/update")
    @Operation(summary = "编辑规则")
    public BaseResponse<Boolean> updateRule(@RequestBody RuleUpdateRequest request) {
        ThrowUtils.throwIf(request == null, ErrorCode.PARAMS_ERROR);
        boolean result = ruleService.updateRule(request);
        return ResultUtils.success(result);
    }

    @PostMapping("/delete")
    @Operation(summary = "删除规则")
    public BaseResponse<Boolean> deleteRule(@RequestBody DeleteRequest request) {
        ThrowUtils.throwIf(request == null || request.getId() == null || request.getId() <= 0, ErrorCode.PARAMS_ERROR);
        boolean result = ruleService.deleteRule(request.getId());
        return ResultUtils.success(result);
    }

    @GetMapping("/list")
    @Operation(summary = "按 modelId 查规则列表")
    public BaseResponse<List<Rule>> listRule(long modelId) {
        ThrowUtils.throwIf(modelId <= 0, ErrorCode.PARAMS_ERROR);
        List<Rule> list = ruleService.listByModelId(modelId);
        return ResultUtils.success(list);
    }

    @GetMapping("/detail")
    @Operation(summary = "查规则详情（含条件/动作）")
    public BaseResponse<Map<String, Object>> detailRule(long id) {
        ThrowUtils.throwIf(id <= 0, ErrorCode.PARAMS_ERROR);
        Map<String, Object> detail = ruleService.getDetail(id);
        return ResultUtils.success(detail);
    }
}
