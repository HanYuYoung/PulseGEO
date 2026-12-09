# PulseGEO · AI 搜索品牌体检与优化工作台

> **以前买东西先搜百度（SEO），现在先问 AI 再做决策（GEO）。**  
> **PulseGEO** 是一套 **零第三方 Python 依赖、跨平台（Windows / macOS / Linux）** 的生成式 AI 搜索引擎优化（GEO）工作台。  
> 支持监测 **DeepSeek、Kimi、豆包、腾讯元宝、Perplexity** 等多平台可见度，并可按需接入 **DeepSeek、Kimi 以及任意 OpenAI 兼容大模型接口**（如豆包/火山方舟、通义千问、腾讯混元、智谱 GLM、OpenAI 等；不配 Key 也可本地直接运行）。

---

## 核心功能一览

| 模块 | 解决什么问题 | 核心产出 |
|---|---|---|
| **1. 品牌体检** | 填「品牌 + 行业」即可开测，留空自动生成 5 个客户常问问题 | 0–100 综合健康分（S/A/B/C/D）、四维能力雷达图、逐题排名 |
| **2. 漏斗与竞品盲区** | 找出客户在哪个决策环节找不到你、AI 都在推荐谁 | 4 阶段购买漏斗、自动发现未填写的真实对手、AI 印象标签对比 |
| **3. 信源分析与建议** | 查清 AI 回答主要参考知乎、小红书还是公众号 | 引用平台占比排行 + 3 步优先级优化清单 |
| **4. 三端成稿与发前预演** | 针对弱项问题一键出稿，发上网前先验能不能提排名 | 知乎横评 / 小红书笔记 / 公众号科普三端稿件 + 发布前 A/B 效果预演 |
| **5. 复测追踪与客户交付** | 文章发上网收录后追踪真实涨幅，直接打包发客户 | 复测趋势图、按品牌隔离与一键清空、交付包（`.md`）与 PDF 导出 |

---

## 界面预览

| 极简启动页（填 2 项即可开测） | 体检总览（综合评分 + 四维雷达图） |
| :---: | :---: |
| ![极简启动页](docs/preview_home.png) | ![体检总览](docs/preview_monitor.png) |
| **客户购买 4 阶段曝光漏斗** | **三端高推荐文章工作台（知乎/小红书/公众号）** |
| ![购买阶段漏斗](docs/preview_funnel.png) | ![三端文章工作台](docs/preview_studio.png) |
| **发布前 A/B 效果预演（发稿前验质）** | **复测趋势追踪与历史管理** |
| ![发布前预演](docs/preview_ab_preview.png) | ![复测趋势](docs/preview_trend.png) |

---

## 支持的大模型与联网能力

PulseGEO 不绑定单一厂商，你可以按自己手头拥有的 Key 自由组合配置：

| 接口类型 | 环境变量 | 说明 |
|---|---|---|
| **DeepSeek** | `DEEPSEEK_API_KEY` | 实时问答监测、智能挑词与多平台成稿 |
| **Kimi / Moonshot** | `KIMI_API_KEY` | 实时问答监测 + 可选开启官方实时联网搜索（`/v1/tools/search`） |
| **任意 OpenAI 兼容接口** | `OPENAI_API_KEY` + `OPENAI_BASE_URL` + `OPENAI_MODEL` | 可接入豆包（火山方舟）、通义千问、腾讯混元、智谱 GLM、OpenAI 等 |
| **零 Key 本地模式** | 无需配置 | 未配置任何 Key 时自动启用内置评估与模板引擎，可完整体验全流程 |

---

## 快速开始（Windows / macOS / Linux）

> 环境要求：**Python 3.10+**，纯标准库运行，无需 `pip install`。

### 1. 克隆项目 & 配置 Key（可选）

```bash
git clone https://github.com/HanYuYoung/PulseGEO.git
cd PulseGEO

# macOS / Linux
cp .env.example .env

# Windows (PowerShell / CMD)
copy .env.example .env
```

按需在 `.env` 中填入任意一家或多家 API Key（`.env` 与 `data/*.db` 已被 `.gitignore` 忽略，不会上传到 GitHub）。

### 2. 启动工作台（自动打开浏览器）

| 系统 | 启动方式 |
|---|---|
| **Windows** | 双击 `start.bat`（或终端执行 `start.bat`） |
| **macOS / Linux** | 终端执行 `chmod +x start.sh && ./start.sh` |
| **全平台通用命令** | `python3 server.py --port 8791 --open` |

启动后自动打开 `http://127.0.0.1:8791`（支持自定义端口，例如 `./start.sh 8800` 或 `start.bat 8800`）。

---

## 项目结构与测试

```text
PulseGEO/
├── server.py              # HTTP 服务、REST API 与 SQLite 历史管理
├── engine/
│   ├── geo.py             # 体检评分、阶段漏斗、竞品自动发现、三端成稿与 A/B 预演
│   └── llm_bridge.py      # 多厂商大模型桥接（DeepSeek / Kimi / 任意 OpenAI 兼容接口）
├── static/                # 前端工作台（index.html / styles.css / app.js）
├── tests/test_pulsegeo.py # 单元测试
├── docs/                  # 界面预览图
├── start.bat / start.sh   # Windows / macOS / Linux 一键启动脚本
└── .env.example           # 多模型 API Key 配置模板
```

运行单元测试：

```bash
pytest tests -v
```
