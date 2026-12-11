# fingerprint-ledger · 作者风格指纹外部账本

## 用途

在 GitHub 服务端为每章的 `prepare` / `seal` 事件签发 attestation（run id + 服务端时间戳 + commit sha + 事件哈希），使流程证据不由写手本地单方生成。

## 安全边界（必须同时了解）

1. **只存哈希，不存原文**：本仓库仅存事件 JSON、内容与指纹的 SHA1、配方名称；不存正文、不存作者指纹原文。公开仓库无内容泄露风险。
2. **能证明**：事件何时被推送到服务端、此后未被改写（commit sha + 服务端时间戳 + 受保护分支）。
3. **证明不了**：本地"动笔时刻"。写手可先写好正文、再分两次 push 补流程；GitHub 只记录 push 时刻，无法排除这种蓄意重放。
4. **权限已分离（2026-12-10 实测）**：写入只走 fine-grained token，仅授权本仓库，权限实测为 Contents + Workflows 双 write（推送 `.github/workflows/*.yml` 需双权限，只给 Contents 时 403）；未给 Administration/Actions/Issues/PR。token 无 ruleset 绕过权限且 bypass_actors=[]，ruleset 对它仍生效。GitHub App 连接器无写权限（403 实测），不用于写入。
5. 文风是否像作者不在本账本范围内，由人判定。

## 目录

- `genre-map.json`：题材 → 指纹 SHA1 唯一映射（机器可读，与本地注册表同源）
- `.github/workflows/attest.yml`：服务端签发 workflow（push 时触发，只读校验 + artifact 上传，不写回分支）
- `scripts/attest_events.py`：逐章事件校验器（题材匹配、事件哈希、prepare<seal 服务端时间）
- `books/<书名>/events/chNNN.json`：每章事件（prepare / seal 两条）
- 服务端签发物 = GitHub Actions run 页面本身（run id / 服务端时间戳 / commit sha） + run 日志中的 `::notice::FP_ATTEST` 行 + artifact `attestation.json`。**不写回受保护分支**（避免 GITHUB_TOKEN 与 ruleset 冲突）。用户验收时打开 Actions 页面核对，不经写手。
