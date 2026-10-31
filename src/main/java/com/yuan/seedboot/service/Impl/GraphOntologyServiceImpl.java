package com.yuan.seedboot.service.Impl;

import cn.hutool.core.collection.CollUtil;
import cn.hutool.core.util.StrUtil;
import com.baomidou.mybatisplus.core.conditions.query.QueryWrapper;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import com.yuan.seedboot.exception.ErrorCode;
import com.yuan.seedboot.exception.ThrowUtils;
import com.yuan.seedboot.mapper.GraphOntologyEntityTypeMapper;
import com.yuan.seedboot.mapper.GraphOntologyMapper;
import com.yuan.seedboot.mapper.GraphOntologyRelationTypeMapper;
import com.yuan.seedboot.model.entity.GraphOntology;
import com.yuan.seedboot.model.entity.GraphOntologyEntityType;
import com.yuan.seedboot.model.entity.GraphOntologyRelationType;
import com.yuan.seedboot.model.request.OntologyAddRequest;
import com.yuan.seedboot.model.request.OntologyEntityTypeRequest;
import com.yuan.seedboot.model.request.OntologyRelationTypeRequest;
import com.yuan.seedboot.model.request.OntologyUpdateRequest;
import com.yuan.seedboot.service.GraphOntologyService;
import jakarta.annotation.Resource;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.stream.Collectors;

@Slf4j
@Service
public class GraphOntologyServiceImpl extends ServiceImpl<GraphOntologyMapper, GraphOntology>
        implements GraphOntologyService {

    @Resource
    private GraphOntologyEntityTypeMapper entityTypeMapper;

    @Resource
    private GraphOntologyRelationTypeMapper relationTypeMapper;

    // ===================== 本体 =====================

    @Override
    public GraphOntology addOntology(OntologyAddRequest request, Long userId) {
        ThrowUtils.throwIf(request == null || StrUtil.isBlank(request.getName()),
                ErrorCode.PARAMS_ERROR, "本体名称不能为空");
        GraphOntology ontology = new GraphOntology();
        ontology.setName(request.getName().trim());
        ontology.setDescription(request.getDescription());
        ontology.setDomain(request.getDomain());
        ontology.setCreateBy(userId);
        boolean saved = this.save(ontology);
        ThrowUtils.throwIf(!saved, ErrorCode.OPERATION_ERROR, "创建本体失败");
        return ontology;
    }

    @Override
    public boolean updateOntology(OntologyUpdateRequest request) {
        ThrowUtils.throwIf(request == null || request.getId() == null, ErrorCode.PARAMS_ERROR);
        GraphOntology ontology = new GraphOntology();
        ontology.setId(request.getId());
        ontology.setName(request.getName());
        ontology.setDescription(request.getDescription());
        ontology.setDomain(request.getDomain());
        return this.updateById(ontology);
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public boolean deleteOntology(Long id) {
        ThrowUtils.throwIf(id == null, ErrorCode.PARAMS_ERROR);
        // 级联删除实体类型和关系类型
        QueryWrapper<GraphOntologyEntityType> eq = new QueryWrapper<>();
        eq.eq("ontologyId", id);
        entityTypeMapper.delete(eq);

        QueryWrapper<GraphOntologyRelationType> rq = new QueryWrapper<>();
        rq.eq("ontologyId", id);
        relationTypeMapper.delete(rq);

        return this.removeById(id);
    }

    @Override
    public List<GraphOntology> listAll(String domain) {
        QueryWrapper<GraphOntology> qw = new QueryWrapper<>();
        if (StrUtil.isNotBlank(domain)) {
            qw.eq("domain", domain);
        }
        qw.orderByDesc("createTime");
        return this.list(qw);
    }

    @Override
    public GraphOntology getDetail(Long id) {
        return this.getById(id);
    }

    // ===================== 实体类型 =====================

    @Override
    public GraphOntologyEntityType addEntityType(OntologyEntityTypeRequest request) {
        ThrowUtils.throwIf(request == null || request.getOntologyId() == null,
                ErrorCode.PARAMS_ERROR, "本体ID不能为空");
        ThrowUtils.throwIf(StrUtil.isBlank(request.getEntityName()),
                ErrorCode.PARAMS_ERROR, "实体类型名称不能为空");
        GraphOntologyEntityType et = new GraphOntologyEntityType();
        et.setOntologyId(request.getOntologyId());
        et.setEntityName(request.getEntityName().trim());
        et.setDescription(request.getDescription());
        et.setColor(request.getColor());
        et.setIcon(request.getIcon());
        et.setSortOrder(request.getSortOrder() == null ? 0 : request.getSortOrder());
        entityTypeMapper.insert(et);
        return et;
    }

    @Override
    public boolean updateEntityType(Long id, OntologyEntityTypeRequest request) {
        ThrowUtils.throwIf(id == null, ErrorCode.PARAMS_ERROR);
        GraphOntologyEntityType et = new GraphOntologyEntityType();
        et.setId(id);
        et.setEntityName(request.getEntityName());
        et.setDescription(request.getDescription());
        et.setColor(request.getColor());
        et.setIcon(request.getIcon());
        et.setSortOrder(request.getSortOrder());
        return entityTypeMapper.updateById(et) > 0;
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public boolean deleteEntityType(Long id) {
        ThrowUtils.throwIf(id == null, ErrorCode.PARAMS_ERROR);
        // 清理引用该实体类型的关系类型的 source/target
        GraphOntologyEntityType et = entityTypeMapper.selectById(id);
        if (et != null) {
            QueryWrapper<GraphOntologyRelationType> rq = new QueryWrapper<>();
            rq.eq("ontologyId", et.getOntologyId());
            List<GraphOntologyRelationType> rels = relationTypeMapper.selectList(rq);
            for (GraphOntologyRelationType r : rels) {
                boolean changed = false;
                if (id.equals(r.getSourceEntityTypeId())) {
                    r.setSourceEntityTypeId(null);
                    changed = true;
                }
                if (id.equals(r.getTargetEntityTypeId())) {
                    r.setTargetEntityTypeId(null);
                    changed = true;
                }
                if (changed) {
                    relationTypeMapper.updateById(r);
                }
            }
        }
        return entityTypeMapper.deleteById(id) > 0;
    }

    @Override
    public List<GraphOntologyEntityType> listEntityTypes(Long ontologyId) {
        QueryWrapper<GraphOntologyEntityType> qw = new QueryWrapper<>();
        qw.eq("ontologyId", ontologyId).orderByAsc("sortOrder");
        return entityTypeMapper.selectList(qw);
    }

    // ===================== 关系类型 =====================

    @Override
    public GraphOntologyRelationType addRelationType(OntologyRelationTypeRequest request) {
        ThrowUtils.throwIf(request == null || request.getOntologyId() == null,
                ErrorCode.PARAMS_ERROR, "本体ID不能为空");
        ThrowUtils.throwIf(StrUtil.isBlank(request.getRelationName()),
                ErrorCode.PARAMS_ERROR, "关系谓词名称不能为空");
        GraphOntologyRelationType rt = new GraphOntologyRelationType();
        rt.setOntologyId(request.getOntologyId());
        rt.setRelationName(request.getRelationName().trim());
        rt.setDescription(request.getDescription());
        rt.setSourceEntityTypeId(request.getSourceEntityTypeId());
        rt.setTargetEntityTypeId(request.getTargetEntityTypeId());
        rt.setSortOrder(request.getSortOrder() == null ? 0 : request.getSortOrder());
        relationTypeMapper.insert(rt);
        return rt;
    }

    @Override
    public boolean updateRelationType(Long id, OntologyRelationTypeRequest request) {
        ThrowUtils.throwIf(id == null, ErrorCode.PARAMS_ERROR);
        GraphOntologyRelationType rt = new GraphOntologyRelationType();
        rt.setId(id);
        rt.setRelationName(request.getRelationName());
        rt.setDescription(request.getDescription());
        rt.setSourceEntityTypeId(request.getSourceEntityTypeId());
        rt.setTargetEntityTypeId(request.getTargetEntityTypeId());
        rt.setSortOrder(request.getSortOrder());
        return relationTypeMapper.updateById(rt) > 0;
    }

    @Override
    public boolean deleteRelationType(Long id) {
        ThrowUtils.throwIf(id == null, ErrorCode.PARAMS_ERROR);
        return relationTypeMapper.deleteById(id) > 0;
    }

    @Override
    public List<GraphOntologyRelationType> listRelationTypes(Long ontologyId) {
        QueryWrapper<GraphOntologyRelationType> qw = new QueryWrapper<>();
        qw.eq("ontologyId", ontologyId).orderByAsc("sortOrder");
        return relationTypeMapper.selectList(qw);
    }

    // ===================== 构建本体 JSON =====================

    @Override
    public Map<String, Object> buildOntologyJson(Long ontologyId) {
        Map<String, Object> ontology = new HashMap<>();
        List<Map<String, Object>> entities = new ArrayList<>();
        List<Map<String, Object>> relations = new ArrayList<>();

        if (ontologyId != null) {
            List<GraphOntologyEntityType> ets = listEntityTypes(ontologyId);
            Map<Long, String> idToName = ets.stream()
                    .collect(Collectors.toMap(GraphOntologyEntityType::getId,
                            GraphOntologyEntityType::getEntityName, (a, b) -> a));

            for (GraphOntologyEntityType e : ets) {
                Map<String, Object> em = new HashMap<>();
                em.put("name", e.getEntityName());
                em.put("description", e.getDescription());
                entities.add(em);
            }

            List<GraphOntologyRelationType> rts = listRelationTypes(ontologyId);
            for (GraphOntologyRelationType r : rts) {
                Map<String, Object> rm = new HashMap<>();
                rm.put("name", r.getRelationName());
                rm.put("description", r.getDescription());
                rm.put("source", r.getSourceEntityTypeId() != null ? idToName.get(r.getSourceEntityTypeId()) : null);
                rm.put("target", r.getTargetEntityTypeId() != null ? idToName.get(r.getTargetEntityTypeId()) : null);
                relations.add(rm);
            }
        }

        ontology.put("entities", entities);
        ontology.put("relations", relations);
        return ontology;
    }
}
