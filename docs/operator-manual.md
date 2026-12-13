# FormaMill desktop preview — start here

The FormaMill User Manual is an HTML page in English and Chinese (中文). Open it in any web browser:

- In a release: `FormaMill User Manual/index.html`, next to FormaMill.
- In the source: `docs/manual/index.html`.

## Install

- On macOS (Apple Silicon), open the DMG and drag FormaMill into Applications.
  The first time, right-click FormaMill, choose Open and confirm.
- Windows 11 (x64): extract the whole ZIP to a short local folder you can write to, such as `C:\FormaMill`, then
  double-click `Launch-FormaMill.cmd`. The CAD engine is in the `engine` folder; nothing to install, no administrator
  rights. The first launch adds a FormaMill shortcut to the desktop and the Start menu.

Then follow Chapter 3 of the manual, a 30-minute tutorial that touches every stage.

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
