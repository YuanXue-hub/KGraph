package com.yuan.seedboot.model.request;

import lombok.Data;

import java.io.Serializable;
import java.util.List;

@Data
public class ExtractionRequest implements Serializable {

    /**
     * 项目 id
     */
    private Long projectId;

    /**
     * 图谱模型 id
     */
    private Long modelId;

    /**
     * 语料 id（可选，与 inputText 二选一）
     */
    private Long corpusId;

    /**
     * 手动输入文本（与 corpusId 二选一）
     */
    private String inputText;

    /**
     * 抽取模式: zero_shot / few_shot / open
     */
    private String mode;

    /**
     * 自定义实体类型（可选，提供时覆盖模型本体）
     */
    private List<String> customEntityTypes;

    /**
     * 自定义关系类型（可选，提供时覆盖模型本体）
     */
    private List<String> customRelationTypes;

    /**
     * 本体 ID（可选，优先于模型默认 ontologyId；为空时取模型绑定的默认本体）
     */
    private Long ontologyId;

    /**
     * 抽取 LLM 模型 id（可选，llm_model 表 id，空则用 Python 服务默认配置）
     */
    private Long llmModelId;

    private static final long serialVersionUID = 1L;
}
