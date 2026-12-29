# 在 Forma Mill 里拍产品图

首次打开可直接点 **试拍中岛厨房**。这会新建一个可编辑的样例工程，自动拍一张预览。已有工程请点顶栏 **渲染**，或从制作页打开 **渲染此修订**。本机出图无需安装 Blender，也无需帐号和网络。

**只想要一张宣传图？** 点击场景缩略图，等左侧预览更新。可直接点色板试材质，按住“按住看上张”对比。满意后点 **保存高清图**，选好文件名即可。无需先学相机参数。保存以选定的清晰度重新出图。点图放大，滚轮缩放、拖动，点 **100%** 查看成片像素。

![中岛厨房示例](../formamill/render/assets/daylight.jpg)

## 第一次出图

1. 用 **日光家居** 拍明亮的室内主图。**暖光展厅** 适合开放格和玻璃展柜。**木梁阁楼** 适合整墙的高柜与中岛。**纯色摄影棚** 便于比较同机位的不同饰面或制作抠图。
2. 在预览下方选构图。主图用于宣传，正面用于核对排列，特写展示接缝、饰面和柜格，俯视展示布局。主图默认保持竖线平行，扁平产品自动俯拍。已在设计画布转好角度时，点 **画布视角** 沿用当前朝向和透视或正交投影，按照片画幅重新取景。它不复制画布的平移、缩放或标注。打开渲染前选中一个柜体或其板件，就能点 **仅拍选中柜体**。只拍某块板或一次拍多张，请到 **高级设置 → 镜头**。保留周围物体会出现真实遮挡。
3. **材质** 里先选范围，再选饰面。可在木纹上调色、改变粗糙度，也能导入供应商的板材图片。设定该图片横向覆盖的实际毫米数，建议使用正拍、无接缝、没有阴影的图片。所有“自选纹理”目标共享这一张图片。建议显示器调色后再核对实物色板。
4. 在 **灯光与布景** 调窗光、曝光、柜内灯带、墙面和地板。可关闭摆件、换一幅自己的画。厨房、展柜按空余尺寸摆放饰品。落地窗和挂画需要足够大的柜组及墙面，俯视会移除顶棚。部分角度会裁掉装饰。
5. 简洁模式会自动预览。高级设置里点 **快速预览** 只拍第一个勾选的镜头，长边为 768 像素。满意后选择高清 1920 或 4K 3840，再点下方保存按钮。多个镜头会在所选目录下新建一个文件夹。**高级设置 → 配方** 可以保存设置，也可选择仅生成到出图记录。纹理和挂画需单独保留和重新指定。临时预览不会写入出图记录，关闭窗口后会清理。同一个打开的工程再次点渲染，可回到最近一次本机成片。历史任务使用生成时的修订和图片副本。
6. 发布前核对板件、孔位、门缝、纹理比例、玻璃反射、接地、阴影和色差。灯具、梁、窗、吧椅、花器等布景属于拍摄道具。它们和临时饰面均不写回工程、报价或生产清单。无背板的开架会透出原布景，玻璃使用薄玻璃近似。需要精确检查时请看原始 CAD 与拆单。

### 软装、拉手与光线

以下内容保存在工程里，实景视图和照片使用同一份设置，每一步都能撤销。它们不改动板件、拆单和干涉检查。拉手、柜脚和顶线会列入采购清单。

- **软装与电器**　在设计页左侧柜体库里点一下即可放置，再到右侧 **房间与光线** 下方调整位置、角度和大小。
- **自己的模型**　点柜体库最下方的 **导入三维模型…**，支持 OBJ、STL 和 GLB。复杂模型会自动简化，原有贴图不会导入。
- **拉手、柜脚和顶线**　选中柜体，打开 **饰面、拉手与柜脚**。柜脚需要先设置踢脚高度。
- **饰面与时间**　不选柜体时，在 **房间与光线** 里选房间、早晚光线、柜内灯带和饰面。
- **请助手来做**　例如“给所有柜门换成黄铜叶形拉手，窗边放一盆绿植，改成傍晚光线”。助手只能提出预览，由你批准，也不能打开电脑里的文件。

### 柜间视角和取景范围

两排相对的高柜之间有通道时，镜头栏会多一个 **柜间**。点它从入口向内拍，自动使用广角并保持竖线垂直。用缩放调节构图，柜间视角不使用左右角度和焦距设置。它拍整个通道，不能同时指定单柜焦点。软件从板件位置、柜体朝向、通道宽度与净空判断是否适用，普通一字柜和中岛厨房不会多出这个选项。

想突出一个柜子，又希望其他柜体出现在旁边时，在高级设置里选取景对象，保持 **仅拍所选** 关闭。空间很窄时，相机会尽量停在柜体之间，必要时改变视角范围。特写优先寻找没有遮挡的角度，手动指定角度时沿原方向调整距离。软件不会为了透视到后方而删除柜体，若相邻物体挡住了目标，可改用 **仅拍所选**。

## 拍摄 SketchUp 文件

点顶栏菜单或开始页的 **拍摄 SketchUp 文件**，选一个 `.skp`。软件在本机读取，不需要安装 SketchUp，也不会改动原文件。

1. 文件里保存的每个场景会先出一张小图。勾选要用的场景，点 **保存照片** 得到成片，或在 **生成** 里改选 **可走动的漫游**。
2. 灯光自动补充：窗外日光、天花筒灯、层板灯带，以及文件里已有的灯具。每组都能关闭或调强弱。文件没有地面或天花时会自动补上，也可以关闭。
3. 软件先看材质名称，例如 WOOD 按木材处理，再看图片、颜色、高度和形状。带问号的是推测，在 **材质** 列表里选一次即可确认，以后同名材质也会沿用。详见下一节。
4. **相机被挡住** 的场景会自动向前移动。实在移不开的会标明，不会悄悄换成别的角度。
5. 需要核对颜色时勾选 **真实色彩**。
6. **阳光** 可选早晨、正午、傍晚或阴天，**灯光色温** 可选暖、中、冷。**构图** 可校正垂直线、改为人眼高度或拍近景。需要时可加背景虚化和灯具光晕。
7. **添加花瓶、书和碗作为装饰** 默认关闭。漫游里会注明这些不属于设计。

### 选择材质

在 **材质** 列表里点 **更多材质…**，或在设计页的饰面列表里点同名选项。

- **内置材质**　石材、木材、金属、布料皮革、涂料和瓷砖共三十多种，可调颜色、纹理大小、方向和光泽。调整后的材质存入 **我的材质**，只保存在本机。
- **由智能体生成**　通过 MCP 连接您的智能体，用一句话描述，例如“暖白色大理石，细金色纹理”。智能体把新材质写进打开的工程，由你预览并批准。之后它会列在“我的材质”中，选用后也可用于其他工程和 SketchUp 照片。
- **使用图片**　要还原某一款板材时，导入供应商的平整图片，并填写它的实际宽度。只有你能导入图片，助手不能。此功能目前用于 SketchUp 照片。
- **可订购与仅为视觉方案**　填写供应商和型号后，材质标为可订购。其他材质，包括助手生成的，都标为仅为视觉方案，客户在漫游里也能看到。

SketchUp 文件里原有的图片不会被替换，除非你为它选了新材质。

这些照片只供观看。从 SketchUp 读到的内容不会变成柜体、拆单或报价。要继续设计和生产，请用导入功能。读过的文件会留一份缓存，再次打开会快很多。

## 客户漫游、互动照片和风格

在渲染窗口点 **互动与风格**。

- **客户漫游**　生成一个可以走动的 HTML 文件，推荐用它给客户看设计。右侧面板列出灯光、饰面、停留位置和备注，点房间里的门板也会选中对应饰面。走到停留位置站定后，画面会换成清晰照片。详见下一节。
- **可调灯光、换饰面的照片**　生成一个 HTML 文件，手机和电脑都能离线打开。可以分别调日光、顶灯和灯带，换门板饰面，透视柜内，环视房间。光线已提前算好，拖动时没有等待。
- **九种风格**　同一设计换九种房间、光线和饰面。可以取第一张的房间、第二张的光线、第三张的饰面，合成一种。点 **用于工程** 后仍需批准。
- **参考一张照片**　从照片读出明暗、冷暖和主色，给出四种接近的搭配。照片不会离开电脑，也不会放进成片。
- **打开客户的回复**　客户在 HTML 里选好饰面、写好备注后，可下载一个小文件发回。软件确认它来自这个工程发出的文件，再列出内容。饰面可变成待批准的提案，备注可转给助手。

### 客户漫游

1. 停留位置默认自动选取。也可以请助手编写：它会保存视线高度的相机，为每处写名称和一句说明，由你批准。说明里的尺寸若在设计中找不到依据，生成后会提醒。
2. 工程没有房间时，会临时加一间朴素的房间供人走动，不会写入工程。
3. 点 **生成文件**，光线算好后会列出文件内容和需要检查的地方，例如太暗、被遮挡、没拍到的柜子。
4. **在手机上查看** 会显示二维码。同一 Wi-Fi 下的手机扫码即可走动，客户的话和选择会出现在窗口里。关闭窗口后网址立即失效。电脑防火墙询问时需要允许。
5. **保存 HTML 文件** 得到一个可离线打开的文件。iPhone 从“信息”或“文件”里打开 HTML 时会禁止脚本，此时显示为可左右滑动的照片。要在 iPhone 上走动，请用二维码，或用 **保存为网站文件夹** 放到自己的网站上。

6. 客户换饰面时会看到大块样品，可拖动分界线对比前后，也可点 **近看** 走到该表面前。还可以放一个 1.70 米的人物参照，或打开安静的室内声音。
7. 勾选 **访客可测量尺寸** 后，客户能点两处量距离。结果是近似值，不能用于生产。

走动画面需要制作文件的电脑有可用显卡。没有显卡时，同一个文件只含照片。拍摄 SketchUp 文件的窗口也能生成漫游，步骤相同，客户的回复会显示为清单。

**发给客户之前** 先看窗口里的内容清单。HTML 默认不含板件名称、尺寸和价格，需要时再勾选。场景名称会显示在文件里。任何人拿到 HTML 都能打开，撤不回来。

## 和助手合作

可在设计助手里输入下面的短句，审阅后再点预览或出图。中英文常用短句可以在本地解析。遇到含糊或额外要求时，使用当前配置的模型。修改工程和出渲染图应分两次提出。

> 给这个工程渲染一张暖光展厅主图，把门板换成胡桃木，画幅 4:5，附上产品蒙版。只改效果图。

> 渲染一张 4K 木梁阁楼主图和特写。

> 渲染一张暖光展厅柜间视角。

外部 ChatGPT 或其他 MCP 客户端按[连接说明](agent-clients.md)接入。能否连接取决于客户端、账户和传输方式，涉及远程连接时先看[远程部署说明](agent-remote.md)。向助手开放工程、批准本次出图和把图片交给外部生图服务是三个独立决定。渲染工具会验证当前工程、修订与几何，并要求在桌面批准该次外部请求。一次批准只对应同一客户端的一次相同请求。改变参数或工程后须重新审阅。见[完整工具协议](agent-protocol.md)。

### AI 换背景

1. 选择构图和清晰度，点 **AI 换背景**。建议先用简单、完整的主图。选定下列操作后会自动准备带蒙版的图片，也可选择仅生成原图和蒙版。
2. 离线可直接点 **试用内置 AI 背景**。横向使用山景展厅，方形或竖向使用窗边起居室。可用 **导入背景并合成** 换成本地图片。
3. 想直接定制，点 **文字生成新背景**，改写预填的光线、墙面、地板和风格。在本次输入 API 密钥或留空沿用 OPENAI_API_KEY 或已保存的 OpenAI 密钥。点 **发送文字，生成一张（计费）** 才会向 [OpenAI Images API](https://developers.openai.com/api/docs/guides/image-generation) 发出一次请求。只发送框内文字和生成参数，用 API 密钥认证。不会发送图片、蒙版、工程或本机路径。请不要把客户资料写入提示词。使用 `gpt-image-2.5-flare` 的 medium 质量，按画幅生成一张长边 1152–1536 像素的 PNG，背景会适配成片分辨率。需要可用的 API 账户与模型权限，单独计费。停止等待不一定撤销计费。不会自动重发。想留着下次使用，关闭前点 **另存背景**。
4. 想用 ChatGPT 或其他生图工具，也可点 **导出原图、蒙版和提示词**，在选定文件夹下得到独立目录，只有 `product.png`、`mask.png`、`prompt.txt`。白色区域为需要保留的产品和前景摆件。自行把这三份文件交给所选服务，请它生成同机位的**空房间**。避免上传未获许可的客户图片。保存后点 **导入背景并合成**。
5. 滚轮或滑杆放大背景，拖动对齐地面。产品位置和分辨率保持原样。纯白区用原图像素，灰边按覆盖率混合。原图的玻璃反射、摆件投影和光向不会随背景重新计算。柔和投影是可关的二维近似。对比后另存一张合成图，原图、清单和任务回执保持不变。

![竖向室内背景](../formamill/render/assets/salon.jpg)

## 配方和批量出图

开发环境可在项目根目录运行以下命令。首次安装依赖需网络或已有缓存。Windows 便携包已装好运行库，日常只需图形界面。

```sh
uv run --frozen python -m tools.render_examples artifacts/photos
uv run --frozen python -m formamill.render artifacts/photos/island.fmill artifacts/photos/hero --settings artifacts/photos/island-settings.json --quality print
uv run --frozen python -m formamill.render artifacts/photos/kitchen.json artifacts/photos/catalog --preset studio --device cpu --views overview elevation detail high
uv run --frozen python -m formamill.render artifacts/photos/gallery-bom.json artifacts/photos/showroom --preset boutique --aspect 4:5 --views overview
uv run --frozen python -m formamill.render artifacts/photos/walk_in.fmill artifacts/photos/aisle --preset boutique --views aisle detail
```

输入可为已保存的 `.fmill`、工程 JSON 或已编译的 BOM JSON。目标目录必须是新目录或空目录。把 `--settings` 指向单独的 JSON 配方或旧的 `render-manifest.json` 可重拍。以下配方适合上面的厨房样例。实际工程要替换为本工程的目标 ID。

```json
{
  "preset": "boutique",
  "views": ["overview"],
  "focus": "pantry",
  "isolate": true,
  "angle": 22,
  "lens_mm": 52,
  "zoom": 104,
  "lighting": 98,
  "quality": "standard",
  "aspect": "4:5",
  "product_mask": true,
  "finishes": [{"target": "REF_OAK_18", "finish": "walnut", "color": "#90664B"}]
}
```

| 字段 | 可用值与含义 |
| --- | --- |
| `preset` | `daylight`、`boutique`、`loft`、`studio`，依次为日光、暖光、木梁和纯色 |
| `quality` / `aspect` | `preview`、`standard`、`print`。画幅支持 16:9、4:3、1:1、4:5、9:16 |
| `views` | `overview`、`elevation`、`detail`、`high`、`aisle`，按顺序出图。桌面默认主图，API 省略时默认前三项。柜间机位要求两排相对的高柜和通道 |
| `canvas_view` | 仅限本地。含世界坐标下互相垂直的两个单位向量 `back`、`up` 和布尔值 `orthographic`。只与单个 `overview` 配合，不能同时指定 `angle` |
| `focus` / `isolate` | 模块或零件 ID，和是否隐藏其他产品。孤立时必须指定焦点 |
| `angle` / `lens_mm` / `zoom` | 自动或 −65 到 65 度，正值从右拍。焦距 24–100 mm。取景比例 70–160%，大于 100% 可能裁掉产品。正立面为正交投影 |
| `tone` | `photo` 像相机照片，`true` 保持饰面颜色准确，便于对比样板 |
| `key` / `exposure` / `lighting` | `left` 或 `right`。曝光 −2 到 +2 EV，柜灯强度 0–150%，0 为关闭 |
| `floor` / `wall` | 地板可选 planks、parquet、plain、marble。墙面可选 white、ivory、taupe、graphite、sage |
| `light` | `morning`、`noon`、`evening`，早晨、正午和傍晚 |
| `decor` / `product_mask` | 布尔值。纯色摄影棚禁用布景。开启蒙版会额外输出独立灰度 PNG |
| `finishes` | 最多 24 条，按零件 ID、模块 ID、材料 SKU、部位的优先级匹配。部位为 fronts、body、counter。玻璃保持透明 |
| `finish` / `color` / `roughness` | oak、walnut、marble、ivory、white、taupe、sage、graphite、blue、brass。可选 sRGB 十六进制颜色和 0.05–1 的粗糙度 |

本机额外接受 `--artwork` 挂画和 `--sample` 板材贴图。后者配合 `{"finishes":[{"target":"fronts","finish":"sample"}],"sample_width_mm":1200}`，宽度范围 50–10000 mm。每张 JPEG 或 PNG 上限 24 MiB、2400 万像素。支持挂画的墙面使用 4:5 裁切。远端工具不能指定本机路径、URL、可执行文件或渲染设备。

输出目录包含 PNG、至多 64 KiB 的预览 JPEG、`settings.json` 和最后写入的 `render-manifest.json`。后者记录输入与修订、生产摘要、逐件饰面、素材哈希、相机、采样数、耗时和图像哈希。蒙版模式下，`*-mask.png` 仅是 CAD 产品几何的投影，包含玻璃。若道具伸出轮廓，另有 `*-foreground.png` 用于换景。蒙版的白色表示保留，不能直接当成某个第三方 API 的透明区域约定。

## 设计依据与取舍

看过本地的 19 张参考图后，把影响宣传图可信度的因素拆成五项。第一，实际柜体和部件位置准确。第二，材质有真实尺度、纹理方向、反射和细微圆角。第三，摄影机控制透视和竖线。第四，大面积主光、冷色补光、暖色局部灯与接触阴影共同交代深度。第五，窗、梁、木格栅、挂画和比例合适的道具提供尺度参照。参考图只用于研究构图与光线，未放入产品和示例。

原路径用 Blender 4.5.4 LTS 的 Cycles，出图脚本有固定机位、材质和场景，同时要管理整个外部软件。旧脚本保留用于复核历史 .blend 证据。桌面出图现在直接读取已核对的板件快照。对于有异形或加工的板件，桌面使用 FreeCAD/OCCT 对实际实体做三角化。独立 CLI 的普通 BOM 用 Manifold 重建轮廓和切除。小于等于 0.95 mm 的显示倒角只用于给边缘产生高光，不会更改生产几何。图像从零件生成，场景独立搭建。独立命令不能替代桌面的实体校验。

| 候选方案 | 在本项目中的取舍 |
| --- | --- |
| [Mitsuba 3](https://www.mitsuba-renderer.org/) 和 [Dr.Jit](https://github.com/mitsuba-renderer/drjit) | 采用。可直接把三角形、纹理、相机、灯光送到 C++17 渲染器。[RGB 变体](https://mitsuba.readthedocs.io/en/stable/src/key_topics/variants.html)允许无 NVIDIA 的机器走原生 CPU 路径，兼容 GPU 使用 CUDA 和 OptiX |
| [LuxCoreRender](https://github.com/LuxCoreRender/LuxCore) | 成熟的离线渲染候选。需要适配另一套场景、材质、打包和降噪流程。本次未做同机速度排名 |
| [three-gpu-pathtracer](https://github.com/gkjohnson/three-gpu-pathtracer) | 适合未来浏览器内的交互预览。当前桌面是原生 Qt，还需要无合适显卡时的 CPU 方案 |
| [wgpu](https://wgpu.rs/) 或自研 C++ / Rust 渲染器 | 有低层图形控制能力。自研还要解决积分器、采样、玻璃、材质、降噪和多后端一致性。若以后需要实时拖动，可复用当前的几何与配方做独立实时预览 |

语言选择按工作量划分。几何布尔由 [Manifold](https://github.com/elalish/manifold) 或 OCCT 执行。光线求交、采样、积分与降噪使用编译好的原生库，GPU 分批渲染并用 OptiX 的反照率和法线引导降噪，CPU 由 [Intel Open Image Denoise](https://www.openimagedenoise.org/) 处理。Python 复用现有的 FreeCAD 接口、Qt UI、任务和 MCP 协议，图像变换使用数组运算与原生库，程序没有用 Python 逐光线计算光照。重型依赖在单独的进程内加载，可取消，也避免与 CAD 主进程的动态库互相干扰。

默认 `--device auto` 依次尝试 NVIDIA 显卡、Apple 芯片的显卡和 CPU，普通 GPU 初始化或运行异常会改用 CPU 重试。可用 `--device cpu` 或环境变量 `FORMAMILL_RENDER_DEVICE=cpu` 固定到 CPU。显卡驱动导致的进程异常退出可能需要人工重试。暂未实现 AMD 或 Intel GPU 加速。Windows 有时会记录 LLVM 探测警告，本应用使用 scalar_rgb、cuda_ad_rgb 或 metal_ad_rgb。若出图失败，检查任务目录中的 `worker.log` 和剩余内存。

### 实际测量

Windows x64，i9-13900K，GeForce RTX 4090 24 GB，桌面内置 Python 3.11。先出样图预热，再对每种配置用独立进程运行三次，取各列中位数。完整耗时由启动命令至返回，含加载、场景、渲染、写盘。未包括打开 GUI、初次下载、CAD 核对或外部生图。生成作品集时首张 GPU 高清耗时 7.42 秒。首次编译与其他机器会有差异。

| 场景 | 尺寸 | 每像素采样 | 光线追踪 | 单镜头含降噪与写盘 | 整次 |
| --- | --- | ---: | ---: | ---: | ---: |
| 119 件厨房，GPU 草图 | 768 × 432 | 12 | 0.58 秒 | 0.86 秒 | 2.52 秒 |
| 119 件厨房，GPU 高清 | 1920 × 1080 | 64 | 1.83 秒 | 2.30 秒 | 3.84 秒 |
| 同一厨房，CPU 高清 | 1920 × 1080 | 20 | 10.74 秒 | 11.66 秒 | 13.02 秒 |
| 149 件中岛，GPU 印刷及蒙版 | 3840 × 2160 | 160 | 10.01 秒 | 11.66 秒 | 13.51 秒 |

119 件图使用 kitchen-bom.json，日光主图、水平角度 −4°、缩放 115%。高清图的几何准备分别约 0.111 和 0.112 秒。旧版同一份 BOM 的 1920 × 1080 画面记录为 25.07 秒，CPU、24 次采样、8 个线程。旧版与新版本机位、布景、线程预算和采样不同，只能对比各自使用体验。主图用较高的采样数保留纹理，预览和 CPU 降噪可能柔化细缝。

开发环境用 `uv run --frozen python -m tools.render_benchmark artifacts/photos/timings.json` 重测。测便携版时，可加 `--worker 路径/engine/bin/python.exe --site 路径/site` 指定其运行环境。脚本校验每张图的尺寸、零件清单、版本与哈希。每项的变体、采样、三次测量和中位数会写入一个新的 JSON 文件。

本机旧 Blender 目录占 932.3 MB。Windows 安装包按白名单选择 [Mitsuba 3.9.1](https://pypi.org/project/mitsuba/3.9.1/)、[Dr.Jit 1.5.0](https://pypi.org/project/drjit/1.5.0/)、Manifold 和 [pyoidn](https://pypi.org/project/pyoidn/2.5.1.0/) 的运行文件。这四项完整目录约 221.6 MB，选取后约 105.0 MB，另有约 9 MB 素材。单位为十进制 MB。数字不含共用的 Python、NumPy、Pillow、CAD 引擎和其他应用组件。软件整体仍包含 FreeCAD。安装目录的 metadata/renderer-runtime.json 可查所选文件、体积、哈希与排除项。预览版 4 之后的 macOS 版按同一份白名单选取文件，约 112 MB。上面的 Windows 性能数字不适用于 Mac。

### 素材和原始提示词

随包提供 [Poly Haven](https://polyhaven.com/license) 和 [ambientCG](https://docs.ambientcg.com/license/) 的 CC0 基色、粗糙度贴图。品种包括橡木、胡桃木、直铺木地板、人字拼地板及大理石，具体出处见[第三方清单](../THIRD_PARTY_NOTICES.md)。素材在包内，运行时不依赖外部 CDN。供应商拍摄的板材纹理、客户照片和工程文件仍由用户管理。自行导入图片前请确认使用权。

以下为内置 ImageGen 工具生成的布景，未走命令行生图。两张空房间的参考小图来自合成厨房和单独玻璃柜的本地渲染，未向工具提供客户工程或竞品图。AI 生成的布景来自以下完整提示词。

#### [挂画](../formamill/render/assets/persimmons.jpg)

Create a single original fine-art giclée print for a warm contemporary kitchen gallery, portrait 4:5. Entire image is the flat artwork, straight-on full bleed to all edges, no frame, no room, no typography, no signature. Abstract still life of a deep charcoal stoneware pitcher, two burnt sienna persimmons and a single olive branch of delicate dark leaves, asymmetrical silhouettes in hand-painted gouache and torn translucent rice paper collage. Mix quiet warm bone paper negative space, soft pale clay blush, dusty olive, black ink, small ochre accents. Confident spare shapes, rich dry brushwork, tactile grain, bold large-scale composition that reads across a room. No photorealism.

#### [庭院](../formamill/render/assets/courtyard.jpg)

A full-bleed, photographic exterior view into a tranquil contemporary landscaped courtyard, as seen at eye level from inside a ground-floor modern home. Landscape 16:9 image. The entire image contains ONLY the outdoor garden. No windows or window frames in the picture, no interior walls, no text, no people, no furniture. At left a striking slender branching olive tree with loose clusters of delicate green leaves lit from behind by bright late morning sunlight, its irregular trunk rooted in pale gravel just below the frame. At right a second slender leafy tree adjacent to a tall organically shaped dark grey rock, airy green Japanese maples and low grasses. Pale warm off-white matte limestone boundary wall filling the middle distance, a small patch of sunlit leaf shadows on the wall. Layered elegant soft-focus sage-green foliage, luminous high-key natural light, pale silvery bokeh highlights and touches of warm gold, fresh and peaceful, not oversaturated. Ultra-realistic high-end architectural landscape photography, grounded and editorial. Balanced natural detail on both far left and far right. No black bars, no borders, no branding.

#### [竖幅空房间](../formamill/render/assets/salon.jpg)

Create a premium architectural photograph as a clean BACKGROUND PLATE for the vertical 4:5 product image provided, with the same framing, field of view and perspective. The existing glass-front cabinet is only a positioning reference. Remove the entire cabinet and leave the full central area EMPTY so the exact original product can be composited back. Preserve an extremely subtle realistic soft contact shadow on the floor matching the footprint of the original cabinet, spanning 30 to 67 percent horizontally at around 88 percent image height. The room should read as a high-end quiet contemporary Milanese apartment, ivory travertine slab flooring, warm mushroom lime-plaster back wall, delicate afternoon tree shadows across the wall from soft window light on the left, a tall black steel window with softly sunlit olive trees outside and a sheer linen curtain on the far left, a slim sculptural dark bronze floor lamp with an off-white linen dome on the far right (in the rightmost 18% only), the very edge of a rust velvet lounge chair in the bottom right corner. Retain the wall-floor junction towards the bottom of the image with a slight downward slope to the right as in the source. Height of camera approximately 1.4 m, architectural verticals, high-end furniture catalogue styling, rich subtle tactile details, light quiet luxury. No central objects, no furniture in the middle, no cabinets, no shelves, no paintings, no people, no text, no logo. One single full-bleed 4:5 vertical photograph.

#### [横幅空房间](../formamill/render/assets/hills.jpg)

Create a clean landscape BACKGROUND PLATE for a high-end furniture campaign, exactly 16:9 wide as in the reference. Remove the complete cabinet, including the countertop, backsplash and plinth. There must be absolutely no cabinets and no furniture in the scene. Keep the same eye level and framing with a very subtle slope of the floor-wall junction higher on the left. Leave the whole center of the room completely empty for compositing back the exact source cabinet in our 3D product photography app. Photograph a tranquil modernist hillside retreat. In the middle, spanning 70% of the image, a long warm charcoal-grey limewash plaster wall with soft raking afternoon sun, tiny recessed spotlights forming soft light scallops near the top and subtle irregular shadows of the surrounding trees. At the very far left edge a tall bronze-framed floor-to-ceiling open window (about 17% of the image width) looking onto blue-green Italian hills with a beautifully lit olive tree. At the very far right a narrow screen of sophisticated dark stained oak vertical fins with a warm integrated light. Large pale warm grey terrazzo floor catching soft reflections of the trees and stretching from 80% height to the bottom edge. Serene luxury, professional interior photography shot on a medium format tilt shift lens, parallel verticals, rich natural textures, hyper-realistic, natural dynamic range. No people, no signage, no text, no artwork, no freestanding objects. One full-bleed wide 16:9 photograph, no letterboxing.
