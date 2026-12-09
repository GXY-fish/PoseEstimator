# -*- coding: utf-8 -*-
"""pose2sim_runner.py — Pose2Sim 多视角管线子进程（PoseEstimator 集成）。

运行方式（由 GUI 通过 subprocess 调用，也可手动执行）：
    python pose2sim_runner.py <task.json>
    # 须在安装了 Pose2Sim 的环境中运行（捆绑的 pose2sim_env）

task.json 字段:
    videos     : 视角视频绝对路径列表（建议 2 路）
    calib_file : 相机标定文件（Qualisys *.qca.txt 等 Pose2Sim 可转换格式，
                 文件名须含相机类型标记，如 Calib.qca.txt）
    out_dir    : 输出根目录（Pose2Sim 项目建于 out_dir\\pose2sim）

与 GUI 的进度协议（stdout，逐行 flush）:
    PROGRESS <0-100> <消息>
    TRC <滤波 3D TRC 绝对路径>
    ERROR <消息>   （随后 exit 2）
    DONE           （exit 0）

实现要点（Pose2Sim 0.10.x 坑位）:
  - pip 包名 pose2sim，import 名为大写 Pose2Sim；CLI 入口不可用，必须
    函数调用 calibration / poseEstimation / synchronization /
    personAssociation / triangulation / filtering；
  - 标定文件相机数必须与视频路数一致：qca 常含 4 相机而用户只有 2 路，
    转换生成的 Calib_<type>.toml 需裁剪多余相机段；重跑 calibration 会
    从标定文件重新覆盖 toml，故 toml 已存在时跳过标定；
  - display_detection / display_sync_plots / display_figures 必须 false、
    synchronization_gui 必须 false，否则弹窗卡死无人值守运行；
  - Pose2Sim 输出 TRC 单位为米。
"""

import glob
import json
import os
import re
import shutil
import sys
import traceback

from Pose2Sim import Pose2Sim

# 标定文件类型 → Pose2Sim convert_from 值
CONVERT_FROM = {
    "qca": "qualisys", "qualisys": "qualisys",
    "caliscope": "caliscope", "optitrack": "optitrack",
    "vicon": "vicon", "opencap": "opencap", "easymocap": "easymocap",
    "biocv": "biocv", "anipose": "anipose", "freemocap": "freemocap",
}

CONFIG_TEMPLATE = """[project]
project_dir = '.'
multi_person = false
participant_height = 'auto'
participant_mass = 70.0
frame_rate = 'auto'
frame_range = 'auto'
exclude_from_batch = []

[pose]
pose_model = 'Body_with_feet'
mode = 'balanced'
det_frequency = 4
device = 'auto'
backend = 'auto'
parallel_workers_pose = 'auto'
display_detection = false
overwrite_pose = false
save_video = 'none'
blur_faces = false
output_format = 'openpose'
handle_LR_swap = false
undistort_points = false
average_likelihood_threshold = 0.5
tracking_mode = 'sports2d'
predict_displacement = false
match_by = 'keypoints'
max_distance_px = 250
min_iou = 0.2
max_unseen_frames = 100

[synchronization]
synchronization_gui = false
display_sync_plots = false
save_sync_plots = true
keypoints_to_consider = ['RWrist']
approx_time_maxspeed = 'auto'
time_range_around_maxspeed = 2.0
likelihood_threshold_synchronization = 0.4
filter_cutoff = __SYNC_FC__
filter_order = 4

[calibration]
calibration_type = 'convert'

   [calibration.convert]
   convert_from = '__CONVERT_FROM__'

      [calibration.convert.qualisys]
      binning_factor = 1

[personAssociation]
   [personAssociation.single_person]
   likelihood_threshold_association = 0.3
   reproj_error_threshold_association = 20
   tracked_keypoint = 'Neck'

   [personAssociation.multi_person]
   reconstruction_error_threshold = 0.1
   min_affinity = 0.2

[triangulation]
reproj_error_threshold_triangulation = 15
# 收紧三角化（双相机横向深度噪声大）：置信度低的下肢点直接弃用，
# 不强行三角化；重投影 15mm 门限；插值间隙 20→5 帧防"脑补"轨迹
likelihood_threshold_triangulation = 0.4
min_cameras_for_triangulation = 2
predict_displacement = false
match_by = 'keypoints'
max_distance_m = 1.0
max_unseen_frames = 100
interp_if_gap_smaller_than = 5
interpolation = 'linear'
remove_incomplete_frames = false
sections_to_keep = 'all'
min_chunk_size = 10
fill_large_gaps_with = 'last_value'
show_interp_indices = true
make_c3d = false

[filtering]
reject_outliers = true
filter = true
type = 'butterworth'
display_figures = false
save_filt_plots = false
make_c3d = false

   [filtering.butterworth]
   cut_off_frequency = __FILT_FC__
   order = 4

[logging]
use_custom_logging = false
"""


def progress(pct, msg=""):
    print(f"PROGRESS {int(pct)} {msg}", flush=True)


def info(msg):
    print(f"INFO {msg}", flush=True)


def fail(msg):
    print(f"ERROR {msg}", flush=True)


def _crop_calib_toml(path, stems):
    """标定文件相机数多于视频路数时，裁掉多余相机段（qca 4 相机 + 2 视频场景）。

    保留与视频文件名主干匹配的相机（子串匹配），否则按序保留前 N 台；
    无匹配时打印警告。
    """
    if not os.path.isfile(path):
        return
    with open(path, encoding="utf-8") as f:
        text = f.read()
    blocks = [b.strip("\n") for b in re.split(r"(?m)^(?=\[)", text)
              if b.strip()]
    cams = [b for b in blocks
            if re.match(r"\[[\w\-]+\]", b)
            and re.match(r"cam", re.match(r"\[([\w\-]+)\]",
                                          b).group(1), re.I)]
    others = [b for b in blocks if b not in cams]
    if len(cams) <= len(stems):
        return
    keep = [c for c in cams
            if any(re.match(r"\[([\w\-]+)\]", c).group(1).lower() in s.lower()
                   for s in stems)]
    if len(keep) != len(stems):
        info(f"警告：标定相机名与视频文件名不匹配（{[s for s in stems]}），"
             f"按标定顺序保留前 {len(stems)} 台")
        keep = cams[:len(stems)]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n\n".join(keep + others) + "\n")
    info(f"标定相机数多于视频路数，已裁剪至 {len(stems)} 台")


def main():
    task_path = sys.argv[1]
    with open(task_path, encoding="utf-8") as f:
        task = json.load(f)
    videos = task["videos"]
    calib_file = task["calib_file"]
    out_dir = task["out_dir"]

    project = os.path.join(out_dir, "pose2sim")
    os.makedirs(os.path.join(project, "videos"), exist_ok=True)
    os.makedirs(os.path.join(project, "calibration"), exist_ok=True)
    os.chdir(project)  # Pose2Sim 各函数以 cwd 解析项目根

    # ---- 视频就位（文件名主干即相机名）----
    stems = []
    for i, v in enumerate(videos):
        root, ext = os.path.splitext(os.path.basename(v))
        stem = re.sub(r"[^\w\-]", "_", root)
        if not stem.lower().startswith("cam"):
            stem = f"cam{i:02d}_{stem}"
        dst = os.path.join(project, "videos", stem + ext.lower())
        if os.path.abspath(v) != os.path.abspath(dst):
            shutil.copyfile(v, dst)
        stems.append(stem)
    info(f"视角视频: {stems}")

    # ---- 标定文件就位：须命名为 Calib.<type>.txt ----
    base = os.path.basename(calib_file).lower()
    m = re.match(r".*\.(\w+)\.txt$", base)
    calib_type = m.group(1) if m else "qca"
    convert_from = CONVERT_FROM.get(calib_type)
    if convert_from is None:
        info(f"警告：无法识别标定类型 '{calib_type}'，按 Qualisys 处理")
        calib_type, convert_from = "qca", "qualisys"
    calib_dst = os.path.join(project, "calibration",
                             f"Calib.{calib_type}.txt")
    if os.path.abspath(calib_file) != os.path.abspath(calib_dst):
        shutil.copyfile(calib_file, calib_dst)

    with open(os.path.join(project, "Config.toml"), "w",
              encoding="utf-8") as f:
        # 低帧率视频（如 freemocap 6fps 摄像头）下 6Hz 截止频率会超过
        # Nyquist，导致 scipy.butter 报错；按 fps/4（上限 6Hz）自适应
        try:
            import cv2 as _cv2
            _cap = _cv2.VideoCapture(videos[0])
            _fps = _cap.get(_cv2.CAP_PROP_FPS)
            _cap.release()
            if not _fps or _fps <= 1:
                _fps = 30.0
        except Exception:
            _fps = 30.0
        fc = round(min(6.0, _fps / 4.0), 2)
        cfg_text = CONFIG_TEMPLATE.replace("__CONVERT_FROM__", convert_from)
        cfg_text = cfg_text.replace("__SYNC_FC__", str(fc))
        cfg_text = cfg_text.replace("__FILT_FC__", str(fc))
        f.write(cfg_text)
        info(f"视频帧率 {_fps:.1f} fps，滤波截止频率 {fc} Hz")

    # ---- 标定（toml 已存在则跳过：重跑会从标定文件覆盖裁剪结果）----
    toml_path = os.path.join(project, "calibration",
                             f"Calib_{convert_from}.toml")
    if os.path.isfile(toml_path):
        info("已有相机标定 toml，跳过标定")
    else:
        progress(2, f"相机标定转换（{convert_from}）...")
        Pose2Sim.calibration()
        _crop_calib_toml(toml_path, stems)
        progress(8, "相机标定完成")

    # ---- Pose2Sim 主流程 ----
    progress(10, "2D 姿态推理（RTMPose Body_with_feet）...")
    Pose2Sim.poseEstimation()
    progress(48, "2D 姿态推理完成")

    progress(52, "多机位同步...")
    Pose2Sim.synchronization()
    progress(60, "多机位同步完成")

    progress(62, "人体跨视角关联...")
    Pose2Sim.personAssociation()
    progress(68, "人体关联完成")

    progress(70, "三角化 3D 重建...")
    Pose2Sim.triangulation()
    progress(82, "三角化完成")

    progress(84, "滤波（Hampel 离群剔除 + Butterworth 6Hz）...")
    Pose2Sim.filtering()
    progress(92, "滤波完成")

    trc_files = glob.glob(os.path.join(project, "pose-3d", "*_filt_*.trc"))
    if not trc_files:
        trc_files = glob.glob(os.path.join(project, "pose-3d", "*.trc"))
    if not trc_files:
        fail("Pose2Sim 未产出 3D TRC 文件（pose-3d 目录为空）")
        sys.stdout.flush()
        os._exit(2)
    trc = max(trc_files, key=os.path.getmtime)
    print(f"TRC {os.path.abspath(trc)}", flush=True)
    print("DONE", flush=True)
    # Pose2Sim/rtmlib 可能残留非守护线程导致进程不退出，强制结束
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        fail(f"{type(e).__name__}: {e}")
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(2)
