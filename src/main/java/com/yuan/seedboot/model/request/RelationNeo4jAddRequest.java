package com.yuan.seedboot.model.request;

import lombok.Data;

import java.io.Serializable;
import java.util.Map;

/**
 * Neo4j 关系新增请求
 */
@Data
public class RelationNeo4jAddRequest implements Serializable {

    /**
     * 模型 id
     */
    private Long modelId;

    /**
     * 起点节点 elementId
     */
    private String sourceNodeId;

    /**
     * 终点节点 elementId
     */
    private String targetNodeId;

    /**
     * 关系类型（关系显示名）
     */
    private String relationType;

    /**
     * 业务属性（键值对，不能包含系统字段）
     */
    private Map<String, Object> properties;

    private static final long serialVersionUID = 1L;
}
