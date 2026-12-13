package com.yuan.seedboot.model.request;

import lombok.Data;

import java.io.Serializable;

@Data
public class RuleActionRequest implements Serializable {

    /** 动作类型 recommend/derive_relation */
    private String kind;

    /** 建议文案（含 ?t 占位符） */
    private String content;

    /** 置信度 */
    private Double confidence;

    private static final long serialVersionUID = 1L;
}
