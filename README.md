# 潮汐与港口巡展字幕联排服务

市立流动博物馆用这项服务把原声提示、具名译句、场外稿版、固定发行和实际出屏接到同一条出处链。编辑录入原声和中英文译稿，舞监用试排校对字幕，值班员按发行出屏，收班人员按原摘录号复核。

## 运行

使用 Python 3.11 标准库。工作日演示自行建立临时数据库和环回服务，核对实际 HTTP 响应并在结束后清理。项目交付环境提供完整回归入口。

```text
python3 -B -m tests.loopback
python3 -B check_project.py
```

需要保留当日工作库时，从项目目录执行以下命令。服务监听 `127.0.0.1`。`init` 可重复运行，按固定键补齐节目、提示和译句修订，保留已存值和人工增加的修订。样例文件的所有写入在同一事务提交。

```text
python3 -B -m show.http init --db tides.sqlite3 --seed samples/catalog.json
python3 -B -m show.http serve --db tides.sqlite3 --port 8000
```

## 公开 JSON API

表中的花括号表示路径参数。稿号、发行号、场号、摘录号是正整数，其他标识是非空字符串。POST 请求用 UTF-8 JSON 对象。新增资源返回 201，读取、出屏与收班返回 200。失败返回含 `error` 和 `message` 的对象。

| 方法和路径 | 请求及返回 |
| --- | --- |
| `POST /programs/{program}/cues` | 输入 `cue`、`window`、`source`、`translations`。每条译句含 `language`、`revision`、`text`、`reading_beats`、`source`。返回 `program`、`cue` 和本次登记的 `translations` 身份。 |
| `POST /programs/{program}/drafts` | 输入 `languages` 和 `occurrences`。返回 `draft`、`program` 和有序 `occurrences` 出现号。 |
| `GET /drafts/{draft}/preview` | 返回 `draft`、`program`、按稿序的 `entries`、`diagnostics` 和 `publishable`。 |
| `POST /releases` | 输入 `{"draft":1}`。返回 `release`、`draft`、`program` 和冻结 `entries`。有障碍时返回 409 及 `preview`。 |
| `POST /drafts/{draft}/bilingual-releases` | 双语签发。输入 `max_downgrades` 与按稿序对齐的 `entries`，每份给出 `occurrence`、两份固定 `translations`、`kept_language` 和 `downgradable`。返回带 `kind:"bilingual"` 的冻结发行。无法满足窗口或额度时返回 409 `bilingual_plan_blocked` 及结构化 `diagnostics`。 |
| `GET /releases/{release}` | 返回同一份固定发行内容（历史单语发行或双语发行）。 |
| `POST /shows` | 输入 `{"release":1}`。返回 `show`、`release`、`next_occurrence`。 |
| `POST /shows/{show}/advance` | 输入 `{"request":"desk-01","expected":"A"}`。返回出屏行、`show`、`release`、`request`、`display_seq` 和该次成功后的 `next_occurrence`。 |
| `POST /shows/{show}/finish` | 输入 `{}`。齐备后返回 `show`、`excerpt`，再次办理复领同一号。 |
| `GET /excerpts/{excerpt}` | 返回 `excerpt`、`show`、`release`、`draft` 及按实显序的 `rows`。 |

原声窗为 `[start,end)`，两端均使用整数拍且 `start < end`。`source` 是原声分段表或译稿中的出处字符串。在相同原声窗和出处下，可以再次登记同一提示并追加具名新修订。改写已存提示元数据或重复登记译句修订键返回 409。目录提交失败会回滚同批写入。

`languages` 将选用语言映射为必需性，例如 `{"zh":true,"en":false}`。每个出现含 `occurrence`、`cue`、`language` 和 `translation`。`translation` 可以为空，也可以是由 `program`、`cue`、`language`、`revision` 组成的完整引用。同文可用不同出现号重复编排。异节目引用、未选语言和重复出现号返回 422，并且不会生成稿号。`samples/workday.json` 有两份可提交的完整稿。未知节目、稿、发行、场次或摘录返回 404。

## 排拍和实显规则

起拍为本项窗起点与上一可计算项候选结束拍的较大值。读屏拍数必须是正整数，布尔值及小数无效。候选结束拍等于起拍加读屏拍数，等于窗末时通过。超窗出现保留候选区间，下一可计算出现仍使用它的结束拍。没有候选区间的出现不推进拍界。`entries` 标示 `ready`、`skipped` 或 `blocked`，并给出 `window`、`interval`、`text`、`reading_beats` 和已能解析的 `source`。诊断给出 `occurrence`、`code`、`window` 和 `interval`。

必需项缺文报告 `required_translation`。可选项缺文或正文全为空白时显示 `skipped`，仍保留已解析出处，`interval` 为空。显式译句找不到、提示或语言错配、提示未知、拍数无效或超窗都会阻断签发。固定发行含可选空项，待播序列仅含 `ready` 项。

## 双语签发

双语签发在既有稿号上办理，不改动原稿。请求的 `entries` 必须与稿件出现逐一对应、同序且同提示，每份固定两条分属不同已选语言的译句引用，并给出必留语言 `kept_language` 与是否允许降级 `downgradable`。两条译句必须都能解析到非空白正文且读屏拍数为正整数；条目数量、出现身份、语言或引用不合规返回 422，且不写入任何发行行。

每组出现采用同一个起拍。双语组占拍取两条译句读拍的较长者；允许降级的组可只保留必留语言，按该语言读拍占位。所有组都必须完整落在自身原声许可窗 `[start,end)` 内且互不重叠，起拍恒为“本窗起点与上一组结束拍的较大值”。`max_downgrades` 是舞监为全稿设定的最多降级次数。

排定模式时先最大化双语组数；并列时优先保留靠前出现的双语（即把降级尽量推到靠后的可降级组）。模式选定后依序给出每组最早可行起拍。规划用动态规划按“降级次数 → 最小可达结束拍”逐层推进，时间复杂度约为 O(n²)，不逐拍搜索，也不枚举 2ⁿ 种双语组合；全稿最多 100 条、拍值可达十亿时仍按整数算术直接计算。

没有可行计划时返回 409 且不签发：任何模式组合都无法让某组入窗时给出 `outside_window`（可降级组）或 `bilingual_required`（禁止降级组），并附该组在当前最优前界下的候选区间；窗口本身可满足但需要的降级数超过额度时给出 `downgrade_quota`，附 `required_downgrades` 与 `max_downgrades`。

双语发行冻结每组实际采用的单语或双语、组拍位 `interval` 与每条译句的完整来源。双语组的 `captions` 同时含两路来源，`languages` 列出实际语言；降级组仅含必留语言一路。一组只形成一条实际首执，推进与收班沿用既有单号复领机制：现场失答可凭原请求号取回该组结果，重开服务或后续重发译句修订都不会改动原签发或已出屏行。收班摘录按实显序列明列每行实际语言与原译句来源；历史单语场与旧摘录照常读回。


新推进必须指定当前待播出现。错序、完播后发起新推进和成功请求号异参复用返回 409。成功首执保留首次结果，同场同号同参在后续推进、收班或服务重开后仍复领原值。推进与实显在同一 SQLite 写事务提交。收班先核对出现身份、序号及冻结内容，再从实际账行生成摘录。可播项为空的场可领取零行摘录。

工作日样例中 A 和 B 共享译句和许可窗 `[2,8)`，各读三拍，排为 `[2,5)`、`[5,8)`。两者之间的 O 是窗为 `[10,11)` 的可选空项，现场跳过。C 恰在 `[8,11)` 播完。另存并签发下一场的新版后，按原发行开出当晚场次，依次实际出屏 A、B、C。演示还会验证抢播拒绝、重开复领和原号摘录。
