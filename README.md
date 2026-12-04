# PulseGEO · 生成式 AI 搜索引擎优化（GEO）监测与分发平台

> 以前买东西先搜百度（做 **SEO**），现在先问 **DeepSeek / Kimi / 豆包 / 腾讯元宝** 再决策——**PulseGEO** 是一套零第三方 Python 依赖的独立 GEO 作战台，支持直连 **DeepSeek (`deepseek-chat`) + Kimi (`kimi-k3`)** 双原生 API 并发裸测，完成「**AI 挑词 → 逐词查排名 → RAG 引用源溯源 → 生成高引用抢位文章 → 复测看排名上涨**」全闭环。

![PulseGEO 实时监测与逐词排名工作台](docs/preview_monitor.png)

## 核心能力（4 步闭环）

1. **AI 搜索监测 & 智能挑词**：一键生成消费者常问的高价值选购词，4 线程并发直连 DeepSeek / Kimi K3（兼容豆包、腾讯元宝、Perplexity）无偏裸测，输出 **品牌总提及率、AI 声量占比 (SoV)、Top-1 首位率、口碑情感分** 以及 **一词一行逐词排名明细表**（可展开查看 AI 原话，点弱词直跳写文章）。
2. **RAG 引用源溯源**：自动正则提取回答中的参考链接并归并一级域名（保留微信公众号、百家号等核心子域），量化知乎 / 小红书 / 36氪 / 什么值得买等信源占比并生成 P0/P1/P2 优化处方。
3. **GEO 抢位文章 & 6 端分发**：针对弱词实时生成带 **「开头直出结论摘要 + Markdown 对比表 + 自然语言 FAQ」** 的高引用横评文，并编排知乎 / 小红书 / 公众号 / 百家号 / 头条号 / 搜狐号分发队列。
4. **趋势复测 & 诊断报告**：SQLite 自动落盘历史任务，支持复测追踪品牌提及率与顺位上涨曲线，一键导出完整 Markdown《GEO 诊断报告》。

![PulseGEO 复测排名上涨趋势曲线](docs/preview_trend.png)

## 快速启动

```bash
# 1. 可选：配置大模型 API Key（不配置也可使用内置本地基准引擎完整运行）
cp .env.example .env
# 在 .env 中填入你自己的 DEEPSEEK_API_KEY / KIMI_API_KEY（.env 已被 .gitignore 忽略，不会被提交）

# 2. 启动独立服务（Python 3.10+ 标准库即可运行，零第三方依赖）
python server.py --port 8791
```

打开浏览器访问 `http://127.0.0.1:8791`（Windows 用户也可直接双击 `启动PulseGEO.bat`）。

## 运行测试

```bash
pytest tests -v
```
