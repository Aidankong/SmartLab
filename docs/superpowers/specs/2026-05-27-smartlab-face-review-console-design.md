# SmartLab 人脸标注上位机设计

## 背景

SmartLab 当前已经具备 RK1126B 端 C930e 摄像头采集、人脸识别节点、HA Webhook/MQTT 播报链路、Windows 串口 CLI/GUI 应急上位机。下一步需要把“识别结果可人工校正”纳入系统，让现场人员能查看已识别和未知人脸，修正错误归属，并把修正后的样本写回 1126B 的人脸数据库，提高后续识别稳定性。

本设计采用用户确认的推荐方案：双通道标注台、待提交队列、多样本人脸库。

## 目标

- 上位机可以查看 RK1126B 最近识别到的已知人脸、未知人脸和疑似误识别人脸。
- 上位机可以预览人脸照片或缩略图，并显示识别结果、置信度、时间、来源和样本质量。
- 用户可以把未知人脸标注为已有人员、新建人员、保持陌生人、删除样本，或把误识别样本改到正确人员。
- 标注结果先进入“待提交队列”，用户确认后批量应用到 RK1126B。
- RK1126B 人脸库从“一个人一个 embedding”升级为“一个人多个样本”，后续匹配可利用多角度、多光照样本提高准确率。
- 无线网络正常时优先使用 HTTP；网络失效时保留串口应急能力。

## 非目标

- 第一版不做真正的模型再训练，不更新 ONNX/SFace 等识别模型文件，只优化人员样本库和匹配数据库。
- 第一版不把人脸管理放到 HA UI 里；HA 继续负责通知、自动化和播报。
- 第一版不做复杂权限系统；默认只在本地维护网络和串口救援场景使用。
- 第一版不做云端同步，不上传人脸照片到外网。

## 推荐方案

采用 PC 上位机作为人脸标注台，RK1126B 作为人脸数据源和人脸库写入端。

```text
Windows 上位机
  ├─ HTTP 通道: http://192.168.10.50:5000/api/...
  ├─ 串口通道: smartlabctl face ...
  └─ 待提交队列: 本地临时标注，不直接污染人脸库

RK1126B
  ├─ face node: 采集、识别、保存事件和样本
  ├─ face_events: 已知/未知/误识别候选记录
  ├─ known_faces: 人员、多样本 embedding、样本照片
  └─ smartlabctl: 串口应急查询与标注应用
```

HTTP 是主路径，用于快速拉取列表、图片和批量提交。串口是应急路径，用于 WiFi/HTTP 不可用时查看状态、拉取缩略图、写入标注、重启服务。

## 用户流程

1. 用户打开 Windows 上位机，进入“人脸管理”页。
2. 上位机优先连接 1126B HTTP API；失败时提示切换串口模式。
3. 用户按“未知人脸、疑似误识别、已知记录、待提交”筛选记录。
4. 用户选择一条记录，查看人脸裁剪图、识别名、置信度、时间、样本质量和相似候选。
5. 用户选择操作：
   - 标为已有人员，例如 Aidan。
   - 新建人员，并录入名称。
   - 保持陌生人，用于安全日志但不加入已知库。
   - 删除无效样本，例如模糊、背影、误检。
   - 修正误识别，把“识别成 A”的样本改到 B。
6. 操作先加入待提交队列，用户可以撤销或继续标注。
7. 用户点击“一键同步”，上位机把标注批量提交给 1126B。
8. 1126B 校验样本、写入多样本人脸库、刷新内存索引，并返回结果摘要。
9. 上位机刷新列表，已应用的记录从待处理队列中移除。

## 1126B 数据模型

新增 `face_events` 作为识别事件库：

```text
/opt/smartlab-face/data/face_events/
  events.jsonl
  crops/
    <event_id>.jpg
  thumbs/
    <event_id>.jpg
```

每条事件包含：

- `event_id`：稳定 ID，例如时间戳加短随机串。
- `timestamp`：采集时间。
- `classification`：`known`、`unknown`、`corrected`、`ignored`、`deleted`。
- `name`：当前识别名；未知为 `unknown`。
- `confidence`：当前匹配置信度。
- `detector_confidence`：检测置信度。
- `box`：人脸框。
- `crop_path` / `thumb_path`：裁剪图和缩略图路径。
- `embedding_file`：该事件的人脸 embedding 文件。
- `quality`：样本质量摘要，包括 face size、blur score、brightness。
- `source`：`poller`、`api_recognize`、`manual_upload`。

升级 `known_faces` 为多样本结构：

```text
/opt/smartlab-face/data/known_faces/
  faces_meta.json
  people/
    Aidan/
      samples/
        <sample_id>.npy
        <sample_id>.jpg
      person.json
```

`faces_meta.json` 保持兼容入口，但结构升级为每个人多个样本。匹配逻辑第一版使用“候选人所有样本的最高相似度”作为匹配分数，同时保留后续加入 centroid/加权样本的空间。

## 板端 HTTP 接口

第一版新增或扩展以下接口：

- `GET /api/faces/events?status=<all|known|unknown|corrected|ignored|deleted>&limit=50`：列出事件摘要。
- `GET /api/faces/events/<event_id>/thumb`：返回缩略图 JPEG。
- `GET /api/faces/events/<event_id>/image`：返回裁剪图 JPEG。
- `GET /api/faces/people`：列出已知人员和样本数量。
- `POST /api/faces/annotations/preview`：校验待提交标注，不写入库。
- `POST /api/faces/annotations/apply`：批量应用标注，写入样本库。
- `POST /api/register`：继续保留，用于旧工具和单张注册。
- `GET /api/health`：增加事件数量、人员数量、样本数量、数据库版本。

批量应用请求示例：

```json
{
  "items": [
    {
      "event_id": "20260527_201108_ab12",
      "action": "assign_existing",
      "person": "Aidan"
    },
    {
      "event_id": "20260527_201212_cd34",
      "action": "keep_unknown"
    }
  ]
}
```

允许的 `action`：

- `assign_existing`
- `create_person`
- `reassign`
- `keep_unknown`
- `delete_event`
- `mark_false_positive`

## 串口应急接口

串口仍通过 `smartlabctl`，所有 `--json` 输出保持单个 JSON 对象。

新增命令：

- `smartlabctl face events --status unknown --limit 20 --json`
- `smartlabctl face people --json`
- `smartlabctl face thumb --event-id <id> --json`
- `smartlabctl face annotate --event-id <id> --action assign_existing --person Aidan --json`
- `smartlabctl face annotate --event-id <id> --action mark_false_positive --json`
- `smartlabctl face apply --items-json '[...]' --json`
- `smartlabctl face reload --json`

串口模式下图片默认传缩略图，返回 base64 JPEG 和元数据。完整裁剪图只在用户明确请求时分块传输，避免串口卡死。上位机需要显示“串口模式较慢”的状态提示。

## 上位机界面

在现有 `tools/smartlab_serial_gui.py` 上扩展，增加“人脸管理”页。第一版可以继续使用 Tkinter，不引入 Web/Electron。

页面区域：

- 左侧筛选：未知、疑似误识别、已知记录、待提交、已知人员。
- 中间列表：缩略图、时间、识别名、置信度、状态。
- 右侧详情：大图预览、候选人员、操作按钮、备注。
- 底部待提交队列：显示即将应用的变更，可撤销、清空、一键同步。

连接策略：

- 优先尝试 HTTP 连接 1126B。
- HTTP 失败时允许用户选择串口连接。
- GUI 明确显示当前通道：`HTTP`、`串口`、`离线`。

## 识别精度优化策略

第一版的优化来自人工确认后的样本扩充：

- 已知人员可以有多个样本，覆盖正脸、侧脸、不同光照和不同表情。
- 低质量样本不自动加入已知库，必须人工确认。
- 样本写入前进行基础质量检查：人脸框大小、模糊度、亮度、embedding 是否有效。
- 匹配时对每个人的多个样本取最高相似度，避免单一模板无法覆盖现场变化。
- 后续可增加样本权重、中心向量、离群样本检测和自动建议合并。

补充：为降低“非人脸缩略图”进入队列的概率，板端识别前增加 `FaceQualityGate`。它按检测置信度、最小人脸尺寸、宽高比、亮度和清晰度过滤候选；被过滤的候选只返回在 `filtered` 摘要里，不保存事件。已经保存的误检可在上位机标为 `false_positive`，不会写入已知人员库。

## 错误处理

- HTTP 超时：自动保留待提交队列，提示切换串口或稍后重试。
- 串口中断：不丢弃队列，重新连接后继续。
- 样本已被删除：应用时返回该项失败，不影响其他项。
- 人名非法：统一使用板端 `safe_name` 规则生成目录名，保留显示名。
- 写库失败：不刷新内存索引，并返回错误摘要。
- 批量应用部分失败：上位机保留失败项，成功项标记为已应用。

## 隐私与安全

- 人脸照片和 embedding 默认只保存在 1126B 和本地上位机缓存，不上传外网。
- 上位机本地缓存目录加入 `.gitignore`，不得提交人脸照片。
- 串口/HTTP 日志不记录 WiFi 密码、token 或人脸图片 base64 全量内容。
- 删除操作第一版采用软删除或移动到 `deleted/`，便于现场误删恢复；后续可增加彻底清理命令。

## 测试计划

本地单元测试：

- `FaceStore` 多样本持久化、加载和匹配。
- 事件记录写入、列表筛选、缩略图路径生成。
- 标注队列请求校验和应用。
- `smartlabctl face events/thumb/annotate/apply` JSON 输出。
- 上位机 HTTP 通道失败后切串口通道的控制逻辑。

板端验收：

- 识别 Aidan 后，事件列表能看到已知记录。
- 遇到未知人脸后，事件列表能看到未知记录和缩略图。
- 在上位机把未知人脸标为 Aidan，提交后 `known_faces` 样本数量增加。
- 重启 `smartlab-face` 后，新样本仍能加载并参与匹配。
- WiFi 不可用时，通过串口能列出未知事件、查看缩略图并提交标注。

现场验收：

- 连续标注 10 张未知/误识别样本，不出现重复写库或队列丢失。
- 模糊样本可以删除或保持陌生人，不进入已知库。
- 多样本补充后，同一人员在不同角度下识别置信度提高或误识别率下降。

## 分阶段交付

第一阶段：板端数据能力

- 添加 `face_events` 事件记录。
- 为已知和未知识别都保存裁剪图、缩略图、embedding 和元数据。
- 升级 `FaceStore` 支持多样本。
- 添加 HTTP 管理接口和 `smartlabctl face` 子命令。

第二阶段：上位机标注台

- GUI 增加“人脸管理”页。
- 支持 HTTP 拉列表和图片。
- 支持待提交队列和批量应用。
- 支持串口降级的列表、缩略图和标注命令。

第三阶段：现场优化

- 增加质量评分和候选相似度展示。
- 增加样本删除、人员合并和样本导出。
- 根据现场反馈调整阈值和匹配策略。

## 待确认但不阻塞第一版

- 人脸记录保留周期：第一版默认保留最近 500 条事件或 30 天。
- 是否保存完整画面：第一版只保存裁剪脸和缩略图，完整画面暂不保存。
- 人名显示语言：第一版允许英文、数字、下划线、中文显示名；目录名用安全转写。
