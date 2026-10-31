package com.yuan.seedboot.common;

import com.yuan.seedboot.exception.ErrorCode;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;

/**
 * ResultUtils 纯函数单元测试（不启动 Spring 容器，无需数据库）。
 */
class ResultUtilsTest {

    @Test
    void successWrapsData() {
        BaseResponse<String> response = ResultUtils.success("ok-data");

        assertEquals(0, response.getCode());
        assertEquals("ok-data", response.getData());
        assertEquals("ok", response.getMessage());
    }

    @Test
    void errorFromErrorCodeUsesEnumCodeAndMessage() {
        BaseResponse<?> response = ResultUtils.error(ErrorCode.PARAMS_ERROR);

        assertEquals(40000, response.getCode());
        assertEquals("请求参数错误", response.getMessage());
        assertNull(response.getData());
    }

    @Test
    void errorWithCustomCodeAndMessage() {
        BaseResponse<?> response = ResultUtils.error(42200, "自定义错误");

        assertEquals(42200, response.getCode());
        assertEquals("自定义错误", response.getMessage());
        assertNull(response.getData());
    }

    @Test
    void errorFromErrorCodeWithCustomMessageKeepsEnumCode() {
        BaseResponse<?> response = ResultUtils.error(ErrorCode.NOT_FOUND_ERROR, "数据不存在");

        assertEquals(40400, response.getCode());
        assertEquals("数据不存在", response.getMessage());
        assertNull(response.getData());
    }
}
