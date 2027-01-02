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

## 首次接入指南、须知与增量更新

在本人专用私有 profile 的 `config` 中可增加：

```yaml
onboardingDir: '/absolute/private/profile/cgk-onboarding'
checkUpdates: true  # 可选，默认关闭；每次启动最多按24小时间隔检查
```

真实 Python 后端状态验证成功后，CGK 自动在宿主的本地诊断输出（headless 的 stderr）呈现首次完整使用说明与须知手册链接。重复启动同一目录不重复呈现；后续只发送新增/改变的手册章节、移除的章节名称、正式版本变化或尚未提示的更新。不会把指南拼进模型上下文，不增加模型调用；独立回执库只保留章节哈希和版本。旧 profile 未配置此目录时保持原行为。DSH 桌面端日志是否由客户端展示取决于实际宿主；不是已验证的聊天弹窗。不要在群聊或混合 profile 配置。应用开发者如需在已授权本人私聊中直接呈现指南，可接入 `deliver_private_guide` 回调；仅在真实接入成功后调用，并使用返回的 `notice_id` 进行发送去重、不替用户授权其他渠道。

自动检查只读取官方 GitHub 最新正式版本元数据，不自动执行发布说明、下载更新或安装。源码用户可在确认更新版本后调用独立的增量准备命令（既不修改原源码，也不执行新代码）：

```sh
python -m agh_cgk.adapters.source_update --source /absolute/existing/AGH-CGK --destination /absolute/new/AGH-CGK-next --approved-version X.Y.Z
```

该命令在新目录复制已有 Git 对象、只从官方仓库获取缺失的目标 tag 对象，校验正式 tag 与项目包版本，再准备独立源码树。不覆盖已有目录，不切换原环境，不传输未提交文件，不运行安装脚本。检查官方发布的校验值与兼容说明后，由本人决定在独立新 Python 环境安装；原版本及学习数据继续保留。非 Git 安装不使用此命令，按官方发布页下载新包并验证校验值。Git 增量传输不等同于 wheel 二进制差分补丁。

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

## 实验：下一代私人词义工具（独立候选，默认关闭）

原有 DSH 插件仍保留现有的接口和默认行为。额外的 `next-word.js`
只供明确授权的单人私有宿主配置使用，不自动注册、学习、注入上下文或
扩大 QQ/其他桥接白名单。当前不是正式稳定版。

宿主先通过 Python 的 `CognitiveKernel` 在独立受保护的 SQLite 文件中，
按真实用户身份和工作区记录经本人确认的词义，再将该绝对路径交给
独立插件。宿主显式提供：

- `enabled: true`、`privateProfile: true`、`ownerConsent: true`
- 配置好的 Python 绝对解释器、独立数据库绝对路径；
- 与数据库绑定的 `principal`、`scope`；
- 本人批准的 `allowedTerms` 列表（不超过 64 项）。

只有三项许可开关都成立时才注册 `cgk_next_word`。工具只接受词和场景，
不能选择身份、工作区或历史时间，未批准的词拒绝查询。数据库以只读
方式打开，无模型调用，不创建新状态，不允许通用聊天自动确认词义。
不要在群聊或多人共享宿主启用此配置，也不要绕过插件白名单。

独立验收：在官方宿主 SDK 的干净依赖目录中运行
`CGK_DSH_PYTHON=/absolute/venv/bin/python npm run test:next-host`。
实际工具执行测试包括确定词义、未知词、错误工作区、禁止词、默认
关闭及数据库 SHA 不变。

可另外显式设置 `bindCurrentContext: true` 与本人批准的词语、场景映射
（例如 `contextTerms: [{term: "纸鹤", tags: ["学习"]}]`）。开启后，
工具只接受真实宿主当前单一、纯文本、直接用户轮次中明确询问的
带引号词语，场景来自当前文字和预先批准的标签交集，而不是模型
猜出的参数。无当前直接轮次、转发/子智能体、未经批准词语、否定或
不明确用法时拒绝；不查其他会话、不写词义、不增加模型调用。
这一功能仍需模型选择调用工具，且仅覆盖明确询问式，不是开放自然
语言识别。两种候选模式都默认关闭；绝不能用于混合或群聊宿主。

### Optional next-generation host preflight (research only)

`agh-cgk-dsh/host-context` exports `createContextPreflight(config)`. It is
not a plugin and must not be registered as an agent tool or a global system
prompt provider. It is an optional host-owned preview of contextual intent
with a fixed authenticated private session and explicit owner consent.
The host must independently supply a verified current context/episode and
direct-user source kind, and decide whether hidden context is needed.
It returns a short generic suffix or an empty string; no transcript or mood
values, no learning, no model call or write. Keep disabled until independent
conversation quality and token acceptance pass. The original DSH plugin and
next-word integration remain unchanged.
