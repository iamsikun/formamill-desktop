# FormaMill 家具设计桌面版

画柜体、改板件尺寸、看效果图、导出参考清单。**Windows 11 x64 试用版 · 中文 / English**。基础功能可离线使用，无需 GitHub 账号、编程工具或 AI 密钥。仅供设计和复核，不能直接下发机床。

## 第一次安装

1. [点击下载 Install-FormaMill.cmd](https://github.com/iamsikun/formamill-desktop/releases/download/v0.1.0-preview1/Install-FormaMill.cmd)（[备用下载页](https://github.com/iamsikun/formamill-desktop/releases/tag/v0.1.0-preview1)）。请认准发布者 **iamsikun/formamill-desktop**。绿色 Code 按钮里的 ZIP 只有说明和脚本。
2. 双击下载的文件。普通用户即可，建议留出 6 GB 空间。安装程序从本项目和 FreeCAD 官方 GitHub 下载约 551 MB，校验后解压。看到 `[3/3]` 请耐心等几分钟。脚本未签名，若系统或公司策略拦截，请交给管理员核对[脚本](Install-FormaMill.cmd)和[校验值](SHA256SUMS.txt)，不要关闭防护。
3. 等 FormaMill 首页打开，选择 **新建工程 → SYN_BOX 示例**，能看到柜体并旋转视图就完成了。试试另存到“文档”，关闭再打开。请先用示例练习，保留原始图纸。

下次用桌面或开始菜单的 FormaMill 快捷方式。如果没有快捷方式，按 **Win + R**，粘贴下面这行并回车，双击 `Launch-FormaMill.cmd`。中文图文手册在同一目录的 `FormaMill User Manual/index.html`。

```text
%LOCALAPPDATA%\FormaMillApps\v0.1.0-preview1
```

## 让 ChatGPT 或其他助手带你安装

复制这段话给助手。如果它打不开网页，把本页文字也粘贴过去。

> 请读 https://github.com/iamsikun/formamill-desktop 的 README，用中文一步一步带我安装 FormaMill。先教我确认电脑型号和系统类型，每次只说一步，等我回复。先不接 AI，陪我打开示例、保存并重新打开。遇到报错请按原文排查。如果你不能操作我的电脑，告诉我该点哪里。

**给助手**　先让用户在“设置 → 系统 → 系统信息”确认 Windows 11、基于 x64 的处理器。其他系统请停下，不要假设有对应安装包。具备本地操作权限时，先说明下载来源、用户目录和快捷方式变化，经同意后校验安装脚本 SHA-256 再运行。仅能浏览网页时请逐步指导。不要代填密钥、上传图纸、改安全策略或开放网络端口。未确认示例打开前不要声称安装成功。

## 工厂离线安装

联网电脑下载上面的安装脚本、[FormaMill 程序包](https://github.com/iamsikun/formamill-desktop/releases/download/v0.1.0-preview1/FormaMill-Windows-x64.zip) 和 [FreeCAD 官方便携包](https://github.com/FreeCAD/FreeCAD/releases/download/1.1.4/FreeCAD_1.1.4-Windows-x86_64-py311.7z)。**三个文件原名放在同一个文件夹，不要解压**。拷到目标电脑，双击安装脚本。每个 Windows 用户各装一次。管理员可加 `--no-launch` 只安装。

## 常见问题

- **下载失败**　检查能否访问 GitHub Releases。网络受限时用上面的离线方案。出现 SHA256 mismatch 请停止，重新从对应官方链接下载，检查是否被浏览器加了 (1)。
- **解压失败**　检查磁盘空间和 Windows 更新。失败的临时文件在 `%LOCALAPPDATA%\FormaMillApps` 中，关闭安装程序后只清理本次报错显示的 `setup-…` 目录。
- **已经安装**　同版不会覆盖。按上面的路径启动。需要重装时先备份工程，退出软件，把旧版本目录改名再安装。
- **更新或卸载**　工程放在程序目录之外。新版装到独立目录，确认工程能打开再删除旧版。卸载时退出程序并移除对应版本目录及快捷方式。偏好和助手记录保留在 `%LOCALAPPDATA%\FormaMill`，云服务凭据另在 Windows 凭据管理器中。
- **需要帮助**　只提供系统版本、出错步骤和脱敏后的报错文字。公开 Issue 中不要放客户信息、工程、密钥或配对文件。

## 可选 AI 功能

聊天里让助手指导安装，与助手读取当前工程是两件事。安装不会自动配对。需要时再看[设计助手中文指南](AI.md)。建议先用示例和只读权限。云 API 可能另外收费，会发送工程上下文，请先取得工厂许可。浏览器远程连接需要管理员另行配置。

本仓库发布 Windows 试用版和安装说明。程序包内含 FormaMill 的 Python 源码、MIT 许可和第三方声明（`root/THIRD_PARTY_NOTICES.md`）。FreeCAD 1.1.4 由用户从[上游发布页](https://github.com/FreeCAD/FreeCAD/releases/tag/1.1.4)直接获取。
