# DeepSeek Harness 原生适配与验收

[接入说明](../integrations/dsh/README.md) · [官方 DSH 固定版本源码](https://github.com/deepseek-ai/deepseek-harness/tree/dsh-v0.2.1-rc.2) · [工具契约](https://github.com/deepseek-ai/deepseek-harness/blob/dsh-v0.2.1-rc.2/docs/cookbook/adding-a-tool.md)

- 真实 `@deepseek-ai/dsh@0.2.1-rc.2` 宿主，不模拟 `ctx.tools` 或 `SessionStore`；首次独立运行实际 CGK v1.2.0（AGH 固定依赖 `36ec0da031c5819fe207cd9bfa8265a99c68868d`）。本地桥接调用现有 `RelationLayer`，显式 `llm=None`，无 mock LLM 参与。
- 通过官方动态上下文 provider，避免整段重建宿主系统提示；用户选择的 provider/model 不变。实际模型由 DSH 自己调用，CGK 本地观察、审查和持久记录不增加模型调用；动态提示仍占少量宿主输入 tokens。
- 在本地真实模型联调中，使用 [Qwen2.5-0.5B-Instruct-GGUF](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/tree/df5bf01389a39c743ab467d734bf501681e041c5) Q4_K_M（SHA-256 `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db`）与 [llama.cpp b9354](https://github.com/ggml-org/llama.cpp/releases/tag/b9354)，loopback、独立测试 profile、无云模型密钥或付费请求。
- 实测发现 DSH 该版本 pi-ai 兼容层保留 4096 token 安全余量；若声明 contextWindow=4096，请求实际只发 `max_tokens: 1`，造成截断。匹配本地服务器实际 8192 上下文后生成恢复；不要把不具备该容量的模型声明为更大窗口。另发现异步完成后观察在 headless 退出时可能丢回执，改为 completed 边界短时同步持久提交。截断和取消不作为有效学习。

此集成验证不等于用户具体设备或真实 DeepSeek API 账户验证，不意味着小模型自然表达能力达到通用认知目标。模型输出及状态跨会话的实际验收收据在通过后附于开发候选；未批准发布前不修改正式版本。

## 实际运行结果（2026-12-30）

[脱敏、逐会话真实收据](evaluation/dsh-real-integration.json)保留实际 DSH 请求、会话状态、模型身份、token 使用及输出。真实 host + Qwen 0.5B 两个独立进程，第一次回复“好的。”并保存一条已完成学习回执；第二次重新启动、另一会话，实际请求上下文含“尽量一两句，保留关键条件”，回复“1+1等于2。”，回执累计两条。两个 turn 均完成，CGK 额外模型调用为 0。结果未严格做到只输出数字，不能据此认定表达或推理质量达标。

此前显式暴露审查工具的真实模型探针发生误调用并答错简单算术；保留失败证据。因此普通对话默认不暴露 `cgk_review`，需显式 `reviewTool: true`。两种模式使用实际 CGK 工具注册和宿主事件；Python 完整回归 1,289 项通过。没有使用用户的 DSH 密钥或设备，独立私有测试 profile 中不执行真实业务任务，也未证实其他 DSH 版本或用户当前模型。

## 官方 npm latest 0.4.0-rc.2 兼容补充（2026-12-30）

实际安装官方 0.4.0-rc.2；工具使用共享原生 JSON-Schema 定义，不再额外导入 `defineTool`。新版 `SessionStore` 迁至 `@deepseek-ai/dsh-session-store`，使用正式会话数据、投影服务及 NativeToolRegistry，以真实工具批次执行验证。旧版仍使用原生 Registry 单次调用。两版会话事件观察均经过真实服务，非 mock。

两个独立的新版 headless 进程使用本地 Qwen2.5-0.5B Q4_K_M（8192 context），私有临时 profile，默认不暴露 reviewTool。第一轮输入要求简短，实际输出“好的。”；第二轮系统请求携带真实 CGK 风格偏好“尽量一两句，保留关键条件”，但输出“4”（1+1 算术错误）。两个 turn 均完成，累计两个观察回执，CGK 额外模型调用为 0。仅证明接入与状态续接，**不证明模型回答质量**。未测试 0.4.1-alpha.1、实际用户的模型或 QQ 桥接；桥接权限应由管理员独立配置，群聊/混合 profile 不启用学习。
