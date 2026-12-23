# AGH-CGK 项目记忆

- 仓库：https://github.com/Gray2006/AGH-CGK（独立 public，不是 fork）
- 契约：Gray2006/AGH#1 已合并，`GOVERNANCE_CONTRACT.md` 在主库 main；版本 `agh-governance-contract/1.0`
- 依赖锁定：`agh-gestalt @ git+https://github.com/Gray2006/AGH.git@36ec0da031c5819fe207cd9bfa8265a99c68868d`（v5.14.0 tag）
- 结构：src/agh_cgk/{events,ledger_adapter,questions,retrieval,memory,reasoning,skills,leases,governance,global_ledger,user_relation,distill,adapters}, loop.py, relation.py, audit_bridge.py
- 测试：129 项（unit/contract/replay/tamper/budget/governance/e2e_mock），零真实 Token；CI（3.12/3.13 + Windows）全绿
- 关键约束：所有 AGH import 只在 adapters/agh_adapter.py；预算 purpose 编码在 owner 字符串；分用途上限冻结，不自动追加；T2 需 human/formal；事件签名 HMAC（AGH KeyRing）
- 踩坑记录：
  - AGH 内部随机 lease_id 会让重放摘要漂移 → 事件里用确定性 public_id
  - GovernanceMachine 只在 transition 时查 frozen 层，不能每次 decide 重置为 frozen=None（要先保存再重建）
  - EvidenceSigner 验签不能每次新 EnvelopeVerifier（防重放窗口），改成无状态验签 + EvidenceLedger 防重复 id
  - AGH 3.8.0 已安装版与本地 5.14.0 公开面文件逐字节一致，CI 用 git commit 锁定
  - 真实测试切到 pip 安装 v5.14.0 后 AGH 版本断言不要写死 major
- 已知限制：HMAC 共享密钥；本地哈希链不防整份日志截断；AGH 主库 main 既有 CI 失败（gen_v3.py E501，非本次引入）；QQ/LLM/检索为 mock