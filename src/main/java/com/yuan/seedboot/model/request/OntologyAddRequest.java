package com.yuan.seedboot.model.request;

import lombok.Data;

import java.io.Serializable;

@Data
public class OntologyAddRequest implements Serializable {

    /**
     * 本体名称
     */
    private String name;

    /**
     * 本体描述
     */
    private String description;

    /**
     * 领域标签
     */
    private String domain;

    private static final long serialVersionUID = 1L;
}
