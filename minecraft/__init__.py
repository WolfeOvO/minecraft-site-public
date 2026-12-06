"""游戏版本库站点生成器（2026-10-26 重构版）。

模块划分：
    config     站点常量（游戏 / 平台 / 渠道 / 架构 / 来源登记表）
    model      数据层（排序、大版本分组、来源拆解）
    md         Markdown 构件（tabs / details / 按钮 / chip 图例）
    cards      版本卡（文件信息 + 下载层级）
    pages      首页 / 游戏专题 / 平台页 / 大版本页
    info       来源页 / 关于页
    resources  模组加载器页面
    build      入口（生成 docs/*.md）
"""

__version__ = "2.0.0"
