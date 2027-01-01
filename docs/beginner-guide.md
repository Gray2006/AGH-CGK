# 零基础使用指南：给你的 AI 接入 CGK

不懂编程也可以从这里开始。你不需要自己写代码；有电脑、会安装软件、会复制命令就能体验。先完成免费离线演示，再决定是否连接真实 AI。

适用版本：AGH-CGK v1.2.0。以下命令使用正式版本，避免下载到正在开发的代码。

<a name="cgk-guide-top"></a>

## 章节导航

- **一、入门与准备**
  - [1. CGK 到底是什么？](#cgk-guide-what)
  - [2. 选择适合你的接入方式](#cgk-guide-choose)
  - [3. 第一次安装](#cgk-guide-install)
    - [Windows](#cgk-guide-install-windows)
    - [macOS / Linux](#cgk-guide-install-mac-linux)
  - [4. 免费离线体验](#cgk-guide-offline)
- **二、连接 AI 与日常使用**
  - [5. 接入 GPT / DeepSeek](#cgk-guide-online)
    - [获取 API 密钥](#cgk-guide-online-key)
    - [设置模型](#cgk-guide-online-config)
    - [开始聊天](#cgk-guide-online-chat)
  - [6. 接入本地 AI](#cgk-guide-local)
  - [7. 日常对话与反馈](#cgk-guide-use)
- **三、进阶功能与接入**
  - [8. 长期记忆、主动学习、主动消息](#cgk-guide-memory)
  - [9. CGK 的非聊天能力](#cgk-guide-tasks)
    - [免费运行通用任务演示](#cgk-guide-task-demos)
    - [实际项目怎样接入](#cgk-guide-task-integration)
  - [10. 已有 AI 应用接入 CGK](#cgk-guide-integration)
- **四、维护与帮助**
  - [11. 常见问题与排查](#cgk-guide-faq)

<a name="cgk-guide-what"></a>

## 1. CGK 到底是什么？

把普通 AI 想成会回答问题的“大脑”，CGK 是帮助它积累经验、调整表达、检查学习结果的“认知内核”。

- **模型（GPT、DeepSeek、通义千问等）**：理解问题、生成回答。
- **CGK**：帮助保存偏好、减少机械表达、发现可学习的问题，并按规则评估、保留或撤销学习结果。
- **AI 应用**：负责聊天界面、接受输入、调用模型、保存数据和发送消息。

一次实际对话大致是这样的：

```text
你说话 → CGK 整理语境和已学偏好 → AI 模型生成回答
       ← CGK 检查、调整表达 ← AI 的回答
        ↓
        你的反馈 → CGK 积累并验证经验
```

CGK 不是需要另开窗口才能使用的聊天软件，也不替代大模型。目前提供 Python 核心库及可交互的命令行示例；没有正式发布的独立图形化聊天客户端、通用远程 API 或 MCP 服务。

[↑ 返回目录](#cgk-guide-top)

<a name="cgk-guide-choose"></a>

## 2. 选一种接入方式

| 你的情况 | 推荐方式 | 需要准备什么 |
| --- | --- | --- |
| 只是想体验，不想注册模型账号或付费 | 第 3～4 节的离线演示 | 电脑、Python、Git |
| 想和真实 GPT 或 DeepSeek 对话 | 第 5 节在线模型 | 上述软件、对应平台的 API 密钥、网络及可用额度 |
| 想尽量在自己的电脑上处理，不用购买模型 API 额度 | 第 6 节本地模型 | Ollama、适合电脑配置的模型、足够磁盘及内存 |
| 已有自己的 AI 助手、智能体或项目 | 第 10 节接入已有 AI | 能修改该应用的开发环境或编码助手 |
| 只在手机上使用 ChatGPT / DeepSeek 官方 App | 暂不能直接安装 CGK | 需要一个已集成 CGK 的独立应用或服务 |

**重要区别：**在官方聊天网页里发送仓库链接、复制文档或说“请接入 CGK”，不会改变后台运行的模型，也不等于接入成功。必须有实际运行 CGK 的应用或开发环境。手机本身不是这份安装教程的目标设备；建议先在 Windows、macOS 或 Linux 电脑上操作。

[↑ 返回目录](#cgk-guide-top)

<a name="cgk-guide-install"></a>

## 3. 第一次安装（不用编程）

<a name="cgk-guide-install-windows"></a>

### Windows 电脑

**[下载 CGK 1.4.0 Windows x64 独立安装程序（预览版）](https://github.com/Gray2006/AGH-CGK/releases/download/v1.4.0-preview.1/CGK-1.4.0-preview-windows-x64.exe)** · [SHA-256](https://github.com/Gray2006/AGH-CGK/releases/download/v1.4.0-preview.1/CGK-1.4.0-preview-windows-x64.exe.sha256) · [历史版本](https://github.com/Gray2006/AGH-CGK/releases)

预览版未签名，请先校验 SHA-256。双击安装后，在开始菜单打开 CGK Preview，输入 `cgk --help` 查看离线审计工具。若要在 Python 项目或 AI 宿主中接入完整认知内核，请继续按下面的开发环境步骤操作。

**第 1 步：安装两个免费工具。**

1. 到 [Python 官网](https://www.python.org/downloads/) 安装 Python 3.12 或 3.13（项目要求 3.11 及以上）。
2. 到 [Git 官网](https://git-scm.com/downloads) 安装 Git。普通用户可使用默认安装选项。
3. 安装完成后，关闭旧的命令窗口，点击 Windows 开始菜单，搜索并打开 **PowerShell**。不需要以管理员身份运行。
4. 将下面每一行复制到 PowerShell，按回车：

```powershell
py -3.13 --version
git --version
```

如果安装的是 Python 3.12，将后续命令里的 `py -3.13` 换为 `py -3.12`。如果看到两个版本号，说明准备好了。

**第 2 步：下载 CGK。**

在 PowerShell 里逐行执行。第一行让你返回自己的用户文件夹，第二行下载正式版本，第三行打开项目目录。

```powershell
cd $HOME
git clone --branch v1.2.0 --depth 1 https://github.com/Gray2006/AGH-CGK.git
cd AGH-CGK
```

如果提示 AGH-CGK 文件夹已经存在，不要删除已有文件；确认是不是之前下载过，或在下载命令末尾添加不同的新目录名，再进入该目录。

**第 3 步：安装 CGK 所需要的组件。**

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
```

第一行创建项目专用的 Python 环境，不会改变其他软件。第二行安装 CGK 和它需要的依赖（包括 AGH），第一次需要联网。等待安装完成，看到类似 `Successfully installed` 的文字后再继续。

后续命令直接使用这个项目专用的 Python，不需要变更 PowerShell 执行策略。

<a name="cgk-guide-install-mac-linux"></a>

### macOS / Linux 电脑

先安装或确认 Python 3.12/3.13 和 Git。macOS 可从 [Python 官网](https://www.python.org/downloads/) 与 [Git 官网](https://git-scm.com/downloads) 获取，Linux 可通过系统的软件包管理器安装 Python、其 venv 组件和 Git。

打开“终端”（Terminal），逐行复制：

```bash
python3 --version
git --version
cd ~
git clone --branch v1.2.0 --depth 1 https://github.com/Gray2006/AGH-CGK.git
cd AGH-CGK
python3 -m venv .venv
.venv/bin/python -m pip install .
```

如果 `python3 --version` 不是 3.12 或 3.13，请安装其中之一，并在创建环境时使用对应的命令，例如 `python3.13 -m venv .venv`。无需使用管理员权限运行 CGK。

[↑ 返回目录](#cgk-guide-top)

<a name="cgk-guide-offline"></a>

## 4. 先免费体验：不需要任何模型账号

打开刚才项目所在的命令窗口。

**Windows：**

```powershell
.\.venv\Scripts\python.exe examples/adaptive_chat.py
```

**macOS / Linux：**

```bash
.venv/bin/python examples/adaptive_chat.py
```

你会看到“离线演示，模型草稿预先给定。”，接下来是几轮示例对话，例如用户把“没电”定义成“好累”，CGK 根据语境理解，调整语气并演示撤回学习结果。结尾可看到 `签名验证 True`。

这证明安装和基本流程能运行。**这不是在和真正的大模型聊天**：示例使用预先写好的回答，不需要模型密钥、不发起真实模型请求，也不会产生模型 API 费用。

如果只想了解认知内核的功能，到这里就可以了。想自己输入消息与真实 AI 聊天，再选择下面的一种方式。

[↑ 返回目录](#cgk-guide-top)

<a name="cgk-guide-online"></a>

## 5. 接入真实在线 AI（GPT / DeepSeek）

<a name="cgk-guide-online-key"></a>

### 第 1 步：取得自己的 API 密钥

API 密钥就像允许软件调用模型的密码。请在官方平台创建，不要向陌生人购买或复制别人的密钥。

- GPT：登录 [OpenAI API 平台的密钥页面](https://platform.openai.com/api-keys)，创建密钥，确认该 API 项目有可用模型与额度。
- DeepSeek：登录 [DeepSeek 开放平台](https://platform.deepseek.com/)，在 API Keys 中创建密钥。服务的使用规定见 [官方 API 文档](https://api-docs.deepseek.com/)。

网页聊天会员与 API 额度是两回事。正式运行前请在模型平台查看计费说明和用量限制；本指南不要求购买额度。CGK 开源免费，真实模型服务可能收费。

**不要把密钥发送给聊天机器人、写入公开代码、截图或上传到 GitHub。** 下文会让你在自己的终端中输入密钥，输入时隐藏内容，只对当前终端及其启动的进程生效。

<a name="cgk-guide-online-config"></a>

### 第 2 步：设置模型（任选一种，不要全部执行）

项目默认的在线模型分别为 `gpt-4.1-mini` 和 `deepseek-flash`。如果提供商已更名或你的账号无权使用，请参考该平台提供的模型名称，通过 `CGK_LLM_MODEL` 选择已授权且兼容的模型。

<details open>
<summary>Windows：接 GPT</summary>

在项目目录下的 PowerShell 逐行执行：

```powershell
$env:CGK_REAL_LLM = "1"
$env:CGK_LLM_BACKEND = "openai"
$env:CGK_LLM_MODEL = "gpt-4.1-mini"
$env:OPENAI_API_KEY = [System.Management.Automation.PSCredential]::new("cgk", (Read-Host "请输入 OpenAI API 密钥" -AsSecureString)).GetNetworkCredential().Password
```

最后一行运行后会让你输入密钥；粘贴后按回车，屏幕不会显示原始密钥。
</details>

<details>
<summary>Windows：接 DeepSeek</summary>

```powershell
$env:CGK_REAL_LLM = "1"
$env:CGK_LLM_BACKEND = "deepseek"
$env:CGK_LLM_MODEL = "deepseek-flash"
$env:CGK_DEEPSEEK_THINKING = "disabled"
$env:DEEPSEEK_API_KEY = [System.Management.Automation.PSCredential]::new("cgk", (Read-Host "请输入 DeepSeek API 密钥" -AsSecureString)).GetNetworkCredential().Password
```

最后一行同样隐藏你输入的密钥。普通对话默认不启用 DeepSeek 思考模式。
</details>

<details>
<summary>macOS / Linux：接 GPT</summary>

先输入 `bash` 切到 Bash，再在同一窗口执行：

```bash
export CGK_REAL_LLM=1
export CGK_LLM_BACKEND=openai
export CGK_LLM_MODEL=gpt-4.1-mini
read -rsp '请输入 OpenAI API 密钥：' OPENAI_API_KEY; echo
export OPENAI_API_KEY
```

提示出现后粘贴自己的密钥，回车确认。
</details>

<details>
<summary>macOS / Linux：接 DeepSeek</summary>

先输入 `bash`，再执行：

```bash
export CGK_REAL_LLM=1
export CGK_LLM_BACKEND=deepseek
export CGK_LLM_MODEL=deepseek-flash
export CGK_DEEPSEEK_THINKING=disabled
read -rsp '请输入 DeepSeek API 密钥：' DEEPSEEK_API_KEY; echo
export DEEPSEEK_API_KEY
```
</details>

<a name="cgk-guide-online-chat"></a>

### 第 3 步：开始聊天

完成上一步之后，在**同一个命令窗口**执行：

Windows：

```powershell
.\.venv\Scripts\python.exe examples/adaptive_chat.py --chat --single-pass
```

macOS / Linux：

```bash
.venv/bin/python examples/adaptive_chat.py --chat --single-pass
```

看到 `你 >` 就可以用中文自己输入消息了。每次回车后等待 `AI >` 的真实回答。这条命令启用了真实模型。首次试用先不要保存个人状态，不要输入敏感信息；`--single-pass` 关闭额外一次改写，适合控制开销，但仍会产生常规模型输入、输出用量。

本示例不会自动打开网页聊天界面。退出后重新打开终端，需要再次设置模型和密钥，再运行同一条聊天命令。

[↑ 返回目录](#cgk-guide-top)

<a name="cgk-guide-local"></a>

## 6. 另一种方式：把 AI 模型放在自己电脑上

如果电脑配置允许，可用 Ollama 运行本地模型，不需要 GPT/DeepSeek 平台的 API 密钥。

1. 访问 [Ollama 下载页面](https://ollama.com/download) 安装并打开 Ollama。
2. 打开终端，先下载一个较小的模型：

```bash
ollama pull qwen2.5:3b
```

电脑性能允许时，可改用 `qwen2.5:7b` 等更大的模型，下载示例见 [Qwen2.5 模型页面](https://ollama.com/library/qwen2.5)。第一次下载需要网络；模型文件不随 CGK 提供。小模型可能答错或表达较生硬，并非 CGK 接入失败。

3. 保持 Ollama 服务运行，回到 CGK 项目目录。Windows PowerShell：

```powershell
$env:CGK_REAL_LLM = "1"
$env:CGK_LLM_BACKEND = "ollama"
$env:CGK_LLM_MODEL = "qwen2.5:3b"
.\.venv\Scripts\python.exe examples/adaptive_chat.py --chat --single-pass --focused-context
```

macOS / Linux：

```bash
export CGK_REAL_LLM=1
export CGK_LLM_BACKEND=ollama
export CGK_LLM_MODEL=qwen2.5:3b
.venv/bin/python examples/adaptive_chat.py --chat --single-pass --focused-context
```

如果提示连接失败，确认 Ollama 已启动；如系统未自动启动服务，可在另一个终端运行 `ollama serve`（如果已运行，就不要重复启动）。确认下载的模型名与设置一致。

以上使用默认的本机地址，不主动向外部模型服务发送聊天内容。不额外启用联网查阅时，模型和 CGK 都可以在安装完成后本地使用；仍需考虑磁盘、电力、内存及本机数据保护。

[↑ 返回目录](#cgk-guide-top)

<a name="cgk-guide-use"></a>

## 7. 接入之后，怎样像平常一样使用？

可以把命令窗口当成最简单的聊天框。先试试这几句话，观察模型是否根据你的反馈调整。

| 你可以说 | 你可以观察什么 |
| --- | --- |
| 我说的「没电」就是好累。 | 给 CGK 教一个自己的用语。 |
| 今天又没电了，只想说两句。 | 是否理解用语并给你表达空间。 |
| 以后直接点，别总反问我。 | 是否记录长期沟通偏好。 |
| 这次详细一点。 | 是否仅在本轮调整，而不是永久覆盖偏好。 |
| 你还记得我说的「没电」是什么意思吗？ | 能否从已保存的用语回忆，而不是猜测。 |

这些是体验问题，不保证任意模型的每次回答都完全正确。打开 CGK 不代表模型获得了真人情绪、意识或永久记住一切的能力。

聊天窗口还可以输入以下短命令（原样输入）：

| 命令 | 作用 |
| --- | --- |
| `/like 这次说得很自然` | 给上一条回答正面反馈 |
| `/dislike 太多反问了` | 告诉 CGK 上一条哪里需要改善 |
| `/undo` | 尝试撤回最近一次可撤销的偏好或策略学习 |
| `/quit` | 退出聊天 |

`/undo` 不是删除所有记忆，也不会退还已经发生的模型费用。退出后再次使用相同的 `--state` 文件，可恢复已保存的个人状态；改用新文件即可单独体验新的个人状态。

[↑ 返回目录](#cgk-guide-top)

<a name="cgk-guide-memory"></a>

## 8. 记忆、主动学习和主动消息怎么用？

**让 AI 在下次聊天时记住你教给它的用语：**首次体验结束后，若愿意在自己的电脑保存个人偏好，再把上一条启动命令追加 `--state .tmp/my-chat.json`。以 Windows 为例：

```powershell
.\.venv\Scripts\python.exe examples/adaptive_chat.py --chat --single-pass --state .tmp/my-chat.json
```

macOS / Linux：

```bash
.venv/bin/python examples/adaptive_chat.py --chat --single-pass --state .tmp/my-chat.json
```

教 AI 一句新用语，例如“我说的「没电」就是好累。”，再输入 `/quit` 退出。用相同的模型设置和同一条启动命令重新打开，问“你还记得我说的「没电」是什么意思吗？” 观察它能否恢复已保存的用语。本机模型也可以使用自己的独立状态文件，使用时保留原本的模型设置和 `--focused-context`。

| 需求 | 当前这个聊天示例是否直接支持？ |
| --- | --- |
| 记住明确告知的用语和沟通习惯 | 支持，配合 `--state` 保存和恢复。 |
| 自动记录所有日常经历 | 不默认开启。应用需要得到同意并额外连接个人记忆库。 |
| 自动查阅公开词条 | 可选。启动命令追加 `--wiki 心流`，仅授权这个公开词条；实际查阅由语境触发。 |
| 关闭聊天后继续学习 | 当前聊天窗口不会自行常驻。需另行配置后台学习进程、允许的资料和验证规则。 |
| AI 自己给我发消息 | 核心有主动交流决策机制，但需要应用提供日程、消息发送通道和用户许可；聊天示例不会主动通知你的手机。 |
| 自动改进策略、技能并淘汰坏方案 | 核心支持证据、评估和回滚；应用须提供真实任务、独立验收标准和权限，不能默认任意修改代码、账户或模型权重。 |

进阶功能的接入说明：[长期记忆](durable-memory-style.md)、[自动记录与隐私](grounded-dialogue.md)、[后台学习](background.md)、[主动交流](contextual-initiative.md)、[技能验证与回滚](learning_v09.md)。

**隐私和预算：**状态文件可能包含个人信息且未加密，请放在只有自己能访问的目录，切勿上传或共享。清除状态前先退出并按需备份；删除自己的状态文件只会清除该文件中的记录，不会清除模型服务的日志或应用另建的数据库。在线模型会收到必要输入和上下文。CGK 有本地预算机制，但不能代替服务商账单或硬限额；使用在线模型前应在官网查看用量，必要时停止运行。

[↑ 返回目录](#cgk-guide-top)

<a name="cgk-guide-tasks"></a>

## 9. CGK 不只会聊天：还可以帮助 AI 做真实任务

CGK 的核心思想是让 AI 从有依据的结果中积累经验，而不是仅仅在对话中表现得更自然。

| 能力 | 普通人可以怎样理解 | 适合用在哪里 |
| --- | --- | --- |
| 事实与时间记忆 | AI 分清旧资料与后来更正的新资料，保留出处和变化时间 | 项目需求、规格管理、知识库 |
| 自主发现知识缺口 | 遇到没弄懂的问题，先提出要核查什么，再查阅获准资料 | 学习助手、资料研究、工作知识整理 |
| 证据核对 | 对照不同来源，发现材料冲突或重复，证据不足时暂缓采纳 | 资料核查、工程验证 |
| 通用任务拆解与策略学习 | 把任务分成可检查的步骤，记录哪些方法有效、哪些失败 | 数据清洗、工程辅助、业务自动化 |
| 组合和比较方案 | 从既有操作中组合候选，在新样本中检查是否真的改进 | 自动化流程、策略研究 |
| 经验迁移 | 把已经验证的经验用于类似的新任务；不适用时退回独立探索 | 跨项目问题求解 |
| 自我评估与回滚 | 新方法表现不好就停止采用、回到旧方法；保留可追溯记录 | 稳定的持续优化 |
| 预算治理与审计 | 控制可用资源，查看学习从哪里来、为何通过或拒绝 | 有长期任务的自主 AI |

<a name="cgk-guide-task-demos"></a>

### 不花模型额度，也能实际体验上述能力

完成第 3 节安装后，在 CGK 项目目录复制以下命令。Windows 请使用 PowerShell 中的 `.\.venv\Scripts\python.exe`；macOS / Linux 使用 `.venv/bin/python`。以下以 Windows 为例：

```powershell
.\.venv\Scripts\python.exe examples/general_tasks.py
.\.venv\Scripts\python.exe examples/compose_tasks.py
.\.venv\Scripts\python.exe examples/task_lifecycle.py
.\.venv\Scripts\python.exe examples/policy_learning.py
.\.venv\Scripts\python.exe examples/e2e_learning_loop.py
.\.venv\Scripts\python.exe examples/budget_refusal.py
```

每行是独立的离线示例，逐条运行即可。输出中的英文可按下面理解：

- **general_tasks.py**：同一工程的规格从 12V 改为 5V，旧记录和新记录分别核查；再比较资料来源和排序方法。看到 `Board specification match before/after [False, True]` 与 `Sort review eligible`，表示示例验证完成。
- **compose_tasks.py**：从给定操作中尝试组合，在模拟库存补货与传感器数据清洗任务中寻找能通过检查的方案。
- **task_lifecycle.py**：体验多步骤任务规划、逐步取消实验，查看设备输入变化后系统如何停止推荐旧做法。
- **policy_learning.py**：比较独立探索、固定迁移和自适应迁移的模拟成本；不是股票收益率或真实模型用量。
- **e2e_learning_loop.py**：从两种预设解释出发，记录来源、检查学习、采用新技能、回滚。看到 `replay check mismatches: []` 表示示例的审计重放一致。
- **budget_refusal.py**：体验资源不足时拒绝某项操作，而不是无限调用模型或工具。

这些示例使用本地合成/预设数据，不会替你修改实际工程、执行真实金融交易或访问外部模型。

<a name="cgk-guide-task-integration"></a>

### 在实际项目里怎么接

例如，你有一个 PCB 审查、数据整理或量化研究应用。原有应用继续负责读取工程、执行工具和显示结果，CGK 则负责记录带出处的事实、对照方案与学习历史。应用提供经过授权的任务、可信资料、操作与独立验收标准，CGK 才能在这个边界内发挥作用。

CGK 不会仅凭安装就自动具备所有业务工具，也不是专业工程检查、量化回测或数据服务本身。量化场景应先做离线研究、独立数据验证与模拟，不把示例当实际交易能力或收益保证。

进一步了解：[通用任务学习](general-learning-v1.md) · [可组合任务与实验](general-tasks.md) · [自主学习架构](cognitive-architecture.md) · [事实演化](cognition-v11.md)。

[↑ 返回目录](#cgk-guide-top)

<a name="cgk-guide-integration"></a>

## 10. 已有 AI 应用，想让它真正接入 CGK

如果你使用的是具备代码开发能力的 AI 助手，可以让它在你的应用项目中操作，而不需要自己写集成代码。

将下面这段需求复制给能够**实际修改项目文件并运行测试**的编码助手（不是普通网页聊天窗口）：

> 请在我的 AI 应用中接入 https://github.com/Gray2006/AGH-CGK/tree/v1.2.0 。先检查现有模型和聊天入口，保留原本的界面、模型及功能。安装正式版本，将 CGK 接到真实对话流程，默认采用低额外调用模式，为不同用户隔离并保存状态，提供反馈、更正和删除能力。未经许可不要开启自动联网、后台外部任务、主动消息或额外费用。不读取或上传我的密钥。先使用离线测试确认 CGK 确实被调用，再经我同意使用真实模型验证多轮对话、状态重启恢复、反馈和退出行为。列出实际改了什么、通过了什么测试、哪些能力还没有开通。

接入完成后，请让编码助手证明以下几点：

1. 应用真实调用了 CGK，而不是只将仓库链接写入提示词。
2. 你原有的 AI 模型、聊天界面和功能仍可使用。
3. 教给 AI 的新词或偏好在关闭、重启后按预期恢复；切换用户不会混用记录。
4. 纠正、撤销、禁用相关功能有效。
5. 有可查看的错误报告和用量记录，不掩盖模型错误，不自动开启未经同意的服务。

开发者参考：[接入接口](usage.md) · [真实模型配置](adaptive_dialogue.md) · [通用任务接口](general-tasks.md)。

[↑ 返回目录](#cgk-guide-top)

<a name="cgk-guide-faq"></a>

## 11. 遇到问题怎么办？

| 看到的提示 / 情况 | 可以这样处理 |
| --- | --- |
| 找不到 `py` / `python3` / `git` | 确认对应工具安装完成；关掉终端后重新打开，先运行版本检查命令。 |
| 找不到 `examples/adaptive_chat.py` | 确认终端位于 AGH-CGK 项目目录，而不是 Downloads 或其他文件夹。 |
| 安装依赖失败、连接 GitHub 超时 | 首次安装需要访问依赖来源，检查网络后重新运行安装命令；不要从陌生网站下载替代安装包。 |
| 提示设置 `CGK_REAL_LLM=1` | 先设置对应模型的环境变量，再在同一窗口启动聊天。 |
| `missing API key env var` 或 HTTP 401/403 | 检查密钥是否在当前窗口设置、账号权限和模型平台状态；不要把密钥贴进求助消息。 |
| HTTP 402 / 429、额度不足或请求过多 | 停止重试，查看模型平台的额度、余额、速率限制和账单，再决定是否继续。不要因报错反复刷新或自动充值。 |
| Ollama 连接失败、模型不存在 | 检查本地服务和 `ollama list`；确保模型名称与下载一致。 |
| “本次会话预算不足，已停止” | 这是内核的预算保护；先检查真实服务用量和本次操作。重新运行可新建进程预算，不等同于获得免费额度。 |
| 总是记错、重启忘记 | 确认使用同一状态文件，先用第 7 节的明确用语测试；更广泛的自动记忆需要额外组件。 |
| 模型回复生硬或不准确 | 试着给具体反馈，对比同一模型和设置的前后效果。CGK 无法保证每次都正确。 |
| 想停止使用 | 输入 `/quit`，关闭终端即可停止本例。自行配置的后台服务需要另外停止。 |

如仍无法解决，可在 [GitHub Issues](https://github.com/Gray2006/AGH-CGK/issues) 提交问题。说明系统、Python 版本、CGK 版本、执行的命令和去除私密信息后的错误提示，切勿提供 API 密钥、个人状态文件或完整私密聊天。

[↑ 返回目录](#cgk-guide-top) · 回到 [项目主页](../README.md) ｜ [技术接入指南](usage.md) ｜ [正式版本](https://github.com/Gray2006/AGH-CGK/releases)

## 接入成功后的自动使用说明与升级提醒

如果你的 AI 使用本项目的实际接入适配器，可以在本人独立私有环境开启自动指南（宿主必须支持并授权其显示方式）。首次接入成功时会给出完整用法、隐私和权限须知；重启不重复，升级后仅提示变化。DSH 用户见 [首次接入指南和增量更新](../integrations/dsh/README.md#首次接入指南须知与增量更新)。自动检查不自动替你安装新软件，原版及数据保留。
