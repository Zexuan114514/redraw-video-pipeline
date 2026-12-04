# 重绘视频工程

用源片逐帧分析动作和曝光，用独立的重绘素材合成新画面，再通过 FFmpeg 编码和核验。工具负责建项、抽帧、清单校验与合成。角色绘制、镜头判断和播放审核由制作者完成。

## 快速试跑

安装 Python 3.11 或更高版本，以及带 `libx264` 和原生 AAC 编码器的 FFmpeg。把 `ffmpeg` 和 `ffprobe` 加入 `PATH`。在仓库根目录运行以下 PowerShell 命令。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts/demo.py --project projects/demo
```

在 Linux 或 macOS 上使用 `python3 -m venv .venv` 并将后两行的解释器换成 `.venv/bin/python`。示例在新项目目录生成测试图、测试音和两种重绘姿态，完成 48 帧合成。结果见 `projects/demo/build/demo/candidate.mp4` 和同目录的 `technical_qc.json`。再次试跑时使用另一个项目目录。

制作自己的视频时，默认在同一会话从试片做到交付，根据用户对候选片的具体反馈局部返修。建项命令、素材与曝光格式、试片和验收步骤见 [AGENTS.md](AGENTS.md)。`projects/` 下的本地素材、抽帧及构建结果由 Git 忽略。
