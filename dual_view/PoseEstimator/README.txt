PoseEstimator v2.3.0 - Windows 2D/3D 人体姿态估计与运动学分析（含多视角）
================================================================

一、简介
  PoseEstimator 基于 RTMDet（人体检测）+ RTMPose（COCO 17 关键点）做 2D 姿态估计，
  v2.0.0 新增单目 3D 姿态重建（MotionBERT 2D-to-3D lifting）与运动学分析，支持：
  1. 视频文件模式：对本地视频推理，输出
     - 带骨架标注的视频（*_pose.mp4，保留原始分辨率与 FPS）
     - 逐帧逐人体 2D 关键点（*_pose.csv，UTF-8 BOM，可用 Excel 打开）
     - 3D 相对关节坐标（PoseEstimator_Output\pose_3d.csv）
     - 关节角（joint_angles.csv / joint_angles_smoothed.csv）
     - 关节轨迹（joint_trajectories.csv）
     - 可旋转/缩放/播放的 3D 骨架动画（3d_animation.html，浏览器打开）
     - run_info.txt（版本、设备、参数、坐标约定、角度定义、耗时、异常）
  2. 摄像头实时模式：实时 2D 骨架与 FPS，窗口内按 Q 或 ESC 退出
     （CPU 下约 2 FPS，流畅实时建议 GPU 环境；实时模式不做 3D）。

二、启动方式
  1. 图形界面：双击 PoseEstimator.exe（"启用 3D 姿态估计与运动学分析"默认勾选）；
  2. 命令行批处理（便于自动化验证）：
     PoseEstimator.exe --no-gui --video "D:\Videos\test.mp4"
     PoseEstimator.exe --no-gui --video "D:\Videos\test.mp4" --no-3d       # 仅 2D
     PoseEstimator.exe --no-gui --video "D:\Videos\test.mp4" --no-3d-html  # 不生成 HTML
     PoseEstimator.exe --no-gui --video "D:\Videos\test.mp4" --no-smooth   # 不输出平滑角度
     PoseEstimator.exe --no-gui --camera 0                                 # 摄像头实时

三、可视化与 3D 分析页
  - 画关键点 / 画骨架连线 / 置信过滤（关键点阈值默认 0.30）；
    CSV 中始终保留全部 17 点原始置信度，不受阈值影响；
  - 3D 分析页：显示 3D 状态、设备、滑窗数与耗时、各关节 ROM（最小~最大/均值）、
    左右对称性（绝对差均值）、左右膝/髋/踝角度-时间曲线；
    提供"打开 3D 动画"与"打开输出文件夹"按钮。

四、输出位置与文件
  默认在输入视频同目录创建 PoseEstimator_Output\：
    输入视频.mp4
    └─ PoseEstimator_Output\
       ├─ 输入视频_pose.mp4       2D 标注视频
       ├─ 输入视频_pose.csv       2D 关键点（17×3：x,y,conf）
       ├─ pose_3d.csv             3D 关键点（17×4：x,y,z,conf）
       ├─ joint_angles.csv        原始关节角 + 左右差异
       ├─ joint_angles_smoothed.csv  平滑角度 + 角速度（°/s）
       ├─ joint_trajectories.csv  髋/膝/踝 XYZ(t)
       ├─ 3d_animation.html       Plotly 3D 骨架动画（可选）
       └─ run_info.txt            运行信息（含全部约定与摘要）

五、3D 方法与坐标约定（重要）
  - 模型：MotionBERT DSTFormer ft-243frm（mmpose v1 human3d 路线，
    H36M 17 点，官方报告 MPJPE 26.9mm），权重
    motionbert_ft_h36m-d80af323_20230531.pth（Apache-2.0，OpenMMLab）；
  - 衔接方式：直接复用本程序已算出的逐帧 2D 关键点，不重复跑 2D 推理；
    COCO 17 → H36M 17 按 mmpose 官方映射合成 pelvis/thorax/spine/head；
    2D 输入按关键点外接框归一化到 H36M 统计尺度（bbox_center=(528,427)、
    bbox_scale=400），等价官方 demo 的 norm_pose_2d；
  - 时序：243 帧窗口、步长 81 帧（与官方 multiple_target_step 一致），
    首尾复制 padding，重叠帧预测取平均；单次向前可输出窗口内全部帧；
  - 3D CSV 关键点顺序为 H36M 17 点：
    0 pelvis, 1 right_hip, 2 right_knee, 3 right_ankle, 4 left_hip,
    5 left_knee, 6 left_ankle, 7 spine, 8 thorax, 9 neck, 10 head,
    11 left_shoulder, 12 left_elbow, 13 left_wrist, 14 right_shoulder,
    15 right_elbow, 16 right_wrist；
  - 坐标：H36M 相机坐标系（+x 向右、+y 向下、+z 向前），根节点=骨盆，
    输出为根相对坐标；单目 lifting 无法给出米制尺度，**不可**把 XYZ 直接
    当作真实距离；
  - 漏检帧：pose_3d.csv 中坐标/置信度写 NaN，模型输入用线性插值补齐；
  - 置信度：3D 模型不输出逐点置信度，kpt_i_conf 关联对应 2D 置信度。

六、运动学指标定义
  - 三点夹角：目标关节 B，u=A-B，v=C-B，theta=arccos(clip(cos,-1,1))；
  - 膝屈曲角 = 180° - ∠(髋,膝,踝)：伸直≈0°，深屈≈120°以上；
  - 髋关节角 = 180° - ∠(胸椎,髋,膝)：直立≈0°，抬腿前屈增大；
  - 踝关节角：H36M 17 点无足部关键点，故定义为小腿长轴（膝→踝）与竖直
    向下方向的夹角，直立≈0°；它不等于生物力学踝背屈角，仅作趋势参考；
  - 左右差异 = left - right（带符号）；ROM = 最大值 - 最小值；
  - 角速度 = 平滑角度对时间一阶差分（°/s），仅写入 smoothed CSV；
  - 平滑：Savitzky-Golay（window=11, polyorder=3），原始角度不平滑。

七、参数与性能（CPU 实测，1280×720 @29.97fps，356 帧）
  - 2D：约 1.8 FPS（检测+姿态，逐帧推理）；
  - 3D：约 35 帧/秒（3 个 243 帧窗口，含官方 flip TTA，总耗时约 10 秒）；
  - 3D 与 2D 解耦：3D 失败只在 run_info 中记录异常，2D 产物照常输出。

八、模型权重（外置，位于 weights 文件夹）
  - det_config.py / det_checkpoint.pth：RTMDet-s（COCO，取 person）
  - pose_config.py / pose_checkpoint.pth：RTMPose-m（COCO 17 点）
  - lifting_config.py / lifting_checkpoint.pth：MotionBERT（H36M 17 点）
    下载：https://download.openmmlab.com/mmpose/v1/body_3d_keypoint/
          pose_lift/h36m/motionbert_ft_h36m-d80af323_20230531.pth
  更新模型时替换对应文件即可，无需重新打包 EXE。

九、限制与科研注意
  - 单目视频无法可靠恢复绝对深度与米制尺度；
  - 视角、遮挡、训练域差异会造成深度方向误差，建议固定机位并做代表性验证；
  - 首版为单人最高置信度模式（逐帧取 person_id=0），多人场景不做跨帧跟踪；
  - 3D 结果用于角度/趋势分析前，建议先在人工标注或公开基准上评估误差；
  - 若需要真实空间距离，应使用多相机标定或专业 motion capture。

十、常见错误
  - "模型文件缺失"：确认 weights 与 exe 同级，2D 四个文件齐备；
    启用 3D 时还需 lifting_config.py 与 lifting_checkpoint.pth；
  - "无法打开视频/摄像头"：确认文件未占用、编码受支持、摄像头未被占用；
  - 运行设备显示 CPU：GPU 不可用或初始化失败已自动回退，速度较慢属正常；
  - 3D 状态显示"失败（2D 结果不受影响）"：查看 run_info.txt 与日志，
    通常是 3D 权重缺失或内存不足；
  - 首次启动较慢：模型加载需要时间，状态栏会有提示。

十一、日志
  程序目录下 pose_estimator.log 记录运行与错误信息，便于排查。

十二、多视角三角化（v2.2.0）
  1. 能力：≥2 路同步视频 + 相机标定 → 每路 2D（带骨架标注视频 + 2D CSV），
     置信度加权 DLT 三角化得到米制世界坐标 3D；两视角即可一键出结果。
     入口：主界面「多视角分析（独立窗口）」打开独立窗口；主界面只保留
     「日志 / 3D 分析」页签，单视频 2D/3D 功能与参数保持不变。
  2. 两视角退化判据（任一不满足即写 NaN，不做外推）：
     - 单点置信度 ≥0.50（3+ 视角为 0.30）；
     - 参与视角 ≥2；
     - 视线夹角（parallax）≥2°；
     - 基线/深度比 ≥0.04；
     - 深度相对不确定度 σz/z ≤10%（σ_px=2 px）；
     - 最大重投影 ≤25 px（3+ 视角为 30 px）。
     注意：两视角重投影天然很小，不能当作深度质量指标。
  3. 精度增强（默认开，可用 --mv-no-enhance 关闭）：
     H36M 骨长一致性门控（相对偏差 >20% 且 >4×MAD 才剔除）
     + Savitzky-Golay 时序平滑（窗口 9、3 阶、最大插值间隔 10 帧）。
     原始结果保留在 multiview_pose_3d.csv，增强结果在
     multiview_pose_3d_smoothed.csv；角度/轨迹/HTML 使用增强结果。
  4. 命令行：
     PoseEstimator.exe --no-gui --multi-view v0.mp4 v1.mp4 ^
         --calib calib.json
     可选：--mv-outdir <目录>、--mv-start-frame N、--mv-frame-count N、
           --mv-max-frames N、--no-mv-2d-video、--mv-no-enhance、
           --mv-smooth-window N、--mv-compare-mono、--no-mv-html
  5. 标定 JSON 格式（也兼容 OpenCV YAML/XML 与 Tsai 文本）：
     {
       "unit": "mm",
       "convention": "world_to_camera",
       "cameras": [
         {"name": "cam0",
          "K": [[fx,0,cx],[0,fy,cy],[0,0,1]],
          "dist": [k1,k2,p1,p2,k3],
          "R": [[...],[...],[...]],
          "t": [tx,ty,tz],
          "size": [960,540]}
       ]
     }
     - convention 为 "world_to_camera" 时：x_cam = R @ X_world + t；
     - convention 为 "camera_to_world" 时：R 按 R_cw 解释、t 按相机中心解释，
       程序自动转成 world_to_camera 并写入 run_info；
     - 相机顺序必须与 --multi-view 的视频顺序一致。
  6. 输出目录：默认在第一个视频同目录下 PoseEstimator_MultiView_Output\
     - view<i>_<cam>_pose.mp4  每路带骨架的 2D 标注视频（沿用原绘制风格）
     - view<i>_<cam>_pose2d.csv 各视角 2D 关键点（COCO 17 点，带置信度）
     - multiview_pose_3d.csv     三角化结果（H36M 17 点 x/y/z + 每点重投影
                                误差 + 参与视角数 + 每视角 used 标记）
     - multiview_pose_3d_smoothed.csv 增强后的 H36M 17 点米制 3D
     - multiview_joint_angles.csv / multiview_joint_angles_smoothed.csv
     - multiview_joint_trajectories.csv（世界坐标绝对位置）
     - multiview_3d.html          Plotly 3D 骨架 + 两台相机位姿，可切换视角
     - run_info_multiview.txt     标定/约定/单位/退化判据/精度/耗时/限制
     顺序说明：2D CSV 为 COCO 17 点，3D/角度/轨迹/HTML 为 H36M 17 点。
  7. 精度基准（p10s1，125 帧，MoCap 真值；根对齐 = 全局刚性旋转 + 逐帧骨盆平移）：
     两视角 c1+c2：有效率 88.3%，几何退化 0.00%，重投影中位 1.99 px，
     骨长 CV 3.02%（增强后 2.94%），MPJPE 171.5 mm（增强后 171.2 mm）；
     4 视角：重投影中位 4.72 px，骨长 CV 2.56%，MPJPE 184.8 mm；
     单目 c1（尺度对齐）：MPJPE 198.8 mm，骨长 CV 2.74%。
     两视角在 MPJPE 与深度方向（93.0 mm vs 单目 99.3 mm）更好，
     但骨长稳定性略逊于单目；深度方向仍是相对最不可靠的维度。
  8. 与单目 3D 的关系：--mv-compare-mono 会在 mono_view0\ 下另跑 MotionBERT，
     仅做角度定性与并列查看；单目为根相对无量纲坐标，多视角为世界坐标，
     两者不做拼接；MPJPE 对比时单目额外做全局尺度对齐，已在说明中注明。
  9. 已知限制：帧号硬同步（不自动估计时间偏移）；单人假设（每视角取最高分）；
     标定精度直接决定三角化精度；两视角深度方向仍存在尺度不确定性；
     快速运动/遮挡时深度会跳变（表现为 NaN 或骨长门控剔除）。

十三、3D 看起来“扁”怎么办（v2.3.0）
  1. 先看 run_info 的「身体比例检查」一节，不再靠肉眼判断：
     - 肩宽/身高（合理 0.23–0.27）、大腿/小腿（0.85–1.18）、
       上臂/前臂（0.85–1.18）、左右腿长比与左右臂长比（0.85–1.18）；
     - 同时给出三轴量程/标准差与骨向量逐轴平均投影，可直接看出
       “某一轴是否被乘了系数”（正常站立时竖直轴约为水平轴的 3–4 倍，
       两个水平轴应大致相当，比值接近 1）。
  2. 判定规则：比例项全部通过、两个水平轴投影相当 → 几何没有被压扁，
     “扁”的观感来自显示或视角；若某项明显偏离区间，才按几何问题排查。
  3. 显示已做的保证：单目 3d_animation.html 与多视角 multiview_3d.html
     均使用 Plotly aspectmode="data"（三轴按真实量程等比显示），并额外
     写入 aspectratio 兜底；多视角相机视锥改为按“相机到人物距离 +
     内参视场角”的真实尺度绘制，不再按场景比例放大。
  4. 单目 3D 的单位是相对单位（非米制，约 1 单位 ≈ 1 米量级），
     多视角标定后是 mm；两者数值大小不可直接比较，坐标轴标题已注明单位。
  5. 若你手上的 HTML 是旧版本生成的（生成时间早于本版），请重新生成：
     旧文件可能仍用 Plotly 默认的非等比盒体，会让人体在所有角度上
     持续显得扁平——这与几何无关，重新生成即可。
