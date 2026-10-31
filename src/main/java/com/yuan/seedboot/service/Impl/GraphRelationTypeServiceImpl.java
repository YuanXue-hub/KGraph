package com.yuan.seedboot.service.Impl;

import cn.hutool.core.collection.CollUtil;
import cn.hutool.core.util.ObjUtil;
import cn.hutool.core.util.StrUtil;
import com.baomidou.mybatisplus.core.conditions.query.QueryWrapper;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import com.yuan.seedboot.exception.ErrorCode;
import com.yuan.seedboot.exception.ThrowUtils;
import com.yuan.seedboot.mapper.GraphModelMapper;
import com.yuan.seedboot.mapper.GraphRelationTypeMapper;
import com.yuan.seedboot.model.entity.GraphModel;
import com.yuan.seedboot.model.entity.GraphOntologyRelationType;
import com.yuan.seedboot.model.entity.GraphRelationProperty;
import com.yuan.seedboot.model.entity.GraphRelationType;
import com.yuan.seedboot.model.request.OntologyRelationTypeRequest;
import com.yuan.seedboot.model.request.RelationTypeAddRequest;
import com.yuan.seedboot.model.request.RelationTypeUpdateRequest;
import com.yuan.seedboot.service.GraphOntologyService;
import com.yuan.seedboot.service.GraphRelationPropertyService;
import com.yuan.seedboot.service.GraphRelationTypeService;
import jakarta.annotation.Resource;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.BeanUtils;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.ArrayList;
import java.util.List;
import java.util.stream.Collectors;

/**
 * @description 针对表【graph_relation_type(关系类型)】的数据库操作Service实现
 */
@Slf4j
@Service
public class GraphRelationTypeServiceImpl extends ServiceImpl<GraphRelationTypeMapper, GraphRelationType>
        implements GraphRelationTypeService {

    @Resource
    private GraphRelationPropertyService graphRelationPropertyService;

    @Resource
    private GraphModelMapper graphModelMapper;

    @Resource
    private GraphOntologyService graphOntologyService;

    private Long getModelOntologyId(Long modelId) {
        if (modelId == null) return null;
        try {
            GraphModel model = graphModelMapper.selectById(modelId);
            return model != null ? model.getOntologyId() : null;
        } catch (Exception e) {
            return null;
        }
    }

    @Override
    public GraphRelationType addRelationType(RelationTypeAddRequest request) {
        ThrowUtils.throwIf(request == null, ErrorCode.PARAMS_ERROR);
        ThrowUtils.throwIf(request.getModelId() == null, ErrorCode.PARAMS_ERROR, "模型 id 为空");
        ThrowUtils.throwIf(StrUtil.isBlank(request.getRelationName()), ErrorCode.PARAMS_ERROR, "关系名称为空");
        ThrowUtils.throwIf(request.getSourceEntityTypeId() == null, ErrorCode.PARAMS_ERROR, "起始实体类型 id 为空");
        ThrowUtils.throwIf(request.getTargetEntityTypeId() == null, ErrorCode.PARAMS_ERROR, "终止实体类型 id 为空");

        Long ontologyId = getModelOntologyId(request.getModelId());
        if (ontologyId != null) {
            OntologyRelationTypeRequest req = new OntologyRelationTypeRequest();
            req.setOntologyId(ontologyId);
            req.setRelationName(request.getRelationName());
            req.setDescription(request.getDescription());
            req.setSourceEntityTypeId(request.getSourceEntityTypeId());
            req.setTargetEntityTypeId(request.getTargetEntityTypeId());
            GraphOntologyRelationType rt = graphOntologyService.addRelationType(req);
            GraphRelationType result = new GraphRelationType();
            BeanUtils.copyProperties(rt, result);
            return result;
        }

        GraphRelationType relationType = new GraphRelationType();
        BeanUtils.copyProperties(request, relationType);
        relationType.setSortOrder(ObjUtil.defaultIfNull(relationType.getSortOrder(), 0));
        boolean result = this.save(relationType);
        ThrowUtils.throwIf(!result, ErrorCode.OPERATION_ERROR, "新增关系类型失败");
        return relationType;
    }

    @Override
    public boolean updateRelationType(RelationTypeUpdateRequest request) {
        ThrowUtils.throwIf(request == null || request.getId() == null, ErrorCode.PARAMS_ERROR);
        // 判断 id 是否属于模型表，否则路由到本体表
        GraphRelationType existing = this.getById(request.getId());
        if (existing == null) {
            OntologyRelationTypeRequest req = new OntologyRelationTypeRequest();
            req.setRelationName(request.getRelationName());
            req.setDescription(request.getDescription());
            req.setSourceEntityTypeId(request.getSourceEntityTypeId());
            req.setTargetEntityTypeId(request.getTargetEntityTypeId());
            return graphOntologyService.updateRelationType(request.getId(), req);
        }
        GraphRelationType relationType = new GraphRelationType();
        BeanUtils.copyProperties(request, relationType);
        boolean result = this.updateById(relationType);
        ThrowUtils.throwIf(!result, ErrorCode.OPERATION_ERROR, "编辑关系类型失败");
        return true;
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public boolean deleteRelationType(Long id) {
        ThrowUtils.throwIf(id == null || id <= 0, ErrorCode.PARAMS_ERROR);
        GraphRelationType relationType = this.getById(id);
        if (relationType == null) {
            // 路由到本体表
            return graphOntologyService.deleteRelationType(id);
        }
        // 删除属性
        List<GraphRelationProperty> properties = listProperties(id);
        if (CollUtil.isNotEmpty(properties)) {
            for (GraphRelationProperty property : properties) {
                graphRelationPropertyService.deleteProperty(property.getId());
            }
        }
        return this.removeById(id);
    }

    @Override
    public List<GraphRelationType> listByModelId(Long modelId) {
        ThrowUtils.throwIf(modelId == null, ErrorCode.PARAMS_ERROR);
        Long ontologyId = getModelOntologyId(modelId);
        if (ontologyId != null) {
            List<GraphOntologyRelationType> rts = graphOntologyService.listRelationTypes(ontologyId);
            if (CollUtil.isEmpty(rts)) return new ArrayList<>();
            return rts.stream().map(r -> {
                GraphRelationType rt = new GraphRelationType();
                rt.setId(r.getId());
                rt.setRelationName(r.getRelationName());
                rt.setDescription(r.getDescription());
                rt.setSourceEntityTypeId(r.getSourceEntityTypeId());
                rt.setTargetEntityTypeId(r.getTargetEntityTypeId());
                rt.setSortOrder(r.getSortOrder());
                return rt;
            }).collect(Collectors.toList());
        }
        QueryWrapper<GraphRelationType> queryWrapper = new QueryWrapper<>();
        queryWrapper.eq("modelId", modelId);
        queryWrapper.orderByAsc("sortOrder");
        return this.list(queryWrapper);
    }

    @Override
    public List<GraphRelationProperty> listProperties(Long relationTypeId) {
        ThrowUtils.throwIf(relationTypeId == null, ErrorCode.PARAMS_ERROR);
        QueryWrapper<GraphRelationProperty> queryWrapper = new QueryWrapper<>();
        queryWrapper.eq("relationTypeId", relationTypeId);
        queryWrapper.orderByAsc("sortOrder");
        return graphRelationPropertyService.list(queryWrapper);
    }
}
