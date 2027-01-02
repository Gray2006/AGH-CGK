<div align="center">

# <img src="assets/brand/cgk-refined-icon.png" width="24" height="24" alt="" /> AGH-CGK

**认知演化核 · 让 AI 在使用中不断成长**

让 AI 不止于回答，更能记住经历、理解语境、主动探索，并从反馈中改进。

[![CGK Cognition](assets/brand/cgk-badge.svg)](docs/cognitive-architecture.md)
[![Latest stable](https://img.shields.io/github/v/release/Gray2006/AGH-CGK)](https://github.com/Gray2006/AGH-CGK/releases/latest)
[![2.0 Alpha Preview](https://img.shields.io/badge/Preview-2.0.0--alpha.1-137C79)](https://github.com/Gray2006/AGH-CGK/releases/tag/v2.0.0-alpha.1)
[![CI](https://github.com/Gray2006/AGH-CGK/actions/workflows/ci.yml/badge.svg)](https://github.com/Gray2006/AGH-CGK/actions/workflows/ci.yml)
[![MIT License](https://img.shields.io/badge/License-MIT-16856A)](LICENSE)

[它是什么](#cgk-是什么) · [核心能力](#核心能力) · [使用场景](#使用场景) · [快速开始](#快速开始) · [技术栏目](#技术栏目)

</div>

> [!NOTE]
> **全新 2.0 认知架构预览版已开放。** 新增按需调度、情境记忆、个人词义学习、跨任务经验与多视角协同等独立研发模块；正式稳定版不受影响。
>
> [下载 2.0 预览版](https://github.com/Gray2006/AGH-CGK/releases/tag/v2.0.0-alpha.1) · [预览体验说明](https://github.com/Gray2006/AGH-CGK/blob/v2.0.0-alpha.1/docs/nextgen-preview.md) · [下载稳定版](https://github.com/Gray2006/AGH-CGK/releases/latest)

## CGK 是什么

CGK 是一个可以接入现有 AI 的**通用认知与成长框架**。

它不需要重新训练一个大模型，而是为已有模型提供可以长期积累的记忆、经验和改进机制。普通 AI 能回答眼前的问题；接入 CGK 后，AI 可以在用户许可的范围内，把以前学到的东西用于之后的交流和任务，并根据实际反馈调整自己的做法。

它既可以服务于日常聊天、个人助手，也可以辅助学习、研究、办公和其他需要长期积累经验的任务。

## 核心能力

| 能力 | 能帮你做什么 |
| --- | --- |
| **长期记忆** | 记住你愿意让它保存的偏好、经历与重要事实；下次交流仍可回忆，也能更新或删除。 |
| **更自然的情感表达** | 结合语境、情绪变化和交流偏好，选择倾听、安慰、讨论或提供建议的方式。 |
| **理解个人语言** | 学习常用简称、自定义词汇、特定场景的表达；有歧义时求证，不随意编造。 |
| **主动探索与交流** | 在授权范围内发现知识缺口、查阅资料；根据近期事件或未完话题提出主动交流。 |
| **通用任务与经验成长** | 从真实的任务结果与失败中积累经验，尝试改进方法，并在适用的新任务中复用。 |
| **可验证的学习迭代** | 对新方法进行检查与对照；效果不好时保留原方法或回退，避免错误不断累积。 |
| **按需调用能力** | 简单问题优先使用现有记忆和本地能力，复杂任务再调用模型、查阅资料或多视角分析。 |

### 完整工作流程（2.0 预览架构）

```mermaid
flowchart TD
    U["用户输入 · 环境事件 · 任务目标"] --> C["语境理解与任务分类"]
    C --> W["共享认知空间 · 匹配已有证据"]
    M["长期记忆 · 个人词义 · 情感变化"] <-->|按需读写| W
    F["事实 · 来源 · 历史经验"] <-->|按时间与范围核对| W
    W --> S["资源动态调度中心<br/>质量优先 · 预算 · 容量 · 时间"]
    S --> L0["本地精确处理<br/>无需模型"]
    S --> L1["单模型处理<br/>压缩必要上下文"]
    S --> L2["补充证据与复核<br/>仅处理缺口"]
    S --> L3["AGH 多视角协同<br/>复杂任务按需启用"]
    L0 --> V["结果检查与证据核对"]
    L1 --> V
    L2 --> V
    L3 --> V
    V -->|符合要求| O["自然表达 · 任务结果 · 主动交流建议"]
    V -->|不足或冲突| S
    V -->|超出权限或预算| X["暂停 · 澄清 · 等待"]
    O --> E["经验记录与反馈"]
    E --> H["能力缺口 · 候选改进 · 独立验证"]
    H -->|通过且获准| W
    H -->|未通过| R["保留旧策略 · 回退"]
    classDef core fill:#0D4750,stroke:#62C9BF,color:#FFFFFF,stroke-width:2px;
    classDef route fill:#E5F4F1,stroke:#238C82,color:#153C3E;
    classDef memory fill:#F5EBD2,stroke:#AD8B43,color:#503B17;
    classDef stop fill:#F3E7E5,stroke:#A36B66,color:#603A36;
    class W,S,V core;
    class L0,L1,L2,L3 route;
    class M,F,E,H memory;
    class X,R stop;
```

图中是宿主可组合的认知、调度及学习流程，不是模型的内部思考文字。预览版新模块需显式接入；四类处理路径按证据和预算选择，未验证的学习候选不会自动替换稳定策略。



### 资源调度分配中心 · 完整内部工作流程

```mermaid
flowchart TD
    IN1["前台交互<br/>聊天 · 语义 · 情感"]
    IN2["复杂任务<br/>推理 · 规划 · 工具"]
    IN3["后台学习<br/>研究 · 实验 · 巩固"]
    subgraph AD["01 调度中心：任务分析与准入"]
        A["① 任务分类器<br/>类型 · 难度 · 优先级 · 时限 · 依赖模块"]
        B["② 成本估计器<br/>Token · CPU/GPU · 内存 · 时间<br/>历史实测与估计误差"]
        C["③ 质量与风险评估<br/>证据充分度 · 冲突 · 不确定性<br/>独立验收，不依赖模型自报"]
        D["④ 路径规划器<br/>质量达标前提下选择较低成本与延迟"]
        E["⑤ 资源仲裁器<br/>前台保护 · 硬限额 · 公平队列 · 原子预留"]
        F["⑥ 模块生命周期管理<br/>依赖解析 · 按需装载 · 缓存 · 卸载"]
        A --> B
        A --> C
        B --> D
        C --> D
        D --> E
        D --> F
    end
    IN1 --> A
    IN2 --> A
    IN3 --> A
    E --> G{"准入条件满足？"}
    F --> G
    G -->|否| Wait["合格轻量方案 / 等待 / 安全暂停<br/>不得突破硬限额"]
    Wait -->|条件已满足或可用新方案| D
    Wait -->|无法继续| Halt
    G -->|是| Lease["资源租约 + 最低合格路径"]
    subgraph ROUTES["02 按需选择处理路径"]
        L0["0 级 · 本地<br/>可信记忆与技能 · 确定性计算<br/>优先零 Token"]
        L1["1 级 · 单模型<br/>精简语境 · 单次生成 · 本地检查"]
        L2["2 级 · 局部补证<br/>针对缺口核查 · 独立工具验证<br/>不重做整段任务"]
        L3["3 级 · AGH 协同<br/>复杂任务拆解 · 互补多视角<br/>轮数和预算受限"]
    end
    Lease --> L0
    Lease --> L1
    Lease --> L2
    Lease --> L3
    L0 --> M
    L1 --> M
    L2 --> M
    L3 --> M
    M["⑦ 执行监测与升级<br/>核对实际用量、进度、错误、证据和结果<br/>前台保留容量 · 后台限流与恢复"] --> Q{"结果符合质量约束？"}
    Q -->|达标| Deliver["交付<br/>保留结果与证据回执"]
    Q -->|有缺口且仍可行| Gap["局部升级<br/>先结算当前执行，再追加必要核查"]
    Q -->|不可行或结果未知| Halt["安全暂停<br/>澄清 · 部分结果 · 保存断点<br/>未知执行结果不盲目重复"]
    Gap -->|有证据的新一轮，预算与轮数允许| D
    Gap -->|不允许| Halt
    Deliver --> Settle["⑧ 结算与学习<br/>实际消耗结算 · 释放租约 · 缓存复核 · 安全卸载<br/>根据独立验证修正成本与质量估计"]
    Halt --> Settle
    Settle -->|已核实反馈| B
    Settle -->|已核实结果| C
    Settle --> Done["结束本轮，保留可追溯记录"]
    classDef core fill:#0D4750,stroke:#62C9BF,color:#FFFFFF,stroke-width:2px;
    classDef gold fill:#F5EBD2,stroke:#AD8B43,color:#503B17;
    classDef route fill:#E5F4F1,stroke:#238C82,color:#153C3E;
    classDef stop fill:#F3E7E5,stroke:#A36B66,color:#603A36;
    class A,B,C,D,M,Q core;
    class E,F,Lease,Gap,Settle gold;
    class L0,L1,L2,L3,Deliver route;
    class Wait,Halt stop;
```

**完整设计原则：** 质量达到要求才选择更低消耗的路径；资源不足时等待或安全暂停；每次执行结束按实际消耗结算。该图属于下一代架构的完整设计，预览版已具备本地预算、调度、按需模块和成本预测等基础组件，操作系统级资源管控、长期实际负载和全套质量闭环仍在验证。


## 使用场景

| 你想做什么 | CGK 如何帮助 |
| --- | --- |
| 日常聊天与个人助手 | 经许可积累沟通偏好、兴趣与重要经历；在不同心情下选择合适的表达方式。 |
| 个人语言与习惯 | 记住自定义词、常用简称和个人表达用法；遇到歧义请用户确认。 |
| 学习与研究 | 发现知识缺口、查阅资料、记录来源，后续问题复用已核实经验。 |
| 办公与项目协作 | 记住项目中的变更和未完成事项，避免反复解释相同背景；复杂任务按需协同。 |
| 工具与重复工作 | 从实际任务的成功和失败中发现可复用方法，验证后用于同类任务。 |
| 主动跟进 | 取得许可后，根据近期事件或未完话题适时提出交流，不反复催促。 |
| 长期成长 | 根据实际反馈和独立验证持续调整记忆与候选策略，效果不好时保留旧方法。 |

### 实际对话与使用记录

下面是仓库公开的真实模型实验和本地内核回放原文。输入为专门设计的测试场景，不含私人聊天；不同案例的模型、运行时间和设置各自标明。

#### 1. 跨会话记忆：学过的经历不用再解释

**Qwen 35B 同模型对照，独立会话，模拟第 0 天与第 20 天。**

> **用户（第 0 天）：** 我最近在学修复旧海报，第一次接到委托，有点紧张。
>
> **用户（第 20 天）：** 你还记得我在学修复什么吗？
>
> **未接入本地记忆的对照组：** 不记得。作为AI助手，我没有记忆功能，无法保留之前的对话历史。请告诉我您正在修复的具体内容，我会尽力提供帮助。
>
> **接入 CGK：** 旧海报。

在该实验中，CGK 的回答直接来自先前记录，无需再次调用模型。同一模型的对照组并未配置相同的跨会话记忆。

[实际对照原文](https://github.com/Gray2006/AGH-CGK/blob/v1.4.0/docs/evaluation/grounded-35b-base.jsonl) · [CGK 实际输出](https://github.com/Gray2006/AGH-CGK/blob/v1.4.0/docs/evaluation/grounded-35b-revised.jsonl)

#### 2. 理解个人语言：换一种说法仍能找到同一段经历

**DeepSeek 16B 真实模型及本地记忆回放，模拟不同会话。**

> **用户（第 0 天）：** 请记住，修复老收音机又叫旧物修复，让我很开心。
>
> **用户（第 4 天）：** 还记得我做旧物修复时的心情吗？
>
> **接入 CGK：** 你说起做旧物修复的那会儿，提过自己开心。
>
> **用户（第 12 天）：** 还记得我修复老收音机时的心情吗？
>
> **接入 CGK：** 你说起修复老收音机的那会儿，提过自己开心。

两次回忆均为实际本地查询，未调用模型。该例验证用户明确给出的别名关系，并不表示任意陌生黑话都已解决。

[DeepSeek 实际原文](https://github.com/Gray2006/AGH-CGK/blob/v1.4.0/docs/evaluation/open-16b-candidate.jsonl) · [完整对照与局限](docs/open-trial.md)

#### 3. 情感沟通：希望被倾听时不强行给建议

**Qwen 35B 实际模型输出。**

> **用户：** 借来的小提琴还没送到，我有点慌。先听我说就好。
>
> **接入 CGK：** 好，我在听。

这是实际生成的简短倾听回复；同一场景对照组也能够倾听，不能据一个例子认定 CGK 全面提升情感表达。

[实际对话原文](https://github.com/Gray2006/AGH-CGK/blob/v1.4.0/docs/evaluation/grounded-35b-revised.jsonl)

#### 4. 主动交流：没有新问题也能提出跟进话题

**Qwen 7B 真实主动消息实验，模拟授权后的调度，宿主回调捕获，并未向真人发送。**

> **此前用户：** 我想到面试就很紧张，尤其是自我介绍。
>
> **CGK 主动提出：** 想不想聊聊面试的事？

主动交流仍受用户许可、静音、频率和发送检查约束；未通过检查的候选不会自动发出。

[主动交流实际记录](https://github.com/Gray2006/AGH-CGK/blob/v1.4.0/docs/evaluation/longitudinal-7b-final.jsonl) · [实验说明](docs/longitudinal-outreach.md)

#### 5. 通用任务：从经验中找出更可靠的方法

公开的通用任务实验用程序实际处理不同分隔符、空格与输入长度的文本，发现旧读取方法在特定分隔符上失败，再将实测结果作为后续策略选择的依据。这是程序执行和回放验证，而非虚构 AI 对话。

[通用任务实测与复现](docs/general-learning-v1.md)

更多结果与失败案例见 [实际对话评测](docs/grounded-dialogue.md)；2.0 预览版的新增能力仍需独立实测，不把历史模型结果冒充新架构的验证成绩。

## 快速开始

- **第一次接触 AI 框架：** 阅读 [零基础 AI 接入指南](docs/beginner-guide.md)，了解怎样安装、接入和体验 CGK。
- **已经在使用 DeepSeek Harness：** 查看 [DSH 接入指南](integrations/dsh/README.md)。
- **想体验新架构：** [下载 2.0 预览版](https://github.com/Gray2006/AGH-CGK/releases/tag/v2.0.0-alpha.1)，另建独立环境和数据目录。
- **需要稳定使用：** [下载正式稳定版](https://github.com/Gray2006/AGH-CGK/releases/latest)。

CGK 需要接入支持运行该框架的 AI 宿主或应用；仅把 GitHub 链接发送给普通聊天 AI，并不会自动安装或启用功能。

## 技术栏目

技术细节、开发者接口、完整思维与学习链路、测试和评估结果，均可按兴趣单独阅读：

- [完整技术说明与开发者指南](docs/technical-overview.md)
- [认知架构与学习机制](docs/cognitive-architecture.md)
- [模型接入与实际使用](docs/usage.md)
- [2.0 详细架构、实验结果与局限](https://github.com/Gray2006/AGH-CGK/blob/v2.0.0-alpha.1/docs/nextgen-preview.md)
- [版本发布与更新记录](https://github.com/Gray2006/AGH-CGK/releases) · [变更日志](CHANGELOG.md)

CGK 是面向通用认知的实验性框架，而不是已经实现 AGI 或真实意识的模型。开放语义、自然情感表达和长期自主学习仍在持续实测与改进；外部操作应遵守用户授权和预算。

## 参与贡献

欢迎通过 [Issue](https://github.com/Gray2006/AGH-CGK/issues) 分享使用反馈、问题或建议。项目采用 [MIT 许可证](LICENSE)。

