# 发布

此目录为独立候选，不含私人数据和模型。先运行 `python3 tools/run_tests.py`，检查README边界、NOTICE、依赖说明及公开清单。GitHub CI和真机验收分别记录，不将本地测试冒充CI。

使用上层交付中的发布工具或在自己的终端登录GitHub CLI后创建对应仓库。已有远端仅在确认它由本工具为本项目创建且main为空或与本地快照一致时推送；不会覆盖既有项目。发布工具不强推、不改已存在标签、不自动上传YouTube。版本初始候选为v0.1.0，必须通过检查后再发布。

公开前查看 `SOURCE_PROVENANCE.json` 和 `docs/DEPENDENCIES.md`。本项目代码采用Apache-2.0，外部程序、依赖和模型保留各自许可，不包含或重新授权第三方内容。
