from .base import BasePlatformAdapter, PlatformSpec, parse_metric_number
from .douyin import DouyinAdapter
from .kuaishou import KuaishouAdapter
from .wechat_channels import WechatChannelsAdapter
from .xiaohongshu import XiaohongshuAdapter


ADAPTERS = {
    "douyin": DouyinAdapter,
    "wechat_channels": WechatChannelsAdapter,
    "xiaohongshu": XiaohongshuAdapter,
    "kuaishou": KuaishouAdapter,
}

__all__ = ["ADAPTERS", "BasePlatformAdapter", "PlatformSpec", "parse_metric_number"]
