-- 本体管理模块表结构迁移
-- 1. graph_ontology 本体表
-- 2. graph_ontology_entity_type 本体实体类型表
-- 3. graph_ontology_relation_type 本体关系类型表
-- 4. graph_model 增加 ontologyId 字段
SET NAMES utf8mb4;

-- ===== 表: graph_ontology（本体） =====
DROP TABLE IF EXISTS `graph_ontology`;
CREATE TABLE `graph_ontology` (
  `id` bigint NOT NULL COMMENT '主键ID',
  `name` varchar(128) NOT NULL COMMENT '本体名称',
  `description` text COMMENT '本体描述',
  `domain` varchar(64) DEFAULT NULL COMMENT '领域标签（法律/医疗/金融/通用等）',
  `createBy` bigint DEFAULT NULL COMMENT '创建人ID',
  `createTime` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updateTime` datetime DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  `isDeleted` tinyint(1) DEFAULT '0' COMMENT '逻辑删除: 0-未删除 1-已删除',
  PRIMARY KEY (`id`),
  KEY `idx_domain` (`domain`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='知识图谱本体表';

-- ===== 表: graph_ontology_entity_type（本体实体类型） =====
DROP TABLE IF EXISTS `graph_ontology_entity_type`;
CREATE TABLE `graph_ontology_entity_type` (
  `id` bigint NOT NULL COMMENT '主键ID',
  `ontologyId` bigint NOT NULL COMMENT '所属本体ID',
  `entityName` varchar(64) NOT NULL COMMENT '实体类型名称',
  `description` varchar(512) DEFAULT NULL COMMENT '类型描述',
  `color` varchar(16) DEFAULT NULL COMMENT '节点颜色',
  `icon` varchar(64) DEFAULT NULL COMMENT '图标',
  `sortOrder` int DEFAULT '0' COMMENT '排序',
  `createTime` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updateTime` datetime DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  `isDeleted` tinyint(1) DEFAULT '0' COMMENT '逻辑删除: 0-未删除 1-已删除',
  PRIMARY KEY (`id`),
  KEY `idx_ontologyId` (`ontologyId`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='本体实体类型表';

-- ===== 表: graph_ontology_relation_type（本体关系类型） =====
DROP TABLE IF EXISTS `graph_ontology_relation_type`;
CREATE TABLE `graph_ontology_relation_type` (
  `id` bigint NOT NULL COMMENT '主键ID',
  `ontologyId` bigint NOT NULL COMMENT '所属本体ID',
  `relationName` varchar(64) NOT NULL COMMENT '关系谓词名称',
  `description` varchar(512) DEFAULT NULL COMMENT '关系描述',
  `sourceEntityTypeId` bigint DEFAULT NULL COMMENT '源实体类型ID（空=任意）',
  `targetEntityTypeId` bigint DEFAULT NULL COMMENT '目标实体类型ID（空=任意）',
  `sortOrder` int DEFAULT '0' COMMENT '排序',
  `createTime` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updateTime` datetime DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  `isDeleted` tinyint(1) DEFAULT '0' COMMENT '逻辑删除: 0-未删除 1-已删除',
  PRIMARY KEY (`id`),
  KEY `idx_ontologyId` (`ontologyId`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='本体关系类型表';

-- ===== graph_model 增加 ontologyId 字段 =====
ALTER TABLE `graph_model` ADD COLUMN `ontologyId` bigint DEFAULT NULL COMMENT '默认本体ID' AFTER `modelDescription`;
