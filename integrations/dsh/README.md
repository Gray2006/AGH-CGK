# AGH-CGK × DeepSeek Harness（原生接入）

适配已实测的官方 **DeepSeek Harness 0.2.1-rc.2 / 0.4.0-rc.2**（0.4.1-alpha.1 未验证），Node 22.19+/24，Python 3.11+。这是 DSH 插件，不是模拟宿主，也不是一个新的模型代理。DSH 自己选模型、发送请求并处理工具；插件通过本地标准输入输出调用安装好的 `agh_cgk`，不需要给 CGK 单独配置模型 API key。

## 安装到自己的 DSH

1. 从本仓库相应的已验证分支检出，先在独立 Python 环境安装实际 CGK 及依赖（Windows 用相应的 `.venv\\Scripts\\python.exe`）：

   ```sh
   python -m venv .venv
   .venv/bin/python -m pip install -e .
   # 插件入口只使用 Node 内置模块，宿主提供 DSH 服务。无需另外安装一套 DSH SDK。
   ```

2. 在你实际使用的 DSH profile 中添加下列 overlay（桌面一般为 `desktop`，Web 为 `web`）。用本机真实**绝对路径**替换占位符，勿复制测试路径；先保留 `observeTurns: false`。

   ```yaml
   - insert:
       - id: agh-cgk-dsh
         name: '/absolute/path/to/AGH-CGK/integrations/dsh/index.js'
         config:
           python: '/absolute/path/to/AGH-CGK/.venv/bin/python'
           stateDir: '/absolute/private/profile/cgk-state'
           observeTurns: false
           reviewTool: false
           statusTool: true   # 默认 true；受限 profile 可关闭
   ```

   Windows 可在引号内用 `C:/...` 正斜线。重新启动对应 DSH profile。宿主的 provider/model/密钥均由 DSH 自己管理；插件不更改 `agent/request` 或原系统提示装配，不同时代理模型。

3. 在有权限的私有会话使用 `cgk_status` 检查真实后端，应返回 `backend: actual-python-cgk`、实际 `cgk_version`、`host_owns_generation: true`。观察关闭时 `status: disabled` 指学习关闭，并不代表后端故障。如依赖或路径错误，明确失败，不使用虚假返回。
4. 需要对话风格审查时，先显式打开 `reviewTool: true`，再使用 `cgk_review`，传入当前用户原话及已经存在的草稿。实际 RelationLayer 执行本地处理与签名事件复验；审查结果供宿主选择，不自动发送或覆盖已流式发送的信息。代码、JSON、命令等需原样保留的内容请选择不审查。
5. 单人私有 profile 内，希望保留长期风格学习且已同意本地保存时，可把 `observeTurns` 显式改为 `true`。插件只处理实际 DSH `completed` 事件中唯一的直接人类文本与最终模型文本；取消、模型错误、截断、工具调用中间稿、附件、多条直接消息与子智能体跳过。普通对话默认不暴露审查工具，减轻工具误触发与输入开销。默认关闭，未授权时不创建状态库。完成边界用有界本地调用确保短命令进程退出前状态写入；最长 5 秒，失败不会伪造结果。下一次真实宿主组装动态上下文时注入简短的本地风格提示，不修改 DSH 的模型选择或原系统提示。

## 桥接权限与状态隔离

- QQ/MCP 等第三方桥接拒绝 `cgk_status`，说明其工具权限不允许调用；这不是 CGK Python 异常，也不能据此证明已成功接入。仅由桥接管理员在有权的私有会话单独授权所需诊断工具。不得关闭或绕过桥接白名单。
- 受限群聊或混合 profile 可以设置 `statusTool: false`、`reviewTool: false`、`observeTurns: false`。关闭工具并不会自动拦截其他会话事件；若另设 `observeTurns: true`，学习和动态提示仍会运行。因此不应在群聊、多用户或混合 profile 中开启观察，须另建专用单人私有 profile 和目录。CGK 不识别第三方桥接的用户/群身份，未验证实际 QQ 路由。
- 启用观察时，诊断可能初始化状态并返回学习偏好和计数；不要将其当作公开群聊健康检查接口。

## 状态与隐私

单人 profile 独立私有目录内的 `cgk-dsh.sqlite` 保留 CGK 限量偏好状态及最多 4096 个宿主事件身份去重回执；没有原始完整对话历史，也不自动联网学习、读取密钥或传输外部数据。内核仍可能保存偏好和有限表达特征，数据库是明文：只供本人使用，设置目录权限、独立备份。关闭观察并停用插件后再自行管理／删除该目录；不同用户必须配置不同目录，不能共享状态。CGK 不产生额外模型请求，风格上下文仍占少量宿主输入 tokens。观察和审查不等于模型权重更新或独立质量证明。

## 真实宿主测试

```sh
host=$(mktemp -d)
(cd "$host" && npm init -y && npm install --ignore-scripts @deepseek-ai/dsh@0.4.0-rc.2)
# 旧宿主改用 @deepseek-ai/dsh@0.2.1-rc.2；在干净的 integrations/dsh 目录运行。
ln -s "$host/node_modules" node_modules
DSH_EXPECTED_VERSION=0.4.0-rc.2 CGK_DSH_PYTHON=/absolute/path/to/.venv/bin/python npm run test:host
unlink node_modules
```

测试使用从 npm 官方发布包安装的真实 DSH `Context`、`SystemPrompt`、`SessionStore` 和 `ToolRuntime`（新版使用实际 SessionData、Projection 和 NativeToolRegistry），经真实工具分派执行 Python CGK，另用明确标记的合成事件验证完成与截断边界。它不是模型生成效果测试。独立本地模型联调证据见 [验证说明](../../docs/dsh-integration.md)。当前适配范围是风格审查与已获许可的完成轮次学习，不代表 CGK 的全部研究、任务工具或主动消息功能均已接入。
