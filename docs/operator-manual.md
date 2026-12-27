# FormaMill · 便携试用版 / Portable preview

**先用示例工程试用，请勿将输出直接用于机床。** Use the sample for review only. Never send output directly to machinery.

- **Windows 10 / 11 x64**　请完整解压到可写的短路径，例如 `E:\FM`。C 盘空间少时，解压到其他盘，双击 `Launch-Low-Space.cmd`。第一次会先压缩程序文件夹，可能要等几分钟，请不要关闭窗口。普通启动用 `Launch-FormaMill.cmd`。请保留整个目录。Windows 10 至少需要 1809，尚未在 Windows 10 实机验证。
- **Apple 芯片 Mac**　将 FormaMill 拖入“应用程序”，推出磁盘映像，再从“应用程序”打开。此试用版未公证。遇到安全拦截请停止，保留系统防护。
- **试一试**　选择“简体中文”和 mm，点“开始使用” → “示例工程”。将练习文件另存到程序目录以外，再打开确认。

## Open the preview

- **Windows 10 (1809+) or 11 x64**　Extract the whole ZIP to a short writable path such as `E:\FM`. With limited space on C, use another drive and run `Launch-Low-Space.cmd` from the extracted folder. The first time it compresses the app folder, which can take several minutes. Leave the window open. For regular local use run `Launch-FormaMill.cmd`. Keep all folders together. Windows 10 still needs hardware testing.
- **Apple silicon Mac**　Drag FormaMill to Applications, eject the disk image and open the app from Applications. This preview is not notarized. If blocked, stop and keep protections enabled.
- **Try it**　Choose English and mm, then Start → Sample project. Save outside the app folder and reopen your copy.

FreeCAD is included. Quit before ejecting a USB drive. Keep your projects and FormaMill-Data when updating.
See https://github.com/iamsikun/formamill-desktop for setup and the illustrated bilingual manual in `FormaMill User Manual/index.html` for the tutorial.

## Product photography

Try a kitchen render from Home, or open the project and click Render on the top bar for a quick local preview.
Choose a scene or finish and the preview updates automatically. Select the view below the image, then click
Save HD image. Click the photo to zoom. In Advanced, refine lighting, select multiple views or save a JSON recipe.
Design view uses the 3D orientation and projection and reframes the product. Select a cabinet before opening
Render to show Only selected cabinet.
Two facing rows of tall cabinets with a clear passage also unlock an Aisle shot.
Styling never edits your cut list or quote. AI backdrop lets you try an included room or export two images and
a brief for your image generator. Import an empty background and save a separate composite.
Optional online generation sends only the displayed prompt and image settings after confirmation.
It requires a separately billed OpenAI API key. Zoom and drag the room to line up the floor.

在首页点“试拍中岛厨房”，或打开工程后点击顶部的“渲染”。点场景和色板可自动预览，点图可放大。
在预览下方选择主图、正面、特写或俯视，再点“保存高清图”。高级设置可调灯光、导入板材图、选多个镜头或保存配方。
点“画布视角”沿用三维画布的朝向与投影，自动重新取景。先在设计里选中一个柜体再打开渲染，还可以点“仅拍选中柜体”。
两排高柜相对且中间有通道时，点“柜间”即可拍摄展柜内部。
渲染设置不会修改工程、报价和拆单。点“AI 换背景”试用内置背景，或导出两张图片和提示词，自行交给生图工具。导入空房间背景后，将合成图单独保存。
也可以点“文字生成新背景”。确认后仅发送提示词和生图参数，使用 OpenAI API 密钥另行计费。放大并拖动背景即可对齐地面。

Every output of this build is for review. The shop confirms the design, materials, settings and machine route with
the factory verification pack before anything is produced.

## Windows offline check

Close FormaMill and disconnect Wi-Fi and Ethernet. Double-click `Run-Windows-Verification.cmd` in the extracted
folder, choose an evidence folder outside it and select the private SKP references to import. The check edits and
reopens SYN_BOX, creates a reference job, imports the SKPs and renders three views. The evidence folder receives the log,
screenshots and generated files. Reconnect after the result appears.
