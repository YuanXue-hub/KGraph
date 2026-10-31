package com.yuan.seedboot.model.request;

import lombok.Data;

import java.io.Serializable;

@Data
public class OntologyUpdateRequest implements Serializable {

    private Long id;

    private String name;

    private String description;

    private String domain;

    private static final long serialVersionUID = 1L;
}
