package com.yuan.seedboot.controller;

import com.yuan.seedboot.common.BaseResponse;
import com.yuan.seedboot.common.DeleteRequest;
import com.yuan.seedboot.common.ResultUtils;
import com.yuan.seedboot.exception.ErrorCode;
import com.yuan.seedboot.exception.ThrowUtils;
import com.yuan.seedboot.model.entity.GraphOntology;
import com.yuan.seedboot.model.entity.GraphOntologyEntityType;
import com.yuan.seedboot.model.entity.GraphOntologyRelationType;
import com.yuan.seedboot.model.request.OntologyAddRequest;
import com.yuan.seedboot.model.request.OntologyEntityTypeRequest;
import com.yuan.seedboot.model.request.OntologyRelationTypeRequest;
import com.yuan.seedboot.model.request.OntologyUpdateRequest;
import com.yuan.seedboot.service.GraphOntologyService;
import com.yuan.seedboot.service.UserService;
import io.swagger.v3.oas.annotations.Operation;
import jakarta.annotation.Resource;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.web.bind.annotation.*;

import java.util.List;

@RestController
@RequestMapping("/ontology")
public class GraphOntologyController {

    @Resource
    private GraphOntologyService graphOntologyService;

    @Resource
    private UserService userService;

    // ===================== 本体 CRUD =====================

    @PostMapping("/add")
    @Operation(summary = "新增本体")
    public BaseResponse<GraphOntology> addOntology(@RequestBody OntologyAddRequest request,
                                                    HttpServletRequest httpRequest) {
        ThrowUtils.throwIf(request == null, ErrorCode.PARAMS_ERROR);
        Long userId = userService.getLoginUser(httpRequest).getId();
        GraphOntology ontology = graphOntologyService.addOntology(request, userId);
        return ResultUtils.success(ontology);
    }

    @PostMapping("/update")
    @Operation(summary = "编辑本体")
    public BaseResponse<Boolean> updateOntology(@RequestBody OntologyUpdateRequest request) {
        ThrowUtils.throwIf(request == null || request.getId() == null, ErrorCode.PARAMS_ERROR);
        boolean result = graphOntologyService.updateOntology(request);
        return ResultUtils.success(result);
    }

    @PostMapping("/delete")
    @Operation(summary = "删除本体（级联删除实体/关系类型）")
    public BaseResponse<Boolean> deleteOntology(@RequestBody DeleteRequest request) {
        ThrowUtils.throwIf(request == null || request.getId() == null, ErrorCode.PARAMS_ERROR);
        boolean result = graphOntologyService.deleteOntology(request.getId());
        return ResultUtils.success(result);
    }

    @GetMapping("/list")
    @Operation(summary = "本体列表（可按领域筛选）")
    public BaseResponse<List<GraphOntology>> listOntology(@RequestParam(required = false) String domain) {
        List<GraphOntology> list = graphOntologyService.listAll(domain);
        return ResultUtils.success(list);
    }

    @GetMapping("/detail")
    @Operation(summary = "本体详情")
    public BaseResponse<GraphOntology> getOntologyDetail(@RequestParam long id) {
        ThrowUtils.throwIf(id <= 0, ErrorCode.PARAMS_ERROR);
        GraphOntology ontology = graphOntologyService.getDetail(id);
        return ResultUtils.success(ontology);
    }

    // ===================== 实体类型 =====================

    @PostMapping("/entityType/add")
    @Operation(summary = "新增本体实体类型")
    public BaseResponse<GraphOntologyEntityType> addEntityType(@RequestBody OntologyEntityTypeRequest request) {
        ThrowUtils.throwIf(request == null, ErrorCode.PARAMS_ERROR);
        GraphOntologyEntityType et = graphOntologyService.addEntityType(request);
        return ResultUtils.success(et);
    }

    @PostMapping("/entityType/update")
    @Operation(summary = "编辑本体实体类型")
    public BaseResponse<Boolean> updateEntityType(@RequestParam long id,
                                                   @RequestBody OntologyEntityTypeRequest request) {
        ThrowUtils.throwIf(id <= 0 || request == null, ErrorCode.PARAMS_ERROR);
        boolean result = graphOntologyService.updateEntityType(id, request);
        return ResultUtils.success(result);
    }

    @PostMapping("/entityType/delete")
    @Operation(summary = "删除本体实体类型")
    public BaseResponse<Boolean> deleteEntityType(@RequestBody DeleteRequest request) {
        ThrowUtils.throwIf(request == null || request.getId() == null, ErrorCode.PARAMS_ERROR);
        boolean result = graphOntologyService.deleteEntityType(request.getId());
        return ResultUtils.success(result);
    }

    @GetMapping("/entityType/list")
    @Operation(summary = "按本体ID查实体类型列表")
    public BaseResponse<List<GraphOntologyEntityType>> listEntityType(@RequestParam long ontologyId) {
        ThrowUtils.throwIf(ontologyId <= 0, ErrorCode.PARAMS_ERROR);
        List<GraphOntologyEntityType> list = graphOntologyService.listEntityTypes(ontologyId);
        return ResultUtils.success(list);
    }

    // ===================== 关系类型 =====================

    @PostMapping("/relationType/add")
    @Operation(summary = "新增本体关系类型")
    public BaseResponse<GraphOntologyRelationType> addRelationType(@RequestBody OntologyRelationTypeRequest request) {
        ThrowUtils.throwIf(request == null, ErrorCode.PARAMS_ERROR);
        GraphOntologyRelationType rt = graphOntologyService.addRelationType(request);
        return ResultUtils.success(rt);
    }

    @PostMapping("/relationType/update")
    @Operation(summary = "编辑本体关系类型")
    public BaseResponse<Boolean> updateRelationType(@RequestParam long id,
                                                     @RequestBody OntologyRelationTypeRequest request) {
        ThrowUtils.throwIf(id <= 0 || request == null, ErrorCode.PARAMS_ERROR);
        boolean result = graphOntologyService.updateRelationType(id, request);
        return ResultUtils.success(result);
    }

    @PostMapping("/relationType/delete")
    @Operation(summary = "删除本体关系类型")
    public BaseResponse<Boolean> deleteRelationType(@RequestBody DeleteRequest request) {
        ThrowUtils.throwIf(request == null || request.getId() == null, ErrorCode.PARAMS_ERROR);
        boolean result = graphOntologyService.deleteRelationType(request.getId());
        return ResultUtils.success(result);
    }

    @GetMapping("/relationType/list")
    @Operation(summary = "按本体ID查关系类型列表")
    public BaseResponse<List<GraphOntologyRelationType>> listRelationType(@RequestParam long ontologyId) {
        ThrowUtils.throwIf(ontologyId <= 0, ErrorCode.PARAMS_ERROR);
        List<GraphOntologyRelationType> list = graphOntologyService.listRelationTypes(ontologyId);
        return ResultUtils.success(list);
    }
}
