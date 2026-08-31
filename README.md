# moneymake · 猪八戒需求调研爬虫

给后端开发者在猪八戒上筛活用：按关键词和预算抓需求大厅，标出疑似伪需求 / 批量重复发，并粗算投入产出。

定性结论在 [docs/市场调研.md](docs/市场调研.md)。现场数字以你本机登录后的抓取为准。

## 能做什么

- **多条件抓取**：关键词（可多个）、预算区间、招标/比稿、是否托管、翻页数
- **登录**：打开官方登录页，扫码或账号密码+验证码由你完成；脚本只保存 Cookie / Playwright `storage_state`，便于第二天接着用
- **分析**：行业归类、伪需求分、重复帖聚类、抽成后时薪、优先/放弃建议
- **可重复跑**：YAML 配置 + `data/runs/<时间戳>/`

不做：自动过滑块、打码、代理绕过。触发验证时在可视浏览器里自己处理，或加大间隔。

## 环境

Python 3.10+，本机已装 Chrome（脚本默认 `channel=chrome`）。

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
python -m playwright install chrome   # 若本机没有 Chrome 再装 chromium：python -m playwright install chromium
```

若只有 Chromium，把 `src/zbj_spider/session.py` 里 `channel="chrome"` 去掉即可。

## 用法

```bash
# 1. 登录一次（弹出浏览器，完成后 Cookie 写到 data/）
zbj login

# 2. 按关键词抓（显示浏览器，方便遇到滑块时拖一下）
zbj crawl -k 接口对接 -k Python -k 小程序 --min-budget 2000 --pages 5

# 3. 只分析已有 JSON
zbj analyze-file data/runs/20260831-120000/demands.json

# 4. 不联网，用仓库自带样例出报告
zbj demo-report
```

常用参数：

| 参数 | 含义 |
| --- | --- |
| `-k / --keyword` | 可重复 |
| `--min-budget` `--max-budget` | 预算 |
| `--mode 招标` | 交易模式 |
| `--hosted-only / --no-hosted-only` | 是否只要托管 |
| `--pages` | 每关键词页数，默认配置里是 8，请保持慢速 |
| `--headed / --no-headed` | 无头模式更容易被拦 |
| `--login` | 抓取前先登录 |
| `--config` | 覆盖 `config/default.yaml` |

默认关键词和预算在 `config/default.yaml`。类目工时、黑名话术在 `config/backend_profile.yaml`。

登录态文件（勿提交 git）：

- `data/storage_state.json`
- `data/cookies.json`（也可从浏览器插件导出 Cookie 放到这里）

## 输出

`data/runs/<时间>/`：

- `demands.json` / `demands.csv` 原始需求
- `scores.json` 评分
- `summary.json` 汇总
- `report.md` 当次分析

样例报告：`zbj demo-report` → `reports/sample/report.md`

## 合规

只用于你自己的账号研究公开需求、辅助投标决策。控制频率，遵守猪八戒用户协议与 robots 中对支付/合同等路径的限制。不要用本工具做未授权采集、撞库或绕过安全验证。

## 测试

```bash
pytest -q
```
