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
| `GET /releases/{release}` | 返回同一份固定发行内容。 |
| `POST /shows` | 输入 `{"release":1}`。返回 `show`、`release`、`next_occurrence`。 |
| `POST /shows/{show}/advance` | 输入 `{"request":"desk-01","expected":"A"}`。返回出屏行、`show`、`release`、`request`、`display_seq` 和该次成功后的 `next_occurrence`。 |
| `POST /shows/{show}/finish` | 输入 `{}`。齐备后返回 `show`、`excerpt`，再次办理复领同一号。 |
| `GET /excerpts/{excerpt}` | 返回 `excerpt`、`show`、`release`、`draft` 及按实显序的 `rows`。 |

原声窗为 `[start,end)`，两端均使用整数拍且 `start < end`。`source` 是原声分段表或译稿中的出处字符串。在相同原声窗和出处下，可以再次登记同一提示并追加具名新修订。改写已存提示元数据或重复登记译句修订键返回 409。目录提交失败会回滚同批写入。

`languages` 将选用语言映射为必需性，例如 `{"zh":true,"en":false}`。每个出现含 `occurrence`、`cue`、`language` 和 `translation`。`translation` 可以为空，也可以是由 `program`、`cue`、`language`、`revision` 组成的完整引用。同文可用不同出现号重复编排。异节目引用、未选语言和重复出现号返回 422，并且不会生成稿号。`samples/workday.json` 有两份可提交的完整稿。未知节目、稿、发行、场次或摘录返回 404。

## 排拍和实显规则

起拍为本项窗起点与上一可计算项候选结束拍的较大值。读屏拍数必须是正整数，布尔值及小数无效。候选结束拍等于起拍加读屏拍数，等于窗末时通过。超窗出现保留候选区间，下一可计算出现仍使用它的结束拍。没有候选区间的出现不推进拍界。`entries` 标示 `ready`、`skipped` 或 `blocked`，并给出 `window`、`interval`、`text`、`reading_beats` 和已能解析的 `source`。诊断给出 `occurrence`、`code`、`window` 和 `interval`。

必需项缺文报告 `required_translation`。可选项缺文或正文全为空白时显示 `skipped`，仍保留已解析出处，`interval` 为空。显式译句找不到、提示或语言错配、提示未知、拍数无效或超窗都会阻断签发。固定发行含可选空项，待播序列仅含 `ready` 项。

新推进必须指定当前待播出现。错序、完播后发起新推进和成功请求号异参复用返回 409。成功首执保留首次结果，同场同号同参在后续推进、收班或服务重开后仍复领原值。推进与实显在同一 SQLite 写事务提交。收班先核对出现身份、序号及冻结内容，再从实际账行生成摘录。可播项为空的场可领取零行摘录。

工作日样例中 A 和 B 共享译句和许可窗 `[2,8)`，各读三拍，排为 `[2,5)`、`[5,8)`。两者之间的 O 是窗为 `[10,11)` 的可选空项，现场跳过。C 恰在 `[8,11)` 播完。另存并签发下一场的新版后，按原发行开出当晚场次，依次实际出屏 A、B、C。演示还会验证抢播拒绝、重开复领和原号摘录。
