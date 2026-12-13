package com.yuan.seedboot.controller;

import com.yuan.seedboot.common.BaseResponse;
import com.yuan.seedboot.common.ResultUtils;
import com.yuan.seedboot.exception.ErrorCode;
import com.yuan.seedboot.exception.ThrowUtils;
import com.yuan.seedboot.model.entity.ReasoningConclusion;
import com.yuan.seedboot.service.ReasoningConclusionService;
import io.swagger.v3.oas.annotations.Operation;
import jakarta.annotation.Resource;
import org.springframework.web.bind.annotation.*;

import java.util.List;
import java.util.Map;

/**
 * 推理结论审核 Controller
 */
@RestController
@RequestMapping("/reasoningConclusion")
public class ReasoningConclusionController {

    @Resource
    private ReasoningConclusionService reasoningConclusionService;

    @GetMapping("/list")
    @Operation(summary = "按 modelId 与状态查推理结论列表")
    public BaseResponse<List<ReasoningConclusion>> list(long modelId, String status) {
        ThrowUtils.throwIf(modelId <= 0, ErrorCode.PARAMS_ERROR);
        return ResultUtils.success(reasoningConclusionService.listByModelId(modelId, status));
    }

    @PostMapping("/approve")
    @Operation(summary = "审核通过（写 :DERIVED 边）")
    public BaseResponse<Boolean> approve(@RequestBody Map<String, Long> body) {
        ThrowUtils.throwIf(body == null || body.get("id") == null, ErrorCode.PARAMS_ERROR);
        return ResultUtils.success(reasoningConclusionService.approve(body.get("id"), body.get("reviewerId")));
    }

    @PostMapping("/reject")
    @Operation(summary = "审核驳回（留痕）")
    public BaseResponse<Boolean> reject(@RequestBody Map<String, Long> body) {
        ThrowUtils.throwIf(body == null || body.get("id") == null, ErrorCode.PARAMS_ERROR);
        return ResultUtils.success(reasoningConclusionService.reject(body.get("id"), body.get("reviewerId")));
    }
}
