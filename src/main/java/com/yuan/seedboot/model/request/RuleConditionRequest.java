package com.yuan.seedboot.model.request;

import lombok.Data;

import java.io.Serializable;

@Data
public class RuleConditionRequest implements Serializable {

    /** 条件类型 entity_type/property/relation/temporal */
    private String kind;

    /** 变量名 ?t/?asset */
    private String varName;

    /** 条件参数 JSON 字符串 */
    private String params;

    /** 排序 */
    private Integer sortOrder;

    private static final long serialVersionUID = 1L;
}
