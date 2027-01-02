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

### 认知与成长流程

```mermaid
flowchart TD
    A["你提出问题或任务"] --> B["理解目标和语境"]
    B <--> C["相关记忆 · 情感 · 已有经验"]
    B --> D["调度中心：按需选择能力"]
    D --> E["熟悉问题：直接处理"]
    D --> F["陌生问题：查阅和思考"]
    D --> G["复杂任务：多角度分析"]
    E --> H["核对结果"]
    F --> H
    G --> H
    H -->|符合要求| I["交流或完成任务"]
    H -->|证据不足| J["补充信息或澄清"]
    I --> K["记录反馈和经验"]
    K --> L["尝试改进并验证"]
    L -->|验证通过且获准| C
    L -->|未通过| M["保留原方法"]
    classDef core fill:#0D4750,stroke:#62C9BF,color:#FFFFFF,stroke-width:2px;
    classDef memory fill:#F5EBD2,stroke:#AD8B43,color:#503B17;
    class B,D,H core;
    class C,K,L memory;
```

这是 2.0 预览架构的简化工作流程。新模块需要宿主明确接入，并不表示每次对话都会执行全部步骤。

## 使用场景

### 日常交流

你曾经告诉 AI：“我喜欢用木片做书签。” 今后再问到这件事，经许可保存的记忆可以帮助它准确回忆，而不是把书签误当成书。

如果你说“我现在只想有人听我说”，它会尝试按照当下的需要回应。之后改口希望得到建议时，再调整沟通方式。

### 学习与研究

遇到陌生概念，AI 可以在授权范围内进行查阅、保存已核实的知识，并在之后遇到相关问题时使用经验。新信息与旧信息矛盾时，需要重新核对，而不是直接覆盖。

### 工作与复杂任务

一个工作流程反复失败时，AI 可以记录问题、查找可复用经验、比较改进方案，再通过独立检查决定是否采用。这样，改进不只用于一次回答，也能服务于同类任务。

[更多真实能力说明与对话示例](docs/technical-overview.md#对话体验与记忆示例)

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

