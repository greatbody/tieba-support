import asyncio
import json
import os
import re
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
import pymongo

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
KEYWORD = "数字经济"
TOTAL_PAGES = 10  # number of result pages to scrape

# Login credentials — set via environment variables or edit directly
PHONE = os.environ.get("SPOLICY_PHONE", "your_phone_number")
PASSWORD = os.environ.get("SPOLICY_PASSWORD", "your_password")

# MongoDB
MONGO_URI = os.environ.get("MONGO_URI", "mongodb://localhost:27017")
MONGO_DB = "zzdpt"
MONGO_COLLECTION = "shuju"

# MCP Server
SERVER_PARAMS = StdioServerParameters(
    command="npx",
    args=["-y", "chrome-devtools-mcp@0.12.1"],
    env=None,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def get_text(result) -> str:
    """Safely extract text from an MCP tool result."""
    if not result.content:
        return ""
    content = result.content[0]
    # TextContent has a .text attribute; other types (ImageContent etc.) do not
    return getattr(content, "text", "")


def extract_value(result) -> str:
    """
    evaluate_script returns a markdown-wrapped response like:

        # evaluate_script response
        Script ran on page and returned:
        ```json
        "<actual value>"
        ```

    This helper strips the wrapper and returns the raw inner value string.
    If the inner value is a JSON-encoded string (double-encoded), it is
    unwrapped once so callers get the original string.
    """
    text = get_text(result).strip()

    # Strip markdown fenced code block if present
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fence_match:
        text = fence_match.group(1).strip()

    # If the value is a JSON-encoded string (starts/ends with quotes),
    # unwrap it once so callers receive the actual string content.
    if text.startswith('"') and text.endswith('"'):
        try:
            text = json.loads(text)
        except json.JSONDecodeError:
            pass

    return text


async def get_snapshot(session: ClientSession) -> str:
    """
    Take an accessibility snapshot and return the raw plain-text tree.
    Format produced by chrome-devtools-mcp:
        uid=1_0 RootWebArea "page title" url="..."
          uid=1_1 generic
            uid=1_2 button "label"
            ...
    """
    raw = await session.call_tool("take_snapshot", {})
    return get_text(raw)


def find_uid(
    snapshot_text: str, *, role: str | None = None, name_contains: str | None = None
) -> str | None:
    """
    Search the plain-text accessibility snapshot for the first line that
    matches the given role and/or name fragment.
    Each line looks like:   uid=1_5 button "全国"
    Returns the uid string (e.g. "1_5") or None.
    """
    for line in snapshot_text.splitlines():
        line = line.strip()
        # Extract uid
        uid_match = re.match(r"uid=(\S+)", line)
        if not uid_match:
            continue
        uid = uid_match.group(1)

        # Extract role (second token)
        parts = line.split(None, 2)  # ["uid=1_5", "button", '"全国"...']
        if len(parts) < 2:
            continue
        node_role = parts[1]

        # Extract name from first quoted string on the line
        name_match = re.search(r'"([^"]*)"', line)
        node_name = name_match.group(1) if name_match else ""

        role_ok = (role is None) or (node_role == role)
        name_ok = (name_contains is None) or (name_contains in node_name)

        if role_ok and name_ok:
            return uid

    return None


def collect_uids_by_role(snapshot_text: str, role: str) -> list[str]:
    """Return all uids in the snapshot that have the given role."""
    uids = []
    for line in snapshot_text.splitlines():
        line = line.strip()
        uid_match = re.match(r"uid=(\S+)", line)
        if not uid_match:
            continue
        parts = line.split(None, 2)
        if len(parts) >= 2 and parts[1] == role:
            uids.append(uid_match.group(1))
    return uids


async def scroll_page(session: ClientSession, pixels: int = 1700) -> None:
    """Scroll the page down by the given number of pixels via JS."""
    scroll_script = f"() => window.scrollBy(0, {pixels})"
    await session.call_tool("evaluate_script", {"function": scroll_script})
    await asyncio.sleep(1)


async def wait_for_selector(
    session: ClientSession, selector: str, timeout: int = 10
) -> None:
    """Poll until the CSS selector matches at least one element, or timeout."""
    for _ in range(timeout):
        check = f"() => document.querySelectorAll('{selector}').length > 0"
        result = await session.call_tool("evaluate_script", {"function": check})
        value = extract_value(result).strip().lower()
        if value == "true":
            return
        await asyncio.sleep(1)


# ---------------------------------------------------------------------------
# Login
# ---------------------------------------------------------------------------

# Sentinel detail URL used only to trigger the login dialog
_LOGIN_TRIGGER_URL = "https://www.spolicy.com/detail?id=69a19999506b738a9c1d8845"


async def _is_login_dialog_present(session: ClientSession) -> bool:
    """Return True if the login dialog is currently visible on the page."""
    snapshot = await get_snapshot(session)
    # The login dialog contains a textbox with placeholder '请输入登录手机号'
    uid = find_uid(snapshot, role="textbox", name_contains="请输入登录手机号")
    return uid is not None


async def login(session: ClientSession) -> None:
    """
    Trigger the login dialog (by visiting a gated detail page), then fill
    phone + password and submit.  After login, navigate back to the search URL.
    The login dialog only appears when the site requires authentication.
    """
    # Navigate to a detail page to trigger the login dialog
    print("正在通过详情页触发登录弹窗...")
    await session.call_tool("navigate_page", {"url": _LOGIN_TRIGGER_URL})
    await asyncio.sleep(5)

    if not await _is_login_dialog_present(session):
        print("  未检测到登录弹窗，可能已登录或无需登录。")
        return

    print("  检测到登录弹窗，正在填写账号信息...")
    snapshot = await get_snapshot(session)

    # Phone field
    phone_uid = find_uid(snapshot, role="textbox", name_contains="请输入登录手机号")
    if phone_uid:
        await session.call_tool("fill", {"uid": phone_uid, "value": PHONE})
        await asyncio.sleep(0.5)

    # Password field
    password_uid = find_uid(snapshot, role="textbox", name_contains="请输入登录密码")
    if password_uid is None:
        textbox_uids = collect_uids_by_role(snapshot, "textbox")
        if len(textbox_uids) >= 2:
            password_uid = textbox_uids[1]
    if password_uid:
        await session.call_tool("fill", {"uid": password_uid, "value": PASSWORD})
        await asyncio.sleep(0.5)

    # Submit button — labelled "登录" (not "微信登录" or "免费注册")
    snapshot = await get_snapshot(session)
    submit_uid = find_uid(snapshot, role="button", name_contains="登录")
    # Exclude "微信登录" — keep only the plain "登录" button
    if submit_uid:
        # Verify it's not "微信登录"
        for line in snapshot.splitlines():
            if f"uid={submit_uid}" in line and "微信" in line:
                submit_uid = None
                break

    if submit_uid is None:
        # Re-search excluding 微信
        for line in snapshot.splitlines():
            uid_m = re.match(r"\s*uid=(\S+)", line)
            if not uid_m:
                continue
            parts = line.strip().split(None, 2)
            if len(parts) < 2 or parts[1] != "button":
                continue
            name_m = re.search(r'"([^"]*)"', line)
            name = name_m.group(1) if name_m else ""
            if name == "登录":
                submit_uid = uid_m.group(1)
                break

    if submit_uid:
        await session.call_tool("click", {"uid": submit_uid})
        print("  已提交登录，等待跳转...")
        await asyncio.sleep(5)
    else:
        print("  警告：未找到登录提交按钮。")

    # Navigate back to the search page
    search_url = f"https://www.spolicy.com/search?keyword={KEYWORD}&type=0"
    print(f"  正在返回搜索结果页...")
    await session.call_tool("navigate_page", {"url": search_url})
    await asyncio.sleep(5)


# ---------------------------------------------------------------------------
# Data extraction (one page)
# ---------------------------------------------------------------------------

EXTRACTION_SCRIPT = """
() => {
  const results = [];
  const links = Array.from(document.querySelectorAll('a[href*="/detail?id="]'));
  links.forEach(link => {
    const title = link.innerText.split('\\n')[0].trim();
    const url   = link.href;

    // Content snippet: second line of link text, or sibling div
    let neirong = '';
    const lines = link.innerText.split('\\n').map(s => s.trim()).filter(Boolean);
    if (lines.length > 1) neirong = lines.slice(1).join(' ');

    let source = '';
    let date   = '';

    // Walk up to find the card container (up to 3 levels)
    let container = link.parentElement;
    for (let i = 0; i < 3 && container; i++) {
      const text = container.innerText || '';
      const srcMatch  = text.match(/发布网站[：:](.*?)(?:\\n|$)/);
      const dateMatch = text.match(/发布时间[：:](.*?)(?:\\n|$)/);
      if (srcMatch)  source = srcMatch[1].trim();
      if (dateMatch) date   = dateMatch[1].trim();
      if (source && date) break;
      container = container.parentElement;
    }

    if (title) results.push({ title, url, neirong, source, date });
  });
  return JSON.stringify(results);
}
"""


async def extract_page_data(session: ClientSession) -> list[dict]:
    """Run the extraction script and return parsed list of records."""
    result = await session.call_tool("evaluate_script", {"function": EXTRACTION_SCRIPT})
    text = extract_value(result).strip()
    try:
        data = json.loads(text)
        return data if isinstance(data, list) else []
    except (json.JSONDecodeError, TypeError):
        print(f"  警告：无法解析提取结果：{text[:300]}")
        return []


# ---------------------------------------------------------------------------
# Pagination
# ---------------------------------------------------------------------------


async def go_to_next_page(session: ClientSession, current_page: int) -> bool:
    """
    Click the next-page button.  Returns True if successful, False if not found.
    Strategy: look for a button/link labelled with current_page+1 or '下一页'.
    """
    snapshot = await get_snapshot(session)
    next_page_str = str(current_page + 1)

    # Try "下一页" first
    uid = find_uid(snapshot, name_contains="下一页")
    if uid is None:
        uid = find_uid(snapshot, name_contains=next_page_str)
    if uid is None:
        # Fallback: JS click on a pagination button containing the page number
        js = f"""
        () => {{
          const buttons = Array.from(document.querySelectorAll(
            'button, a, li, span'
          ));
          const btn = buttons.find(el =>
            el.innerText.trim() === '{next_page_str}' ||
            el.innerText.trim() === '下一页'
          );
          if (btn) {{ btn.click(); return true; }}
          return false;
        }}
        """
        result = await session.call_tool("evaluate_script", {"function": js})
        clicked = extract_value(result).strip().lower() == "true"
        if clicked:
            await asyncio.sleep(3)
            return True
        return False

    await session.call_tool("click", {"uid": uid})
    await asyncio.sleep(3)
    return True


# ---------------------------------------------------------------------------
# Main scraper
# ---------------------------------------------------------------------------


async def run_scraper():
    print(f"--- 启动 MCP 爬虫，关键词：'{KEYWORD}'，共 {TOTAL_PAGES} 页 ---")

    # MongoDB setup — optional; scraper continues even if Mongo is unavailable
    mongo_client = None
    collection = None
    try:
        mongo_client = pymongo.MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
        # Force a connection check
        mongo_client.admin.command("ping")
        db = mongo_client[MONGO_DB]
        collection = db[MONGO_COLLECTION]
        print(f"已连接 MongoDB：{MONGO_DB}.{MONGO_COLLECTION}")
    except Exception as e:
        print(f"警告：MongoDB 不可用（{e}），结果将仅打印到标准输出。")

    all_records: list[dict] = []

    async with stdio_client(SERVER_PARAMS) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            # ----------------------------------------------------------------
            # 1. Navigate to search results
            # ----------------------------------------------------------------
            search_url = f"https://www.spolicy.com/search?keyword={KEYWORD}&type=0"
            print(f"正在导航到：{search_url}")
            await session.call_tool("new_page", {"url": search_url})
            await asyncio.sleep(8)

            # ----------------------------------------------------------------
            # 2. Login if required
            # ----------------------------------------------------------------
            await login(session)

            # ----------------------------------------------------------------
            # 3. Paginate and scrape
            # ----------------------------------------------------------------
            for page_num in range(1, TOTAL_PAGES + 1):
                print(f"\n--- 第 {page_num}/{TOTAL_PAGES} 页 ---")

                # Scroll to trigger lazy-loaded content
                print("  正在滚动页面以加载内容...")
                for _ in range(3):
                    await scroll_page(session, pixels=800)
                await asyncio.sleep(2)

                # Wait for result links to appear
                await wait_for_selector(session, 'a[href*="/detail?id="]', timeout=10)

                # Extract data from current page
                print("  正在提取数据...")
                records = await extract_page_data(session)
                print(f"  第 {page_num} 页共找到 {len(records)} 条记录。")
                all_records.extend(records)

                # Persist page records to MongoDB (if available)
                if records:
                    for rec in records:
                        rec["keyword"] = KEYWORD
                        rec["page"] = page_num
                    if collection is not None:
                        try:
                            result = collection.insert_many(records)
                            print(
                                f"  已将 {len(result.inserted_ids)} 条记录保存到 MongoDB。"
                            )
                        except Exception as e:
                            print(f"  警告：MongoDB 写入失败：{e}")
                    else:
                        # Fallback: print to stdout as JSON
                        print("  [stdout] " + json.dumps(records, ensure_ascii=False))

                # Navigate to next page (skip on last iteration)
                if page_num < TOTAL_PAGES:
                    print(f"  正在跳转到第 {page_num + 1} 页...")
                    # Scroll back to top for pagination controls
                    await session.call_tool(
                        "evaluate_script", {"function": "() => window.scrollTo(0, 0)"}
                    )
                    await asyncio.sleep(1)
                    success = await go_to_next_page(session, page_num)
                    if not success:
                        print("  未找到下一页按钮，提前终止。")
                        break
                    await asyncio.sleep(3)

    # ----------------------------------------------------------------
    # 4. Summary
    # ----------------------------------------------------------------
    print(f"\n--- 完成。共爬取 {len(all_records)} 条记录 ---")
    if mongo_client is not None:
        mongo_client.close()


if __name__ == "__main__":
    try:
        asyncio.run(run_scraper())
    except KeyboardInterrupt:
        print("\n已被用户中断。")
    except Exception as e:
        import traceback

        traceback.print_exc()
        print(f"\n发生错误：{e}")
