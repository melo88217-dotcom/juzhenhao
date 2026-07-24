from agent.adapters import ADAPTERS
from agent.adapters.interactions import extract_interactions
from agent.adapters.douyin_comments import normalize_douyin_comments, select_recent_douyin_items
from agent.adapters.platforms import PlatformAdapter, parse_metric_number
from agent.adapters.base import extract_metrics_from_json, extract_videos_from_json
from agent.adapters.douyin_metrics import parse_douyin_home_text
from agent.adapters.douyin_videos import parse_douyin_work_list
from agent.adapters.kuaishou_videos import parse_kuaishou_work_list
from agent.adapters.xiaohongshu_videos import parse_xiaohongshu_note_list
import agent.adapters.kuaishou as kuaishou_adapter
import agent.adapters.wechat_channels as wechat_channels_adapter
from agent.adapters.wechat_channels_posts import parse_wechat_channels_post_pages
from agent.main import ExecutorAgent
import agent.main as executor_main
from playwright.sync_api import Error as PlaywrightError, TimeoutError as PlaywrightTimeoutError, sync_playwright


def test_publish_payload_is_materialized_into_local_cache(tmp_path) -> None:
    payload = {
        "asset": {
            "id": "asset-1",
            "video_download_url": "/executors/assets/asset-1/video",
            "cover_download_url": "/executors/assets/asset-1/cover",
        }
    }
    calls: list[tuple[str, object]] = []

    def download(url: str, destination):
        calls.append((url, destination))
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(b"file")
        return destination

    result = executor_main.materialize_publish_payload(payload, tmp_path, download)
    assert result["asset"]["video_path"].endswith("asset-1\\video.mp4")
    assert result["asset"]["cover_path"].endswith("asset-1\\cover.jpg")
    assert len(calls) == 2


def test_parse_metric_number() -> None:
    assert parse_metric_number("12,345") == 12345
    assert parse_metric_number("6.51万") == 65100
    assert parse_metric_number("1.2亿") == 120000000
    assert parse_metric_number("暂无数据") is None


def test_extract_metrics_from_creator_json_response() -> None:
    payload = {
        "data": {
            "fans_count": "12.3万",
            "play_count": 456789,
            "like_count": "8,765",
            "comment_count": 321,
            "item_count": 48,
        }
    }
    assert extract_metrics_from_json(payload) == {
        "followers": 123000,
        "plays": 456789,
        "likes": 8765,
        "comments": 321,
        "published_count": 48,
    }


def test_extract_videos_from_creator_json_response() -> None:
    payload = {"data": {"items": [{
        "item_id": "video-123",
        "title": "授权账号作品",
        "play_count": 1234,
        "like_count": 56,
        "comment_count": 7,
        "publish_time": 1782864000,
    }]}}
    videos = extract_videos_from_json(payload)
    assert videos[0]["platform_video_id"] == "video-123"
    assert videos[0]["plays"] == 1234


def test_douyin_uses_creator_home_for_metrics_and_published_page_for_videos() -> None:
    assert ADAPTERS["douyin"].spec.data_url == "https://creator.douyin.com/creator-micro/home"
    assert ADAPTERS["douyin"].published_works_url == "https://creator.douyin.com/creator-micro/content/manage"


def test_xiaohongshu_uses_current_official_login_page() -> None:
    assert ADAPTERS["xiaohongshu"].spec.login_url == "https://creator.xiaohongshu.com/login"
    assert "/data/overview" not in ADAPTERS["xiaohongshu"].spec.login_url


def test_xiaohongshu_does_not_collect_from_removed_data_overview_page() -> None:
    assert ADAPTERS["xiaohongshu"].spec.data_url == "https://creator.xiaohongshu.com/new/home"


def test_xiaohongshu_account_metrics_ignore_telemetry_responses() -> None:
    adapter = ADAPTERS["xiaohongshu"]("xiaohongshu", object())  # type: ignore[arg-type]
    captured = [
        ("https://apm-fe.xiaohongshu.com/api/data", {"view_count": 897673}),
        ("https://t2.xiaohongshu.com/api/v2/collect", {"fans_count": 999}),
        (
            "https://creator.xiaohongshu.com/api/galaxy/v2/creator/datacenter/account/base",
            {"data": {"fans_count": 7, "play_count": 32}},
        ),
    ]

    assert adapter._extract_captured_metrics(captured) == {"followers": 7, "plays": 32}


def test_douyin_combines_title_description_and_topics_for_current_publish_editor() -> None:
    adapter = ADAPTERS["douyin"]("douyin", object())  # type: ignore[arg-type]

    title, description = adapter._publish_fields({
        "title": "测试000",
        "description": "测试111",
        "topics": ["#测试", "装修", "#111"],
    })

    assert title == ""
    assert description == "测试000\n测试111\n#测试 #装修 #111"


def test_fill_first_only_succeeds_when_browser_contains_expected_text() -> None:
    class Locator:
        first = None

        def __init__(self) -> None:
            self.first = self

        def count(self) -> int:
            return 1

        def is_visible(self, **_: object) -> bool:
            return True

        def fill(self, _value: str) -> None:
            pass

        def evaluate(self, _script: str) -> str:
            return ""

    class Page:
        def locator(self, _selector: str) -> Locator:
            return Locator()

    assert ADAPTERS["douyin"]._fill_first(Page(), ("[contenteditable='true']",), "应写入的文字") is False


def test_douyin_fills_current_visible_description_editor() -> None:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.set_content("""
                <input placeholder="填写作品标题，为作品获得更多流量">
                <textarea placeholder="添加作品简介"></textarea>
            """)
            value = "测试000\n测试111\n#测试 #装修 #111"

            filled = ADAPTERS["douyin"]._fill_first(
                page,
                ADAPTERS["douyin"].spec.description_selectors,
                value,
            )

            assert filled is True
            assert page.locator("textarea").input_value() == value
        finally:
            browser.close()


def test_parse_douyin_home_metrics_with_explicit_scopes() -> None:
    text = """
    抖音号：74034270861
    关注\n58\n粉丝\n3442\n获赞\n729
    数据总览\n近期作品\n直播数据\n时间\n近7日
    播放量\n播放量\n32\n较前7日+11
    主页访问量\n21\n作品点赞\n0\n作品分享\n0\n作品评论\n0
    净增粉丝\n-2
    """

    parsed = parse_douyin_home_text(text)

    assert parsed["metrics"] == {
        "followers": 3442,
        "plays": 32,
        "likes": 729,
        "comments": 0,
        "published_count": None,
    }
    assert parsed["metric_scopes"] == {
        "followers": "lifetime",
        "plays": "last_7_days",
        "likes": "lifetime",
        "comments": "last_7_days",
        "published_count": "unavailable",
    }
    assert parsed["completeness"] == "partial"


def test_parse_kuaishou_home_metrics_from_authorized_profile() -> None:
    text = """
    数据中心
    最新作品
    数据概览
    近期作品
    时间 近7天
    播放量 昨日 +12
    1.2万
    点赞量 昨日 +3
    345
    净增粉丝量 昨日 +1
    8
    完播率
    36.5%
    评论量 昨日 +2
    67
    分享量 昨日 +0
    9
    """

    parsed = kuaishou_adapter.parse_kuaishou_home_text(text)

    assert parsed["metrics"] == {
        "followers": None,
        "plays": 12_000,
        "likes": 345,
        "comments": 67,
        "published_count": None,
    }
    assert parsed["metric_scopes"] == {
        "followers": "unavailable",
        "plays": "last_7_days",
        "likes": "last_7_days",
        "comments": "last_7_days",
        "published_count": "unavailable",
    }
    assert parsed["extra_metrics"] == {
        "net_follower_delta": 8,
        "completion_rate": 36.5,
        "shares": 9,
    }
    assert parsed["completeness"] == "partial"


def test_parse_kuaishou_profile_menu_followers_uses_lifetime_count_not_net_growth() -> None:
    assert kuaishou_adapter.parse_kuaishou_profile_followers("设计师小美\n3 粉丝\n1 关注\n156 获赞") == 3
    assert kuaishou_adapter.parse_kuaishou_profile_followers("粉丝 1.2万\n关注 6") == 12_000
    assert kuaishou_adapter.parse_kuaishou_profile_followers("净增粉丝量 昨日 +8") is None


def test_kuaishou_visible_metrics_promote_profile_menu_followers_to_lifetime(monkeypatch) -> None:
    class Body:
        first = None

        def __init__(self) -> None:
            self.first = self

        def inner_text(self, **_: object) -> str:
            return "播放量 昨日 +0 128 点赞量 昨日 +0 16 评论量 昨日 +0 4"

    class Page:
        def locator(self, _selector: str) -> Body:
            return Body()

    adapter = ADAPTERS["kuaishou"]("kuaishou", object())  # type: ignore[arg-type]
    monkeypatch.setattr(adapter, "_read_profile_followers", lambda _page: 3)

    parsed = adapter._parse_visible_metrics(Page())  # type: ignore[arg-type]

    assert parsed["metrics"]["followers"] == 3
    assert parsed["metric_scopes"]["followers"] == "lifetime"
    assert "followers" not in parsed["missing_metrics"]
    assert parsed["extra_metrics"]["followers_source"] == "profile_menu"


def test_parse_wechat_channels_home_profile_while_yesterday_data_is_loading() -> None:
    parsed = wechat_channels_adapter.parse_wechat_channels_home_text("""
        设计师-小美.
        申请认证
        视频号ID:sphj1jy4bWwP9Bn
        视频 21  关注者 52
        昨日数据
    """)

    assert parsed["metrics"] == {
        "followers": 52,
        "plays": None,
        "likes": None,
        "comments": None,
        "published_count": 21,
    }
    assert parsed["metric_scopes"]["followers"] == "lifetime"
    assert parsed["metric_scopes"]["published_count"] == "lifetime"
    assert parsed["completeness"] == "partial"


def test_wechat_channels_waits_for_profile_and_reloads_once_after_blank_page() -> None:
    class Page:
        wait_calls = 0
        reload_calls = 0

        def wait_for_function(self, expression: str, **kwargs: object) -> None:
            self.wait_calls += 1
            assert "视频号ID" in expression
            assert "关注者" in expression
            assert kwargs["timeout"] == 20_000
            if self.wait_calls == 1:
                raise PlaywrightTimeoutError("blank page")

        def reload(self, **kwargs: object) -> None:
            self.reload_calls += 1
            assert kwargs["wait_until"] == "domcontentloaded"

    page = Page()
    adapter = ADAPTERS["wechat_channels"]("wechat_channels", object())  # type: ignore[arg-type]

    adapter._wait_for_account_data(page)  # type: ignore[arg-type]

    assert page.wait_calls == 2
    assert page.reload_calls == 1


def test_wechat_channels_wait_expression_is_valid_in_real_browser() -> None:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.set_content("<main>视频号ID: sph-test 关注者 52</main>")
            adapter = ADAPTERS["wechat_channels"]("wechat_channels", object())  # type: ignore[arg-type]
            adapter._wait_for_account_data(page)
        finally:
            browser.close()


def test_wechat_channels_parser_keeps_only_public_published_video_and_image_posts() -> None:
    parsed = parse_wechat_channels_post_pages([
        {
            "data": {
                "totalCount": 4,
                "list": [
                    {
                        "objectId": "public-video",
                        "createTime": 1_720_000_000,
                        "visibleType": 1,
                        "status": 1,
                        "desc": {
                            "description": "公开视频",
                            "mediaType": 4,
                            "media": [{"thumbUrl": "https://example.com/video.jpg"}],
                        },
                        "readCount": 120,
                        "likeCount": 12,
                        "commentCount": 3,
                        "forwardCount": 2,
                    },
                    {
                        "objectId": "public-image",
                        "createTime": 1_719_000_000,
                        "visibleType": 1,
                        "status": 1,
                        "desc": {
                            "description": "公开图文",
                            "mediaType": 2,
                            "media": [{"thumbUrl": "https://example.com/image.jpg"}],
                        },
                        "readCount": 80,
                        "likeCount": 8,
                        "commentCount": 1,
                    },
                    {
                        "objectId": "private-video",
                        "createTime": 1_718_000_000,
                        "visibleType": 3,
                        "status": 1,
                        "desc": {"description": "仅自己可见", "mediaType": 4, "media": [{}]},
                    },
                    {
                        "objectId": "reviewing-video",
                        "createTime": 1_717_000_000,
                        "visibleType": 1,
                        "status": 1,
                        "statusText": "审核中",
                        "desc": {"description": "审核中", "mediaType": 4, "media": [{}]},
                    },
                ],
            }
        }
    ])

    assert [item["platform_video_id"] for item in parsed["videos"]] == ["public-video", "public-image"]
    assert parsed["videos"][0]["plays"] == 120
    assert parsed["videos"][0]["shares"] == 2
    assert parsed["videos"][1]["shares"] is None
    assert parsed["videos"][1]["raw_payload"]["content_type"] == "image"


def test_wechat_channels_adapter_supports_recent_full_and_single_post_refresh() -> None:
    adapter_type = ADAPTERS["wechat_channels"]

    assert "collect_account" in adapter_type.__dict__
    assert "collect_video" in adapter_type.__dict__


def test_wechat_channels_post_list_wait_reloads_once_until_api_response_arrives() -> None:
    captured: list[tuple[str, dict, dict]] = []

    class Page:
        wait_calls = 0
        reload_calls = 0

        def wait_for_timeout(self, _milliseconds: int) -> None:
            self.wait_calls += 1
            if self.reload_calls == 1:
                captured.append(("https://channels.weixin.qq.com/post/post_list", {}, {"data": {"list": []}}))

        def reload(self, **kwargs: object) -> None:
            self.reload_calls += 1
            assert kwargs["wait_until"] == "domcontentloaded"

    page = Page()
    adapter = ADAPTERS["wechat_channels"]("wechat_channels", object())  # type: ignore[arg-type]

    adapter._wait_for_post_list_response(page, captured)  # type: ignore[arg-type]

    assert page.reload_calls == 1
    assert len(captured) == 1


def test_wechat_channels_single_refresh_marks_missing_private_or_deleted_post_unpublished(monkeypatch) -> None:
    adapter = ADAPTERS["wechat_channels"]("wechat_channels", object())  # type: ignore[arg-type]
    monkeypatch.setattr(adapter, "_page", lambda: object())
    monkeypatch.setattr(
        adapter,
        "_fetch_published_posts",
        lambda *_args, **_kwargs: {"pages": [], "catalog_complete": True, "fetched_pages": 1},
    )

    result = adapter.collect_video({"platform_video_id": "old-private-post"})

    assert result["videos"] == [{"platform_video_id": "old-private-post", "is_published": False}]

def test_kuaishou_collection_uses_visible_profile_metrics_when_api_capture_is_empty(monkeypatch) -> None:
    class BodyLocator:
        first = None

        def __init__(self, text: str) -> None:
            self.text = text
            self.first = self

        def inner_text(self, **_: object) -> str:
            return self.text

        def count(self) -> int:
            return 1

    class ProfilePage:
        url = "https://cp.kuaishou.com/profile"

        def __init__(self, text: str) -> None:
            self.text = text

        def on(self, *_: object) -> None:
            pass

        def remove_listener(self, *_: object) -> None:
            pass

        def goto(self, *_: object, **__: object) -> None:
            pass

        def wait_for_timeout(self, *_: object) -> None:
            pass

        def bring_to_front(self) -> None:
            pass

        def locator(self, _selector: str) -> BodyLocator:
            return BodyLocator(self.text)

    page = ProfilePage("""
        数据中心 数据概览 时间 近7天
        播放量 昨日 +0\n128
        点赞量 昨日 +0\n16
        净增粉丝量 昨日 +0\n3
        完播率\n25.5%
        评论量 昨日 +0\n4
        分享量 昨日 +0\n2
    """)
    adapter = ADAPTERS["kuaishou"]("kuaishou", FakeContext(page))  # type: ignore[arg-type]
    monkeypatch.setattr(adapter, "_fetch_published_works", lambda *_args, **_kwargs: {
        "data": {"list": [], "total": 0}
    })

    result = adapter.collect_account({})

    assert result["metrics"]["plays"] == 128
    assert result["metrics"]["likes"] == 16
    assert result["metrics"]["comments"] == 4
    assert result["raw_payload"]["extra_metrics"]["net_follower_delta"] == 3
    assert result["completeness"] == "partial"


def test_kuaishou_collection_tolerates_same_url_redirect_during_navigation() -> None:
    class RedirectingPage:
        url = "https://cp.kuaishou.com/profile"
        waited = False

        def goto(self, *_: object, **__: object) -> None:
            raise PlaywrightError(
                "Navigation to profile is interrupted by another navigation to https://cp.kuaishou.com/profile"
            )

        def wait_for_load_state(self, *_: object, **__: object) -> None:
            self.waited = True

    page = RedirectingPage()
    adapter = ADAPTERS["kuaishou"]("kuaishou", object())  # type: ignore[arg-type]

    adapter._navigate_to_data_page(page)

    assert page.waited is True


def test_parse_douyin_work_list_preserves_video_metrics() -> None:
    payload = {
        "aweme_list": [{
            "aweme_id": "7654983217992820834",
            "caption": "测试作品标题",
            "create_time": 1782314670,
            "share_url": "https://www.douyin.com/video/7654983217992820834",
            "statistics": {"play_count": 29, "digg_count": 3, "comment_count": 2},
            "video": {"cover": {"url_list": ["https://example.com/cover.jpg"]}},
            "status": {"is_private": False, "private_status": 0},
        }],
        "has_more": 0,
    }

    parsed = parse_douyin_work_list(payload)

    assert parsed["published_count"] == 1
    assert parsed["has_more"] is False
    assert parsed["videos"] == [{
        "platform_video_id": "7654983217992820834",
        "title": "测试作品标题",
        "published_at": "2026-06-24T15:24:30+00:00",
        "plays": 29,
        "likes": 3,
        "comments": 2,
        "shares": None,
        "is_published": True,
        "platform_url": "https://www.douyin.com/video/7654983217992820834",
        "cover_url": "https://example.com/cover.jpg",
    }]


def test_douyin_published_list_excludes_nested_private_status() -> None:
    parsed = parse_douyin_work_list({
        "aweme_list": [{
            "aweme_id": "published-tab-video",
            "caption": "已发布页作品",
            "create_time": 1782314670,
            "status": {"is_private": True, "private_status": 1},
            "statistics": {},
        }]
    })

    assert parsed["videos"] == []
    assert parsed["published_count"] == 0


def test_parse_kuaishou_published_work_list_preserves_video_metrics() -> None:
    parsed = parse_kuaishou_work_list({
        "data": {
            "photoList": [{
                "photoId": "3xexample",
                "caption": "快手已发布作品",
                "timestamp": 1782314670000,
                "viewCount": 1234,
                "likeCount": 56,
                "commentCount": 7,
                "shareCount": 8,
                "status": 1,
                "permission": 0,
                "coverUrl": "https://example.com/cover.jpg",
            }],
            "hasMore": False,
        }
    })

    assert parsed["published_count"] == 1
    assert parsed["has_more"] is False
    assert parsed["videos"][0] == {
        "platform_video_id": "3xexample",
        "title": "快手已发布作品",
        "published_at": "2026-06-24T15:24:30+00:00",
        "plays": 1234,
        "likes": 56,
        "comments": 7,
        "shares": 8,
        "is_published": True,
        "platform_url": "https://www.kuaishou.com/short-video/3xexample",
        "cover_url": "https://example.com/cover.jpg",
        "raw_payload": {"content_type": "video"},
    }


def test_kuaishou_published_work_list_excludes_private_and_deleted_items() -> None:
    parsed = parse_kuaishou_work_list({
        "data": {
            "list": [
                {"photoId": "public", "caption": "公开", "timestamp": 1782314670000, "permission": 0},
                {"photoId": "private", "caption": "私密", "timestamp": 1782314670000, "permission": 1},
                {"photoId": "deleted", "caption": "删除", "timestamp": 1782314670000, "isDeleted": True},
            ]
        }
    })

    assert [item["platform_video_id"] for item in parsed["videos"]] == ["public"]


def test_kuaishou_published_work_list_identifies_public_image_posts() -> None:
    parsed = parse_kuaishou_work_list({
        "data": {
            "list": [{
                "workId": "public-atlas",
                "title": "公开图文",
                "uploadTime": 1782314670000,
                "publishStatus": 4,
                "photoStatus": 0,
                "showAtlasIcon": True,
                "durationSecond": 0,
                "playCount": 88,
                "likeCount": 7,
                "commentCount": 2,
                "publishCoverUrl": "https://example.com/atlas.jpg",
            }]
        }
    })

    assert parsed["videos"][0]["platform_video_id"] == "public-atlas"
    assert parsed["videos"][0]["plays"] == 88
    assert parsed["videos"][0]["raw_payload"]["content_type"] == "image"


def test_kuaishou_adapter_supports_published_catalog_and_single_video_refresh() -> None:
    assert ADAPTERS["kuaishou"].published_works_url.startswith("https://cp.kuaishou.com/")
    assert "collect_video" in ADAPTERS["kuaishou"].__dict__


def test_kuaishou_single_video_refresh_marks_private_video_unpublished(monkeypatch) -> None:
    adapter = ADAPTERS["kuaishou"]("kuaishou", object())  # type: ignore[arg-type]
    monkeypatch.setattr(adapter, "_page", lambda: object())
    monkeypatch.setattr(adapter, "_fetch_published_works", lambda *_args, **_kwargs: {
        "data": {
            "list": [{
                "workId": "private-video",
                "title": "已转私密",
                "uploadTime": 1782314670000,
                "publishStatus": 4,
                "photoStatus": 1,
            }],
            "total": 1,
        }
    })

    result = adapter.collect_video({"platform_video_id": "private-video"})

    assert result["videos"] == [{"platform_video_id": "private-video", "is_published": False}]


def test_parse_xiaohongshu_published_video_preserves_metrics() -> None:
    parsed = parse_xiaohongshu_note_list({
        "data": {
            "notes": [{
                "id": "public-video",
                "display_title": "公开视频笔记",
                "type": "video",
                "tab_status": 1,
                "permission_code": 0,
                "visible_time": 1782314670,
                "view_count": 321,
                "likes": 12,
                "comments_count": 3,
                "shared_count": 4,
                "images_list": [{"url": "https://example.com/cover.jpg"}],
                "xsec_token": "token-value",
            }],
            "page": -1,
        }
    })

    assert parsed["published_count"] == 1
    assert parsed["has_more"] is False
    assert parsed["videos"] == [{
        "platform_video_id": "public-video",
        "title": "公开视频笔记",
        "published_at": "2026-06-24T15:24:30+00:00",
        "plays": 321,
        "likes": 12,
        "comments": 3,
        "shares": 4,
        "is_published": True,
        "platform_url": "https://www.xiaohongshu.com/explore/public-video?xsec_token=token-value",
        "cover_url": "https://example.com/cover.jpg",
        "raw_payload": {"content_type": "video"},
    }]


def test_xiaohongshu_list_includes_public_images_and_excludes_private_notes() -> None:
    parsed = parse_xiaohongshu_note_list({
        "data": {
            "notes": [
                {"id": "public-video", "display_title": "公开视频", "type": "video", "tab_status": 1, "permission_code": 0, "visible_time": 1782314670},
                {"id": "private-video", "display_title": "私密视频", "type": "video", "tab_status": 1, "permission_code": 1, "visible_time": 1782314670},
                {"id": "image-note", "display_title": "公开图文", "type": "normal", "tab_status": 1, "permission_code": 0, "visible_time": 1782314670},
            ],
            "page": -1,
        }
    })

    assert [item["platform_video_id"] for item in parsed["videos"]] == ["public-video", "image-note"]
    assert parsed["videos"][0]["raw_payload"]["content_type"] == "video"
    assert parsed["videos"][1]["raw_payload"]["content_type"] == "image"


def test_xiaohongshu_adapter_supports_full_catalog_and_single_video_refresh() -> None:
    assert ADAPTERS["xiaohongshu"].published_notes_url.endswith("/new/note-manager")
    assert "collect_video" in ADAPTERS["xiaohongshu"].__dict__


def test_xiaohongshu_single_refresh_marks_private_video_unpublished(monkeypatch) -> None:
    adapter = ADAPTERS["xiaohongshu"]("xiaohongshu", object())  # type: ignore[arg-type]
    monkeypatch.setattr(adapter, "_page", lambda: object())
    monkeypatch.setattr(adapter, "_fetch_published_notes", lambda *_args, **_kwargs: {
        "data": {
            "notes": [{
                "id": "private-video",
                "display_title": "已转私密",
                "type": "video",
                "tab_status": 1,
                "permission_code": 1,
                "visible_time": 1782314670,
            }],
            "page": -1,
        }
    })

    result = adapter.collect_video({"platform_video_id": "private-video"})

    assert result["videos"] == [{"platform_video_id": "private-video", "is_published": False}]


def test_xiaohongshu_published_fetch_tolerates_delayed_next_page() -> None:
    class Response:
        url = "https://creator.xiaohongshu.com/api/galaxy/v2/creator/note/user/posted?tab=1&page=0"

        def __init__(self, page: int, note_id: str) -> None:
            self.page = page
            self.note_id = note_id

        def json(self) -> dict:
            return {"data": {"notes": [{"id": self.note_id}], "page": self.page}}

    class Locator:
        first = None

        def __init__(self, page=None) -> None:
            self.first = self
            self.page = page

        def wait_for(self, **_kwargs) -> None:
            pass

        def click(self) -> None:
            self.page.callback(Response(1, "first"))

        def evaluate(self, _script: str) -> None:
            self.page.scrolls += 1
            if self.page.scrolls == 4:
                self.page.callback(Response(-1, "second"))

        def inner_text(self, **_kwargs) -> str:
            return ""

    class Page:
        url = "https://creator.xiaohongshu.com/new/note-manager"

        def __init__(self) -> None:
            self.callback = None
            self.scrolls = 0

        def on(self, _event: str, callback) -> None:
            self.callback = callback

        def remove_listener(self, *_args) -> None:
            pass

        def goto(self, *_args, **_kwargs) -> None:
            pass

        def get_by_text(self, *_args, **_kwargs) -> Locator:
            return Locator(self)

        def wait_for_timeout(self, *_args) -> None:
            pass

        def locator(self, selector: str) -> Locator:
            return Locator(self if selector == "div.content" else None)

    adapter = ADAPTERS["xiaohongshu"]("xiaohongshu", object())  # type: ignore[arg-type]
    result = adapter._fetch_published_notes(Page(), full_published=True)

    assert [item["id"] for item in result["data"]["notes"]] == ["first", "second"]
    assert result["data"]["page"] == -1


class FakePage:
    def __init__(self) -> None:
        self.visited_url = ""
        self.focused = False

    def goto(self, url: str, **_: object) -> None:
        self.visited_url = url

    def bring_to_front(self) -> None:
        self.focused = True


class FakeContext:
    def __init__(self, page: FakePage) -> None:
        self.pages = [page]


def test_login_check_tolerates_platform_page_with_multiple_body_elements() -> None:
    class FirstBody:
        def inner_text(self, **_: object) -> str:
            return "视频号助手 首页 内容管理"

    class MultipleBodies:
        first = FirstBody()

        def inner_text(self, **_: object) -> str:
            raise PlaywrightError("strict mode violation: locator('body') resolved to 2 elements")

    class Page:
        def locator(self, selector: str) -> MultipleBodies:
            assert selector == "body"
            return MultipleBodies()

    adapter = ADAPTERS["wechat_channels"]("wechat_channels", object())  # type: ignore[arg-type]

    assert adapter._challenge_reason(Page()) is None  # type: ignore[arg-type]


def test_open_login_opens_creator_page_without_attempting_credentials() -> None:
    page = FakePage()
    adapter = PlatformAdapter("douyin", FakeContext(page))  # type: ignore[arg-type]
    assert hasattr(adapter, "open_login")
    result = adapter.open_login({})
    assert page.visited_url.startswith("https://creator.douyin.com/")
    assert page.focused is True
    assert result["credentials_filled"] is False
    assert result["waiting_for_human_login"] is True


def test_xiaohongshu_open_login_navigates_to_official_login_page() -> None:
    page = FakePage()
    adapter = ADAPTERS["xiaohongshu"]("xiaohongshu", FakeContext(page))  # type: ignore[arg-type]

    adapter.open_login({})

    assert page.visited_url == "https://creator.xiaohongshu.com/login"


def test_executor_reports_open_login_as_waiting_human(monkeypatch) -> None:
    reports: list[dict] = []

    class FakeClient:
        def report(self, command_id: str, **payload: object) -> None:
            reports.append({"command_id": command_id, **payload})

    class FakeBrowsers:
        def context_for(self, _: str) -> object:
            return object()

    class FakeAdapter:
        def __init__(self, _: str, __: object) -> None:
            pass

        def open_login(self, _: dict) -> dict:
            return {"waiting_for_human_login": True}

    monkeypatch.setitem(executor_main.ADAPTERS, "douyin", FakeAdapter)
    agent = ExecutorAgent.__new__(ExecutorAgent)
    agent.settings = executor_main.ExecutorSettings(executor_browser_mode="automated")
    agent.client = FakeClient()  # type: ignore[assignment]
    agent.browsers = FakeBrowsers()  # type: ignore[assignment]
    agent.process(
        {
            "id": "command-1",
            "kind": "open_login",
            "account_id": "account-1",
            "payload": {"platform": "douyin"},
        }
    )

    assert reports[0]["status"] == "waiting_human"
    assert "扫码" in str(reports[0]["requires_human_reason"])


def test_executor_reports_login_identity_as_read_only_observation(monkeypatch) -> None:
    reports: list[dict] = []

    class FakeClient:
        def report(self, command_id: str, **payload: object) -> None:
            reports.append({"command_id": command_id, **payload})

    class FakeBrowsers:
        def context_for(self, _: str) -> object:
            return object()

    class FakeAdapter:
        def __init__(self, _: str, __: object) -> None:
            pass

        def inspect_login_identity(self, _: dict) -> dict:
            return {
                "identity": {"display_name": "装修老韩", "handle": "laohan-001", "source": "creator_web_visible_profile"},
                "completeness": "complete",
                "read_only": True,
            }

    monkeypatch.setitem(executor_main.ADAPTERS, "douyin", FakeAdapter)
    agent = ExecutorAgent.__new__(ExecutorAgent)
    agent.settings = executor_main.ExecutorSettings(executor_browser_mode="automated")
    agent.client = FakeClient()  # type: ignore[assignment]
    agent.browsers = FakeBrowsers()  # type: ignore[assignment]

    agent.process({
        "id": "identity-command-1",
        "kind": "inspect_login_identity",
        "account_id": "account-1",
        "payload": {"platform": "douyin"},
    })

    assert reports[0]["status"] == "completed"
    assert reports[0]["result"]["identity"]["handle"] == "laohan-001"
    assert reports[0]["result"]["read_only"] is True


def test_executor_reports_prepared_publish_as_waiting_for_human(monkeypatch, tmp_path) -> None:
    reports: list[dict] = []

    class FakeClient:
        def report(self, command_id: str, **payload: object) -> None:
            reports.append({"command_id": command_id, **payload})

        def download_material(self, *_: object) -> None:
            raise AssertionError("no download expected")

    class FakeBrowsers:
        def context_for(self, _: str) -> object:
            return object()

    class FakeAdapter:
        def __init__(self, _: str, __: object) -> None:
            pass

        def prepare_publish(self, _: dict) -> dict:
            return {"page_ready": True, "final_publish_clicked": False}

    monkeypatch.setitem(executor_main.ADAPTERS, "douyin", FakeAdapter)
    agent = ExecutorAgent.__new__(ExecutorAgent)
    agent.settings = executor_main.ExecutorSettings(executor_browser_mode="automated", cache_root=tmp_path)
    agent.client = FakeClient()  # type: ignore[assignment]
    agent.browsers = FakeBrowsers()  # type: ignore[assignment]
    agent.process(
        {
            "id": "publish-command-1",
            "kind": "prepare_publish",
            "account_id": "account-1",
            "payload": {"platform": "douyin", "asset": {}},
        }
    )

    assert reports[0]["status"] == "waiting_human"
    assert reports[0]["result"]["final_publish_clicked"] is False
    assert "视频已上传" in reports[0]["requires_human_reason"]


def test_manual_mode_opens_normal_chrome_for_login() -> None:
    reports: list[dict] = []
    opened: list[tuple[str, str]] = []

    class FakeClient:
        def report(self, command_id: str, **payload: object) -> None:
            reports.append({"command_id": command_id, **payload})

    class FakeBrowsers:
        def open_manual(self, account_id: str, url: str) -> dict:
            opened.append((account_id, url))
            return {"browser_mode": "manual", "page_url": url}

    agent = ExecutorAgent.__new__(ExecutorAgent)
    agent.settings = executor_main.ExecutorSettings(executor_browser_mode="manual")
    agent.client = FakeClient()  # type: ignore[assignment]
    agent.browsers = FakeBrowsers()  # type: ignore[assignment]
    agent.process(
        {
            "id": "command-manual-login",
            "kind": "open_login",
            "account_id": "account-1",
            "payload": {"platform": "douyin"},
        }
    )

    assert opened == [("account-1", ADAPTERS["douyin"].spec.data_url)]
    assert reports[0]["status"] == "waiting_human"
    assert reports[0]["result"]["browser_mode"] == "manual"


def test_manual_mode_uses_xiaohongshu_official_login_page() -> None:
    opened: list[tuple[str, str]] = []

    class FakeClient:
        def report(self, *_: object, **__: object) -> None:
            pass

    class FakeBrowsers:
        def open_manual(self, account_id: str, url: str) -> dict:
            opened.append((account_id, url))
            return {"browser_mode": "manual", "page_url": url}

    agent = ExecutorAgent.__new__(ExecutorAgent)
    agent.settings = executor_main.ExecutorSettings(executor_browser_mode="manual")
    agent.client = FakeClient()  # type: ignore[assignment]
    agent.browsers = FakeBrowsers()  # type: ignore[assignment]
    agent.process({
        "id": "command-xhs-login",
        "kind": "open_login",
        "account_id": "account-xhs",
        "payload": {"platform": "xiaohongshu"},
    })

    assert opened == [("account-xhs", "https://creator.xiaohongshu.com/login")]


def test_each_platform_has_an_independent_versioned_adapter() -> None:
    assert set(ADAPTERS) == {"douyin", "wechat_channels", "xiaohongshu", "kuaishou"}
    assert len(set(ADAPTERS.values())) == 4
    for platform, adapter_type in ADAPTERS.items():
        assert adapter_type.__module__.endswith(platform)
        assert adapter_type.spec.selector_version
        assert hasattr(adapter_type, "check_login")
        assert hasattr(adapter_type, "collect_videos")
        assert hasattr(adapter_type, "preflight_publish")
        assert hasattr(adapter_type, "collect_interactions")
        assert hasattr(adapter_type, "inspect_login_identity")


def test_interaction_parser_keeps_only_supported_message_types() -> None:
    payload = {"data": [{
        "comment_id": "comment-1",
        "nickname": "咨询客户",
        "content": "请问什么时候营业？",
        "create_time": 1782314670,
    }, {
        "reply_id": "reply-1",
        "parent_comment_id": "comment-1",
        "user_name": "回访客户",
        "reply_text": "收到，谢谢",
        "created_at": "2026-07-07T08:00:00Z",
    }]}

    result = extract_interactions(payload, "comment")

    assert [item["interaction_type"] for item in result] == ["comment", "comment_reply"]
    assert [item["platform_message_id"] for item in result] == ["comment-1", "reply-1"]


def test_douyin_comment_scan_limits_work_to_latest_30_items() -> None:
    items = [{"item_id": f"secure-{index}", "item_id_plain": f"plain-{index}", "title": f"作品{index}", "comment_count": index} for index in range(40)]

    selected = select_recent_douyin_items(items, limit=30)

    assert len(selected) == 30
    assert selected[0]["item_id_plain"] == "plain-0"
    assert selected[-1]["item_id_plain"] == "plain-29"


def test_douyin_comments_use_comment_id_and_include_work_context() -> None:
    work = {"item_id_plain": "video-1", "title": "玄关改造"}
    payload = {"comment_info_list": [{
        "comment_id": "comment-1",
        "create_time": "1773903072",
        "text": "这个方案多少钱？",
        "reply_count": "0",
        "user_info": {"screen_name": "咨询客户", "avatar_url": "https://example.com/avatar.jpg"},
    }]}

    messages = normalize_douyin_comments(work, payload)

    assert messages == [{
        "platform_message_id": "douyin-comment-comment-1",
        "interaction_type": "comment",
        "sender_name": "咨询客户",
        "sender_avatar_url": "https://example.com/avatar.jpg",
        "content": "这个方案多少钱？",
        "subject_title": "玄关改造",
        "platform_url": "https://www.douyin.com/video/video-1",
        "occurred_at": "2026-03-19T06:51:12+00:00",
        "raw_payload": {"work_id": "video-1", "reply_count": 0},
    }]


def test_wechat_channels_comments_keep_30_video_and_30_image_posts() -> None:
    adapter = ADAPTERS["wechat_channels"]("wechat_channels", object())  # type: ignore[arg-type]
    video_posts = [{"objectId": f"video-{index}", "createTime": 200 - index} for index in range(35)]
    image_posts = [{"objectId": f"image-{index}", "createTime": 100 - index} for index in range(34)]

    selected = adapter._select_recent_comment_posts(video_posts, image_posts)  # type: ignore[attr-defined]

    assert [item["objectId"] for item in selected["video"]] == [f"video-{index}" for index in range(30)]
    assert [item["objectId"] for item in selected["image"]] == [f"image-{index}" for index in range(30)]


def test_wechat_channels_comment_normalizer_uses_comment_id_and_post_context() -> None:
    adapter = ADAPTERS["wechat_channels"]("wechat_channels", object())  # type: ignore[arg-type]
    post = {"objectId": "wx-post-1", "desc": {"description": "客厅改造"}}
    payload = {"data": {"comment": [{
        "commentId": "wx-comment-1",
        "content": "这个方案多少钱？",
        "createTime": 1773903072,
        "nickname": "咨询客户",
        "headImgUrl": "https://example.com/avatar.jpg",
        "replyCommentId": "",
    }]}}

    messages = adapter._normalize_comment_payload(post, payload)  # type: ignore[attr-defined]

    assert messages[0]["platform_message_id"] == "wechat-channels-comment-wx-comment-1"
    assert messages[0]["interaction_type"] == "comment"
    assert messages[0]["sender_name"] == "咨询客户"
    assert messages[0]["content"] == "这个方案多少钱？"
    assert messages[0]["subject_title"] == "客厅改造"
    assert messages[0]["raw_payload"]["work_id"] == "wx-post-1"


def test_wechat_channels_comment_normalizer_supports_live_creator_field_names() -> None:
    adapter = ADAPTERS["wechat_channels"]("wechat_channels", object())  # type: ignore[arg-type]
    payload = {"data": {"comment": [{
        "commentId": "live-1", "commentNickname": "melo", "commentContent": "测试2",
        "commentHeadurl": "https://example.com/melo.jpg", "commentCreatetime": "1783500649",
    }]}}

    message = adapter._normalize_comment_payload({"objectId": "post-1"}, payload)[0]  # type: ignore[attr-defined]

    assert message["sender_name"] == "melo"
    assert message["sender_avatar_url"] == "https://example.com/melo.jpg"
    assert message["occurred_at"] == "2026-07-08T08:50:49+00:00"


def test_wechat_channels_greeting_normalizer_joins_session_names() -> None:
    adapter = ADAPTERS["wechat_channels"]("wechat_channels", object())  # type: ignore[arg-type]
    history = {"data": {"msg": [{
        "msgId": "wx-msg-1", "sessionId": "session-1", "content": "测试1", "createTime": 1773903072,
    }]}}
    sessions = {"data": {"sessionInfo": [{
        "sessionId": "session-1", "nickname": "melo", "headImgUrl": "https://example.com/melo.jpg",
    }]}}

    messages = adapter._normalize_greeting_messages(history, sessions)  # type: ignore[attr-defined]

    assert messages[0]["platform_message_id"] == "wechat-channels-message-wx-msg-1"
    assert messages[0]["interaction_type"] == "direct_message"
    assert messages[0]["sender_name"] == "melo"
    assert messages[0]["content"] == "测试1"


def test_kuaishou_comments_scan_only_latest_15_selected_works() -> None:
    adapter = ADAPTERS["kuaishou"]("kuaishou", object())  # type: ignore[arg-type]
    works = [{"photoId": f"ks-{index}", "uploadTime": 200 - index} for index in range(21)]

    selected = adapter._select_recent_comment_works(works)  # type: ignore[attr-defined]

    assert [item["photoId"] for item in selected] == [f"ks-{index}" for index in range(15)]


def test_kuaishou_comment_normalizer_marks_replies() -> None:
    adapter = ADAPTERS["kuaishou"]("kuaishou", object())  # type: ignore[arg-type]
    work = {"photoId": "ks-1", "title": "新房完工"}
    payload = {"data": {"list": [{
        "commentId": 1127438714429, "authorName": "皮针李", "content": "好喜欢这种设计风格",
        "timestamp": 1777695402918, "headurl": "https://example.com/avatar.jpg", "replyToCommentId": 99,
    }]}}

    messages = adapter._normalize_comment_payload(work, payload)  # type: ignore[attr-defined]

    assert messages[0]["platform_message_id"] == "kuaishou-comment-1127438714429"
    assert messages[0]["interaction_type"] == "comment_reply"
    assert messages[0]["subject_title"] == "新房完工"
    assert messages[0]["raw_payload"]["work_id"] == "ks-1"


def test_publish_preflight_stops_when_video_is_not_accessible(tmp_path) -> None:
    adapter = ADAPTERS["douyin"]("douyin", FakeContext(FakePage()))  # type: ignore[arg-type]

    result = adapter.preflight_publish({"asset": {"video_path": str(tmp_path / "missing.mp4")}})

    assert result["ok"] is False
    assert "无法访问" in result["reason"]
def test_prepare_publish_stops_after_upload_without_filling_text(tmp_path) -> None:
    video = tmp_path / "video.mp4"
    video.write_bytes(b"video")

    class Locator:
        first = None

        def __init__(self, *, body: bool = False) -> None:
            self.first = self
            self.body = body
            self.uploaded: list[str] = []

        def wait_for(self, **_: object) -> None:
            pass

        def count(self) -> int:
            return 1

        def inner_text(self, **_: object) -> str:
            return "" if self.body else "unused"

        def set_input_files(self, path: str) -> None:
            self.uploaded.append(path)

    upload = Locator()

    class UploadPage(FakePage):
        url = "https://creator.douyin.com/creator-micro/content/upload"

        def locator(self, selector: str) -> Locator:
            return Locator(body=True) if selector == "body" else upload

    adapter = ADAPTERS["douyin"]("douyin", FakeContext(UploadPage()))  # type: ignore[arg-type]
    result = adapter.prepare_publish({"asset": {
        "video_path": str(video),
        "title": "must not be filled",
        "description": "must not be filled",
        "topics": ["must-not-be-filled"],
    }})

    assert upload.uploaded == [str(video.resolve())]
    assert result["video_uploaded"] is True
    assert result["title_filled"] is False
    assert result["description_filled"] is False
    assert result["final_publish_clicked"] is False
