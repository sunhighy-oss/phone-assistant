# 小荣本地手机助手

对应PA06完整工程、PA09唤醒自启、PA10—PA12功能集成与PA13复现开源，并关联PA04—PA05开发经历。保留Python后台、网页和原生Android界面，使用手机本地模型、曲库与系统能力。

## 已有能力与验证边界

原私有设备上，对话/播报、音乐选歌、唤醒、重启自启、取景/OCR/翻译、辨物有作者成功反馈。这不等于当前公开导出版本已在手机重测。阅读、DOC/DOCX、后台行为和其他语言需专项验收。旧系统及Linux Deploy硬件桥接不能用Termux主线结果替代。

Android源码minSdk22；自动Termux安装主线覆盖Android7+，实际历史主设备为Android8。最低SDK是App可安装范围，不代表完整模型链路普遍可运行。公开App默认8765，项目为Termux主目录phone-assistant，配置为主目录`.phone-assistant/config.json`；与原私有端口和发布路径不同。

## Termux部署

先自行安装相容来源的Termux和Termux:API，核实签名与权限，将源码放到Termux私有目录`~/phone-assistant`。安装步骤会联网并修改软件环境，先预检：

```bash
bash install.sh --termux --check
bash install.sh --termux
# 需要下载聊天及识别模型时，自己选择：
# bash install.sh --termux --models
python scripts/doctor.py
bash scripts/service.sh start
```

依赖与权重按清单来源准备，下载量可能较大；配置保留已有文件。模型及第三方程序不随源码分发。识字/阅读/视觉分别参看`scripts/install-ocr-data.py`、`scripts/install-reading-support.sh`、`scripts/install-vision.py`，执行前查看各脚本参数。先测试单个环节，再整合。

手机网页打开`http://127.0.0.1:8765/`，后台默认仅绑定本机。启停使用`bash scripts/service.sh start|status|stop|restart`（选其中一个动作）。App启动后台需要Termux运行命令授权；发出命令不等于启动成功，以健康响应为准。

## Android构建

已有本地SDK35、Build Tools35和JDK时，可不启动Gradle守护进程：

```bash
python3 tools/build_android_sdk.py --sdk /path/to/android-sdk --java-home /path/to/jdk
```

此方式生成调试签名APK并验证打包，不运行Android lint。正常Gradle构建可用`bash scripts/build-apk.sh --bootstrap --accept-licenses`，该选项表示已经阅读并接受相关SDK许可，且会下载工具。App版本0.4.0-oss1；导出仓库首个快照标签v0.1.0，两者用途不同。

默认不安装手机、不替换私人部署；签名与现有App可能不同，不要为覆盖安装而卸载Termux或丢弃用户数据。公开版未做新的手机安装验收。自启及唤醒通过配置脚本准备，Termux:Boot还需安装、首次打开及系统允许，必须以真实重启检查为准。

## 使用边界

语音识别是分段方案，存在采音空档；不是实时可打断语音。文字与设备命令分流，但仍需确认实际动作。18种翻译目标不代表逐语言专业质量验收。阅读当前进后台会暂停保存；风格取决于系统TTS。辨物模型需要配套文件，速度和名称正确性单独核实。自己的音乐、照片、文件和日志存放在私有配置及data中，不应提交仓库。

其他独立组件见`docs/PROJECT_MAP.md`。此快照不依赖在线拉取那些仓库，组件同源副本有版本和来源记录；以后跨仓库同步要建立新版本，不暗中覆盖已有标签。

此项目是小荣手机助手开发经历中提取的独立开源候选。代码按Apache-2.0发布，外部工具和依赖保留各自许可；不包含模型、私人录音、音乐、照片和书籍。

运行检查：

```bash
python3 tools/verify_repository.py
python3 tools/run_tests.py
```

初始快照v0.1.0。具体本地检查见`docs/VALIDATION.md`；GitHub CI、设备专项和模型实效分别记录，不能由源码测试推定。本地候选不代表远端已发布，真实状态见`OPEN_SOURCE_STATUS.json`。
