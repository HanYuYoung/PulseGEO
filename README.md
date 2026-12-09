# PulseGEO · AI 搜索品牌体检与优化工作台

> **以前客户买东西先搜百度（做 SEO），现在先问 DeepSeek / Kimi / 豆包 / 腾讯元宝再做决策（做 GEO）。**  
> **PulseGEO** 是一套 **零第三方 Python 依赖、跨平台（Windows / macOS / Linux）开箱即用** 的生成式 AI 搜索引擎优化（GEO）工作台——**入口极简，交付有深度**：只填「品牌名 + 所属行业」，1 分钟即可完成联网体检、竞品盲区拆解、三端高推荐成稿、发布前 A/B 效果预演与客户交付包导出。

![PulseGEO 体检总览与四维能力雷达图](docs/preview_monitor.png)

---

## 为什么做 PulseGEO？

- **极低上手成本，给客户看无干扰**：打开即干净的空白启动页，不预置任何旧演示案例；只需填「品牌名 + 行业」就能一键自动生成客户常问问题并开测。
- **咨询级深度诊断**：自动输出 **0–100 综合健康分（S/A/B/C/D 等级）**、**四维能力雷达图**、**客户购买 4 阶段曝光漏斗**、**AI 品牌印象标签对比**，并能在未填写竞品时自动从 AI 回答中识别真实行业对手。
- **真联网检索 + 发布前预演**：接入 **Kimi 官方实时联网搜索（`/v1/tools/search`）** 与 **DeepSeek + Kimi 双原生大模型**；发稿前可做 **A/B 模拟预演** 验质，发上网收录后可联网复测真实排名涨幅。
- **面向客户交付设计**：一键并发生成 **知乎深度横评 + 小红书种草笔记 + 公众号权威科普** 三端稿件，支持 **一键打包下载完整交付包（`.md`）** 与 **可视化 PDF 打印导出**。

---

## 核心界面与 5 步工作流

### 1. 极简启动页：填 2 项即可一键开测
打开页面无多余配置项干扰，填写 **品牌名称** 和 **行业品类** 即可开始（竞品与测试问题均可留空，系统会自动按行业生成 5 个客户真实选购问题）。

![PulseGEO 极简启动页](docs/preview_home.png)

### 2. AI 品牌体检 & 购买阶段曝光漏斗
检测完成后自动呈现 **综合健康总分、四维能力雷达图、AI 提及率 / 推荐占比 / 排第 1 比例 / 口碑好评度**，并按客户从 **「买前求推荐 → 避坑防踩雷 → 货比三家 → 场景刚需」** 4 个购买阶段拆解曝光短板，同时自动抓取 AI 眼中的品牌印象标签与隐形竞争对手。

![PulseGEO 客户购买阶段曝光漏斗](docs/preview_funnel.png)

### 3. 三端高推荐文章工作台（知乎 / 小红书 / 公众号）
点击任意排名靠后的问题，即可一键并发生成 **知乎深度横评版、小红书种草笔记版（含 3 张首图大字报与 `#话题标签`）、公众号权威科普版** 三套专属稿件，并逐项评估 **开头直出结论 / 结构化对比表 / 自然口语问答 / 品牌提及自然度** 得分，支持富文本阅读、纯文本复制与三端合集打包下载。

![PulseGEO 三端高推荐文章工作台](docs/preview_studio.png)

### 4. 发布前效果预演（A/B 预检，发稿前先验质）
文章还没发到网上之前，点击 **「开始发布前效果预演」**，系统会基于当前真实联网网页做 A/B 对比（**未发布前现状 vs 模拟 AI 搜到这篇文章后**），提前检验这篇文章能不能把品牌顶到前排，避免白花推广预算。

![PulseGEO 发布前 A/B 效果预演](docs/preview_ab_preview.png)

### 5. 复测趋势追踪、客户隔离与 PDF / 交付包导出
将文章发布到知乎、小红书、公众号等高权重平台并等待收录后（通常 3–14 天），回到第 4 页点击 **「立刻复测当前问题」**，通过真联网检索记录排名上涨曲线。支持 **按品牌筛选历史、单条删除、两步确认清空记录**，并可一键导出 **完整交付包（报告 + 全套成稿 `.md`）** 或 **打印 / 导出 PDF**。

![PulseGEO 复测趋势与历史记录管理](docs/preview_trend.png)

---

## 快速开始（Windows / macOS / Linux 通用）

> 环境要求：**Python 3.10+**，无需 `pip install` 任何第三方依赖，纯标准库即可运行。

### 第 1 步：克隆项目并配置 API Key（可选）

```bash
git clone https://github.com/HanYuYoung/PulseGEO.git
cd PulseGEO
```

如需启用 **DeepSeek + Kimi 实时问答与真联网搜索**，复制示例配置文件并填入你自己的 Key（**不配置也可直接运行本地快速评估模式**）：

```bash
# macOS / Linux
cp .env.example .env

# Windows (PowerShell / CMD)
copy .env.example .env
```

编辑 `.env` 填入你自己的 API Key：

```env
DEEPSEEK_API_KEY=你的_DeepSeek_Key
PULSEMKT_BASE_URL=https://api.deepseek.com/v1
PULSEMKT_MODEL=deepseek-chat

KIMI_API_KEY=你的_Kimi_Key
KIMI_BASE_URL=https://api.moonshot.cn/v1
KIMI_MODEL=kimi-k3
```

> **安全说明**：`.env` 与本地数据库 `data/*.db` 均已加入 `.gitignore`，不会被提交到 Git 仓库。请勿将真实 API Key 写入代码或公开仓库。

### 第 2 步：启动工作台（自动打开浏览器）

- **Windows**：直接双击 `start.bat`，或在终端运行：
  ```bat
  start.bat
  ```
- **macOS / Linux**：在终端运行：
  ```bash
  chmod +x start.sh
  ./start.sh
  ```
- **任意系统通用命令**（支持自定义端口）：
  ```bash
  python3 server.py --port 8791 --open
  ```

启动后自动打开浏览器访问 `http://127.0.0.1:8791`（支持传入端口参数，例如 `./start.sh 8800` 或 `start.bat 8800`）。

---

## 项目结构

```text
PulseGEO/
├── server.py              # 零依赖 HTTP 服务、REST API 与 SQLite 历史管理
├── engine/
│   ├── geo.py             # 核心引擎：多平台检测、四维评分、阶段漏斗、竞品自动发现、三端成稿与 A/B 预演
│   └── llm_bridge.py      # DeepSeek + Kimi 双模型桥接与 Kimi 官方实时联网搜索 (/v1/tools/search)
├── static/
│   ├── index.html         # 四步极简工作台页面
│   ├── styles.css         # 高可读性卡片排版与 PDF 打印样式
│   └── app.js             # 交互逻辑、SVG 雷达图/趋势图、Markdown 富文本渲染与交付包导出
├── tests/
│   └── test_pulsegeo.py   # 单元测试
├── docs/                  # README 展示截图
├── start.bat              # Windows 一键启动脚本
├── start.sh               # macOS / Linux 一键启动脚本
└── .env.example           # API Key 配置模板
```

---

## 运行单元测试

```bash
pytest tests -v
```
