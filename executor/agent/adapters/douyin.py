from datetime import datetime, timezone
from hashlib import sha256

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from .base import BasePlatformAdapter, PageDiagnosticError, PlatformSpec
from .douyin_metrics import parse_douyin_home_text
from .douyin_videos import parse_douyin_work_list
from .douyin_comments import normalize_douyin_comments, select_recent_douyin_items


class DouyinAdapter(BasePlatformAdapter):
    published_works_url = "https://creator.douyin.com/creator-micro/content/manage"
    spec = PlatformSpec(
        name="抖音",
        publish_url="https://creator.douyin.com/creator-micro/content/upload",
        data_url="https://creator.douyin.com/creator-micro/home",
        selector_version="douyin-2026.09-home-3",
        combined_publish_text=True,
        title_selectors=("input[placeholder*='标题']", "input[placeholder*='作品标题']"),
        description_selectors=(
            "textarea[placeholder*='作品简介']",
            "textarea[placeholder*='简介']",
            "textarea[placeholder*='描述']",
            "[contenteditable='true']",
        ),
        publish_entry_texts=("高清发布",),
    )

    def _parse_visible_interactions(self, page, source: str) -> list[dict]:
        if source != "direct_message":
            return []
        rows = page.locator("li.semi-list-item").evaluate_all(
            """rows => rows.map(row => ({
                unread: row.querySelector('.semi-badge-count')?.textContent?.trim() || '',
                sender: row.querySelector('[class*="item-header-name-"]')?.textContent?.trim() || '',
                time: row.querySelector('[class*="item-header-time-"]')?.textContent?.trim() || '',
                content: row.querySelector('[class*="item-content-"]')?.textContent?.trim() || '',
                avatar: row.querySelector('.semi-avatar img')?.getAttribute('src') || '',
            }))"""
        )
        messages = []
        now = datetime.now(timezone.utc)
        for row in rows:
            if not row.get("unread") or not row.get("content"):
                continue
            sender = str(row.get("sender") or "未知用户")
            content = str(row["content"])
            time_label = str(row.get("time") or "")
            message_id = sha256(f"douyin|{sender}|{content}|{time_label}".encode("utf-8")).hexdigest()
            messages.append({
                "platform_message_id": f"douyin-dom-{message_id}",
                "interaction_type": "direct_message",
                "sender_name": sender,
                "sender_avatar_url": row.get("avatar") or None,
                "content": content,
                "subject_title": None,
                "platform_url": page.url,
                "occurred_at": now.isoformat(),
                "raw_payload": {"time_label": time_label, "unread_count": row.get("unread"), "source": "visible_inbox"},
            })
        return messages

    def _collect_recent_comments(self, page, work_limit: int = 30) -> list[dict]:
        pages = page.evaluate(
            """async ({ workLimit }) => {
                const works = [];
                let cursor = '';
                let hasMore = true;
                for (let pageNo = 0; pageNo < 4 && hasMore && works.length < workLimit; pageNo++) {
                    const response = await fetch(
                        `/aweme/v1/creator/item/list/?cursor=${encodeURIComponent(cursor)}&aid=2906`,
                        { credentials: 'same-origin' },
                    );
                    if (!response.ok) throw new Error(`作品评论列表请求失败 (${response.status})`);
                    const body = await response.json();
                    works.push(...(body.item_info_list || []));
                    hasMore = Boolean(body.has_more);
                    cursor = String(body.cursor || '');
                }
                const result = [];
                for (const work of works.slice(0, workLimit)) {
                    if (Number(work.comment_count || 0) <= 0) continue;
                    let commentCursor = 0;
                    let commentHasMore = true;
                    let comments = [];
                    for (let pageNo = 0; pageNo < 10 && commentHasMore; pageNo++) {
                        const params = new URLSearchParams({
                            cursor: String(commentCursor), count: '20', item_id: String(work.item_id),
                            sort: 'TIME', aid: '2906',
                        });
                        const response = await fetch(
                            `/aweme/v1/creator/comment/list/?${params}`,
                            { credentials: 'same-origin' },
                        );
                        if (!response.ok) throw new Error(`作品评论请求失败 (${response.status})`);
                        const body = await response.json();
                        comments.push(...(body.comment_info_list || []));
                        commentHasMore = Boolean(body.has_more);
                        commentCursor = Number(body.cursor || 0);
                        await new Promise(resolve => setTimeout(resolve, 120));
                    }
                    result.push({ work, payload: { comment_info_list: comments } });
                }
                return { works: works.slice(0, workLimit), pages: result };
            }""",
            {"workLimit": work_limit},
        )
        selected = select_recent_douyin_items(pages.get("works") or [], work_limit)
        selected_ids = {str(item.get("item_id")) for item in selected}
        messages = []
        for item in pages.get("pages") or []:
            if str(item.get("work", {}).get("item_id")) in selected_ids:
                messages.extend(normalize_douyin_comments(item["work"], item["payload"]))
        return messages

    def collect_interactions(self, payload: dict) -> dict:
        result = super().collect_interactions(payload)
        requested = set(payload.get("types") or ())
        if requested.intersection({"comment", "comment_reply"}):
            comments = self._collect_recent_comments(self._page(), work_limit=30)
            merged = {item["platform_message_id"]: item for item in result.get("messages", [])}
            merged.update({item["platform_message_id"]: item for item in comments})
            result["messages"] = list(merged.values())
            result["comment_scan_complete"] = True
            result["comment_work_limit"] = 30
        return result

    def _open_published_works(self, page) -> None:
        page.goto(self.published_works_url, wait_until="domcontentloaded", timeout=60_000)
        page.get_by_text("内容管理", exact=True).or_(
            page.get_by_text("作品管理", exact=True)
        ).first.wait_for(state="visible", timeout=30_000)
        published_tab = page.get_by_text("已发布", exact=True).first
        published_tab.wait_for(state="visible", timeout=30_000)
        published_tab.click()
        page.wait_for_timeout(1_000)
        challenge = self._challenge_reason(page)
        if challenge:
            raise RuntimeError(f"需要人工处理：{challenge}")

    def _fetch_work_list(
        self,
        page,
        *,
        recent_limit: int = 30,
        latest_known_video_id: str | None = None,
        target_video_id: str | None = None,
    ):
        return page.evaluate(
            """async ({ recentLimit, latestKnownVideoId, targetVideoId }) => {
                const all = [];
                let cursor = 0;
                let hasMore = true;
                let pages = 0;
                let foundKnown = false;
                let foundTarget = false;
                const isPublic = item => {
                    const status = item.status || {};
                    return !status.is_delete && !status.is_private && !status.is_prohibited
                        && (status.private_status == null || Number(status.private_status) === 0);
                };
                while (hasMore && pages < 25) {
                    const params = new URLSearchParams({
                        status: '0', count: '20', max_cursor: String(cursor),
                        scene: 'star_atlas', device_platform: 'android', aid: '1128',
                    });
                    const response = await fetch(
                        `/janus/douyin/creator/pc/work_list?${params}`,
                        { credentials: 'same-origin' },
                    );
                    if (!response.ok) throw new Error(`作品列表请求失败 (${response.status})`);
                    const body = await response.json();
                    const items = body.aweme_list || [];
                    all.push(...items);
                    foundKnown ||= Boolean(latestKnownVideoId && items.some(
                        item => String(item.aweme_id || item.item_id || '') === String(latestKnownVideoId)
                    ));
                    foundTarget ||= Boolean(targetVideoId && items.some(
                        item => String(item.aweme_id || item.item_id || '') === String(targetVideoId)
                    ));
                    hasMore = Boolean(body.has_more);
                    pages += 1;
                    if (targetVideoId && foundTarget) break;
                    const publicCount = all.filter(isPublic).length;
                    if (!targetVideoId && latestKnownVideoId && publicCount >= recentLimit && foundKnown) break;
                    const nextCursor = Number(body.max_cursor ?? body.cursor ?? 0);
                    if (hasMore && (!nextCursor || nextCursor === cursor)) break;
                    cursor = nextCursor;
                }
                return { aweme_list: all, has_more: hasMore, fetched_pages: pages };
            }""",
            {
                "recentLimit": recent_limit,
                "latestKnownVideoId": latest_known_video_id,
                "targetVideoId": target_video_id,
            },
        )

    def collect_account(self, payload: dict):
        page = self._page()
        page.goto(self.spec.data_url, wait_until="domcontentloaded", timeout=60_000)
        try:
            page.get_by_text("账号总览", exact=True).or_(
                page.get_by_text("数据总览", exact=True)
            ).first.wait_for(state="visible", timeout=30_000)
        except PlaywrightTimeoutError as exc:
            diagnosis = self.diagnose_page_failure(page, "抖音账号总览未在 30 秒内出现")
            raise PageDiagnosticError(
                f"抖音补采未进入账号总览：{diagnosis['operator_message']}；"
                f"当前页面：{diagnosis['page_url']}；证据：{diagnosis['screenshot_path'] or '截图保存失败'}",
                diagnosis,
            ) from exc
        page.bring_to_front()
        challenge = self._challenge_reason(page)
        if challenge:
            raise RuntimeError(f"需要人工处理：{challenge}")
        parsed = parse_douyin_home_text(page.locator("body").inner_text(timeout=5_000))
        if all(value is None for value in parsed["metrics"].values()):
            evidence = self._evidence(page, "抖音首页未解析到账号指标")
            raise RuntimeError(f"抖音首页指标结构已变化；证据：{evidence['screenshot_path']}")
        self._open_published_works(page)
        work_list = self._fetch_work_list(
            page,
            recent_limit=int(payload.get("recent_video_limit") or 30),
            latest_known_video_id=payload.get("latest_known_video_id"),
        )
        video_result = parse_douyin_work_list(work_list)
        latest_known_id = str(payload.get("latest_known_video_id") or "")
        if latest_known_id:
            recent_limit = int(payload.get("recent_video_limit") or 30)
            known_index = next(
                (index for index, item in enumerate(video_result["videos"]) if item["platform_video_id"] == latest_known_id),
                len(video_result["videos"]),
            )
            selected = []
            for index, item in enumerate(video_result["videos"]):
                if index < known_index or index < recent_limit:
                    selected.append(item)
            video_result["videos"] = selected
        parsed["metrics"]["published_count"] = video_result["published_count"]
        parsed["metric_scopes"]["published_count"] = "lifetime"
        parsed["missing_metrics"] = [key for key, value in parsed["metrics"].items() if value is None]
        parsed["completeness"] = "complete" if not parsed["missing_metrics"] else "partial"
        return {
            **parsed,
            "videos": video_result["videos"],
            "raw_payload": {
                "source": "creator_published_works",
                "platform": self.platform,
                "selector_version": self.spec.selector_version,
                "validation_status": self.spec.validation_status,
                "metric_scopes": parsed["metric_scopes"],
                "video_has_more": video_result["has_more"],
                "video_pages": work_list.get("fetched_pages"),
                "recent_video_limit": int(payload.get("recent_video_limit") or 30),
                "published_catalog_complete": (
                    payload.get("sync_mode") == "full_published"
                    and not video_result["has_more"]
                ) or (
                    not payload.get("latest_known_video_id")
                    and not video_result["has_more"]
                ),
                "page_url": page.url,
            },
        }

    def collect_video(self, payload: dict):
        page = self._page()
        self._open_published_works(page)
        target_id = str(payload.get("platform_video_id") or "")
        work_list = self._fetch_work_list(page, target_video_id=target_id)
        result = parse_douyin_work_list(work_list)
        videos = [item for item in result["videos"] if item["platform_video_id"] == target_id]
        if not videos:
            raise RuntimeError("未在已发布作品列表中找到该视频，作品可能已隐藏、删除或平台列表结构已变化")
        return {
            "videos": videos,
            "raw_payload": {
                "source": "creator_published_works",
                "video_pages": work_list.get("fetched_pages"),
            },
        }
