package com.yuan.seedboot.model.request;

import lombok.Data;

import java.io.Serializable;
import java.util.List;

@Data
public class RuleAddRequest implements Serializable {

    /** 所属图谱模型 ID */
    private Long modelId;

    /** 规则名称 */
    private String name;

    /** 规则描述 */
    private String description;

    /** 优先级，越大越先匹配 */
    private Integer priority;

    /** 是否启用 0-否 1-是 */
    private Integer enabled;

    /** 条件列表 */
    private List<RuleConditionRequest> conditions;

    /** 动作列表 */
    private List<RuleActionRequest> actions;

    private static final long serialVersionUID = 1L;
}
