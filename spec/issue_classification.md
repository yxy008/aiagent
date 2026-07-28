# Issue 分类清单

基于代码扫描（TODO/FIXME/except-pass/NotImplementedError）和已知问题，对现有 issue 进行分类。

## 局部 bug (bug)

| 编号 | 问题 | 位置 | 说明 |
|------|------|------|------|
| I001 | 费用追踪失败静默吞异常 | src/agent/react_loop.py:154 | `except Exception: pass` — 费用追踪失败时无任何日志，排查困难 |
| I002 | 会话存储异常静默吞掉 | src/memory/session_store.py:71,102,320,381,402 | 多处 `except Exception: pass`，会话保存/加载失败时用户无感知 |
| I003 | Milvus 删除失败静默忽略 | src/memory/vector_stores/milvus_store.py:240 | `pass # 删除失败时静默忽略` — 可能导致脏数据残留 |
| I004 | 图片验证异常被吞 | src/multimodal/image_handler.py:167,169 | PIL 未安装或图片损坏时 pass，用户收到空结果无错误提示 |
| I005 | Windows 资源限制跳过 | src/sandbox/process_sandbox.py:81 | `pass # Windows 或权限不足时跳过资源限制` — Windows 下沙箱无资源限制，安全风险 |
| I006 | MCP Server stderr 日志丢失 | src/mcp/client/transports/stdio.py:167 | 仅 debug 级别记录，生产环境默认不输出，排查 MCP 连接问题困难 |

## 设计变更 (design)

| 编号 | 问题 | 位置 | 说明 |
|------|------|------|------|
| I007 | Supervisor 规划超时无降级提示 | src/multi_agent/supervisor.py:77 | 规划异常直接返回错误，未尝试简化规划（如减少任务数） |
| I008 | DAG 执行全层超时未区分 | src/multi_agent/orchestrator.py:179 | 整体超时但未区分哪一层耗时最多，难以定位瓶颈 |
| I009 | LLM 响应解析多级容错策略不透明 | src/llm/response_parser.py:267,275 | 两处 `pass # 忽略异常` — 解析策略降级时用户无感知 |
| I010 | AgentRuntime 上帝对象 | src/agent/runtime.py | 单个类 900+ 行，聚合 LLM/Tools/Session/MCP/Safety/RLHF/Eval 全部职责 |
| I011 | 会话标题截断策略简单 | src/agent/runtime.py:646 | `user_message[:20] + "..."` — 中文 20 字符可能截断在词中间 |
| I012 | 工具执行结果归一化不完整 | src/tools/result_normalizer.py | 部分工具返回格式不统一，归一化覆盖不全 |

## 公共接口或兼容影响 (breaking)

| 编号 | 问题 | 位置 | 说明 |
|------|------|------|------|
| I013 | SessionStore 后端切换影响 API 响应格式 | src/memory/session_stores/ | Redis 和 MySQL 后端序列化差异可能导致 API 返回字段不一致 |
| I014 | chat() 返回值字段扩展未版本化 | src/agent/runtime.py:602 | 新增 `final_prompt_type`/`rounds`/`messages_context` 等字段，旧客户端可能不兼容 |

## 多 issue 同根因 (root-cause)

| 根因编号 | 根因描述 | 关联子 issue |
|---------|---------|-------------|
| RC001 | 异常处理策略不统一：多处 `except Exception: pass` 吞异常 | I001, I002, I003, I004, I009 |
| RC002 | AgentRuntime 职责过重：单类聚合所有组件 | I010, I011, I012 |

## 根因详情

### RC001 - 异常处理策略不统一

**现象**：项目中有 20+ 处 `except Exception: pass` 或 `except Exception as e: ... pass`，导致：
- 关键错误被静默吞掉
- 排查问题时无日志可追踪
- 用户收到空结果或错误结果但无错误提示

**建议修复方向**：
1. 所有 `except Exception: pass` 改为至少 `logger.warning()`
2. 关键路径（会话保存、费用追踪、工具执行）的异常应向上传播或记录到 errors 列表
3. 非关键路径（审计、trace 上报）保持静默但加 warning 日志

### RC002 - AgentRuntime 职责过重

**现象**：AgentRuntime 单类 900+ 行，`__init__` 中初始化 15+ 个组件，chat() 方法串联安全护栏+ReAct+RLHF+会话保存全流程。

**建议修复方向**：
1. 拆出独立依赖：`get_llm()`, `get_session_store()`, `get_tool_registry()`
2. chat() 方法拆分为 `_pre_check()` / `_execute()` / `_post_process()`
3. 会话标题生成提取为独立方法
