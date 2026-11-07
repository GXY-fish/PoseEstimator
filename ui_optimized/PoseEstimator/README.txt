PoseEstimator v2.5.0 - Windows 2D/3D 人体姿态估计与运动学分析（含多视角）
================================================================

v2.5.0 变化（相对 v2.4.0）：
  1. 多视角改为【主窗口内的一页】：点顶部「多视角」直接在同一窗口切换，
     不再弹出独立窗口（Toplevel）；切页时不残留上一页控件，关闭主窗口即退出；
  2. 多视角【只需要两个视频】：默认自动相机自标定（本质矩阵 + RANSAC），
     标定文件不再必填，收进「高级选项（可选）」；
  3. 自动估计尺度：三角化后用骨长先验锚定，所有产物标注
     scale_mode=auto_estimated、unit=mm_estimated（**不是米制真值**）；
  4. 自动标定失败不静默：界面与 run_info 给出原因与拍摄建议，
     并降级为各视角单目 3D（相对单位、不可比距离）；
  5. 新增产物 auto_calib.json（R/t、假设内参、内点数、极线残差、尺度锚）。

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

十二、多视角三角化（v2.5.0：默认自动自标定，只需要两个视频）
  1. 能力：≥2 路同步视频 → 每路 2D（带骨架标注视频 + 2D CSV）；
     默认用两路视频中同一人的 2D 关节对应点自动估计相对位姿（本质矩阵），
     再用骨长先验锚定尺度，置信度加权 DLT 三角化得到 3D；两视角即可一键出结果。
     入口：主界面顶部导航「多视角」，内容作为主窗口内的一页显示（不弹独立窗口）；
     首屏即视频列表 + 「一键运行（两视角起）」，标定文件收进「高级选项（可选）」。
     单视频 2D/3D 功能与参数保持不变。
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
  4. 命令行（默认自动自标定，无需 --calib）：
     PoseEstimator.exe --no-gui --multi-view v0.mp4 v1.mp4
     需要毫米级可信结果时再给真标定：
     PoseEstimator.exe --no-gui --multi-view v0.mp4 v1.mp4 --calib calib.json
     可选：--mv-calib-mode auto|file|relative|baseline、--mv-baseline <mm>、
           --mv-outdir <目录>、--mv-start-frame N、--mv-frame-count N、
           --mv-max-frames N、--no-mv-2d-video、--mv-no-enhance、
           --mv-smooth-window N、--mv-compare-mono、--no-mv-html
     注：不给 --calib 且未指定 --mv-calib-mode 时按 auto 执行；
         自动标定失败退出码 3，但仍写出各视角 2D CSV 与单目 3D 降级产物。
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
     - multiview_pose_3d_smoothed.csv 增强后的 H36M 17 点 3D
                                （自动模式单位为 mm_estimated，非米制真值）
     - multiview_joint_angles.csv / multiview_joint_angles_smoothed.csv
     - multiview_joint_trajectories.csv（世界坐标绝对位置；自动模式随估计尺度缩放）
     - multiview_3d.html          Plotly 3D 骨架 + 两台相机位姿，可切换视角
     - multiview_3d_scene.html    全局场景（相机光心/视锥 + 骨盆轨迹）
     - multiview_front_view.png   X–Z 二维正视图（身高/肩宽/髋宽与参考区间）
     - auto_calib.json           自动自标定结果（R/t、假设内参、匹配帧数、
                                 内点数/内点率、极线残差、尺度锚与因子）
     - run_info_multiview.txt     标定/约定/单位/尺度模式/退化判据/精度/耗时/限制
     自动标定失败时另写：view<i>_<cam>_pose2d.csv + view<i>_<cam>_mono_pose_3d.csv
     （各视角单目 3D，相对单位、不可比距离）。
     顺序说明：2D CSV 为 COCO 17 点，3D/角度/轨迹/HTML 为 H36M 17 点。
  7. 精度基准（p10s1，125 帧，MoCap 真值；根对齐 = 全局刚性旋转 + 逐帧骨盆平移）：
     两视角 c1+c2（真标定）：有效率 88.3%，几何退化 0.00%，重投影中位 1.99 px，
     骨长 CV 3.02%（增强后 2.94%），MPJPE 171.5 mm（增强后 171.2 mm）；
     4 视角：重投影中位 4.72 px，骨长 CV 2.56%，MPJPE 184.8 mm；
     单目 c1（尺度对齐）：MPJPE 198.8 mm，骨长 CV 2.74%。
     两视角在 MPJPE 与深度方向（93.0 mm vs 单目 99.3 mm）更好，
     但骨长稳定性略逊于单目；深度方向仍是相对最不可靠的维度。
     自动自标定（不给标定文件，同一序列）：内点率 68.8%、极线中位 0.85 px，
     相对旋转误差 31.8°、平移方向误差 21.4°，重投影中位 1.33 px，
     有效点 88.3%，骨长 CV 12.56%，MPJPE 188.6 mm（较真标定 +10%），
     肩宽 465.6 mm / 身高 1797 mm（尺度被高估）。详见「十二·补」。
  8. 与单目 3D 的关系：--mv-compare-mono 会在 mono_view0\ 下另跑 MotionBERT，
     仅做角度定性与并列查看；单目为根相对无量纲坐标，多视角为世界坐标，
     两者不做拼接；MPJPE 对比时单目额外做全局尺度对齐，已在说明中注明。
  9. 已知限制：帧号硬同步（不自动估计时间偏移）；单人假设（每视角取最高分）；
     标定精度直接决定三角化精度；两视角深度方向仍存在尺度不确定性；
     快速运动/遮挡时深度会跳变（表现为 NaN 或骨长门控剔除）。

十二·补、自动自标定与自动尺度（v2.5.0，默认；含义与局限）
  1. 输入：两路同步视频即可，无需标定文件。每帧 17 个 COCO 关节作为跨视角
     对应点（多帧累积），`findEssentialMat`（5 点/RANSAC，默认 2 px）+
     `recoverPose` 得到相对旋转 R 与平移方向 t（尺度不定）。
     内参未知时按 f≈1.15×图像宽、主点=图像中心假设；该假设只用于归一化，
     不代表真实内参，auto_calib.json 与 run_info 明确标为"假设内参"。
  2. 尺度回定：三角化得到尺度自由的 3D 后，取"大腿+小腿（髋-膝、膝-踝）"
     全序列中位值锚定到 860 mm（ASF/H36M 成人口径）；锚值 ±10% 时全部长度
     同比 ±10%。锚值、尺度因子与敏感性写入 auto_calib.json 与 run_info。
  3. 标注：`scale_mode=auto_estimated`、`unit=mm_estimated`（GUI 状态文字、
     run_info、CSV 单位字段一致）。**它不是米制真值**，不能当作测量工具；
     若腿点不足无法锚定，自动降级为 `relative_nonmetric` / `unit=unknown`
     并在警告中写明，绝不把 scale=1 伪装成毫米。
  4. 失败降级：跨视角内点不足（inliers<20 或内点率<25%）时不静默报错，
     界面弹窗 + run_info 写明原因，并降级为各视角单目 3D
     （`view<i>_<cam>_mono_pose_3d.csv`，相对单位、不可比距离）；
     拍摄建议：两机夹角 60°–120°、人物全身入镜且画面占比 ≥50%、
     两路严格同步、同一人且无明显遮挡，或改用「高级：导入标定文件」。
  5. 会失败/精度明显下降的场景：两机夹角过小或基线近零（例如同一机位）、
     两路不同步、画面中不同人/多人串号、人物长时间漏检、全身未入镜、遮挡严重。
  6. 实测（p10s1，c1+c2，125 帧；真标定为基准）：相对旋转误差 31.8°、
     平移方向误差 21.4°；骨长 CV 12.56%（真标定 3.02%）；
     MPJPE 188.6 vs 171.5 mm（+10%，根对齐无尺度对齐）；
     肩宽 465.6 vs 357.6 mm、身高 1797 vs 1496.5 mm、髋宽 245.9 vs 194.4 mm。
     结论：自动模式只适合形状/运动趋势与非米制预览；需要毫米级可信距离时
     请在「高级选项」导入真实标定（`scale_mode=calibrated`、`unit=mm`）。

十三、主界面导航（v2.5.0）
  顶部一行三个入口，当前页高亮，同一窗口内切换，默认进入「单视角」：
  1. 单视角：原有单视频 2D + 3D（MotionBERT）流程，功能与参数不变；
  2. 多视角：内容直接在主窗口内作为一页显示（**不再弹独立窗口**），
     首屏即视频列表 + 「一键运行（两视角起）」，默认自动自标定；
     标定文件在「高级选项（可选）」；页内「与单视角并列对比」为可选勾选项
     （默认不勾），勾选后左侧多视角、右侧单目，两图各自独立坐标系与刻度，
     界面明确标注"不可直接比距离"；
  3. 使用说明：程序内直接渲染随包分发的《多视角使用说明.md》，
     可滚动阅读、可「重新加载」，文档更新后界面内容随之更新，
     不维护第二份文案。
  切页行为：先对三页统一 `grid_remove()` 再显示目标页，不残留上一页控件；
  全程序无额外弹窗（除文件选择/提示框）；关闭主窗口即退出。

十四、标定模块接入（v2.5.0）
  1. 支持导入：本程序 JSON、OpenCV FileStorage YAML/XML（.yml/.yaml/.xml）、
     既有 Tsai 文本。JSON 内的 unit 会统一换算到 mm（mm/cm/m/inch）；
     未声明单位时按 unit=unknown 标注，米制结论不成立。
  2. GUI：多视角页「高级选项（可选）」内的「标定文件」旁有「校对标定」，
     导入前先显示相机数、fx/fy/cx/cy、畸变、各相机对基线（mm）；标定来源可选：
     - 自动自标定（默认，无需文件）；
     - 文件标定（高级）；
     - 无标定-相对尺度（本质矩阵相对位姿，unit=relative_nonmetric，
       尺度任意，禁止当作米制）；
     - 无标定-给定基线（用户填两相机实际间距 mm，unit=user_baseline）。
  3. 棋盘格向导：「棋盘格向导...」按钮，选每相机视频/图片目录、内角点列/行、
     方格边长与单位、输出 JSON；自动逐相机标定内参 + stereoCalibrate 外参，
     完成后回填标定路径并显示 RMS 与基线。合成数据验证：stereo RMS 0.171 px，
     基线 61.76 mm（真值 60，+2.9%），fx 811/819（真值 800）。
  4. CLI：--calib-preview <文件>（只做解析与摘要，不推理）；
     --calib-wizard <src1> <src2> ... --wizard-cols/rows/square/unit/out；
     --mv-calib-mode auto|file|relative|baseline、--mv-baseline <mm>；
     --calib-unit <mm|cm|m|inch> 覆盖单位。

十五、3D 看起来“宽/扁”怎么调视角（v2.4.0，重要）
  1. 根因（已核实）：旧版 HTML 同时写了 Plotly 的 aspectmode="data" 与
     自定义 aspectratio。Plotly 中 aspectratio 会覆盖 aspectmode，且旧算法
     对三轴统一加 0.1×最大量程的绝对边距，小轴被相对放大。p10s1 125 帧
     实际写入 {x:0.2594, y:1.0, z:0.4274}，而真实量程比应为
     {0.1119, 1.0, 0.3123}——X 相对 Y 被放大 2.32 倍，正视 X:Z 宽高比
     被放大 1.70 倍，所以"前向看很宽"。v2.4 已删除 aspectratio，只保留
     aspectmode="data"，三轴范围按各轴自身量程 5% 留边（比例不变）。
     run_info_multiview.txt 的「3D 显示视角」一节会逐轴列出
     drawn/ref 量程比与误差（实测误差 0.000%）。
  2. 两种视角，输出两个 HTML，顶部有链接相互切换：
     - multiview_3d.html（人物特写/跟拍，默认）：逐帧以骨盆为原点，
       水平 ±1.2 m、竖直 0–1.9 m，人填满画面，用于判断骨架形状；
     - multiview_3d_scene.html（全局场景）：世界坐标 + 相机光心/真实视锥
       + 骨盆行走轨迹，用于判断走位与相机关系。
     特写模式不画相机（相机在骨盆相对坐标里没有意义）。
  3. 二维正视图 multiview_front_view.png：X–Z 投影 + 等高网格，
     标注身高/肩宽/髋宽实测毫米数与参考区间（身高 1450–1900 mm（H36M
     头中心口径）、肩宽 330–420 mm、髋宽 240–370 mm），可直接判断肩宽是否超标。
  4. 数据判定（p10s1，125 帧，与 Vicon/ASF 真值同 H36M 关节口径、根对齐）：
     肩宽 357.6 vs 352.1 mm（+1.6%）、髋宽 194.4 vs 261.3 mm（−25.6%）、
     身高 1496.5 vs 1539.4 mm（−2.8%）、肩宽/身高 0.238 vs 0.229（+4.2%）。
     肩宽没有系统性偏大，"宽"来自显示比例；髋宽偏窄是两视角深度方向
     不确定性与 H36M 髋关节定义的已知限制，本轮不为了好看改数据。
  5. 单目 3D 是相对单位（非米制），多视角标定后是 mm；两者数值不可直接比。
     若仍用旧版 HTML，请重新生成（旧文件会持续显扁/显宽）。


