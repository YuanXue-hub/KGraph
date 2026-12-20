// KGraph Neo4j 索引初始化脚本（Neo4j 5+，可重复执行）
// 说明：图谱数据按 modelId 隔离；节点统一使用 :Entity 标签，普通关系为 :RELATION，推导关系为 :DERIVED。

// 实体按模型过滤、按模型 + 名称/规范名查找
CREATE INDEX entity_model_id IF NOT EXISTS
FOR (n:Entity) ON (n.modelId);

CREATE INDEX entity_model_name IF NOT EXISTS
FOR (n:Entity) ON (n.modelId, n.name);

CREATE INDEX entity_model_canonical_name IF NOT EXISTS
FOR (n:Entity) ON (n.modelId, n.canonicalName);

// 关系按模型过滤
CREATE INDEX relation_model_id IF NOT EXISTS
FOR ()-[r:RELATION]-() ON (r.modelId);

CREATE INDEX derived_model_id IF NOT EXISTS
FOR ()-[r:DERIVED]-() ON (r.modelId);
