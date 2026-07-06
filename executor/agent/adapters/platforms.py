"""兼容旧导入路径；新代码应从 agent.adapters 导入平台注册表。"""

from .base import BasePlatformAdapter, PlatformSpec, parse_metric_number
from .douyin import DouyinAdapter
from .kuaishou import KuaishouAdapter
from .wechat_channels import WechatChannelsAdapter
from .xiaohongshu import XiaohongshuAdapter


SPECS = {
    "douyin": DouyinAdapter.spec,
    "wechat_channels": WechatChannelsAdapter.spec,
    "xiaohongshu": XiaohongshuAdapter.spec,
    "kuaishou": KuaishouAdapter.spec,
}


class PlatformAdapter(BasePlatformAdapter):
    def __init__(self, platform, context):
        self.spec = SPECS[platform]
        super().__init__(platform, context)


__all__ = ["PlatformAdapter", "PlatformSpec", "SPECS", "parse_metric_number"]
