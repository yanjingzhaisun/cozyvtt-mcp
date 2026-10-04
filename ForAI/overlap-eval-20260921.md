---
KEYWORD_EN: CozyVTT,MCP,TDQS,Disambiguation,EvidenceReview,ToolCount,Completeness
KEYWORD_CN: 虚拟桌面,工具消歧,证据评审,工具数量,完整性,处置提案
---

# TDQS 重叠工具对证据评审（2026-09-21）

**结论：保留全部现有工具及名字；两对属表观重叠，一对属命名误导，一对有真实能力交集。优先补 HP 与 token 创建的选择边界；Tool Count 申请按锚点复核；另立 `map_get` 功能提案补上 token 检视缺口。** 所有工具改动均为 proposal，本轮没有实施。

评审基线：工作树 HEAD `920a8d9`，v0.4.0、41 工具；评分取用户提供的 2026-09-20T17:55 重扫结果：D/N/T/C = 3/4/1/4，coherence=3.0，overall=4.1，全部工具 A，最低分 4.4。历史 [TDQS_Quality_Report.md](TDQS_Quality_Report.md) 不替代本轮评分。本文中文和指定文件名遵从本次任务要求。

证据约定：桥接代码路径相对仓库根目录；`U/` **完整展开为** Hermes 数据目录下的 `cache/CozyVTT-v1.4.0/backend/src/`，所有 U 引用均是该 v1.4.0 只读快照。本文是源码评审，没有连接实际战役，也没有验证旧版服务器行为。评分规范链接为 [TDQS 1.2 specification](https://tdqs.dev/spec)；本次在线打开失败，规范引文与评分原话按用户提供的已核实材料引用，不能说成独立在线复核成功。shadow candidate pairs 只是结构候选，不等于语义重复已经成立。

## 1. 逐对裁定与处置候选

### 1.1 逐对裁定表

| 工具对 | 真实差异与证据 | 裁定 | 推荐处置 |
|---|---|---|---|
| `document_list` / `campaign_document_list` | 前者 REST `GET /api/assets?type=DOCUMENT`：按资产 scope（含 USER/CAMPAIGN/GLOBAL）、search、page/limit 查询；USER 管理员请求加 uploadedBy。后者 REST `GET /api/campaigns/{id}/documents`：配置战役原生文档与显式共享链接的合并集合，无过滤参数。前者要求登录并按资产/战役访问规则过滤，后者要求战役成员；不是 DM 专用。桥接：`tools/document_tools.py:184–248`；上游：`U/routes/assets.ts:129–233`、`U/routes/campaigns.ts:1813–1867`。 | **表观重叠（描述已足够，属评分方误判）**。资产库与战役集合是不同查询域，即便 CAMPAIGN 原生资产会同时出现，也不使两条查询等价。 | 保留两工具、现有 schema 和 annotations；提交域差异证据即可。可选采纳 §2.1–2.2 `[需改码]` 的首段强化，降低扫读误判；不是功能修复。 |
| `document_share` / `document_unshare` | REST `POST /api/campaigns/{id}/documents {assetId}` 建链接；REST `DELETE /api/campaigns/{id}/documents/{document_id}` 撤链接。均 DM；share 另验资产可读性和分享权，unshare 不删除资产。桥接：`tools/document_tools.py:332–377`；上游：`U/routes/campaigns.ts:1885–1952`。 | **表观重叠（描述已足够，属评分方误判）**。同一资源的逆操作有明确不同后置状态，不是两个相同动作。 | 原样保留；不合并、不再堆叠描述。现有首句、删除边界与重试约束已足够：`tools/document_tools.py:345–350,369–373`。 |
| `token_hp_update` / `character_update`（HP） | 前者 WS `character.hp.update {characterId,delta}`，对战役已分配角色作有符号增量，受上游系统 HP 规则约束；仅返回 pending。后者 REST `PUT /api/characters/{character_id}`，sheet data 更新先 GET 后递归合并，标量为绝对值；顶层只允许 name/data/tokenImageUrl。桥接：`tools/write_tools.py:301–328,437–478`。权限均涉及 owner/DM，但 WS 还查当前 socket 战役的 roster 归属；REST 按角色 owner 或角色所属战役 DM 判断，owner 不必依赖当前 socket 战役。上游：`U/websocket/handlers/characters.ts:37–121`、`U/routes/characters.ts:468–535`。 | **命名误导（名字与实际对象不符）**。`token_` 暗示地图 token，但入参和落点实际是 character sheet；不能仅以通道不同就说它们没有 HP 能力交集。 | 选 H1：保留名字，在两个 docstring 的前段给出“损失/恢复多少”与“设为多少”的明确路由，直接解释兼容名字。§2.3–2.4 `[需改码]`。 |
| `token_add` / `token_place_creature` | 前者直接 REST POST 手工规格，可定尺寸、layer、visibility、controller、character link；后者 GET `/api/campaigns/{id}/creatures/{creature_id}` 取模板后 POST **同一** `/api/campaigns/{id}/maps/{map_id}/tokens`，只复制 name/image，固定 1×1、token 层、visible=true，无角色链接。两条创建最终均受 `campaignDM` 限制。桥接：`tools/write_tools.py:221–246,573–596`；上游：`U/routes/maps.ts:848`。 | **真重叠（会误导选型）**，限于默认可见 1×1 的创建子集；不是两工具整体等价。模板信息已知时 token_add 能构造相同创建载荷；现有互指说明了能力，却没有明确交集中的优先路径。 | 选 P1：保留专用快捷入口和手工入口，用“只有模板 ID 且接受固定默认值”对“已知名称图片或需自定义”的输入/意图规则消歧，提醒一次放置只调用一个创建工具。§2.5–2.6 `[需改码]`。 |

文档列表的范围必须说完整：`document_list` **也包含 CAMPAIGN scope**，不能简化成“只查个人/全局”。反过来，`campaign_document_list` 也不是“用户能读取的全平台文档全集”：上游只合并本战役的链接与原生 CAMPAIGN 文档，并不自动列出全部 GLOBAL 文档（`U/routes/campaigns.ts:1831–1864`）。两边 docstring 已分别写出 asset filters 与 native/shared（`tools/document_tools.py:214–218,241–244`）；评分方将其列为混淆项，并没有给出新的不可区分输入案例。

**背景事实的一处修正：** 当前 `document_share` annotations 为 readOnly=false / destructive=false / **idempotent=false** / openWorld=true（`tools/document_tools.py:332–335`）；`document_unshare` 为 false / true / **true** / true（`:356–359`），并非两者 idempotent 都为 true。v1.4.0 share 路由确实以 `upsert(update:{})` 使重复链接不增加记录（`U/routes/campaigns.ts:1922–1929`），但这不等于当前跨版本工具契约已承诺幂等；本轮不改 annotations。合并还会丢失 destructive 和 idempotent 的逐动作区分。

### 1.2 HP 对：三个候选

下表方向指预期，**不是重扫保证**。D=Disambiguation，T=Tool Count，C=Completeness，Q=工具质量聚合分。只改善个别描述未必改变离散单项分；Parameters 的 100% 覆盖 baseline=3 也不会因多写一句话自然升分（本轮评分事实）。

| 候选 | 改什么、改动面与代价 | 风险与四项预期 |
|---|---|---|
| **H1，推荐 `[需改码]`** | 只替换 `tools/write_tools.py` 中两工具 docstring 的开头，见 §2.3–2.4；工具名、参数、schema 结构、annotations、实现不变。低代价：2 处公开工具描述复核；后续实施时检查导出的工具描述。 | D **升或不动**：把实际对象、增量/绝对、示例提到最前。T **不动**（41）；C **不动**（无新增能力）；Q **不动为基准、可能升**（明确意图/限制，不能承诺 Parameters 升分）。名字误导仍存在，不能保证 D=5。 |
| H2 `[需改码]` | 在 H1 之外强化 `token_hp_update.character_id`、`delta` 和 `character_update.data` 的 Field.description：强调 shared sheet ID、delta=-3 与绝对 current=5；不重命名参数。涉及 MCP inputSchema 的描述元数据，2 工具、3 参数，代价中低。 | D **升或不动**；T/C **不动**；Q **不动为基准、可能升**。现参数描述已说明 ID 与 signed delta（`tools/write_tools.py:304–311,445–446`），收益小、描述重复可能降低可读性；不纳入首轮推荐。 |
| H3，文档方案 | 仅在后续 SPEC/调用指南增加“扣 3 HP→token_hp_update(delta=-3)；设为 5→character_update(绝对字段)”选型例子，不改工具定义。低代价；维护 1 处示例。 | D **不动为基准**：没有证据表明仅仓库说明会进入 coherence 工具定义评分输入；T/C/Q **不动**。能帮助读指南的客户端，不能替代 H1。 |

不提供合并或改名作为可执行候选：用户底线禁止；把 HP 动作塞入通用 patch 还会模糊 WS pending 与 REST 持久化、系统规则与绝对写值的边界（`tools/write_tools.py:315–328,450–478`）。参数 `character_id` 本来已命名正确，改成别的名字没有事实收益且会破坏具名调用。

### 1.3 token 创建对：三个候选

| 候选 | 改什么、改动面与代价 | 风险与四项预期 |
|---|---|---|
| **P1，推荐 `[需改码]`** | 只替换 `tools/write_tools.py` 两个 docstring 的前段，见 §2.5–2.6。低代价：2 处描述，保留两者原返回契约与 annotations。 | D **升或不动**：给交集确定的优先路由，降低双重创建风险；结构 shadow pair 仍可能存在。T/C **不动**；Q **不动为基准、可能升**：选择条件更具体。 |
| P2 `[需改码]` | 在 P1 之外强化 `token_place_creature.creature_id` 及 `token_add.name/image_url` 的 Field.description，写入“模板 ID 快捷入口/显式值入口”提示；不重命名参数、不改必填性。3 处 schema 描述元数据，代价中低。 | D **升或不动**；T/C **不动**；Q **不动为基准、可能升**。现描述已有模板图像与手工名称/图像定义（`tools/write_tools.py:165–174,551–554`），重复收益不确定，schema baseline 不因字数自动涨分；不优先。 |
| P3，文档方案 | 后续在调用指南给三个静态选型例：模板 ID+默认值→place；有名称/图片→add；需 character link/隐藏/尺寸→add。保留“均只建 token”的声明。低代价，不动 MCP 定义。 | D **不动为基准**（同 H3 的评分输入限制）；T/C/Q **不动**。适合作为 P1 的说明材料，不能消除评分输入中的 shadow pair。 |

真实交集仍然存在，但快捷入口有独立价值：从模板 ID 自动解引用名称/图片，调用方不必先准备手工字段（`tools/write_tools.py:583–595`）。不能为消除候选对而删除该入口、将 CRUD 改成 action 多路复用、改名，或把模板放置扩成另一套万能创建器。两者也不能被描述为“相同返回”：`token_add` 增加 persisted/broadcast_confirmed（`:245–246`），place 返回上游数据（`:596`）。P1 保留该差异。

## 2. “改描述”方案：可直接评审的英文 before → after

以下全部为 **`[需改码]` proposal**，目前只存在本文。更改 docstring 会改变公开 MCP description，虽然不改执行逻辑，也不能称为“已经修复”。每段只替换所列连续原文，**其后约束、幂等、返回/错误契约全部保留**。推荐必选 4 处（§2.3–2.6），可选强化 2 处（§2.1–2.2）；share/unshare 与 saved rolls 无需再改。引用文本保持现有源码措辞与换行，省略 Python 引号和统一缩进。

### 2.1 `document_list`：可选，资产域前置

来源：`tools/document_tools.py:214–218`；语义证据：`U/routes/assets.ts:152–204`、`U/routes/campaigns.ts:1831–1864`。

**Before**

```text
List document assets with scope, search, and page filters.
Use campaign_document_list to discover personal documents shared into this campaign;
use document_read for content. Read-only; upstream filters by access. USER restricts
to personal assets (including an explicit current-user filter for admins); null scope
leaves filtering to upstream. Repeated listing does not consume or modify assets.
```

**After**

```text
Search the document asset library by scope, text, and page.
Use campaign_document_list for this campaign's native documents and explicit shared
links; use document_read for content. scope=CAMPAIGN filters asset ownership scope,
not share links, so it does not include personal assets merely shared into the campaign.
Read-only; upstream filters by access. USER restricts to personal assets (including
an explicit current-user filter for admins); null scope leaves filtering to upstream.
Repeated listing does not consume or modify assets.
```

方向：D 升或不动；T/C 不动；Q 不动为基准、可能升。只是把已存在的区别更显眼地展开，不能把它记作新增功能或必然修复评分。

### 2.2 `campaign_document_list`：可选，给出 scope=CAMPAIGN 不等价原因

来源：`tools/document_tools.py:241–244`；语义证据：`U/routes/campaigns.ts:1831–1867`。

**Before**

```text
List native and shared documents visible in the configured campaign.
Use document_list for asset-library filters and document_read for content.
Read-only for members. shared=false identifies a native document without a separate
link to revoke; document_unshare cannot remove that source of access.
```

**After**

```text
List the configured campaign's native documents and explicitly shared documents.
Use document_list to search or paginate the asset library; use document_read for content.
This member-only, read-only list combines native CAMPAIGN documents with share links,
including personal assets shared into this campaign. document_list(scope=CAMPAIGN)
does not enumerate those personal share links. This tool takes no search or page filters.
shared=false identifies a native document without a separate link to revoke;
document_unshare cannot remove that source of access.
```

方向与 §2.1 相同。避免声称“所有 GLOBAL 可读文档”也出现在这个集合。

### 2.3 `token_hp_update`：必选，保留兼容名、明确角色对象和增量

来源：`tools/write_tools.py:315–319`；语义证据：同文件 `:327`、`U/websocket/handlers/characters.ts:61–121`。不宣称 WS 增量是跨客户端原子事务；上游仍是 read-modify-write。

**Before**

```text
Apply a signed HP delta to a character sheet through WS, not to a token ID.
Use character_get to inspect HP or character_update for an absolute sheet patch.
Upstream requires character ownership or DM authority and campaign assignment;
its system-specific HP rules determine the result. Positive delta heals, negative
delta damages. Repeating applies the delta again and is not idempotent.
```

**After**

```text
Apply a signed HP change to a campaign-assigned character sheet through WS.
Use this tool for "lose 3 HP" (delta=-3); use character_update for "set HP to 5"
or other absolute sheet edits. Use character_get to inspect the character's HP first.
The token_hp_update name is retained for compatibility: character_id identifies a
character sheet, not a map token, and this operation changes that sheet's HP.
Upstream requires character ownership or DM authority and campaign assignment;
its system-specific HP rules determine the result. Positive delta heals, negative
delta damages. Repeating applies the delta again and is not idempotent.
```

原 `Returns sent:true,confirmed:false,status:"pending"` 与 events_poll/禁止盲重试段（`:320–324`）必须保留。这里的“lose 3”是请求意图，不承诺穿透 HP 上下界；系统规则约束仍紧随其后。

### 2.4 `character_update`：必选，绝对值与 WS 增量对照

来源：`tools/write_tools.py:450–452`；语义证据：同文件 `:461–478`、`U/routes/characters.ts:502–535`。

**Before**

```text
Patch an existing sheet while preserving unspecified fields (owner or campaign DM).
Use character_get first; use token_hp_update for a signed HP change and character_create
for a new sheet. data is a request-field object, e.g. {"data":{"hp":{"current":5}}}.
```

**After**

```text
Set absolute field values on an existing character sheet through REST while preserving unspecified fields (owner or campaign DM).
Use character_get first; use token_hp_update for a signed HP change such as "lose 3 HP",
and character_create for a new sheet. For "set HP to 5", supply the absolute value at
the HP path used by that sheet's game system; this tool does not accept an HP delta.
data is a request-field object, e.g. {"data":{"hp":{"current":5}}} for a sheet using hp.current.
```

原递归合并、arrays/scalars/null、系统、并发与非幂等/错误段（`:453–460`）保留。不能把示例 `hp.current` 当成所有系统通用路径：CoC7e 上游使用 `derivedStats.hp`（`U/websocket/handlers/characters.ts:102–110`）。

### 2.5 `token_add`：必选，明确显式值与自定义入口

来源：`tools/write_tools.py:221–226`；语义证据：同文件 `:235–245,590–596`。

**Before**

```text
Create a manually configured token on a campaign map (DM only).
Use token_place_creature for a library template's name/image, token_move for an
existing token, and character_create when a new sheet is needed. This creates only
a token; character_id optionally links an existing sheet. Position uses map units;
upstream checks map bounds and layer. Width/height are integer sizes in 1..10.
visible and controlled_by govern display/control subject to server permissions.
```

**After**

```text
Create a campaign-map token from explicit name/image values and optional custom settings (DM only).
Use token_place_creature when starting from a library template ID and accepting its
fixed visible 1x1 token-layer defaults with no character link. Use this tool when you
already have name/image values or need custom size, layer, visibility, controller,
or a character link. Choose one creation tool per intended token; calling both creates two.
Use token_move for an existing token and character_create when a new sheet is needed.
This creates only a token; character_id optionally links an existing sheet.
Position uses map units; upstream checks map bounds and layer. Width/height are integer
sizes in 1..10. visible and controlled_by govern display/control subject to server permissions.
```

原 REST persisted/broadcast_confirmed、重复创建、返回契约段（`:227–231`）保留；不暗示手工入口不能使用从模板获得的名称与图片。

### 2.6 `token_place_creature`：必选，明确模板快捷路径的固定边界

来源：`tools/write_tools.py:573–576`；语义证据：同文件 `:583–596`。

**Before**

```text
Create a visible 1x1 token from a library template's name and image (DM only).
Use creature_search to obtain a template ID; use token_add for custom size, layer,
controller, visibility, or a character link. This reads the template and copies
only name/image into a token: it does not create a sheet or copy creature stats.
```

**After**

```text
Create one visible 1x1 token on the token layer by resolving a library template ID (DM only).
Use creature_search to obtain a template ID. Choose this shortcut when you have that ID
and accept its fixed placement defaults; use token_add when you already have name/image
values or need custom size, layer, controller, visibility, or a character link.
Choose one creation tool per intended token; calling both creates two.
This reads the template and copies only name/image into a new token, with no character
link. It does not create a sheet or copy creature stats.
```

原缺图失败、坐标约束、重复创建、无广播回执与返回/错误段（`:577–581`）保留。这里不承诺模板数值或怪物能力已变成可操作角色。

## 3. Tool Count：可做复核，不可承诺工程性提分

**结论：有正当可做的动作——准备证据申请评分复核/同版本重扫；在保留 41 工具的底线下，没有可保证 1→2 的工程改动。** 本轮仅形成复核材料，不联系评分方、不触发重扫。

用户提供的 [TDQS 1.2](https://tdqs.dev/spec) Tool Count 原文：

> 5=well-scoped, each tool earns its place (typically 3-15 tools). 4=slightly over or under but reasonable. 3=borderline (1-2 tools feels thin, 16-25 feels heavy). 2=too many (26+) or too few (1). 1=extreme mismatch (50+ tools, or a single trivial tool).

41 落在 26+ 而低于 50。**若评分理由仅是数量，那么 1 分相对上述锚点明显偏严，按锚点复核为 2 有依据。** 但 “extreme mismatch” 是定性判断，括号示例不能被虚构为强制算法边界；我们没有评分方 Tool Count 的完整理由和完整 shadow 列表，不能断言引擎 bug，也不能保证复核一定更正。

当前能证明的结构情况是：文档对不是重复、share/unshare 是逆操作、HP 有操作语义区别；token 创建存在一个子集交集，但模板解引用保留了输入路径价值（§1 的逐行证据）。这能反驳“点名这些对就证明工具集极端失配”，不能冒充对 41 工具所有组合的全面无冗余证明。`SPEC.md:95–141` 的工具清单也显示覆盖多个战役子域；这比“全部 CRUD 都该合为一个 action 工具”更有领域依据。

可执行复核材料：附本报告 §1 的端点/权限/语义对照、当前 41 个名字及 annotations 的定义快照、上述 26+/50+ 锚点、原评分的版本与时间；请求解释为何 41 判为 extreme mismatch，并区分结构候选与实际语义重复。若后续获准实施 §2，再提交同评分版本的一次前后对照，不把 LLM 波动当作可靠因果。**预计 T 升或不动，D/Q/C 不能仅凭复核承诺变化；T+1 对 overall 仅贡献 0.3×1/4=0.075。**

不可做：合并 CRUD、删功能、隐藏工具以降低扫描计数、加别名后只给评分方看子集、拆出实际仍需一起使用的伪服务。前两项直接违反底线，其余不能在相同真实功能面上证明“每工具有必要”；还会造成评分面与客户端面不一致。即使删除一个快捷入口到 40，也仍在同一 26+ 档，既违约又没有数字跨档收益。

Naming 保持 4 为测算基准：原评语把 `character_get` 称为 verb_noun，字面顺序实际是 resource/action；这是评语精确性问题，不是改名授权。仅靠说明不能保证 `campaign_document_list`/`token_place_creature` 的命名异议消失（`SPEC.md:114,119,124`）。

## 4. Completeness：推荐另立 `map_get` 提案，不加 saved_roll_get

### 4.1 单地图返回体已核实含 tokens

| 证据 | 可成立的结论 |
|---|---|
| `tools/read_tools.py:163–170` → `GET /api/campaigns/{id}/maps`；`U/routes/maps.ts:185–203` 显式 select 无 tokens | 当前 map_list 只列地图元信息，不能从该结果检视 token。不能把名称里的 list 解释成已经具备 token 列表。 |
| `U/routes/maps.ts:484–507`：`GET /api/campaigns/:campaignId/maps/:id`，findUnique 无 select，校验地图属于路径战役；`:509–538` 查成员、调用 filterMapData 并返回 `{map:responseMap, spiritVisible}` | 单地图端点提供完整地图数据的过滤结果，而不是返回地图列表的同一投影。 |
| `U/utils/spirit-layer.ts:357–400`：返回 `{...mapData,tokens:filteredTokens,...}`；`:198–229` 角色/layer/visible 过滤；`:374–385` 非 DM 的动态光照过滤 | **map.tokens 确实存在**；DM 可读全部 tokens，玩家只能看到其可见子集，DM notes 被移除。不可宣传任何角色都可“列出所有 token”。 |

### 4.2 决策与净效果

**加：将一个 `map_get(map_id)` 列为后续 `[需改码]` proposal，本轮不实施。** 工具数 41→42，用地图 ID 返回该地图数据和可见 tokens；调用者从 `map.tokens` 按 token ID 查找，不再另增 token_get/token_list。新工具不重命名任何现有工具，符合一工具一动作。

这是领域功能需求：现有创建、移动、删除路径存在，但 map_list 无 token 快照；只能依赖返回值、后续事件或 VTT，不能把某次事件当完整当前状态（`tools/write_tools.py:227–229,578–579`、`U/routes/maps.ts:185–203`）。单地图 GET 提供明确可用的读闭环。

净分数必须分开说：

- C **可能升 4→5，也可能仍为 4**：消除评分方点名的 token 检视缺口；不是对所有领域缺口的穷举审计。规范 5 是 “complete CRUD/lifecycle coverage for the domain, no dead ends”，不能只凭补一个端点保证满足。
- T 数量负担增加 1，但 **41 和 42 都在 26+ 档且都低于 50**；当前已是 1 分下限，不能再数值下降。若先纠偏至 2，再重扫仍可能被 LLM 判回 1，但不是 42 必然跨档。
- D **可能不动，也可能降**：map_list/map_get 可能成为新 shadow pair；“选地图 ID/尺寸”与“读指定地图含 token 快照”有真实不同目的，配对描述可以解释，不能声称一定不会被误判。
- Q **新增工具带来新的 min 风险**：新定义低于现最低 4.4 会拉低 min；即使全 A，也不保证 Q 不降。必须先做完整参数/返回/权限描述与离线契约检查，再考虑发布。

在 Q 不变、T 仍为 1 的敏感性计算：C+1/D不变 → coherence+0.25，overall+0.075；C+1/D−1 → 两项抵消；C不变/D−1 → overall−0.075。故**推荐加的理由是补真实只读能力，评分净收益并不确定**，不是把 Completeness+1 当成既成事实。

改动面与代价（中）：`tools/read_tools.py` 增加只读工具；沿用模块注册，核对工具数断言/元数据导出；添加有意义的离线契约覆盖（指定路径、返回保留、404/403 诊断，不自行扩大可见性）；按 [Coding_Conventions.md P14](Coding_Conventions.md#p14-tool-change-documentation-workflow) 同步 SPEC、两版 README、41→42 的开发入口/计数检查与相应发布记录。建议 annotations 为 readOnly=true/destructive=false/idempotent=true/openWorld=true，执行仍走现有 client/wrap。风险是大地图返回体、玩家结果非全集、新工具最低分及旧版行为未核实；禁止为取全量自行绕过 filterMapData。本轮不新增工具、不修改上述文件、不跑测试。

后续 proposal 的 `map_get` docstring（**Before：无此工具；After：新增文本**）：

```text
Read one campaign map with its current tokens, filtered by upstream visibility rules.
Use map_list to choose a map ID and inspect summary dimensions; use this tool to inspect
that map's token IDs and current state. Find an individual token by ID in map.tokens.
Read-only for campaign members. The server checks campaign ownership and filters data
by role, layer visibility, and lighting; a player's result is not the full token set.
Returns map and spiritVisible from REST; repeated reads leave game state unchanged.
Returns {ok:true,data} on success; tool-body failures return {ok:false,error} with optional
diagnostic data. Argument-schema errors are MCP errors.
```

仅在该 proposal 实施时，同步替换 `map_list` 的开头（`tools/read_tools.py:164–166`），**不属于 §2 的纯描述包**：

**Before**

```text
List maps accessible in the configured campaign to choose a map ID and inspect dimensions.
Use map_switch to activate one; listing does not switch maps or place tokens.
Read-only for campaign members; repeated calls leave game state unchanged.
```

**After**

```text
List campaign map summaries to choose a map ID and inspect dimensions.
Use map_get for one map's current tokens; this summary list does not contain tokens.
Use map_switch to activate a map. Read-only for campaign members; repeated calls
leave game state unchanged.
```

### 4.3 Saved Rolls 并无点名的读取缺口

`saved_roll_list` 明言 complete macros、只读、无骰子执行（`tools/campaign_tools.py:33–40`）；上游 `GET /api/campaigns/:campaignId/macros` 是按 caller userId/campaignId 的 findMany，无字段 select、无分页截断，返回完整 `{macros}`（`U/routes/campaigns.ts:1649–1655`）。它已完成“view all saved rolls”在**当前用户/当前战役**的定义范围；没有跨用户读取是权限边界，不是缺少 get 工具。

上游实际上也有单条 GET `/api/campaigns/:campaignId/macros/:macroId`（`U/routes/campaigns.ts:1707–1721`）。因此准确说法是“桥接不需要重复暴露”，不是“上游不存在”。保留当前刻意省略 saved_roll_get 的决定（`SPEC.md:172`），不为评语加无额外读取能力的工具。

评分方说 saved_roll_list/create “clearly different”，并提到与 dice_roll 的直接关系；这段不是一条已成立的歧义指控。list 读取、create 保存且不执行（`tools/campaign_tools.py:60–71`）、dice_roll 执行（`tools/write_tools.py:72`）；交叉指引正好连接生命周期，不应删去以规避 shadow 提示。

## 5. 一页结论：投入、评分边界与算式

**采纳顺序：H1+P1 的 4 处描述为首选；文档列表 2 处为可选强化；share/unshare 与 saved rolls 原样保留。工具名、CRUD 拆分、状态机工具、annotations 均不改。** 所有 §2 描述实施后仍是 41 工具；map_get 为独立功能提案，不混入“只改描述”的收益。申请 Tool Count 复核也独立记账。

已知公式（用户提供的 TDQS 1.2）：

`Q = 0.6 × mean + 0.4 × min`

`coherence = (D + N + T + C) / 4`

`overall = 0.7 × Q + 0.3 × coherence`

**测算假设：工具质量 Q 不变，Naming 固定 4，Completeness 固定 4；只改变有依据的 D 和另列的 T。** 这避免把“描述变清晰”重复记作 Parameters、Naming、Completeness 都涨分。41 个工具均为 A 和 min=4.4 不足以直接算出 mean；只能用已显示 overall=4.1 反推一个校准估计，不能冒充评分方原始未舍入数据：

`Q估计 = (4.1 − 0.3×3.0) / 0.7 = 32/7 ≈ 4.571429`

校验其与 min 相容：`mean估计 = (32/7 − 0.4×4.4)/0.6 ≈ 4.685714`。这个 mean 只用于算式自洽检查，不是已获取的 41 工具实测均值。

| 场景 | D/N/T/C | coherence 算式 | overall（Q 固定，以 4.1 校准） |
|---|---|---|---|
| **全部描述采纳，最保守：评分不认可改善** | 3/4/1/4 | `(3+4+1+4)/4 = 3.0` | `0.7×(32/7)+0.3×3.0 = 4.10` |
| 较温和改善：D+1 | 4/4/1/4 | `(4+4+1+4)/4 = 3.25` | `3.2+0.975 = 4.175`（约 4.2） |
| **全部描述采纳，纯描述最乐观：D=5** | 5/4/1/4 | `(5+4+1+4)/4 = 3.5` | `3.2+1.05 = 4.25`（约 4.3，见舍入限制） |
| **额外复核成功的条件上界：D=5 且 T=2** | 5/4/2/4 | `(5+4+2+4)/4 = 3.75` | `3.2+1.125 = 4.325`（约 4.3） |

纯描述最乐观落点为 **coherence 3.5 / overall约4.25**，最保守预期为 **3.0 / 约4.10**。若把 Tool Count 纠偏也计入另一个成功条件，上界才是 **3.75 / 约4.325**，不能把它宣传成改描述必得。D=5 也只是乐观情景：兼容名字仍误导、token 创建交集仍在，D=4 更容易论证。

显示值精度限制：若 4.1 来自四舍五入到一位，则真实旧 overall 约在 `[4.05,4.15)`；Q 固定时，纯描述乐观加 0.15 得 `[4.20,4.30)`，额外 T 纠偏再加 0.075 得 `[4.275,4.375)`。没有未舍入总分/mean 与舍入规则，**不能保证最终 UI 恰好显示 4.3**。上表是可比较的校准估计。各情景按 A≥3.5 均为 A，不会再升 tier。

“最保守”指明确假设下的规划下界，不是 LLM 的数学保证：若工具质量变为 `Q+ΔQ`，所有 overall 再加 `0.7×ΔQ`；重新评分也可能负向波动。仅仅提升某个非最低工具 ε，若 min 不变，overall 增量为 `0.7×0.6×ε/41`，并非 `0.7×ε`。因此不值得为几百分之一的显示分破坏现有协议。

本次交付范围：此证据报告及其本地索引项；没有修改 `tools/`、工具名、schema、annotations，没有 commit、pytest、活战役调用、评分方联系或重扫。未来实施和重扫需要另一次任务授权；本文的 proposal 不是已经完成的产品改动。
