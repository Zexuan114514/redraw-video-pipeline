# 重绘视频制作指南

接手项目时，确认源片、角色与服装、需要重绘的画面范围、音轨、文字语言和交付规格。用户指定参考时，用原片核对姿势、构图、道具接触与节奏。项目资料、生成图、原片和交付物都放在 `projects/<项目名>/` 或仓库之外。

## 会话与制作批次

默认在同一会话完成需求确认、风格定稿、绘制、合成、审核与返修，通常无需启用子智能体。将已确认的需求、试片路径、素材版本和待修镜头记入工程文件，便于继续工作和核对取舍。同一会话保留这些判断，可以减少重复读入素材与交接带来的用量。

按镜头或共用动作组织素材与曝光。每包记录项目帧区间、参考、关键状态、图层和边界衔接。只有当任务边界清晰、交付可以独立核验且委派收益明确时，才少量使用子智能体，例如核对一段时间线或检查一组已渲染镜头。委派时提供必要参考和独占输出路径，当前会话复核结果并负责合成和交付。

## 安装与试跑

1. 安装 Python 3.11 或更高版本。安装包含 `libx264`、原生 AAC 和 `h264_metadata` 的 FFmpeg 发行版，确保 `ffmpeg` 与 `ffprobe` 可从 `PATH` 调用。Pillow 通过 `requirements.txt` 安装。
2. 在仓库根目录运行 `python -m venv .venv`。Windows PowerShell 用 `.\.venv\Scripts\Activate.ps1` 激活环境。Linux 或 macOS 用 `python3 -m venv .venv` 和 `source .venv/bin/activate`。也可直接调用环境中的 Python，路径见 `README.md`。
3. 运行 `python -m pip install -r requirements.txt` 和 `python scripts/demo.py --project projects/demo`。打开 `projects/demo/build/demo/candidate.mp4`，核对两秒内的画面切换和测试音，并查看同目录 `technical_qc.json` 的 `passed`。示例会生成所需的全部视频和图层素材。

## 建项与分析

```powershell
python scripts/redraw_video.py --project projects/my_video init --source "path/to/reference.mp4"
python scripts/redraw_video.py --project projects/my_video ingest
```

`init` 要求项目目录尚未存在，并复制本地源片。将出处填入 `project.json` 的 `source_url`，把角色设定、服装色板和来源记录放入 `references/`。

- 可在 `init` 上加 `--size 1280 720 --fps 24` 来指定交付规格。默认采用源尺寸和可确认的恒定帧率，输出宽高须为偶数。可变帧率源需要指定工作帧率，可使用 `24000/1001` 等有理数。入口将源画面映射到恒定工作帧率，保留原始 PTS 供查阅。明确要求保留原 VFR 时间戳时，需按源 PTS 另行装配与核验。
- 查看 `analysis/probe.json` 获取媒体信息。`analysis/source_frames/` 按显示顺序保存每张源图，`analysis/timing.json` 保存源帧 PTS、源时间基、音频偏移和 `source_frame_for_output`。制作、预览和验收统一使用项目帧号，定位源 PNG 时查映射。
- 做一份关键画面联系表，标记切镜和动作组。逐段确认姿势、表情、手部、道具、遮挡、歌词与背景的变化。对重复曝光记录持有帧数，对循环检查首尾动作。将实际绘画变化和仅由位置、尺度、透明度或文字运动造成的变化分别记到清单里。

## 试片与风格定稿

冻结角色外形、服装、色板、形体比例和各镜头的角色实例，再挑约 5–10 秒代表段，覆盖制作难点。重绘角色、背景和道具，按需要为歌词和前景遮挡保留独立透明层。检查头部比例、重心、视线、接触关系和转场。可以通过已配准素材复用姿态、人工补绘，或使用图像生成辅助绘制。使用图像生成时保存参考、选图与后处理记录，并逐个检查状态切换。

将认可的试片及对应角色比例、辨识特征、画法和材质记录为全片视觉基线。延展镜头时沿用这套设定，涉及风格取舍时用同镜对照校验。按镜头更新 `assets.json` 与曝光清单，复核新镜头和前后段的衔接。

## 写入素材与曝光

`assets.json` 登记素材状态，`packages/*.json` 保存每包区间与曝光。序号从 0 开始，区间为 `[start, end)`。包区间不能重叠，每个输出帧须归属一包并有曝光。一个帧内图层名和 `z` 各自唯一，`z` 按从小到大叠加。所有素材路径相对于项目目录。

`assets.json` 示例

```json
{
  "backdrop": {"mode": "solid", "rgb": [34, 52, 83]},
  "pose_a": {"mode": "fit", "file": "assets/shot01/pose_a.png"},
  "caption_a": {"mode": "screen", "file": "assets/shot01/caption_a.png"}
}
```

`packages/shot01.json` 示例

```json
{
  "start": 0,
  "end": 48,
  "required_layers": [
    {"layer": "actor", "start": 0, "end": 48},
    {"layer": "caption", "start": 24, "end": 48}
  ],
  "exposures": [
    {"start": 0, "end": 48, "layer": "bg", "z": 0, "state": "backdrop"},
    {"start": 0, "end": 48, "layer": "actor", "z": 10, "state": "pose_a", "bounds": [140, 60, 180, 150]},
    {"start": 24, "end": 48, "layer": "caption", "z": 20, "state": "caption_a"}
  ]
}
```

- `screen` 使用尺寸等于项目画布的 RGB 或 RGBA PNG，适合已经配准的整帧、透明层和烘焙转场。
- `fit` 按可见 alpha 边界裁切素材，再缩放到 `bounds`。坐标为画布像素，顺序为左、上、右、下。运动可拆成连续的区间，每段登记对应位置或重绘状态。
- `solid` 提供纯色画面或底层。空场、黑场和闪白也应显式登记。使用 `required_layers` 明确检查人物、歌词等元素各自必须存在的时间段。歌词验证字形、内容、位置和出入时刻后导出透明 PNG。

## 按反馈局部返修

先提供可完整播放的候选片供用户审看。根据反馈所指的版本、时间点、截图或参考图，将问题定位到完整镜头的帧区间和受影响图层。用户用时间点举例时，核查其他使用同一素材或处理方法的镜头。在 `qa/` 记录影响范围、拟修内容和已经认可的画面或动作。

沿用上一版已认可的风格和通过审核的镜头，给需修改的素材和构建另存版本，复查新素材引用的全部帧。先生成局部前后对照，核对切镜、遮挡、字幕和已认可动作，再合成完整候选并重做技术与播放检查。用每轮的明确反馈更新待修事项，避免反复重绘同一段。交付时注明修订区间以及尚待用户确认的视觉项。

## 合成与交付

```powershell
python scripts/redraw_video.py --project projects/my_video validate --range 0 48
python scripts/redraw_video.py --project projects/my_video render --name pilot --range 0 48
python scripts/redraw_video.py --project projects/my_video validate
python scripts/redraw_video.py --project projects/my_video render --name cut-v1
```

把 `0 48` 换成实际试片范围。每次渲染使用新的构建名。`build/<name>/` 保存合成帧、输入哈希、逐帧清单、编码命令、质检报告和通过技术验证的 `candidate.mp4`。

- 技术检查覆盖 H.264、`yuv420p`、BT.709 限幅、画布、帧数、PTS、时长、全片解码和 `faststart`。默认取源片第一条音轨，按源音频偏移及构建时段对齐并编码 AAC。源片无音轨或在 `project.json` 设为 `"audio": "none"` 时输出无声视频。
- 逐镜对照独立曝光、切镜、循环、镜头包的衔接、文字时间点和音画同步。在正常速度完整播放候选片，并在慢速下复看动作和转场。将检查范围、时间点和返修理由记入 `qa/`。自动质检通过后仍需检查实际画面与声音。
- 视觉审核后将同一候选文件复制到项目 `output/`，核对复制件 SHA-256 与 `technical_qc.json` 一致。交付成片、规格、重要适配决定、剩余差异及审核记录，保留可供局部返修的设定、素材和曝光清单。
