# PoseEstimator

Windows 人体姿态估计软件（PyInstaller 打包发布版），包含四个版本：

## 目录结构

| 目录 | 版本 | 说明 |
|------|------|------|
| `only_2D/` | v1.1.0 | 仅 2D 视角：RTMDet 人体检测 + RTMPose 17 关键点估计 |
| `ONE_sight/` | v2.0.0 | 2D + 3D 重建：在 v1.1.0 基础上新增 MotionBERT 单目 3D 姿态重建与运动学分析 |
| `dual_view/` | 双视角实验版 | 在 v2.0.0 基础上增加双视角输入，目的是提高 3D 重建精度；**实验结论：前向效果不佳**，精度提升未达预期 |
| `ui_optimized/` | UI 优化版 | 在双视角版本基础上优化 UI 界面；**包含完整模型权重与运行时**（大文件经 Git LFS 存储） |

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

## 技术栈

- 检测：RTMDet（COCO 预训练）
- 姿态估计：RTMPose（COCO 17 关键点）
- 3D 重建：MotionBERT（ONE_sight、dual_view 与 ui_optimized）
- 运行环境：Windows x64，CPU 即可运行（实时模式建议 GPU）

## 说明

- 本仓库为 PyInstaller 打包后的可执行发布版（`PoseEstimator.exe` + `_internal/` 运行时依赖 + `weights/` 模型权重）。
- `only_2D` / `ONE_sight` / `dual_view` 受 GitHub 单文件 100MB 限制，不含以下文件（ONE_sight 与 dual_view 各一份）：
  - `weights/lifting_checkpoint.pth`（162MB）
  - `_internal/torch/lib/torch_cpu.dll`（125MB）
- `ui_optimized` 为完整版本，上述大文件已通过 **Git LFS** 包含在内（克隆前请安装 git-lfs）。
