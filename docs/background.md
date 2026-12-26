# 持续学习和技能恢复

后台和对话进程共享同一用户的 SQLite 文件。后台只读指定的本地 JSONL 资料，不需要模型密钥。安装本项目后，在仓库根目录启动一个常驻进程。

```bash
mkdir -p state
python -m agh_cgk.background state/user.sqlite examples/topics.jsonl --checks examples/checks.json --interval 3600 --poll 10
```

首次运行会从 [示例资料](../examples/topics.jsonl) 中发现“星桥”，生成核查问题，核对两条来源并尝试启用技能。加上 `--once` 只处理一个到期任务并退出。按 Ctrl+C 或发送 SIGTERM 会在当前轮结束后退出。重启时沿用原数据库。修改资料后在下次复查时生效。

## 接入对话

```python
from agh_cgk.background import SkillStore
from agh_cgk.loop import CGKContext
from agh_cgk.relation import RelationLayer

store = SkillStore("state/user.sqlite")
ctx = CGKContext()  # 在实际对话中指定 llm 和预算
chat = RelationLayer(ctx, skill_store=store, learning_topics=("星桥",))
store.refresh(ctx)
print(store.status())
print([v.artifact for v in ctx.skills.relevant("星桥")])
```

- 每次普通 `converse` 开始前刷新技能。私密模式跳过刷新和任务入队。对话只会提交宿主预先允许的主题名，最多一个，不把聊天原文写入任务表。关闭 `learn_unknown` 可禁用该轮入队。
- 资料记录的 `topic` 可独立触发学习。没有 `topic` 的通用资料可通过 `store.enqueue("星桥")` 或上述对话入口触发。主题为 2 至 80 个字符，不能含英文冒号。检索时应能在正文或结论中找到相应词语。
- 每次轮询最多处理一个任务。重复任务合并，资料指纹相同则跳过。失败后指数退避，最长一天。资料文件上限 8 MiB、1 万行，使用 UTF-8，建议写好新文件后原子替换。用 `store.status()` 查看主题、状态、连续失败数、下次执行的 Unix 时间。
- 资料需有不同 URI、不同正文和一致的 claim。两个 URI 不能保证来源真正独立。来源冲突或不足时不发布新版本。移除资料不会自动删除原技能。
- [验收文件](../examples/checks.json) 要与待学习资料分开维护。指定后，要求每项结论包含该主题的所有必需片段、主题名且不超过 600 字。缺少规则时暂停该主题。字符串检查无法判断事实真伪。对于复杂业务，改用 `Worker(store, path, replay=..., contract=...)` 提供独立的回放与契约检查。未配置检查时，首版执行内置验证，后续变更停在 `pending_evaluation`。JSON 验收规则内容也参与任务指纹；即使资料未改变，规则变更后也会在该主题下次到期时复查活动版本。缺规则或活动版本不再满足新规则时暂停引用，并持久化暂停状态；旧版本保留失效标记。规则恢复后，后台须从资料重新完成核验，才能生成独立新版本。因评估失败或旧版未注明原因而暂停的技能仍需人工复核。回调函数的代码改变不纳入文件指纹，请由宿主管理其版本和复验。
- 宿主根据独立标准评估真实任务，再调用 `store.record_outcome(skill_id, version, sample_id="case-42", passed=False)`。传入生成当时实际引用的版本，过期版本会被拒绝。最近 64 个样本 ID 去重，连续三个不同样本失败时回滚，首版失败则暂停。不要把聊天文本当样本 ID。回滚后同样的失败结论不会自动重新启用。
- 使用 `with store.edit() as loop:` 执行其他短时技能写操作，正常退出时提交，异常退出时撤销。不要在事务中等待用户或网络。直接改聊天进程的内存技能会在下次刷新时丢失。

## 作为服务运行

以下示例适用于已安装 systemd 的 Linux 主机。将仓库和已安装项目的虚拟环境放在相应位置，按实际路径调整。以普通用户创建 `~/.config/systemd/user/agh-learning.service`，并提前创建仅该用户可访问的 state 目录。

```ini
[Unit]
Description=AGH-CGK local learning worker

[Service]
WorkingDirectory=%h/AGH-CGK
ExecStart=%h/AGH-CGK/.venv/bin/python -m agh_cgk.background state/user.sqlite examples/topics.jsonl --checks examples/checks.json
Restart=on-failure
RestartSec=15
UMask=0077
NoNewPrivileges=yes

[Install]
WantedBy=default.target
```

```bash
systemctl --user daemon-reload
systemctl --user enable --now agh-learning.service
systemctl --user status agh-learning.service
systemctl --user disable --now agh-learning.service
```

最后一行用于停止并禁用。无人登录时运行依赖主机用户服务的驻留配置。服务不会随库导入自动安装。

## 存储边界

每个用户使用独立、受信任的本地数据库及目录。SQLite 串行化写操作，快照和任务进度一起提交。快照包含技能正文、验证结果、版本链、暂停状态和评估窗口。恢复事件记录元数据与摘要，旧进程的完整事件日志、原始证据、问题账本、预算和聊天记录不在快照内。个人偏好另用 `persist_state` 和 `load_state`。摘要检测意外损坏，不能防止有写权限的人篡改文件。数据库未加密。定期使用 SQLite 备份接口，保留独立资料副本，监控版本历史和文件大小。

[真实模型实验与局限](model-evaluation.md)
