# spolicy.com 爬虫 — 原始版本 vs MCP 版本对比

## 概述

两个脚本都使用关键词 `数字经济` 从 [spolicy.com](https://www.spolicy.com) 抓取政策文件，但它们在浏览器自动化的实现方式上有本质区别。

---

## 原始版本（`zzdpt.py`）

**技术路线：** 通过 Chrome DevTools Protocol（CDP）直接调用 Playwright 进行浏览器自动化

### 功能说明

1. 通过 `subprocess` 以 `--remote-debugging-port=7899` 参数启动本地 Chrome 浏览器。
2. 使用 Playwright 通过 CDP 连接到该 Chrome 实例。
3. 导航到 `https://www.spolicy.com/`，并模拟以下 UI 操作：
   - 点击搜索按钮，输入关键词 `数字经济`。
   - 滚动页面并点击翻页按钮（最多翻 10 页）。
   - 遇到登录弹窗时自动填写手机号和密码。
4. 对每页的每条结果提取以下字段：
   - `title` — 文档标题
   - `neirong` — 内容摘要
   - `fabu` — 发布机构
   - `jishu` — 技术分类
   - `shujian` — 发布日期
5. 将每条记录存入本地 **MongoDB** 数据库（集合：`zzdpt.shuju`）。

### 原始代码中的已知问题

- 第 64–65 行使用了从未定义的变量 `next`（应为 `next_button`，但 `next_button` 被赋值为 `.click()` 的返回值 `None`，而非定位器对象）。运行时会抛出 `NameError` / `AttributeError`。
- 第 70 行的 `collection.insert_one(dit)` 在循环体外，只会插入**最后一条**记录，而非所有记录。
- 硬编码了 Windows 路径（`C:\Users\林\...`）和明文账号密码（`shoujihao`、`mima`），移植性差且存在安全隐患。
- 全程使用 `time.sleep()` 而非 Playwright 内置的异步等待机制，稳定性较差。

---

## MCP 版本（`zzdpt_mcp_flow.py`）

**技术路线：** 通过 [模型上下文协议（MCP）](https://github.com/modelcontextprotocol) 和 `chrome-devtools-mcp` 服务端进行浏览器自动化

### 功能说明

1. 通过 `npx` 启动 MCP 服务端 `chrome-devtools-mcp@0.12.1`，并建立基于 `asyncio` 的 MCP `ClientSession` 连接。
2. **多页抓取逻辑**：支持循环处理 `TOTAL_PAGES`（默认为 10 页），并能自动点击“下一页”按钮。
3. **登录处理**：
   - 自动检测并处理登录弹窗。
   - 使用环境变量（`SPOLICY_PHONE`, `SPOLICY_PASSWORD`）安全地填充并提交登录表单。
4. **动态加载与滚动**：内置 `scroll_page` 函数，通过模拟滚动触发懒加载内容。
5. **数据提取**：通过 `evaluate_script` 注入 JS，从 DOM 中精确提取 `title`（标题）、`url`（链接）、`neirong`（内容摘要）、`source`（发布网站）和 `date`（发布时间）。
6. **数据持久化**：支持连接本地 **MongoDB**（`zzdpt.shuju`），并使用 `insert_many` 批量保存每页结果。

### 相比原始版本的改进之处

| 能力对比 | 原始版本 | MCP 版本 |
|---|---|---|
| 跨平台兼容性 | 否（仅限 Windows 路径） | 是 |
| 异步 / 现代 Python 写法 | 否 | 是（使用 `asyncio`） |
| 无硬编码账号密码 | 否 | 是（支持环境变量） |
| 直接 URL 导航 | 否 | 是 |
| 结构化 JS 数据提取 | 部分（XPath 定位器） | 是（CSS 选择器 + 正则） |
| **数据入库逻辑** | 仅存单条（含 Bug） | 批量入库（`insert_many`） |

---

## 总结

`zzdpt_mcp_flow.py` 现在是一个功能完整的爬虫版本。它不仅通过 MCP 协议实现了标准化的浏览器自动化控制，还修复了原始版本中的逻辑错误，支持登录鉴权、多页翻页、懒加载处理以及 MongoDB 结构化存储，具有更好的可移植性和稳定性。
