package com.yuan.seedboot.service;

import com.baomidou.mybatisplus.extension.service.IService;
import com.yuan.seedboot.model.entity.GraphOntology;
import com.yuan.seedboot.model.entity.GraphOntologyEntityType;
import com.yuan.seedboot.model.entity.GraphOntologyRelationType;
import com.yuan.seedboot.model.request.OntologyAddRequest;
import com.yuan.seedboot.model.request.OntologyEntityTypeRequest;
import com.yuan.seedboot.model.request.OntologyRelationTypeRequest;
import com.yuan.seedboot.model.request.OntologyUpdateRequest;

import java.util.List;
import java.util.Map;

public interface GraphOntologyService extends IService<GraphOntology> {

    GraphOntology addOntology(OntologyAddRequest request, Long userId);

    boolean updateOntology(OntologyUpdateRequest request);

    boolean deleteOntology(Long id);

    List<GraphOntology> listAll(String domain);

    GraphOntology getDetail(Long id);

    // ---- 实体类型 ----
    GraphOntologyEntityType addEntityType(OntologyEntityTypeRequest request);

    boolean updateEntityType(Long id, OntologyEntityTypeRequest request);

    boolean deleteEntityType(Long id);

    List<GraphOntologyEntityType> listEntityTypes(Long ontologyId);

    // ---- 关系类型 ----
    GraphOntologyRelationType addRelationType(OntologyRelationTypeRequest request);

    boolean updateRelationType(Long id, OntologyRelationTypeRequest request);

    boolean deleteRelationType(Long id);

    List<GraphOntologyRelationType> listRelationTypes(Long ontologyId);

    /**
     * 构建本体 JSON（供抽取使用），结构与 buildOntology 兼容：
     * { entities: [{name, description}], relations: [{name, description, source, target}] }
     */
    Map<String, Object> buildOntologyJson(Long ontologyId);
}
