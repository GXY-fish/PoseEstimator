PoseEstimator v1.1.0 - Windows 人体姿态估计软件
================================================

一、简介
  PoseEstimator 基于 RTMDet（人体检测）+ RTMPose（17 关键点估计），
  支持两种工作模式：
  1. 视频文件模式：对本地视频（MP4/AVI 等）推理，输出：
     - 带骨架标注的视频（*_pose.mp4，保留原始分辨率与 FPS）
     - 逐帧、逐人体的关键点坐标与置信度（*_pose.csv，UTF-8 BOM，可用 Excel 打开）
     - run_info.txt（本次运行的环境与参数信息）
  2. 摄像头实时模式：点击"摄像头实时模式"即开即用，实时显示骨架与 FPS，
     窗口内按 Q 或 ESC 退出（CPU 下约 2 FPS，流畅实时建议 GPU 环境）。

二、启动方式
  1. 图形界面：双击 PoseEstimator.exe；
  2. 命令行批处理：
     PoseEstimator.exe --video "D:\Videos\test.mp4" --det 0.5 --kpt 0.3 [--single]
     PoseEstimator.exe --camera 0                      # 摄像头实时模式
     PoseEstimator.exe --camera 0 --no-points          # 不画关键点（仅骨架线）

三、可视化控制
  - 画关键点：勾选后为每个 conf >= 关键点阈值 的点绘制彩色圆点；
  - 画骨架连线：按 COCO 骨架定义自动连接相邻关键点（19 条），两端点
    置信度均达到阈值才绘制；取消勾选则只画点或只画线；
  - 关键点阈值（默认 0.30）：同时控制点和线的置信过滤；
    CSV 中始终保留全部 17 点的原始置信度，不受阈值影响。

四、输出位置
  默认在输入视频同目录创建独立输出文件夹 PoseEstimator_Output\，例如：
    D:\Videos\walking_test.mp4
    D:\Videos\PoseEstimator_Output\walking_test_pose.mp4
    D:\Videos\PoseEstimator_Output\walking_test_pose.csv
    D:\Videos\PoseEstimator_Output\run_info.txt

五、参数说明
  - 检测阈值（默认 0.50）：低于该置信度的人体检测框被丢弃；
  - 单人模式：仅保留每帧最高置信度的人体（适合单人运动分析）；
  - CSV 结构：frame, timestamp_sec, person_id, kpt_0_x/y/conf ... kpt_16_x/y/conf；
    未检测到人体的帧仍会写入记录，关键点字段为空值（NaN）；
    person_id 为帧内编号，不承诺跨帧身份一致。

六、模型权重（外置，位于 weights 文件夹）
  - det_config.py / det_checkpoint.pth ：RTMDet-s（COCO 80 类，取 person）
    来源：OpenMMLab mmdetection v3.0（Apache-2.0）
  - pose_config.py / pose_checkpoint.pth ：RTMPose-m（COCO 17 点）
    来源：OpenMMLab mmpose v1 RTMPose 项目（Apache-2.0）
  更新模型时替换上述文件即可，无需重新打包 EXE。

七、常见错误
  - 启动即提示"模型文件缺失"：确认 weights 文件夹与 PoseEstimator.exe 同级，
    且四个文件齐全、未损坏；
  - 提示"无法打开视频"：确认视频未被占用、编码受支持（MP4/AVI）；
  - 提示"无法打开摄像头"：确认摄像头已连接且未被其他程序占用，
    内置摄像头索引一般为 0，外接 USB 摄像头可尝试 1/2；
  - 运行设备显示 CPU：未检测到可用 NVIDIA GPU 或初始化失败，程序已自动回退，
    CPU 速度较慢属正常现象（视频模式约 2 FPS，实时模式约 2 FPS）；
  - 输出文件夹为空 / 视频写出失败：检查磁盘空间与目标目录写入权限；
  - 首次启动较慢：模型加载需要时间，请耐心等待状态栏提示。

八、日志
  程序目录下 pose_estimator.log 记录运行与错误信息，便于问题排查。
