# cozyvtt-mcp

[![cozyvtt-mcp MCP server – quality and maintenance score on Glama](https://glama.ai/mcp/servers/yanjingzhaisun/cozyvtt-mcp/badges/card.svg)](https://glama.ai/mcp/servers/yanjingzhaisun/cozyvtt-mcp)

[English](README.md) | **中文**

[CozyVTT](https://github.com/CheekyChinchilla/CozyVTT)（自托管、开源的虚拟跑团桌）的 MCP（Model Context Protocol）桥。让 AI agent 以 **GM/DM/KP** 身份加入战役：聊天叙事、发送私密耳语、服务器公证骰、移动 token、切地图、管先攻、查询已安装规则系统并结算角色卡。

为 [Hermes Agent](https://github.com/NousResearch/hermes-agent) 打造并实测，但兼容任意 MCP 客户端（stdio 传输）。

## 升级说明

本 README 说明如何安装与使用当前版本；版本变更历史见 [CHANGELOG.md](CHANGELOG.md)。升级前请注意以下不兼容变更：

- **CozyVTT `< v1.7.0`（`v1.5.x`）**：`campaign_transfer_dm` 现调用规范路由 `PUT /api/campaigns/{id}/gm`，`chat_send` 默认 `type="GM"`。如果你的服务器仍运行 CozyVTT `v1.5.x`，请固定使用 `cozyvtt-mcp v0.6.1`。详见[不兼容变更与迁移说明](CHANGELOG.md#breaking)。
- **工具改名（0.3.0）**：`campaign_status` → `campaign_get`、`initiative_state` → `initiative_read`、`token_hp` → `token_hp_update`（不注册别名）。
- **`chat_read` 分页（0.2.0）**：使用 `limit`/`cursor` 分页（`offset` 参数已移除）。

默认加载全部工具；可选预设见[工具集](#工具集)。

## 工具集

**默认加载全部工具（`all`）。** 可选的注册期筛选会让未选工具完全不出现在 `tools/list` 中，其余工具的行为不受影响。多个预设用逗号分隔并取并集，允许重复名称，包含 `all` 时加载全部工具。命令行参数优先于 `COZYVTT_MCP_TOOLSETS` 环境变量。空值或未知名称会报错退出，并列出有效预设名称与工具数量。`--list-toolsets` 打印全部预设成员及默认项，然后成功退出，无需连接 CozyVTT。

| 预设 | 工具数 | 包含工具 |
|---|---:|---|
| `play` | 21 | `campaign_get`, `character_temp_hp_set`, `chat_read`, `chat_send`, `creature_search`, `dice_roll`, `events_poll`, `initiative_manage`, `initiative_read`, `map_create`, `map_delete`, `map_list`, `map_switch`, `session_list`, `session_manage`, `session_notes_update`, `token_add`, `token_delete`, `token_hp_update`, `token_move`, `token_place_creature` |
| `docs` | 9 | 全部 `document_*` 工具，加 `campaign_document_list` |
| `roster` | 9 | `character_list`, `character_get`, `character_create`, `character_update`, `character_validate`, `character_hitdice_spend`, `character_delete`, `game_system_list`, `game_system_definition_get` |
| `macros` | 4 | 全部 `saved_roll_*` 工具 |
| `admin` | 1 | `campaign_transfer_dm` |
| `all`（默认） | 44 | 全部工具 |

```sh
.venv/bin/python server.py --toolsets play,macros
COZYVTT_MCP_TOOLSETS=docs,roster .venv/bin/python server.py
.venv/bin/python server.py --list-toolsets
```

MCP 客户端可在服务的 `args` 中追加 `"--toolsets", "play"`，或在 `env` 中设置 `COZYVTT_MCP_TOOLSETS`。

以下数据由 `.venv/bin/python scripts/measure_tool_budget.py` 离线 stdio 实测。字节数为各工具定义的 UTF-8 JSON 大小之和，不含 JSON-RPC 外层和列表分隔符；token 数按 `bytes // 4` 估算，并非 tokenizer 实测。

| 预设 | JSON 字节数 | 估算 token | 相比全量节省 |
|---|---:|---:|---:|
| `play` | 36,579 | 9,144 | 47% |
| `docs` | 13,655 | 3,413 | 80% |
| `roster` | 12,246 | 3,061 | 82% |
| `macros` | 5,668 | 1,417 | 92% |
| `admin` | 1,319 | 329 | 98% |
| `all` | 69,467 | 17,366 | 0% |

使用 `map_create` 可基于已有图片资产创建地图；使用 `map_delete` 删除当前地图前须先调用 `map_switch` 切换。`token_delete` 移除地图上的 token；`token_hp_update` 与 `character_temp_hp_set` 接收角色 ID 以调整角色卡 HP。`character_delete` 永久删除自己拥有的角色卡。需要角色、规则系统或文档工具时可追加 `roster` 或 `docs`。

## 兼容性

| cozyvtt-mcp | CozyVTT | 说明 |
|---|---|---|
| **0.7.0** | **v1.8.2**（`eb73dd8`） | 当前主绑定基线。完整比对 `v1.5.3`→`v1.8.2` 的 `backend/docs`（161→201 个 REST 接口与 Express 201/201 一致、91→105 个 WS 事件条目）、审阅 `docs/api-changes/1.5.4.md`–`1.8.2.md` 与 `backend/src` 源码，并通过 44 工具（112 参数）离线契约测试。本版未执行 `v1.8.2` 真实战役冒烟；`v1.5.0` 仍是最后记录的真实冒烟基线。运行 CozyVTT `< v1.7.0`（`v1.5.x`）的用户必须固定使用 `cozyvtt-mcp v0.6.1`。 |
| **0.6.1** | **v1.5.3**（`1dd6bcc`） | 仅修改工具脚本的补丁：支持配置冒烟版本绑定及离线部署证据校验。Python 3.12.13 下 503 项离线测试通过，包含 v0.6.0 契约覆盖；41 个运行时工具及参数模式不变。未执行新的真实战役冒烟。 |
| **0.6.0** | **v1.5.3**（`1dd6bcc`） | 离线审查 v1.5.0→v1.5.3（REST/WS 文档及实现）：按 scope 判定文档编辑权限、守密人笔记过滤、新输入限制、保守骰子节流及 `campaign.access.revoked`。Python 3.12.13 下 456 项离线测试通过；41 个工具不变。未执行 v1.5.3 真实战役冒烟。 |
| **0.5.0** | **v1.5.0**（`b03e287`） | 最后一次真实冒烟基线。Python 3.12.13 下离线 379 项通过（89 项适配 + 62 项冒烟助手 + 228 项历史回归）；已记录的 2026-10-04 15:44 CST DM 只读 REST/被动 WS 冒烟：16/16 项通过，含清理后的退出证据及实际退出码 0。部署版本身份由操作员确认。 |
| **0.4.0** | **v1.2.2 / v1.4.0** | 双基线。工具集预设，加 `map_create`/`map_delete`/`token_delete`/`character_delete`。离线契约 228/228；`Dockerfile` 已在真实 `python:3.12-slim` rootfs 内校验并重放（空环境列出 41 工具）。未做真实战役验证。 |
| **0.3.0** | **v1.2.2 / v1.4.0** | 双基线。参数描述、MCP annotations、容器镜像。离线 176/176；镜像已构建并空环境启动（37 工具）。未做真实战役验证。 |
| **0.2.0** | **v1.2.2 / v1.4.0** | 双基线：保留原有工具；新 REST 路由在旧实例上明确降级报错。离线 176/176；v1.4.0 真实实例冒烟（读写＋Documents/Saved Rolls 往返）2026-09-17 通过。 |
| 0.1.1 | v1.2.2 | 早期 20 工具版本 |

已记录的 2026-10-04 真实 DM 冒烟（`v1.5.0`）使用 PREPARATION 状态的 `CALL_OF_CTHULHU_7E` 战役：22 次请求（1 次登录 + 21 次 GET）、1 个被动 WS 连接，仅发送 `authenticate` / `initiative.request_state`。未测试真实战役写入、并发冲突写入往返、多用户可见性或秘密骰接收者隔离。角色卡和文档检查因数量均为零而跳过；场次、Saved Roll 和自定义生物列表为空。较早版本行仅保留历史证据。

兼容表描述的是已支持的契约，不是推断的服务器版本。`campaign_get.features` 中未探测的 API 能力一律保持 `unknown`；空列表或业务 404 不能作为路由不存在的证据。完整 44 工具契约见 [SPEC v2](SPEC.md)，完整验证记录与边界见 [CHANGELOG.md](CHANGELOG.md#070---2026-12-19)。

## 功能

44 个工具（112 个参数），工具体结果统一返回 `{ok, data?, error?}`；参数模式校验由 FastMCP 处理：

- **场次/战役**：`campaign_get`（role 与 owner 分开报告；未探测能力保持 `unknown`）、`session_manage`（`start` / `pause` / `resume` / `end`）、`session_list`、`session_notes_update`、`campaign_transfer_dm`（规范 `/gm` 移交与 owner 收回）、`map_list`、`map_switch`
- **叙事与耳语**：`chat_send`（`GM` / 旧别名 `DM` / `PLAYER`、通过 `recipient_id` 发私密耳语、通过 `client_id` 做 10 分钟去重）、`chat_read`（游标分页）
- **骰子**：`dice_roll`（服务器公证出骰，支持 `d%` 与尾缀 `adv`/`dis`；`is_secret=true` 对应线上字段 `secret`，投递给掷骰者与 GM）、`events_poll`（近期缓冲事件，不是持久历史；`DICE_ROLL` 记录不出现在聊天历史中）
- **Token/地图**：`token_add`（整数尺寸 1..10，支持 `auto_place`）、`token_move`、`token_hp_update`、`character_temp_hp_set`（1..99999 不叠加临时 HP）、`token_place_creature`（支持 `auto_place`）、`token_delete`、`map_create`、`map_delete`、`creature_search`（SRD＋自定义怪库）
- **战斗**：`initiative_manage`（`add` / `remove` / `roll` / `set` / `reorder` / `start` / `next` / `end`）、`initiative_read`
- **角色**：`character_list`、`character_get`、`character_create`、`character_delete`、`character_validate`、`character_update`（规则数值由 agent 计算，桥只负责写值）
- **规则系统**：`game_system_list`（内置规则系统＋已启用的安装规则包）、`game_system_definition_get`（读取规则包完整 JSON 定义与校验和，支持 `If-None-Match` / 304）
- **文档**：`document_upload`、`document_create`、`document_list`、`campaign_document_list`、`document_read`、`document_update`、`document_share`、`document_unshare`、`document_delete`
- **Saved Rolls**：`saved_roll_list`、`saved_roll_create`、`saved_roll_update`、`saved_roll_delete`（按用户×战役私有；支持可选 `character_name` 与 `purpose`；每用户每战役上限 50 条，表达式由服务器校验）。`saved_roll_list` 返回完整宏，没有 `saved_roll_get`。
- **Hit Dice**：`character_hitdice_spend`（仅 `FIFTH_EDITION` / 旧别名 `DND_5E`；只扣一次，不骰骰子不回血）

## 系统门控

桥保持规则系统无关，但四项能力依赖特定系统语义，会按战役 `gameSystem`（懒取并缓存）在本地门控。支持的标识包括 CozyVTT 规范内置系统（`FIFTH_EDITION`、`FANTASY_D20`、`HORROR_D100`）、已安装规则系统包 ID（`^[a-z0-9-]{3,40}$`）以及旧别名（`DND_5E`、`PATHFINDER_2E`、`CALL_OF_CTHULHU_7E`、`SHADOWRUN_6E`）：

| 能力 | 放行系统 | 原因 |
|---|---|---|
| `creature_search source=srd` | `FIFTH_EDITION`（旧 `DND_5E`） | SRD 怪库由 Open5e 播种——仅包含 5e 数据 |
| `initiative_manage action=roll` | `FIFTH_EDITION`、`FANTASY_D20`、`HORROR_D100`、已安装规则包、旧 `DND_5E` / `PATHFINDER_2E` / `SHADOWRUN_6E` | 服务器按系统推导先攻（`HORROR_D100` 按 DEX 排位而不骰骰；规则包按 `table.initiative`）。旧 `CALL_OF_CTHULHU_7E` 与未设系统的 flexible 战役继续门控 |
| `character_hitdice_spend` | `FIFTH_EDITION`（旧 `DND_5E`） | 仅做本地系统门控；WS 无可靠能力探测手段，发送后永远返回 pending |
| `character_temp_hp_set` | `FIFTH_EDITION`、`FANTASY_D20`（旧 `DND_5E` / `PATHFINDER_2E`）、已安装规则包 | 临时 HP 为不叠加整值（`1..99999`）；规则包是否支持取决于上游 `table.hitPoints`，而 `HORROR_D100` 与 flexible 战役无临时 HP |

被门控的调用返回明确的 `{ok: false, error}` 说明放行系统，而不是发出一个服务器会忽略或拒绝的事件。未设 `gameSystem` 的（flexible）战役在门控工具上 fail-closed。未指定 `source` 时，非 5e、规则包及 flexible 战役只搜 `custom`；5e 战役可搜两种来源。`campaign_get().features` 报告当前战役可用的门控能力（`temp_hp`、`hitdice_spend`、`initiative_roll`、`srd_creature_library`，其余未探测键为 `unknown`）。

## 架构

```
MCP 客户端（stdio）
  └─ server.py（FastMCP、懒初始化、首次调用同步自检）
      ├─ auth.py        — rememberMe 会话 Cookie、10 分钟保活、≥180 秒冷却、429/503 Retry-After
      ├─ client.py      — REST 封装：单次 401→重登→重试、429 退避（1/2/4s，≤3）、JSON/原文/304
      ├─ ws_listener.py — Socket.IO 监听、24 类订阅事件、500 条环形缓冲、单重连工作线程
      └─ tools/         — 44 个 MCP 工具（读写、文档、战役、规则系统、工具集预设）
```

设计要点：

- **必须使用会话 Cookie**：CozyVTT 的个人 API Key（`X-API-Key`）仅支持 REST，无法用于 Socket.IO 鉴权、`/health` 或 `/gm` 移交。因此本桥统一使用邮箱/密码登录获取会话 Cookie 来驱动 REST 与 WS。
- **公证骰纪律**：骰面由服务器生成并持久化。公开结果广播给全桌；暗骰（`secret: true`）投递给掷骰者与 GM。桥只提供近期内存缓冲事件，而非持久掷骰历史查询。
- **规则在桥外**：技能检定、SAN 损失、伤害及规则包机制均由 agent/GM 计算，桥只负责公证出骰与写入状态。
- **`token_move` 与 `map_switch`**：`token_move` 走 REST PUT；服务器检查 GM/`controlledBy` 权限，桥额外拒绝旁观者。REST 与 WS `token.move` 使用相同的地图权限规则：PLAYER 必须使用战役当前地图，GM（旧 DM）可以使用本战役任意地图。REST 落库始终返回 `broadcast_confirmed: false`。`map_switch` 先 REST 落库再显式发送 WS `map.change`；WS 失败不影响已成功的 REST 结果，也绝不重放。

## 结果与更新契约

- 资源 ID 只表示一个 URL 路径段。空 ID 与 `.`/`..` 会被拒绝；其他 ID 中的分隔符会被编码，避免无效 ID 经 URL 规范化后指向另一个资源。
- 临时登录失败至少等待 180 秒，并遵守服务器更长的 `Retry-After`（包括 HTTP `429` 以及密码哈希并发受限时返回的 HTTP `503`）。登录返回 HTTP `401` 或 HTTP `403 Password Sign-In Off`（仅启用 OIDC 的实例）后，本进程会停止后续密码重试，直到修正配置或服务器设置并重启桥。
- 保活不会延长登录的绝对有效期。会话到期的 `401` 最多尝试一次恢复；策略拒绝的 `403` 保留上游错误码。桥未实现 MFA 或交互式 OIDC 登录流程。
- 请按路由要求传递整格 token 坐标、`MAP`/`TOKEN` 图片资产以及宽高不超过 500 格的地图（网格尺寸 10..500，超出可能默认回落到 50）。`token_add` 与 `token_place_creature` 支持 `auto_place=true`，由服务器自动寻找最近空格并对重名编号。骰子标签上限为 `character_name` 200 字符、`purpose` 300 字符。桥原样保留服务器的拒绝信息及返回坐标，不会静默转换输入。
- 业务 REST 响应格式无效时返回 `INVALID_RESPONSE` 和实际 HTTP 状态码。写入可能已发生，请先检查状态再决定是否重试。切换地图的 REST 响应无效时，不会继续发送 WS 广播。文档原文、条件 HTTP `304` 读取和 `/health` 连通性检查保留各自的处理方式。
- WS 写操作——`dice_roll`、`chat_send`、`token_hp_update`、`character_temp_hp_set`、`initiative_manage`、`character_hitdice_spend`——一律返回 `sent: true`、`confirmed: false`、`status: "pending"`。请用 `events_poll` 读取业务广播和 `system.error`，切勿盲目重放写操作。上游不提供关联业务 ACK。`chat_send` 支持 `recipient_id`（仅发送者与接收者可见的 `WHISPER`，其他 GM 也不可见）和 `client_id`（上游 10 分钟去重）。Hit Dice 花费、掷骰与回血是三个独立步骤，并非事务。
- `token_hp_update` 应用带符号 HP 增量（`-100000..100000`），`character_temp_hp_set` 设置不叠加临时 HP（`1..99999`）。临时 HP 吸收与是否允许负 HP 由系统规则决定（`HORROR_D100` 及配置了 `belowZero: true` 的已安装规则包允许负 HP）。
- `events_poll` 按最早未读优先返回。保存 `next_seq` 作为下次 `since`；`latest_seq` 是其兼容别名。`high_water_seq` 是缓冲高水位，不是分页游标。请检查 `gap`、`cursor_reset`、`has_more`、`connected` 和 `authenticated`。
- `character_update(character_id, data={"data": {"hp": {"current": 5}}})` 在 PUT 前递归合并卡面字段。未指定字段保留；数组/标量整体替换，`null` 为显式置空。顶层只允许 `name`、`data`、`tokenImageUrl`。每次更新在进程锁内先 GET，存在有效 `updatedAt` 时原样透传作乐观锁守卫；`409 CHARACTER_CHANGED`、`409 GAME_SYSTEM_CHANGED` 和 `503`（规则包未加载）原样返回且不重试；缺失时间戳时保留旧版无保护路径。服务器管理的 `converted`/`retired` 字段由上游保留；固定系统解析校验可能丢弃未声明字段。
- `character_create` 先建卡、查 roster、确认未入列才调用 assign。assign 失败时错误信息包含已建角色 ID：请在 UI 中分配该卡，切勿重复创建。服务器会对非 GM 过滤 GM 专属笔记（如 `HORROR_D100` 的 `data.notes` 及规则包 `gmOnly` 区块），请勿凭空补造未返回的私密字段。
- `game_system_list` 列出内置规则系统与已启用的安装规则包；`game_system_definition_get` 读取规则包完整 JSON 定义与校验和，支持 `if_none_match`（裸校验和自动加引号），HTTP `304` 返回 `{not_modified: true}`。
- `session_manage` 走 REST：`start` 新建场次，`resume` 恢复已暂停场次而不回滚休会期间的编辑，`pause`/`end` 解析 `campaign.activeSession.id`。`end` 接受 `notes`（≤2000 字，全战役可读）与 `save_state=true`。空 end notes 不会清掉旧摘要；清空请用 `session_notes_update(session_id, notes="")`。`session_list` 最多返回最近 50 个场次（含进行中场次）。
- 文档 scope 为 `USER`（个人）、`CAMPAIGN` 或 `GLOBAL`。`document_list` 过滤资产库；`campaign_document_list` 可发现共享给本战役的私人文档。直接创建/编辑 txt/md 限 900 KiB UTF-8；文件上传走实例上限（默认 50 MiB）。PDF 内容不可编辑。服务器提供 `canEdit`/`canChange` 时请参考；编辑权限取决于资产 scope 和当前成员身份。即使是管理员也无法分享他人的私有 `USER` 文档。unshare 只删一条链接（`shared: false` 表示战役原生文档）；删除会移除资产及其全部链接。
- WS 重连使用最新的、按 URL 过滤的 Cookie，并在战役认证后主动请求当前先攻状态。远程部署请使用 HTTPS。
- `chat_read` 用 `limit` + `cursor` 分页：先读最新一页，再把返回的 `pagination.nextCursor` 原样作 `cursor` 传入，`nextCursor` 为 `null` 即到底。无游标元数据的旧实例只服务最新一页，并明确报错而不会重复同一页。
- 文档原文读取保留 MIME 与 ETag。文本返回 `{mime_type, etag, content}`；PDF 原子写入 `downloads/<document_id>.pdf` 并返回 `{mime_type, etag, file_path, file_size}`。传 `etag` 作 `If-None-Match` 时，HTTP `304` 返回 `{not_modified: true}`。`downloads/` 已 gitignore，上游删除不会清掉本地副本。
- REST `401` 会使 WS 认证与战役缓存失效；失去战役成员资格会取消 WS 认证并清除缓存权限。`campaign_transfer_dm` 会清除角色和系统缓存。桥缓冲 24 类事件，包括 `campaign.gm.transferred`（及旧 `campaign.dm.transferred`）、`campaign.role.changed`（`GM`/`DM`/`PLAYER`/`SPECTATOR`）、`campaign.settings.updated`、`gameSystem.changed`、`map.deleted`、`character.updated`、`roster.updated`、`dice.historyCleared`、`map:settings:updated`、`token:appeared`、`token:disappeared` 及 `campaign.access.revoked`（全部 5 种原因：`removed`、`left`、`campaign-deleted`、`signed-out`、`not-member`）。撤销事件同时记录 `system.error`；仅 `signed-out` 会触发受冷却和登录拒绝约束的凭据刷新。
- `character_validate` 上游支持校验固定系统、flexible 和已加载规则包的角色卡，但桥始终附带 `validation_reliable: false`，因为运行中的服务器版本未经校验。
- `initiative_read(refresh=true)` 主动拉取最新状态，超时报告未知；请使用服务器返回的 token 坐标，因为服务器可能将占位钳制在地图边界内。
- 路由缺失型 404（上游原文恰好是 `The requested resource does not exist`）返回「当前 CozyVTT 实例未提供此功能；请升级到支持该功能的版本后重试。」；其他 404 返回「资源不存在或当前账号无权访问（HTTP 404）：<上游 message>」。错误 `data` 保留状态码与上游细节。向旧上传路由传 `DOCUMENT` 类型可能返回 400，桥会原样返回而不重试。

## 环境要求

- Python ≥ 3.11
- 一个开启了密码登录的 CozyVTT v1.8.2 实例（当前默认基线；CozyVTT `v1.5.x` 需使用 `cozyvtt-mcp v0.6.1`；参见[兼容性](#兼容性)），以及你的账号在目标战役中拥有各工具所需权限
- [uv](https://docs.astral.sh/uv/)（推荐）或 pip

## 安装

```bash
git clone https://github.com/yanjingzhaisun/cozyvtt-mcp.git
cd cozyvtt-mcp
uv sync   # 或: python -m venv .venv && .venv/bin/pip install fastmcp requests "python-socketio[client]" websocket-client
```

### Docker（stdio）

```bash
docker build -t cozyvtt-mcp:0.7.0 .
docker run --rm -i --env-file /path/to/cozyvtt.env cozyvtt-mcp:0.7.0
```

使用 `-i` 保持标准输入打开；MCP 通过 stdin/stdout 通信，不需要开放网络端口或 TTY。镜像仅从 `uv.lock` 安装经过哈希校验的运行时 wheel（包括 `fastmcp`、`requests`、`python-socketio[client]` 与 `websocket-client`），不执行可编辑安装或重新解析依赖。凭据在运行时传入。即使未设置任何 `COZYVTT_*` 环境变量，`initialize` 与 `tools/list` 仍可正常工作，只有调用业务工具时才会初始化认证。需要调用 `document_upload` 时请将待上传文件挂载进容器并传入容器内路径；如需在容器删除后保留下载的二进制文件，请挂载 `/app/downloads`。

wheel 地址来自锁文件中的直链及 `sha256` 校验和，因此只需配置拉取这些文件的镜像主机。默认使用官方 CDN；中国大陆构建者可改用字节完全一致的国内镜像（哈希校验保持不变）：

```bash
docker build --build-arg WHEEL_BASE=https://mirrors.aliyun.com/pypi/packages -t cozyvtt-mcp:0.7.0 .
```

运行 `scripts/docker_requirements.py --wheel-base ""` 可保留锁文件中的原始链接。

## 配置

环境变量（仓库不含任何密钥；由于 CozyVTT 个人 API Key 仅支持 REST，会话 Cookie 登录必须提供邮箱与密码）：

| 变量 | 示例 | 说明 |
|---|---|---|
| `COZYVTT_URL` | `http://localhost:8899` | 实例地址 |
| `COZYVTT_EMAIL` | `gm@example.local` | GM/DM 账号 |
| `COZYVTT_PASSWORD` | — | GM/DM 密码 |
| `COZYVTT_CAMPAIGN_ID` | `uuid` | 目标战役 |

### Hermes Agent（`config.yaml`）

```yaml
mcp_servers:
  cozyvtt:
    command: /path/to/cozyvtt-mcp/.venv/bin/python
    args: [/path/to/cozyvtt-mcp/server.py]
    env:
      COZYVTT_URL: "http://localhost:8899"
      COZYVTT_EMAIL: "gm@example.local"
      COZYVTT_PASSWORD: "<secret>"
      COZYVTT_CAMPAIGN_ID: "<campaign-uuid>"
```

注册后需重启 Hermes（MCP server 不热加载）。

### 通用 MCP 客户端

任意支持 stdio 的客户端：command 填 venv 的 python，args 填 `server.py`，env 同上。

## 测试

```bash
.venv/bin/python -m pytest -q
```

带防护的冒烟助手保留原文件名 `scripts/smoke_v150.py`，支持明确指定上游版本绑定。`--deployed-version` 默认为 `v1.8.2`；`--deployed-revision` 默认为 `eb73dd8af1634365577eb0cff098fa28a2ea32f1`，必须是完整的 40 位十六进制修订号。助手接受 `GM`/`DM`/`PLAYER`/`SPECTATOR`、`HORROR_D100`/`CALL_OF_CTHULHU_7E` 与 `GET /api/game-systems`。非空版本号和修订号必须与 `--deployment-evidence` 所指定 JSON 文件中的 `cozyvtt_version`、`source_revision` 完全一致；报告也会记录这两个值。测试旧版或其他修订时，同时指定两个参数并提供匹配的证据。

在仓库外创建以下结构的证据文件，将 `evidence` 替换为操作员实际核实部署身份的记录，禁止包含凭据：

```json
{
  "cozyvtt_version": "v1.8.2",
  "source_revision": "eb73dd8af1634365577eb0cff098fa28a2ea32f1",
  "evidence": "替换为操作员实际核实部署身份的记录"
}
```

真实运行前先离线检查版本绑定：

```bash
COZYVTT_SMOKE=1 .venv/bin/python scripts/smoke_v150.py \
  --dry-run --allow-login \
  --deployed-version v1.8.2 \
  --deployed-revision eb73dd8af1634365577eb0cff098fa28a2ea32f1 \
  --deployment-evidence /path/to/deployment-evidence.json \
  --report /path/to/smoke-dry-run.json
```

`--dry-run` 校验证据时不读取凭据、不初始化桥、不访问网络。报告明确标记为演练，不证明真实兼容性。此模式仍需 `COZYVTT_SMOKE=1`、明确选择 `--cookie-file` 或 `--allow-login`、证据文件及报告路径。

获得真实实例只读冒烟授权后，按[配置](#配置)一节设置 `COZYVTT_URL`、`COZYVTT_CAMPAIGN_ID`、`COZYVTT_EMAIL`、`COZYVTT_PASSWORD` 环境变量，再执行：

```bash
COZYVTT_SMOKE=1 .venv/bin/python scripts/smoke_v150.py \
  --allow-login \
  --deployed-version v1.8.2 \
  --deployed-revision eb73dd8af1634365577eb0cff098fa28a2ea32f1 \
  --deployment-evidence /path/to/deployment-evidence.json \
  --report /path/to/smoke-report.json
```

也可将 `--allow-login` 换成 `--cookie-file /path/to/session-cookie.txt`：文件必须位于仓库外且权限为 `0600`；助手没有默认凭据路径。仅在被动 WS 观察也获授权时加 `--ws`。HTTP/WS 白名单、单次登录/连接限制、只读状态比较及清理检查均保留。部署身份由操作员确认；`/health` 不负责发现服务器版本。

（`scripts/smoke_write.py` 会写聊天、一颗公骰和一颗暗骰——只在一次性测试战役里手动跑。它校验发送者与唯一 purpose；要证明玩家收不到暗骰，还需一个独立的玩家连接。）

离线测试屏蔽 TCP，包含真实 FastMCP 内存与 stdio 检查，不需要战役凭据。尚未针对 CozyVTT `v1.8.2` 运行真实实例冒烟；2026-10-04 对经确认的 `v1.5.0` 实例完成的认证只读 REST 与被动 WS 冒烟仍是最后记录的真实验证，`v1.4.0` 读写证据仍为历史记录。

## 排障

- **日志**：`logs/cozyvtt-mcp.log`（auth 事件、WS 状态、工具调用；绝不含密码）
- **登录返回 401 / 403 / 503**：CozyVTT 限制每 IP 每 15 分钟最多 5 次失败登录、每账号每小时最多 10 次失败登录，密码哈希并发饱和时可能返回带 `Retry-After` 的 `503`。桥在各次调用间强制至少 180 秒冷却（并遵循更长的 `Retry-After`）。登录返回 `401` 或 `403 Password Sign-In Off`（仅启用 OIDC 的实例）后会停止重试，需修正凭据或服务器设置并重启桥。
- **`events_poll` 为空**：可能只是没有新事件。检查 `connected`、`authenticated`、`last_error`、`connection_error`；单一 WS 工作线程会重连断开或被拒的连接。临时初始化失败在 180 秒冷却过后可不重启重试。
- **`HORROR_D100` / CoC7e 先攻不骰骰**：上游规则行为——`HORROR_D100` 按 DEX 直接排位而不产生骰子，旧 `CALL_OF_CTHULHU_7E` 在本地被门控。

## 许可证

MIT（见 [LICENSE](LICENSE)）。CozyVTT 本体为 AGPLv3——本项目是独立的 API 客户端，不含 CozyVTT 代码。

## 链接

- CozyVTT 上游：https://github.com/CheekyChinchilla/CozyVTT
- AI 集成讨论：https://github.com/CheekyChinchilla/CozyVTT/issues/32
- 版本历史与不兼容对照：[CHANGELOG.md](CHANGELOG.md)
- Releases：https://github.com/yanjingzhaisun/cozyvtt-mcp/releases
- 工具定义准确度审计（措辞修正与边界）：[ForAI/TDQS_Quality_Report.md](ForAI/TDQS_Quality_Report.md)

## 生态

- [dnd5e-rules](https://github.com/yanjingzhaisun/dnd5e-rules)——确定性 D&D 5e 规则结算（纯函数，SRD 5.1 数据 CC-BY-4.0）。与本桥配套的规则层：服务器出骰面，桥负责传输，这个库算数，agent 负责叙事。
