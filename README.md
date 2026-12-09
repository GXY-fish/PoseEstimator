# PoseEstimator

Windows 人体姿态估计软件（PyInstaller 打包发布版），包含六个版本：

## 目录结构

| 目录 | 版本 | 说明 |
|------|------|------|
| `only_2D/` | v1.1.0 | 仅 2D 视角：RTMDet 人体检测 + RTMPose 17 关键点估计 |
| `ONE_sight/` | v2.0.0 | 2D + 3D 重建：在 v1.1.0 基础上新增 MotionBERT 单目 3D 姿态重建与运动学分析 |
| `dual_view/` | 双视角实验版 | 在 v2.0.0 基础上增加双视角输入，目的是提高 3D 重建精度；**实验结论：前向效果不佳**，精度提升未达预期 |
| `ui_optimized/` | UI 优化版 | 在双视角版本基础上优化 UI 界面；**包含完整模型权重与运行时**（大文件经 Git LFS 存储） |
| `增加了肌骨模型/` | 增加肌骨模型版 | 在完整版基础上集成肌骨模型；含完整模型权重与运行时（大文件经 Git LFS 存储） |
| `正常肌骨模型/` | 正常肌骨模型版 | 基于 2D 关键点驱动 OpenSim 肌骨模型：附带 `opensim_env`、`pose2sim_env` 完整运行环境、`opensim_runner.py` 与 `OpenSim_Output/` 输出示例；`ipopt-3.dll`（105MB）经 Git LFS 存储 |

## only_2D（v1.1.0，仅 2D 视角）

- 视频文件模式：输出带骨架标注视频（`*_pose.mp4`）、逐帧逐人体关键点坐标与置信度（`*_pose.csv`）、运行信息（`run_info.txt`）
- 摄像头实时模式：实时显示骨架与 FPS
- 启动：双击 `PoseEstimator.exe`，或命令行 `PoseEstimator.exe --video test.mp4` / `--camera 0`

## ONE_sight（v2.0.0，2D + 3D 重建）

- 在 2D 姿态估计基础上，新增 MotionBERT 2D-to-3D lifting 单目 3D 重建：
  - 3D 相对关节坐标（`pose_3d.csv`）
  - 关节角与平滑结果（`joint_angles.csv` / `joint_angles_smoothed.csv`）
  - 关节轨迹（`joint_trajectories.csv`）
  - 可旋转/缩放/播放的 3D 骨架动画（`3d_animation.html`）
- 启动：双击 `PoseEstimator.exe`，或命令行 `PoseEstimator.exe --no-gui --video test.mp4`

## dual_view（双视角实验版）

- 基于 v2.0.0（ONE_sight）增加双视角输入，尝试通过多机位观测提高单目 3D 重建的精度
- **实验结果：前向效果不佳**，3D 精度提升未达预期，该版本仅作为实验记录保留
- 目录结构与 ONE_sight 相同

## ui_optimized（UI 优化版）

- 在双视角版本基础上优化 UI 界面
- **完整版本**：包含 `weights/lifting_checkpoint.pth`（162MB）与 `_internal/torch/lib/torch_cpu.dll`（125MB），通过 Git LFS 存储（需安装 git-lfs 后克隆，或直接下载 zip 包）
- 目录结构与 ONE_sight 相同

## 增加了肌骨模型（增加肌骨模型版）

- 在 ui_optimized 完整版基础上集成肌骨模型相关内容
- **完整版本**：包含 `weights/lifting_checkpoint.pth`（162MB）与 `_internal/torch/lib/torch_cpu.dll`（125MB），通过 Git LFS 存储
- 目录结构与 ui_optimized 相同

## 正常肌骨模型（正常肌骨模型版）

- 基于 2D 姿态关键点驱动 OpenSim 肌骨模型，实现从姿态估计到肌骨动力学分析的完整流程
- 附带两套完整 Python 运行环境：`opensim_env/`（OpenSim 4.x，含 `ipopt-3.dll` 优化求解器 105MB，经 Git LFS 存储）与 `pose2sim_env/`（Pose2Sim）
- `opensim_runner.py`：OpenSim 批处理运行脚本；`OpenSim_Output/`：肌骨模型输出示例结果
- `PoseEstimator.exe`：配套的姿态估计主程序

## 技术栈

- 检测：RTMDet（COCO 预训练）
- 姿态估计：RTMPose（COCO 17 关键点）
- 3D 重建：MotionBERT（ONE_sight、dual_view、ui_optimized 与 增加了肌骨模型）
- 肌骨建模：OpenSim 4.x + Pose2Sim（正常肌骨模型，2D 关键点 → 肌骨动力学）
- 运行环境：Windows x64，CPU 即可运行（实时模式建议 GPU）

## 说明

- 本仓库为 PyInstaller 打包后的可执行发布版（`PoseEstimator.exe` + `_internal/` 运行时依赖 + `weights/` 模型权重）。
- `only_2D` / `ONE_sight` / `dual_view` 受 GitHub 单文件 100MB 限制，不含以下文件（ONE_sight 与 dual_view 各一份）：
  - `weights/lifting_checkpoint.pth`（162MB）
  - `_internal/torch/lib/torch_cpu.dll`（125MB）
- `ui_optimized` 与 `增加了肌骨模型` 为完整版本，上述大文件已通过 **Git LFS** 包含在内（克隆前请安装 git-lfs）。
- `正常肌骨模型` 的 `opensim_env/.../ipopt-3.dll`（105MB）同样通过 **Git LFS** 存储；其余环境文件（约 3.5 万个）均为普通文件。
- 克隆含 LFS 的版本前请先安装 git-lfs，否则大文件只会下载到指针文本；也可直接下载仓库 zip 包获取完整文件。
