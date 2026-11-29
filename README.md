# Kling Prompt Engineering (KPE)

面向快手可灵（Kling）与即梦 Seedance 的视频提示词工程库。包含 28 篇分镜与镜头语言手册、20 个可安装的 Agent Skill，以及提示词质检、分镜校验和多模型适配脚本。

* **兼容模型**：Kling 4.0 / 3.0 / 3.0 Omni / O1 (video-o1) / 2.6 Pro / 2.5 Turbo，以及 Seedance 2.5 / 2.0（各型号时长、分辨率与参考上限以 [adapters/model_facts.yaml](adapters/model_facts.yaml) 为准）

* **覆盖模式**：文生视频（T2V）· 图生视频（I2V）· 多图参考 · 视频续写 · 动作迁移 · 口型同步 · 文生图首尾帧（T2I）

## 快速开始

### 1. 直接查阅手册与模板

* 不确定从哪篇读起：[17-user-journey.md](17-user-journey.md)（按经验分层给出阅读顺序）

* 已有镜头想法、直接套结构：[13-templates.md](13-templates.md) 与 [examples/](examples/)

* 生成结果不稳定或频繁变形：[09-anti-slop.md](09-anti-slop.md) 与 [18-troubleshooting-gallery.md](18-troubleshooting-gallery.md)

* 按顺序系统阅读：`01` → `02` → `13` → `08` → `15` → `16`

### 2. 作为 Skill 安装到 AI 工具

支持 Claude Code、Cursor、Codex、Windsurf、Trae、Qwen Code，安装脚本会复制标准技能目录（`skills/*/SKILL.md` + `references/`）与质检脚本：

```
./install.sh claude   # 可替换为 cursor / codex / windsurf / trae / qwen

```

### 3. 本地跑质检与分镜适配

```
pip install -r requirements.txt

# 单条提示词质检（支持 t2v / i2v / t2i 与 --json 输出）
python3 scripts/prompt_lint.py --mode t2v "雨夜，快递员穿过湿滑的天桥，铁门缓缓关闭。低角度侧面跟拍，琥珀色工作灯勾出冷色轮廓。声音：雨打钢架、铁门电机嗡鸣。约束：无文字、无水印。"

# 结构化分镜全链路：校验 → 生成目标模型请求计划 → 逐镜质检
bash workflows/text-to-video.sh --storyboard examples/storyboard-example.json --model kling_4_0

# 按关键词检索 24 号风格库（156 条）
python3 scripts/search_styles.py "赛博朋克"

```

## 核心写法

写 prompt 前先确定五个前提，再把它们翻译成景别、运动、光线和声音：

1. **场景功能**：引入 / 深化 / 转折 / 收束

2. **价值变化**：画面前后发生了什么状态翻转（如安全 → 威胁、掌控 → 失控）

3. **观众视角**：贴近主角感受，还是保持旁观距离

4. **空间权力**：谁占据画面中心，谁被挤压到边缘

5. **潜台词**：角色表面动作和真实意图之间的落差

**基本结构：**

```
[主体 + 动作] + [景别 + 角度 + 运动] + [真实光源 + 方向] + [声音] + [约束]

```

**示例：**

```
雨夜，快递员穿过湿滑的天桥，一扇铁门正在缓缓关闭。
镜头：低角度侧面跟拍，从左到右，停在快递员的手抓住铁门的瞬间。
光线：薄雾中的琥珀色工作灯，月光在湿金属上勾出冷色轮廓。
声音：雨打钢架、呼吸声、铁门电机嗡鸣。
约束：无文字、无 logo、无多余人物。

```

## 避免空洞修饰词

原则很简单：摄影机、麦克风、测光表或秒表检测不到的词，都拆成可观察的物理描述。

| 避免写法 | 替换为 | 
| ----- | ----- | 
| 电影感 / cinematic | 景别 + 运镜方向 + 光源 + 色温 | 
| 史诗感 / epic | 物理尺度 + 镜头距离 + 环境密度 | 
| 8K / 杰作 / 超高清 | 直接删掉（分辨率属于渲染参数） | 
| 氛围感 / 高级感 | 具体光源 + 材质反射 + 环境声 | 
| 雨夜,霓虹,赛博朋克,4K | 完整句子：谁在哪做什么 | 

完整替换表见 [09-anti-slop.md](09-anti-slop.md)，对应自动化词表见 [data/anti_slop.yaml](data/anti_slop.yaml)。

## 常用镜头结构

| 模式 | 适用场景 | 默认运镜 | 
| ----- | ----- | ----- | 
| **定锚式** | 产品展示、人物肖像、建筑空间 | 固定锁定 | 
| **递进式** | 叙事开场、品牌片、旅拍 | 推镜 → 跟拍 → 锁定 | 
| **对比式** | 变装、季节更替、空间改造 | 固定远景 | 
| **揭示式** | 悬念铺垫、产品揭幕、人物出场 | 缓推 | 
| **跟随式** | 奔跑、骑行、追逐 | 稳定器同速跟拍 | 

具体骨架和反例拆解见 [13-templates.md](13-templates.md)。

## 常见翻车排查

| 现象 | 常见原因 | 调整方式 | 
| ----- | ----- | ----- | 
| 面部变形 | 近景叠加快速运动 | 拉远景别或降低动作速度 | 
| 产品 / logo 漂移 | 未在开头显式锁定特征 | I2V 首行声明「保持 [特征] 完全不变」 | 
| 音画错位 | 缺少时间锚点 | 使用统一时间轴标记对齐动作与音效 | 
| 画面静止像壁纸 | 主体与镜头均无变化 | 补充一个缓慢运镜或环境物理变化 | 
| 画面文字乱码 | 模型未开启原生文字渲染 | 加「无文字」约束后期叠加，或切到 Kling 3.0 / 4.0 | 
| 续写跳变 | 续接段丢弃身份与光线锚点 | 续写时重复身份、光源和镜头参数 | 

完整 5 类 23 条排错矩阵见 [18-troubleshooting-gallery.md](18-troubleshooting-gallery.md)。

## 文档索引

### 基础篇

| 文件 | 说明 | 
| ----- | ----- | 
| [01-directing-engine.md](01-directing-engine.md) | 导演引擎：五问推导、一致性原则、节拍编排 | 
| [02-shot-language.md](02-shot-language.md) | 镜头语言：景别、角度、运镜、支撑方式、FPV | 
| [03-t2v-guide.md](03-t2v-guide.md) | 文生视频：prompt 结构、多镜头语法、时长控制 | 
| [04-i2v-guide.md](04-i2v-guide.md) | 图生视频：源图承载边界、保持 vs 变化模式、主体保护 | 
| [09-anti-slop.md](09-anti-slop.md) | 反空话词典：6 类弱词、替换表与中文空话陷阱 | 
| [13-templates.md](13-templates.md) | 即用模板：各模式骨架、Recipe Cards 与 5 种组合模式 | 
| [17-user-journey.md](17-user-journey.md) | 分层阅读路径：入门 / 进阶 / 专业自测与路线 | 

### 进阶篇

| 文件 | 说明 | 
| ----- | ----- | 
| [05-multi-image-omni.md](05-multi-image-omni.md) | 多图参考：角色锁定、运动参考、镜头参考分工 | 
| [06-video-extension.md](06-video-extension.md) | 视频续写：衔接策略、漂移修复、序列状态管理 | 
| [07-motion-transfer.md](07-motion-transfer.md) | 动作迁移：参考视频动作嫁接到目标角色 | 
| [08-audio-guide.md](08-audio-guide.md) | 音频指南：原生音频、对白、口型同步与 10 个音画示例 | 
| [10-allocation-model.md](10-allocation-model.md) | 算力分配：身份保真、动作幅度与场景密度的权衡 | 
| [11-genre-guides.md](11-genre-guides.md) | 类型片指南：叙事/非叙事分道 + 15 种常见题材 | 
| [12-kling-capability-map.md](12-kling-capability-map.md) | 模型能力边界：支持范围、限制与绕行方案 | 
| [16-language-strategy.md](16-language-strategy.md) | 中英文混合策略与速查表 | 

### 专业与资产篇

| 文件 | 说明 | 
| ----- | ----- | 
| [14-model-mechanics.md](14-model-mechanics.md) | 生成器底层行为机制与 prompt 响应规律 | 
| [15-timeline-syntax.md](15-timeline-syntax.md) | 时间轴语法：状态层 + 运动层 + 节奏层与 5 个案例 | 
| [18-troubleshooting-gallery.md](18-troubleshooting-gallery.md) | 故障拆解：5 类 23 条对比与根因分析 | 
| [19-cinematography-dictionary.md](19-cinematography-dictionary.md) | 摄影术语词典（100+ 词条） | 
| [20-style-tags.md](20-style-tags.md) | 风格标签：导演风格、视觉风格、情绪风格组合 | 
| [21-retake-protocol.md](21-retake-protocol.md) | 重拍协议：单变量调整、预算上限与拍摄日志 | 
| [22-text-to-image.md](22-text-to-image.md) | 文生图主入口，拆分为 [22a 相机光线](22a-camera-lighting.md) / [22b 色彩负面](22b-color-negative.md) / [22c 风格体系](22c-style-system.md) / [22d 类型专项](22d-type-specials.md) | 
| [23-first-last-frame.md](23-first-last-frame.md) | 首尾帧指南：配对原则、T2I 构图与多镜头链式衔接 | 
| [24-prompt-library.md](24-prompt-library.md) | 风格与氛围库（106 风格 + 50 氛围，含 Kolors/Qwen/Seedream 适配；索引见 [data/styles.json](data/styles.json)） | 

### 工作流与速查

| 文件 | 说明 | 
| ----- | ----- | 
| [QUICK-REF.md](QUICK-REF.md) | 单页速查表 | 
| [CHECKLIST.md](CHECKLIST.md) | 生成前检查清单 | 
| [CHALLENGES.md](CHALLENGES.md) | 10 道分级练习题 | 
| [workflows/storyboard-to-prompt.md](workflows/storyboard-to-prompt.md) | 分镜表转 Prompt 流程与字段映射 | 
| [references/anti_slop_lexicon.md](references/anti_slop_lexicon.md) | Anti-Slop 完整词库 | 
| [references/failure_atlas.md](references/failure_atlas.md) | 失败诊断速查表 | 
| [references/negative_prompt_library.md](references/negative_prompt_library.md) | 生成后反向核对清单 | 
| [references/seedance-prompt-guide.md](references/seedance-prompt-guide.md) | Seedance 写法参考 | 

## 目录结构

```
kling-prompt-engineering/
├── 01-directing-engine.md ... 24-prompt-library.md   # 28 篇编号文档
├── SKILL.md / CLAUDE.md / QUICK-REF.md / CHECKLIST.md
├── adapters/      # model_facts.yaml（单一事实源）、model_router 与各模型适配规则
├── data/          # anti_slop.yaml（词表 SSOT）、styles.json（风格库索引）
├── schemas/       # storyboard.schema.json（结构化分镜 Schema）
├── scripts/       # prompt_lint、validate_storyboard、adapt_prompt、check_model_facts 等
├── workflows/     # text-to-video.sh、storyboard-to-prompt.md、video_pipeline.yaml
├── evals/         # cases.json、run_evals.py（多后端评估）、score_video.py
├── experiments/   # variant_eval.py（变体对比脚手架）
├── skills/        # 20 个标准技能目录（*/SKILL.md + references/）与 archive/
├── examples/      # 5 个实战案例与 storyboard-example.json
├── references/    # 词库、诊断图谱与上游参考资料
└── research/      # 竞品与风格调研记录

```

## 来源说明与协议

* **移植自 [seedance-2.0 Skill OS](https://github.com/Emily2040/seedance-2.0)**：导演五问框架、可检测物理现象原则、I2V 源素材承载规则、叙事/非叙事分道、重试协议与 Prompt 压缩优先级。

* **本项目新增与工程化部分**：算力预算分配模型、音画三层结构、时间轴语法、5 种组合模式、中文 Anti-Slop 适配与单一数据源、故障诊断矩阵、156 条风格索引、结构化分镜校验与 OpenTimelineIO 导出、多模型硬事实防漂移与可执行适配器、多后端评估脚本。

基于 [MIT License](LICENSE) 开源。
