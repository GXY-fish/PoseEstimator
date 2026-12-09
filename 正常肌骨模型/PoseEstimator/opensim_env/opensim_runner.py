# -*- coding: utf-8 -*-
"""opensim_runner.py — OpenSim 肌骨激活估计子进程入口（PoseEstimator v2.6 新增）。

运行方式（由 GUI 通过 subprocess 调用，也可手动执行）：
    python opensim_runner.py <task.json>

task.json 字段:
    mode        : "demo" | "trc" | "video"
                  demo  = 内置官方 subject01 步态示例数据一键演示
                  trc   = 用户自选 TRC 标记点文件
                  video = 视频闭环研究预览（主程序已把视频关键点映射为近似 marker TRC）
    trc_path    : trc/video 模式的 TRC 文件路径（demo 模式忽略）
    noise              : true 时追加一次 σ=5mm 高斯 + 3% 丢点运行并输出对比（研究口径）
    personalized_compare: true 时用捆绑的个性化模型（虚拟受试者）再跑一次并输出对比
    out_dir     : 输出目录

与 GUI 的进度协议（stdout，逐行 flush）:
    PROGRESS <0-100> <消息>
    ERROR <消息>   （随后 exit 2）
    DONE <输出目录>（exit 0）

科学口径（重要）：
  - 基线为官方 gait2392/subject01 示例数据的"基线仿真参考解"，非生理真值；
  - 官方流程在 SO 前会跑 RRA，本流水线统一跳过 RRA（弱残差驱动器吸收动力学
    不一致），日志中的约束违例提示属预期现象，不影响相对比较；
  - SO 个别帧可能出现 Ipopt "Maximum iterations exceeded" 次优解警告（预期内）；
  - SO 激活以各肌肉最大等长收缩力（Fmax）归一化；
  - video 模式的 marker 为关节中心近似 + 固定偏移、体型缩放未个体化，
    仅为研究预览，不可用于临床测量。

依赖：opensim-python 4.x / numpy / pandas / matplotlib（opensim_env 内置）。
数据：本脚本同目录 data/ 下的 OpenSim 官方 gait2392 示例数据（无自造数据）。
"""

import json
import os
import re
import shutil
import subprocess
import sys
import traceback
from pathlib import Path

import numpy as np
import pandas as pd

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "SimSun"]
plt.rcParams["axes.unicode_minus"] = False

import opensim as osim

# ---------------------------------------------------------------------------
# 路径（相对本脚本定位，打包后位于 opensim_env/ 内）
# ---------------------------------------------------------------------------
HERE = Path(__file__).resolve().parent


def _find_data_dir():
    cands = [HERE / "data", HERE / "opensim_report" / "data"]
    for c in cands:
        if (c / "subject01.osim").is_file():
            return c
    raise FileNotFoundError(
        f"未找到 OpenSim 数据目录（subject01.osim），尝试过: "
        + ", ".join(str(c) for c in cands))


DATA_DIR = _find_data_dir()
TEMPLATE_MODEL = DATA_DIR / "subject01.osim"


def _find_personal_model():
    cands = [DATA_DIR / "subject01_personalized.osim",
             HERE / "opensim_report" / "results" / "task3_virtual"
             / "subject01_personalized.osim"]
    for c in cands:
        if c.is_file():
            return c
    return cands[0]


PERSONAL_MODEL = _find_personal_model()
CLEAN_TRC = DATA_DIR / "subject01_walk1.trc"
GRF_XML = DATA_DIR / "subject01_walk1_grf.xml"
GRF_MOT = DATA_DIR / "subject01_walk1_grf.mot"
IK_SETUP_XML = DATA_DIR / "subject01_Setup_IK.xml"
RESIDUAL_XML = DATA_DIR / "gait2392_SO_weak_Residual_Actuators.xml"
SO_SETUP_TEMPLATE = DATA_DIR / "setup_static_optimization.xml"

# Rajagopal2016 全身肌肉版（v2.8.0 起替换官方下肢肌肉变体）：基于
# Ross Wilkinson cyclistFullBodyMuscle（Rajagopal2016 + Allaire2020 分段
# 躯干 + Saul2015/McFarland2019 上肢，MIT 许可），520 块肌肉覆盖下肢、
# 躯干与完整上肢（三角肌/肱二头肌/肱三头肌等）；已迁移官方模型 60 个
# IK 近似 marker（默认位姿世界坐标一致）并锁定未测坐标（145 个）。
# 用户 TRC 含全身近似 marker（RASI/RSJC 等）时启用；demo 保持 gait2392。
FULLBODY_MODEL = DATA_DIR / "rajagopal" / "Rajagopal2016.osim"
FULLBODY_IK_SETUP = DATA_DIR / "rajagopal" / "setup_IK_fullbody.xml"

# 官方 demo 数据的实验时间窗（一个完整步态周期）
DEMO_T0, DEMO_T1 = 0.5, 2.0
# 任务 2 噪声口径
NOISE_SIGMA_MM, NOISE_MISS = 5.0, 0.03

KEY_JOINTS = ["hip_flexion_r", "hip_adduction_r", "knee_angle_r",
              "ankle_angle_r", "hip_flexion_l", "knee_angle_l",
              "ankle_angle_l"]
KEY_MUSCLES = ["rect_fem_r", "vas_lat_r", "vas_med_r", "semimem_r",
               "semiten_r", "bifemlh_r", "med_gas_r", "lat_gas_r",
               "soleus_r", "tib_ant_r"]
# 全身肌肉模型代表关节/肌肉（图表与动画导出按模型切换）。
# v2.8.0：模型为全身肌肉版（520 块肌肉，上肢有真肌肉）——肩用 elv_angle
# （矢状面前屈，0=垂下 +=前抬），躯干分段坐标已锁定不展示。
KEY_JOINTS_FULL = ["hip_flexion_r", "knee_angle_r", "ankle_angle_r",
                   "hip_flexion_l", "knee_angle_l", "ankle_angle_l",
                   "elv_angle_r", "elbow_flex_r",
                   "elv_angle_l", "elbow_flex_l"]
KEY_MUSCLES_FULL = ["recfem_r", "vaslat140_r", "vasmed_r", "semimem_r",
                    "semiten_r", "bflh140_r", "gasmed_r", "gaslat140_r",
                    "soleus_r", "tibant_r",
                    "DELT1", "BIClong_r", "TRIlat_r",
                    "DELT1_l", "BIClong_l", "TRIlat_l"]
# 全身模式下动画上肢骨骼着色所用真实肌肉激活列：
# 上臂 = 三角肌前束（DELT1），前臂/手 = 肱二头肌长头（BIClong_r）
ARM_ACT_COLS = ("DELT1", "BIClong_r", "DELT1_l", "BIClong_l")
# 动画上肢着色：body -> (肩/肘肌肉索引 0-3)，仅渲染 mesh_map 中存在的
ARM_BONE_MAP = {"humerus_r": 0, "ulna_r": 1, "radius_r": 1, "hand_r": 1,
                "humerus_l": 2, "ulna_l": 3, "radius_l": 3, "hand_l": 3}
# 动画肌肉显示集：全身肌肉版共 520 块肌肉，全量导出路径点会显著拖慢
# 生成与浏览器加载；肌肉数 > 300 时只导出显示集（约 90 条代表肌肉）。
_MUSC_DISP_BASE = ["glmax1", "glmax2", "glmax3", "glmed1", "glmed2",
                   "glmed3", "piri", "recfem", "vaslat140", "vasmed",
                   "vasint", "semimem", "semiten", "bflh140", "bfsh140",
                   "gasmed", "gaslat140", "soleus", "tibant", "tibpost",
                   "perbrev", "perlong", "fdl", "fhl", "edl", "ehl",
                   "grac", "sart", "psoas"]
MUSC_DISPLAY_FULL = set(
    [f"{m}_r" for m in _MUSC_DISP_BASE]
    + [f"{m}_l" for m in _MUSC_DISP_BASE]
    + ["rect_abd_r", "rect_abd_l",
       "DELT1", "DELT2", "DELT3", "DELT1_l", "DELT2_l", "DELT3_l",
       "BIClong_r", "BICshort_r", "TRIlat_r", "TRIlong_r", "TRImed_r",
       "BIClong_l", "BICshort_l", "TRIlat_l", "TRIlong_l", "TRImed_l",
       "BRA_r", "BRD_r", "BRA_l", "BRD_l",
       "SUPSP", "INFSP", "SUBSC", "TMAJ", "TMIN", "CORB",
       "SUPSP_l", "INFSP_l", "SUBSC_l", "TMAJ_l", "TMIN_l", "CORB_l",
       "PECM1", "PECM2", "PECM3", "PECM1_l", "PECM2_l", "PECM3_l"])
MUSCLE_CN = {
    "rect_fem_r": "股直肌", "vas_lat_r": "股外侧肌", "vas_med_r": "股内侧肌",
    "semimem_r": "半膜肌", "semiten_r": "半腱肌", "bifemlh_r": "股二头肌长头",
    "med_gas_r": "内侧腓肠肌", "lat_gas_r": "外侧腓肠肌", "soleus_r": "比目鱼肌",
    "tib_ant_r": "胫骨前肌",
    # Rajagopal2016 短命名（全身肌肉版：部分肌肉带 140 后缀 = 140N/m 应力）
    "recfem_r": "股直肌", "vaslat140_r": "股外侧肌", "vasmed_r": "股内侧肌",
    "vasint_r": "股中间肌", "bflh140_r": "股二头肌长头", "bfsh140_r": "股二头肌短头",
    "gasmed_r": "内侧腓肠肌", "gaslat140_r": "外侧腓肠肌", "tibant_r": "胫骨前肌",
    "tibpost_r": "胫骨后肌", "perbrev_r": "腓骨短肌", "perlong_r": "腓骨长肌",
    "glmax1_r": "臀大肌1", "glmax2_r": "臀大肌2", "glmax3_r": "臀大肌3",
    "glmed1_r": "臀中肌1", "piri_r": "梨状肌", "grac_r": "股薄肌",
    "sart_r": "缝匠肌", "psoas_r": "髂腰肌", "semimem_r": "半膜肌",
    "semiten_r": "半腱肌", "soleus_r": "比目鱼肌",
    # 上肢真肌肉（右侧无后缀 / 左侧 _l）
    "DELT1": "右三角肌前束", "DELT2": "右三角肌中束", "DELT3": "右三角肌后束",
    "DELT1_l": "左三角肌前束", "DELT2_l": "左三角肌中束", "DELT3_l": "左三角肌后束",
    "BIClong_r": "右肱二头肌长头", "BICshort_r": "右肱二头肌短头",
    "BIClong_l": "左肱二头肌长头", "BICshort_l": "左肱二头肌短头",
    "TRIlat_r": "右肱三头肌外侧头", "TRIlong_r": "右肱三头肌长头",
    "TRImed_r": "右肱三头肌内侧头",
    "TRIlat_l": "左肱三头肌外侧头", "TRIlong_l": "左肱三头肌长头",
    "TRImed_l": "左肱三头肌内侧头",
    "BRA_r": "右肱肌", "BRD_r": "右肱桡肌", "BRA_l": "左肱肌", "BRD_l": "左肱桡肌",
    "SUPSP": "右冈上肌", "INFSP": "右冈下肌", "SUBSC": "右肩胛下肌",
    "SUPSP_l": "左冈上肌", "INFSP_l": "左冈下肌", "SUBSC_l": "左肩胛下肌",
    "TMAJ": "右大圆肌", "TMIN": "右小圆肌", "CORB": "右喙肱肌",
    "TMAJ_l": "左大圆肌", "TMIN_l": "左小圆肌", "CORB_l": "左喙肱肌",
    "PECM1": "右胸大肌1", "PECM2": "右胸大肌2", "PECM3": "右胸大肌3",
    "PECM1_l": "左胸大肌1", "PECM2_l": "左胸大肌2", "PECM3_l": "左胸大肌3",
    "rect_abd_r": "右腹直肌", "rect_abd_l": "左腹直肌",
}
JOINT_CN = {
    "hip_flexion_r": "右髋屈曲", "hip_adduction_r": "右髋内收",
    "knee_angle_r": "右膝(伸为正)", "ankle_angle_r": "右踝跖屈",
    "hip_flexion_l": "左髋屈曲", "knee_angle_l": "左膝(伸为正)",
    "ankle_angle_l": "左踝跖屈",
    # 全身肌肉版躯干/上肢
    "lumbar_extension": "腰椎屈伸", "lumbar_bending": "腰椎侧屈",
    "lumbar_rotation": "腰椎旋转",
    "elv_angle_r": "右肩前屈(抬臂)", "elbow_flex_r": "右肘屈曲",
    "elv_angle_l": "左肩前屈(抬臂)", "elbow_flex_l": "左肘屈曲",
    "arm_flex_r": "右肩前屈", "arm_flex_l": "左肩前屈",
}


def _is_fullbody(model_path):
    return "rajagopal" in Path(model_path).name.lower()


def select_model_sets(model_path):
    """按模型切换图表/动画导出用的代表关节与肌肉（模块级全局）。"""
    global KEY_JOINTS, KEY_MUSCLES
    if _is_fullbody(model_path):
        KEY_JOINTS, KEY_MUSCLES = KEY_JOINTS_FULL, KEY_MUSCLES_FULL


def progress(pct, msg=""):
    """向 GUI 上报进度（stdout 单行，立即 flush）。"""
    print(f"PROGRESS {int(pct)} {msg}", flush=True)


def ensure_dir(p) -> Path:
    p = Path(p)
    p.mkdir(parents=True, exist_ok=True)
    return p


# ---------------------------------------------------------------------------
# IK / SO（移植自研究流水线 common_pipeline.py，已知坑全部保留）
# ---------------------------------------------------------------------------
def _polish_ik_mot(model_path, ik_mot):
    """IK 输出后处理：生理限幅（按模型坐标范围裁剪）+ 6Hz 零相位低通。

    对应 Pose2Sim→IK 工作流的"角度修正"环节：剔除超出生理范围的反
    人类角度，平滑高频抖动（万向锁/检测噪声引起的锯齿）。骨盆平移
    列为米制不做度换算。
    """
    from scipy.signal import butter, filtfilt

    try:
        model = osim.Model(str(model_path))
        model.initSystem()
        cs = model.getCoordinateSet()
        cinfo = {}
        for i in range(cs.getSize()):
            c = cs.get(i)
            try:
                lo, hi = c.get_range(0), c.get_range(1)
            except Exception:  # noqa: BLE001
                lo = hi = None
            cinfo[c.getName()] = (lo, hi)
    except Exception as e:  # noqa: BLE001
        print(f"WARN IK 后处理跳过（模型范围读取失败）: {e}", flush=True)
        return

    lines = Path(ik_mot).read_text(encoding="utf-8").splitlines()
    i = lines.index("endheader")
    cols = lines[i + 1].split()
    data = np.array([[float(v) for v in ln.split()]
                     for ln in lines[i + 2:] if ln.strip()])
    names = cols[1:]
    n = data.shape[0]
    n_clamp = 0
    for k, name in enumerate(names):
        col = data[:, 1 + k]
        lo, hi = cinfo.get(name, (None, None))
        if lo is not None:
            is_ang = not name.startswith(("pelvis_tx", "pelvis_ty",
                                          "pelvis_tz"))
            rng = (np.degrees(lo), np.degrees(hi)) if is_ang else (lo, hi)
            clamped = np.clip(col, rng[0], rng[1])
            # 步态生理限幅：髋旋转步行通常 ±6° 内，防 IK 拧出内旋猫步
            if name.startswith("hip_rotation"):
                clamped = np.clip(clamped, -6.0, 6.0)
            if not np.allclose(clamped, col):
                n_clamp += 1
            col = clamped
        if n >= 12 and n > 1:
            dt = data[-1, 0] - data[0, 0]
            fps = max(1.0, (n - 1) / dt) if dt > 0 else 30.0
            fc = 6.0
            if fc < fps / 2 - 1e-6:
                b, a = butter(4, fc / (fps / 2))
                col = filtfilt(b, a, col)
        data[:, 1 + k] = col
    if n_clamp:
        print(f"INFO IK 后处理: {n_clamp} 个坐标触发生理限幅", flush=True)
    out = lines[:i + 2]
    for r in data:
        out.append("\t".join([f"{r[0]:.6f}"]
                             + [f"{v:.6f}" for v in r[1:]]))
    Path(ik_mot).write_text("\n".join(out) + "\n", encoding="utf-8")


def run_ik(model_path, trc_path, out_dir, tag, t0, t1):
    """逆运动学。tag 禁止含小数点（OpenSim 输出前缀含 '.' 会截断扩展名）。"""
    out_dir = ensure_dir(out_dir)
    ik_mot = out_dir / f"ik_{tag}.mot"
    model = osim.Model(str(model_path))
    model.initSystem()
    # 按模型选 IK setup：全身模型用 setup_IK_fullbody（60 marker 任务 +
    # 10 个未测 DOF 固定），gait2392 用官方 subject01 setup
    setup_xml = (FULLBODY_IK_SETUP if _is_fullbody(model_path)
                 else IK_SETUP_XML)
    ik = osim.InverseKinematicsTool(str(setup_xml))
    ik.setModel(model)
    ik.setName(f"IK_{tag}")
    ik.setMarkerDataFileName(str(trc_path))
    # 全身模式：TRC 同目录的 .prior.mot 关节角先验（IKCoordinateTask
    # value_type=from_file 加权跟踪，避免摆动腿屈膝陷入直腿局部极小）；
    # 无先验文件时跳过
    if _is_fullbody(model_path):
        prior = Path(trc_path).with_suffix(".prior.mot")
        if prior.is_file():
            ik.setCoordinateFileName(str(prior))
    ik.setStartTime(t0)
    ik.setEndTime(t1)
    ik.setResultsDir(str(out_dir))
    ik.setOutputMotionFileName(str(ik_mot))
    ik.run()
    _polish_ik_mot(model_path, ik_mot)
    return ik_mot


def _xml_sub(text, tag, val):
    return re.sub("<" + tag + ">.*?</" + tag + ">",
                  f"<{tag}> {val} </{tag}>", text, flags=re.S)


def run_so(model_path, ik_mot_path, out_dir, tag, t0, t1, use_grf=True):
    """
    Static Optimization（官方 XML setup 路线）。
    use_grf=False 时清空 external_loads_file（用户 TRC 无对应 GRF，
    动力学残差由弱残差驱动器吸收，结果仅作预览）。
    """
    out_dir = ensure_dir(out_dir)
    txt = SO_SETUP_TEMPLATE.read_text(encoding="utf-8", errors="ignore")
    txt = _xml_sub(txt, "model_file", Path(model_path).resolve().as_posix())
    txt = _xml_sub(txt, "force_set_files", RESIDUAL_XML.resolve().as_posix())
    txt = _xml_sub(txt, "results_directory", out_dir.resolve().as_posix())
    txt = _xml_sub(txt, "initial_time", f"{t0:.6f}")
    txt = _xml_sub(txt, "final_time", f"{t1:.6f}")
    txt = _xml_sub(txt, "coordinates_file", Path(ik_mot_path).resolve().as_posix())
    if use_grf:
        ext_xml = out_dir / f"ext_loads_{tag}.xml"
        g = GRF_XML.read_text(encoding="utf-8", errors="ignore")
        g = re.sub(r"<datafile>.*?</datafile>",
                   f"<datafile> {GRF_MOT.resolve().as_posix()} </datafile>",
                   g, flags=re.S)
        ext_xml.write_text(g, encoding="utf-8")
        txt = _xml_sub(txt, "external_loads_file", ext_xml.resolve().as_posix())
    else:
        txt = _xml_sub(txt, "external_loads_file", "")
    # step_interval 同时控制 IPOPT 求解与记录频率；2 = 30 Hz 输出与耗时的平衡
    txt = _xml_sub(txt, "step_interval", "2")
    txt = txt.replace('<AnalyzeTool name="subject01">',
                      f'<AnalyzeTool name="SO_{tag}">')
    setup_xml = out_dir / f"so_setup_{tag}.xml"
    setup_xml.write_text(txt, encoding="utf-8")
    tool = osim.AnalyzeTool(str(setup_xml))
    tool.run()
    # SO 输出前缀 = 工具名，按模式搜索（不按模型名）
    cands = sorted(out_dir.glob("*ctivation*.sto"))
    if not cands:
        raise FileNotFoundError(f"未找到 SO 激活输出文件（{out_dir}）")
    return cands[0]


_SO_SEG_WORKER = '''# -*- coding: utf-8 -*-
"""SO parallel segment worker: opensim + model in its own process."""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, __RUNNER_DIR__)
import opensim_runner as R

p = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
act = R.run_so(p["model"], p["ik"], p["out"], p["tag"],
               p["t0"], p["t1"], p["grf"])
print("SEG_DONE", act, flush=True)
# OpenSim Python 解释器退出清理可能间歇性挂起（实测 30 分钟+），结果
# 已落盘，直接硬退出；正常 return 会让父进程 p.wait() 永久阻塞
sys.stdout.flush()
os._exit(0)
'''


def _so_seg_worker_path(out_dir: Path) -> Path:
    p = out_dir / "_so_seg_worker.py"
    # worker 被写到输出目录，其所在目录不在 opensim_runner.py 的搜索路径
    # 上，必须显式注入本脚本目录（否则 ModuleNotFoundError 秒崩后静默
    # 回退串行 SO，单次耗时放大 n 倍）
    # encoding 必须显式 UTF-8：打包环境下默认编码是 GBK，含非 ASCII 的
    # worker 源文件会被 Python 3 以 UTF-8 解析失败 → 6 个 worker 秒崩 →
    # 静默回退串行 SO（用户等 1 小时以上的元凶）
    p.write_text(_SO_SEG_WORKER.replace("__RUNNER_DIR__",
                                        repr(str(HERE))),
                 encoding="utf-8")
    return p


def run_so_parallel(model_path, ik_mot_path, out_dir, tag, t0, t1,
                    use_grf=True, n_proc=None):
    """分时间片并行 Static Optimization。

    SO 逐帧独立求解、无跨帧耦合，可按时间分段并行：每段起独立 python
    子进程（各自加载 OpenSim 与模型），完成后按 time 合并激活输出并去重
    （段边界共享一帧避免漏帧）。任一段失败或合并异常时回退串行整段
    run_so，保证结果可用性。耗时约缩短为 1/n（n 为并行段数）。
    """
    n = n_proc or min(6, max(2, (os.cpu_count() or 4) - 2))
    out_dir = ensure_dir(out_dir)
    try:
        ik_df = read_storage(ik_mot_path)
        times = np.sort(ik_df["time"].unique())
        times = times[(times >= t0 - 1e-9) & (times <= t1 + 1e-9)]
        if times.size < 4:
            raise ValueError("时间帧过少，不并行")
        n = int(max(1, min(n, times.size // 2)))
        if n <= 1:
            raise ValueError("不足分段")
        idx = np.linspace(0, times.size - 1, n + 1).astype(int)
        segs = []
        for k in range(n):
            s0 = float(t0) if k == 0 else float(times[idx[k]])
            s1 = (float(t1) if k == n - 1
                  else float(times[idx[k + 1]]) + 1e-6)
            segs.append((s0, s1))
    except Exception:
        return run_so(model_path, ik_mot_path, out_dir, tag, t0, t1, use_grf)

    worker = _so_seg_worker_path(out_dir)
    procs = []
    for k, (s0, s1) in enumerate(segs):
        seg_dir = ensure_dir(out_dir / f"so_p{k}")
        pj = seg_dir / f"seg{k}.json"
        pj.write_text(json.dumps(dict(
            model=str(Path(model_path).resolve()),
            ik=str(Path(ik_mot_path).resolve()),
            out=str(seg_dir.resolve()), tag=f"{tag}p{k}",
            t0=s0, t1=s1, grf=bool(use_grf))), encoding="utf-8")
        # stdout 重定向到段日志（AnalyzeTool 输出量大，PIPE 不读会死锁）
        log = open(seg_dir / f"seg{k}.log", "w", encoding="utf-8")
        procs.append((k, subprocess.Popen(
            [sys.executable, str(worker), str(pj)],
            stdout=log, stderr=subprocess.STDOUT), seg_dir, log))
    print(f"INFO SO 并行分段 n={n}: "
          + ", ".join(f"[{s0:.2f}-{s1:.2f}]" for s0, s1 in segs), flush=True)
    acts, failed = {}, []
    for k, p, seg_dir, log in procs:
        p.wait()
        log.close()
        # 以结果文件为准判定成功（worker 用 os._exit 退出时 returncode
        # 未必为 0，但激活 .sto 已完整落盘）
        cands = sorted(seg_dir.glob("*ctivation*.sto"))
        if cands:
            acts[k] = cands[0]
            print(f"INFO SO 段 {k + 1}/{n} 完成", flush=True)
        else:
            failed.append(k)
    if failed or len(acts) != n:
        print(f"WARN SO 并行段失败 {failed}，回退串行整段重算", flush=True)
        return run_so(model_path, ik_mot_path, out_dir, tag, t0, t1, use_grf)
    try:
        parts = [read_storage(acts[k]) for k in range(n)]
        df = (pd.concat(parts).sort_values("time")
              .drop_duplicates(subset="time", keep="first")
              .reset_index(drop=True))
        cols = list(df.columns)
        lines = [f"ParallelSO_{tag} ({n} segments)",
                 str(len(cols)), "endheader", "\t".join(cols)]
        for row in df.itertuples(index=False):
            lines.append("\t".join(f"{float(v):.10g}" for v in row))
        merged = out_dir / f"SO_{tag}_StaticOptimization_activation.sto"
        merged.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return merged
    except Exception as e:
        print(f"WARN SO 并行合并失败（{e}），回退串行整段重算", flush=True)
        return run_so(model_path, ik_mot_path, out_dir, tag, t0, t1, use_grf)


def run_ik_so(model_path, trc_path, out_dir, tag, t0, t1, use_grf=True):
    run_dir = ensure_dir(out_dir) / tag
    ik_mot = run_ik(model_path, trc_path, run_dir, tag, t0, t1)
    progress_done = False
    try:
        act = run_so_parallel(model_path, ik_mot, run_dir, tag, t0, t1,
                              use_grf)
    except Exception:
        # 极少数情况下 SO 首次失败，重试一次（Ipopt 数值问题）
        act = run_so_parallel(model_path, ik_mot, run_dir, tag, t0, t1,
                              use_grf)
    return ik_mot, act


# ---------------------------------------------------------------------------
# TRC 读取 / 写入 / 噪声注入
# ---------------------------------------------------------------------------
def read_trc(path):
    lines = Path(path).read_text(errors="ignore").splitlines()
    hdr = lines[2].split()
    data_rate = float(hdr[0])
    num_frames = int(hdr[2])
    num_markers = int(hdr[3])
    units = hdr[4]
    marker_names = lines[3].split()[2:]
    start = None
    for i, ln in enumerate(lines[4:], start=4):
        parts = ln.split()
        if parts:
            try:
                int(parts[0])
                start = i
                break
            except ValueError:
                continue
    if start is None:
        raise ValueError(f"TRC 中未找到数据起始行: {path}")
    rows = [[float(x) for x in ln.split()]
            for ln in lines[start:] if ln.split()]
    arr = np.asarray(rows, dtype=float)
    assert arr.shape[0] >= num_frames, f"TRC 行数异常: {arr.shape}"
    arr = arr[:num_frames]
    return dict(data_rate=data_rate, units=units, marker_names=marker_names,
                frame=arr[:, 0], time=arr[:, 1],
                xyz=arr[:, 2:].reshape(num_frames, num_markers, 3),
                header_lines=lines[:start])


def write_trc(path, trc: dict):
    xyz = np.asarray(trc["xyz"], dtype=float)
    F, M, _ = xyz.shape
    flat = xyz.reshape(F, M * 3)
    lines = list(trc["header_lines"])
    for i in range(F):
        vals = [f"{int(trc['frame'][i])}", f"{trc['time'][i]:.6f}"]
        vals += [f"{v:.6f}" for v in flat[i]]
        lines.append("\t".join(vals))
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def make_noisy_trc(out_path, src_path, sigma_mm=NOISE_SIGMA_MM,
                   missing_rate=NOISE_MISS, seed=0, t0=DEMO_T0, t1=DEMO_T1):
    """模拟视觉姿态误差：高斯噪声 + marker-frame 随机丢点（NaN，IK 自动忽略）。"""
    rng = np.random.default_rng(seed)
    trc = read_trc(src_path)
    in_win = (trc["time"] >= t0) & (trc["time"] <= t1)
    xyz = trc["xyz"].copy()
    xyz[in_win] += rng.normal(0.0, sigma_mm, size=xyz[in_win].shape)
    miss = np.zeros_like(xyz, dtype=bool)
    if missing_rate > 0:
        miss = rng.random(xyz.shape[:2]) < missing_rate
        miss[~in_win, :] = False
        xyz[miss] = np.nan
    trc["xyz"] = xyz
    out_path = Path(out_path)
    ensure_dir(out_path.parent)
    write_trc(out_path, trc)
    return out_path


# ---------------------------------------------------------------------------
# 结果读取与指标
# ---------------------------------------------------------------------------
def read_storage(path) -> pd.DataFrame:
    lines = Path(path).read_text(errors="ignore").splitlines()
    end = next(i for i, ln in enumerate(lines)
               if ln.strip().lower() == "endheader")
    cols = lines[end + 1].split()
    rows = [[float(x) for x in ln.split()]
            for ln in lines[end + 2:] if ln.strip()]
    return pd.DataFrame(rows, columns=cols)


def read_activation(path, model_path):
    """读取 SO 激活：保留时间列 + 该模型定义的肌肉列；全身肌肉版额外
    确保上肢着色肌肉列（DELT1/BIClong 等，本就是肌肉列）存在。"""
    df = read_storage(path)
    model = osim.Model(str(model_path))
    model.initSystem()
    ms = model.getMuscles()
    names = [ms.get(i).getName() for i in range(ms.getSize())]
    keep = ["time"] + [m for m in names if m in df.columns]
    if _is_fullbody(model_path):
        keep += [c for c in ARM_ACT_COLS
                 if c in df.columns and c not in keep]
    return df[keep].copy()


def rmse(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    return float(np.sqrt(np.mean((a - b) ** 2)))


def pearson_r(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    if a.std() < 1e-12 or b.std() < 1e-12:
        return float("nan")
    return float(np.corrcoef(a, b)[0, 1])


def align_on_grid(df, grid):
    out = {}
    for c in df.columns:
        if c == "time":
            continue
        out[c] = np.interp(grid, df["time"].values, df[c].values)
    return pd.DataFrame(out, index=grid)


# ---------------------------------------------------------------------------
# 绘图
# ---------------------------------------------------------------------------
def _grid_axes(n, ncols=4):
    nrows = int(np.ceil(n / ncols))
    fig, axes = plt.subplots(nrows, ncols, figsize=(3.2 * ncols, 2.6 * nrows),
                             sharex=True)
    return fig, np.atleast_1d(axes).ravel()


def fig_joint_angles(ik_mot, title, out_png):
    df = read_storage(ik_mot)
    fig, axes = _grid_axes(len(KEY_JOINTS))
    for ax, j in zip(axes, KEY_JOINTS):
        if j in df.columns:
            ax.plot(df["time"], df[j], lw=1.2)
        ax.set_title(JOINT_CN.get(j, j), fontsize=9)
        ax.grid(alpha=0.3)
    for ax in axes[len(KEY_JOINTS):]:
        ax.axis("off")
    fig.suptitle(title, fontsize=12)
    fig.supxlabel("时间 (s)")
    fig.supylabel("关节角 (°)" if "angle" in title else "关节角")
    fig.tight_layout()
    fig.savefig(out_png, dpi=160)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 3D 模型动画：OpenSim 模型骨架 + 10 块肌肉路径按激活着色
# ---------------------------------------------------------------------------
_BONE_DEF = [
    ("骨盆-右髂前", ("V.Sacral", "R.ASIS")),
    ("骨盆-左髂前", ("V.Sacral", "L.ASIS")),
    ("右髂前-右髋", ("R.ASIS", "R.hip")),
    ("左髂前-左髋", ("L.ASIS", "L.hip")),
    ("右大腿", ("R.hip", "R.knee")),
    ("左大腿", ("L.hip", "L.knee")),
    ("右小腿", ("R.knee", "R.Heel")),
    ("左小腿", ("L.knee", "L.Heel")),
    ("右脚", ("R.Heel", "R.Toe.Tip")),
    ("左脚", ("L.Heel", "L.Toe.Tip")),
]
_CLUSTER = {
    "R.hip": ("R.Thigh.Upper", "R.Thigh.Front", "R.Thigh.Rear"),
    "L.hip": ("L.Thigh.Upper", "L.Thigh.Front", "L.Thigh.Rear"),
    "R.knee": ("R.Shank.Upper", "R.Shank.Front", "R.Shank.Rear"),
    "L.knee": ("L.Shank.Upper", "L.Shank.Front", "L.Shank.Rear"),
}


def _keypoint_table(mkr_names, xyz):
    """由 19 个近似 marker 计算 11 个骨架关键点（米）。返回 dict[name]->(F,3)，
    缺 marker 的关键点为 NaN。"""
    idx = {n: i for i, n in enumerate(mkr_names)}
    F = xyz.shape[0]
    pts = {}

    def get(name):
        i = idx.get(name)
        if i is None:
            return np.full((F, 3), np.nan)
        return xyz[:, i, :]

    for key, members in _CLUSTER.items():
        arrs = [get(m) for m in members if m in idx]
        if arrs:
            stack = np.stack(arrs)
            valid = ~np.isnan(stack).any(axis=2)
            cnt = valid.sum(axis=0)
            pts[key] = np.where(cnt[:, None] > 0,
                                np.nansum(stack * valid[:, :, None], axis=0)
                                / np.maximum(cnt[:, None], 1), np.nan)
        else:
            pts[key] = np.full((F, 3), np.nan)
    for n in ("V.Sacral", "R.ASIS", "L.ASIS", "R.Heel", "L.Heel",
              "R.Toe.Tip", "L.Toe.Tip"):
        pts[n] = get(n)
    return pts


def _act_color(v):
    """激活值 0-1 -> 颜色（蓝=放松，红=高激活）。"""
    v = float(np.clip(v, 0.0, 1.0))
    # 蓝(48,106,205) -> 黄(240,200,60) -> 红(200,40,40)
    if v < 0.5:
        t = v / 0.5
        c = (48 + (240 - 48) * t, 106 + (200 - 106) * t, 205 + (60 - 205) * t)
    else:
        t = (v - 0.5) / 0.5
        c = (240 + (200 - 240) * t, 200 + (40 - 200) * t, 60 + (40 - 60) * t)
    return "rgb(%d,%d,%d)" % tuple(int(round(x)) for x in c)


def _coord_is_translational(c):
    """Coordinate 是否为平移（米制）。旋转=1、平移=2；API 不可用时按
    OpenSim 命名约定 _tx/_ty/_tz 判断。"""
    try:
        return int(c.getMotionType()) == 2
    except Exception:
        return c.getName().lower().endswith(("_tx", "_ty", "_tz"))


def export_model_animation(model_path, ik_mot, act_df, out_html,
                           max_frames=100):
    """用 IK 结果驱动 OpenSim 模型，导出含肌肉路径的 Plotly 3D 动画。"""
    import plotly.graph_objects as go

    model = osim.Model(str(model_path))
    ik_df = read_storage(ik_mot)
    T = len(ik_df)
    step = max(1, int(np.ceil(T / max_frames)))
    sel = ik_df.iloc[::step]
    times = sel["time"].to_numpy()

    # 坐标映射：.mot 列名 -> Coordinate；>3 的绝对值视为角度制并转弧度
    cs = model.getCoordinateSet()
    coord_map = {}
    for i in range(cs.getSize()):
        c = cs.get(i)
        coord_map[c.getName()] = c
    ang_cols = [c for c in sel.columns if c != "time" and c in coord_map]
    # .mot 存储约定：旋转列为角度制、平移列为米制 —— 必须分列处理，
    # 否则 pelvis_ty（米）被按角度转弧度后模型整体沉入地面。
    trans = {c for c in ang_cols
             if _coord_is_translational(coord_map[c])}
    is_deg = any(np.nanmax(np.abs(sel[c].to_numpy())) > 3.0
                 for c in ang_cols if c not in trans)
    scale = np.pi / 180.0 if is_deg else 1.0

    state = model.initSystem()
    mks = model.getMarkerSet()
    muscles = model.getMuscles()
    marker_names_all = [mks.get(i).getName() for i in range(mks.getSize())]

    frames_xyz = []  # 每帧: dict[keypoint]->(3,)
    paths = []       # 每帧: list[(npts,3)] 与 order 对齐
    order = [m for m in KEY_MUSCLES
             if any(muscles.get(j).getName() == m
                    for j in range(muscles.getSize()))]
    for _, row in sel.iterrows():
        for c in ang_cols:
            v = row[c]
            if np.isnan(v):
                continue
            s = 1.0 if c in trans else scale
            coord_map[c].setValue(state, float(v) * s)
        model.realizePosition(state)
        xyz = np.array([[mks.get(i).getLocationInGround(state)[k]
                         for k in range(3)]
                        for i in range(mks.getSize())])
        table = _keypoint_table(marker_names_all,
                                xyz.reshape(1, len(marker_names_all), 3))
        frames_xyz.append({k: v[0] for k, v in table.items()})
        # 肌肉路径（ground 系，米）。PathPoint.getLocation 是父骨骼局部
        # 坐标，必须用 findStationLocationInGround 转到地面系，否则肌肉
        # 会缩成一团画在原点附近。
        frame_paths = []
        for m in order:
            mu = muscles.get(m)
            pp = mu.getGeometryPath().getCurrentPath(state)
            n = pp.getSize()
            pts = []
            for j in range(n):
                p = pp.get(j)
                pts.append(p.getParentFrame().findStationLocationInGround(
                    state, p.getLocation(state)))
            frame_paths.append(np.array(pts) if pts else np.zeros((0, 3)))
        paths.append(frame_paths)

    # 模型整体抬升：模式③ TRC 以髋为中心逐帧重建，IK 解的骨盆在 y≈0、
    # 脚在 y≈-0.9（骨架挂在地面上方为负）。整副骨架刚性上移到脚底贴地，
    # 不改变任何关节角。
    ys = [p[1] for tbl in frames_xyz for p in tbl.values()
          if not np.isnan(p).any()]
    if ys:
        dy = 0.03 - float(np.min(ys))
        for tbl in frames_xyz:
            for k, p in tbl.items():
                if not np.isnan(p).any():
                    tbl[k] = p + np.array([0.0, dy, 0.0])
        paths = [[p + np.array([0.0, dy, 0.0]) if p.size else p
                  for p in fp] for fp in paths]

    # 激活着色（按时间最近邻）
    def act_at(t):
        if act_df is None or not order:
            return [0.0] * len(order)
        i = int(np.argmin(np.abs(act_df["time"].to_numpy() - t)))
        row = act_df.iloc[i]
        return [float(row[m]) if m in act_df.columns and np.isfinite(row[m])
                else 0.0 for m in order]

    # 组装 Plotly 动画
    nf = len(frames_xyz)
    act_rows = [act_at(times[i]) for i in range(nf)]

    def bone_traces(i):
        pts = frames_xyz[i]
        traces = []
        for label, (a, b) in _BONE_DEF:
            pa, pb = pts.get(a), pts.get(b)
            if pa is None or pb is None or np.isnan(pa).any() or np.isnan(pb).any():
                continue
            traces.append(go.Scatter3d(
                x=[pa[0], pb[0]], y=[pa[1], pb[1]], z=[pa[2], pb[2]],
                mode="lines", line=dict(color="#333333", width=6),
                showlegend=False, hoverinfo="skip"))
        return traces

    def muscle_traces(i):
        traces = []
        for mi, m in enumerate(order):
            p = paths[i][mi]
            if p.size == 0:
                continue
            traces.append(go.Scatter3d(
                x=p[:, 0], y=p[:, 1], z=p[:, 2], mode="lines",
                line=dict(color=_act_color(act_rows[i][mi]), width=10),
                name=m, showlegend=(i == 0),
                hovertext=f"{MUSCLE_CN.get(m, m)} {act_rows[i][mi]:.2f}",
                hoverinfo="text"))
        return traces

    def marker_trace(i):
        pts = frames_xyz[i]
        xs, ys, zs = [], [], []
        for n in ("V.Sacral", "R.ASIS", "L.ASIS", "R.hip", "L.hip",
                  "R.knee", "L.knee", "R.Heel", "L.Heel",
                  "R.Toe.Tip", "L.Toe.Tip"):
            p = pts.get(n)
            if p is not None and not np.isnan(p).any():
                xs.append(p[0]); ys.append(p[1]); zs.append(p[2])
        return go.Scatter3d(x=xs, y=ys, z=zs, mode="markers",
                            marker=dict(size=3, color="#1f77b4"),
                            showlegend=False, hoverinfo="skip")

    all_pts = np.concatenate(
        [np.concatenate([v.reshape(1, 3) for v in frames_xyz[i].values()
                         if not np.isnan(v).any()], axis=0)
         for i in range(nf) if frames_xyz[i]], axis=0) \
        if frames_xyz and frames_xyz[0] else np.zeros((1, 3))
    lo, hi = np.nanmin(all_pts, axis=0) - 0.15, np.nanmax(all_pts, axis=0) + 0.15

    fig = go.Figure(data=[marker_trace(0)] + bone_traces(0) + muscle_traces(0))
    fig.frames = [go.Frame(
        data=[marker_trace(i)] + bone_traces(i) + muscle_traces(i),
        name=f"{times[i]:.2f}s") for i in range(nf)]

    fig.update_layout(
        title="OpenSim 肌骨模型动画 — 骨架(灰) + 肌肉路径(蓝→红=激活升高)",
        scene=dict(aspectmode="data",
                   camera=dict(eye=dict(x=2.4, y=1.4, z=1.0),
                               up=dict(x=0, y=1, z=0),  # 模型 y 向上
                               center=dict(x=0, y=0, z=0)),
                   xaxis=dict(range=[lo[0], hi[0]]),
                   yaxis=dict(range=[lo[1], hi[1]]),
                   zaxis=dict(range=[lo[2], hi[2]])),
        updatemenus=[dict(type="buttons", buttons=[
            dict(label="▶ 播放", method="animate",
                 args=[None, dict(frame=dict(duration=40, redraw=True),
                                  transition=dict(duration=0), mode="immediate")]),
            dict(label="⏸ 暂停", method="animate",
                 args=[[None], dict(mode="immediate")]),
        ], x=0.0, y=1.08, direction="right")],
        sliders=[dict(steps=[
            dict(method="animate",
                 args=[[f.name], dict(mode="immediate",
                                      frame=dict(duration=0, redraw=True))],
                 label=f.name) for f in fig.frames],
            x=0.05, len=0.9, currentvalue=dict(prefix="时间: "))],
        margin=dict(l=0, r=0, t=50, b=0),
        height=720)
    fig.write_html(str(out_html), include_plotlyjs=True)
    return nf


# ---------------------------------------------------------------------------
# three.js 版 3D 动画：真实骨骼网格(.vtp) + 全部肌肉 + 棋盘格地面
# （效果对齐 OpenSim GUI；Geometry/three 资源缺失时回退到上面的 plotly 版）
# ---------------------------------------------------------------------------
def _find_geometry_dir(model_path):
    # 先找模型同目录的 Geometry（全身模型 Rajagopal2016 的 mesh 在
    # data\rajagopal\Geometry，gait Geometry 下无同名 vtp，优先级错了
    # 会导致全身动画全部回退线框）
    cands = [Path(model_path).resolve().parent / "Geometry",
             DATA_DIR / "Geometry",
             HERE / "Geometry",
             DATA_DIR.parent / "Geometry"]
    for c in cands:
        if c.is_dir():
            return c
    return None


def _find_three_assets():
    cands = [DATA_DIR.parent / "three_assets", HERE / "three_assets",
             DATA_DIR / "three_assets"]
    for c in cands:
        if (c / "three.min.js").is_file() and (c / "OrbitControls.js").is_file():
            return c
    return None


def _parse_vtp(path):
    """解析 VTK PolyData XML(ascii) -> (顶点 Nx3, 三角索引 flat list)。
    多边形按扇形三角化；binary/appended 格式抛 ValueError。"""
    import xml.etree.ElementTree as ET
    root = ET.parse(str(path)).getroot()
    piece = root.find("PolyData/Piece")
    if piece is None:
        raise ValueError(f"VTP 无 PolyData/Piece: {path}")
    pts_da = piece.find("Points/DataArray")
    if pts_da is None or pts_da.get("format") != "ascii":
        raise ValueError(f"VTP 点数据非 ascii 格式: {path}")
    P = np.array([float(x) for x in pts_da.text.split()],
                 dtype=float).reshape(-1, 3)

    def arr(parent, name):
        for da in parent.findall("DataArray"):
            if da.get("Name") == name:
                return [int(x) for x in da.text.split()]
        raise ValueError(f"VTP 缺少 {name}: {path}")

    polys = piece.find("Polys")
    conn = arr(polys, "connectivity")
    offs = arr(polys, "offsets")
    tris = []
    prev = 0
    for off in offs:
        poly = conn[prev:off]
        for k in range(1, len(poly) - 1):
            tris += [poly[0], poly[k], poly[k + 1]]
        prev = off
    return P, tris


def _parse_model_meshes(model_path, geom_dir):
    """解析 .osim XML 中每个 Body 的 attached_geometry Mesh。
    返回 {body_name: [(顶点Nx3(scaled), 三角索引)], ...}；scale_factors 烘焙进顶点。
    全身模型头骨/颈椎网格嵌套在 Body>components>PhysicalOffsetFrame 的
    attached_geometry 下（如 head_neck），其 frame 平移/朝向一并烘焙进顶点。
    Ground 上的 treadmill 网格跳过（JS 端用棋盘格地面替代）。"""
    import xml.etree.ElementTree as ET
    root = ET.parse(str(model_path)).getroot()
    out = {}

    def _load(mesh, R, t):
        mf = mesh.find("mesh_file")
        if mf is None or not (mf.text or "").strip():
            return None
        fname = mf.text.strip()
        sf = mesh.find("scale_factors")
        scale = ([float(x) for x in sf.text.split()] if sf is not None
                 and (sf.text or "").strip() else [1.0, 1.0, 1.0])
        scale = (scale + [1.0, 1.0, 1.0])[:3]
        vp = geom_dir / Path(fname).name
        if not vp.is_file():
            print(f"WARNING 网格文件缺失，跳过: {fname}", flush=True)
            return None
        try:
            P, tris = _parse_vtp(vp)
        except Exception as e:
            print(f"WARNING VTP 解析失败，跳过 {fname}: {e}", flush=True)
            return None
        P = P * np.asarray(scale)
        if R is not None:
            P = P @ R.T + t
        return (P, tris)

    def _frame_xform(pof):
        tr, orr = pof.find("translation"), pof.find("orientation")
        t = np.zeros(3)
        o = np.zeros(3)
        if tr is not None and (tr.text or "").strip():
            t = np.array([float(x) for x in tr.text.split()][:3])
        if orr is not None and (orr.text or "").strip():
            o = np.array([float(x) for x in orr.text.split()][:3])
        R = np.eye(3)
        if np.abs(o).max() > 1e-12:
            from scipy.spatial.transform import Rotation
            R = Rotation.from_euler("xyz", o).as_matrix()
        return R, t

    def _walk(el, R_p, t_p, meshes):
        for pof in el.findall("./components/PhysicalOffsetFrame"):
            R_l, t_l = _frame_xform(pof)
            R_c = R_p @ R_l
            t_c = R_p @ t_l + t_p
            for mesh in pof.findall("./attached_geometry/Mesh"):
                r = _load(mesh, R_c, t_c)
                if r is not None:
                    meshes.append(r)
            _walk(pof, R_c, t_c, meshes)

    for body in root.iter("Body"):
        name = body.get("name")
        meshes = []
        for mesh in body.findall("./attached_geometry/Mesh"):
            r = _load(mesh, None, None)
            if r is not None:
                meshes.append(r)
        _walk(body, np.eye(3), np.zeros(3), meshes)
        if meshes:
            out[name] = meshes
    return out


_HTML_TEMPLATE = r"""<!doctype html>
<html>
<head>
<meta charset="utf-8">
<title>OpenSim 3D 模型动画 — 骨骼网格 + 肌肉</title>
<style>
  html,body{margin:0;padding:0;height:100%;background:#f2f2f2;font-family:
    "Microsoft YaHei",sans-serif;overflow:hidden}
  #top{position:fixed;top:0;left:0;right:0;z-index:10;background:rgba(255,255,255,.92);
    border-bottom:1px solid #ccc;padding:8px 14px;display:flex;align-items:center;gap:12px}
  #top button{padding:4px 18px;font-size:14px;cursor:pointer}
  #sl{flex:1}
  #tl{min-width:64px;font-size:14px;color:#333}
  #legend{position:fixed;right:12px;top:56px;z-index:10;background:rgba(255,255,255,.9);
    border:1px solid #ccc;border-radius:6px;padding:8px 12px;font-size:12px;line-height:1.7}
  .sw{display:inline-block;width:12px;height:12px;border-radius:2px;margin-right:6px;
    vertical-align:-2px}
</style>
</head>
<body>
<div id="top">
  <button id="btn">⏸ 暂停</button>
  <input id="sl" type="range" min="0" max="1" step="1" value="0">
  <span id="tl">0.00 s</span>
  <span style="color:#666;font-size:12px">鼠标左键旋转 · 右键平移 · 滚轮缩放</span>
</div>
<div id="legend"><b>关键肌肉（按激活着色）</b><br><span id="lg-items"></span>
<br><span class="sw" style="background:#7a1010"></span>其余肌肉（暗红）
<hr style="border:none;border-top:1px solid #bbb;margin:6px 0">
<b>上肢着色（上肢肌肉激活）</b><br><span id="lg-arm"></span>
<br><span style="color:#666;font-size:11px">上臂=三角肌前束、前臂/手=
肱二头肌长头，骨骼按真实肌肉激活变红</span></div>
<div id="view"></div>
<script>__THREE__</script>
<script>__ORBIT__</script>
<script>
const MESHES=__MESHES__;
const TR=__TR__;
const TIMES=__TIMES__;
const MUSC_FRAMES=__MFRAMES__;
const KEY_IDX=__KIDX__;
const KEY_ACT=__KACT__;
const KEY_NAMES=__KNAMES__;
const ARM_BONES=__ARMBONES__;
const ARM_ACT=__ARMACT__;

let W=window.innerWidth,H=window.innerHeight;
const renderer=new THREE.WebGLRenderer({antialias:true});
renderer.setSize(W,H);renderer.setPixelRatio(window.devicePixelRatio);
renderer.setClearColor(0xf2f2f2);
document.getElementById("view").appendChild(renderer.domElement);
const scene=new THREE.Scene();
const camera=new THREE.PerspectiveCamera(45,W/H,0.01,100);
camera.up.set(0,1,0);

// 自动取景：按所有帧骨骼平移包围盒计算相机与目标点
(function(){
  let lo=[1e9,1e9,1e9],hi=[-1e9,-1e9,-1e9];
  for(const f of TR)for(const bn in f){
    const a=f[bn];
    for(let k=0;k<3;k++){
      lo[k]=Math.min(lo[k],a[9+k]);hi[k]=Math.max(hi[k],a[9+k]);}
  }
  const pad=0.35;  // 骨骼网格相对 body 原点的最大延伸（头骨/股骨头等）
  for(let k=0;k<3;k++){lo[k]-=pad;hi[k]+=pad;}
  lo[1]=Math.max(lo[1],0.05);hi[1]=Math.max(hi[1],1.85);  // 覆盖脚到头顶
  const c=[(lo[0]+hi[0])/2,(lo[1]+hi[1])/2,(lo[2]+hi[2])/2];
  const rad=0.5*Math.max(hi[0]-lo[0],hi[1]-lo[1],hi[2]-lo[2]);
  const dist=rad/Math.sin(camera.fov*Math.PI/360)*1.08;
  const dir=new THREE.Vector3(1.0,0.55,1.6).normalize();
  camera.position.set(c[0]+dir.x*dist,c[1]+dir.y*dist,c[2]+dir.z*dist);
  window.__camTarget=new THREE.Vector3(c[0],c[1],c[2]);
  // 相机跟随参考：骨盆平均水平位置。人沿路径行走时画面随之水平平移，
  // 不再因相机 target 固定在整段包围盒中心而"越走越偏向一侧"。
  let px=0,pz=0,pf=false;
  for(const f of TR){const p=f["pelvis"]||f["Pelvis"];
    if(p){px+=p[9];pz+=p[11];pf=true;}}
  window.__pelvisFit=pf?[px/TR.length,pz/TR.length]:null;
})();
const controls=new THREE.OrbitControls(camera,renderer.domElement);
controls.target.copy(window.__camTarget);
controls.enableDamping=true;controls.dampingFactor=0.1;
scene.add(new THREE.HemisphereLight(0xffffff,0x999999,0.55));
const dl=new THREE.DirectionalLight(0xffffff,0.45);dl.position.set(3,6,4);scene.add(dl);

// 棋盘格地面（CanvasTexture）
(function(){
  const c=document.createElement("canvas");c.width=c.height=256;
  const g=c.getContext("2d"),n=8,s=256/n;
  for(let i=0;i<n;i++)for(let j=0;j<n;j++){
    g.fillStyle=(i+j)%2?"#9a9a9a":"#d8d8d8";g.fillRect(i*s,j*s,s,s);}
  const tex=new THREE.CanvasTexture(c);
  tex.wrapS=tex.wrapT=THREE.RepeatWrapping;tex.repeat.set(16,16);
  const ground=new THREE.Mesh(new THREE.PlaneGeometry(16,16),
    new THREE.MeshStandardMaterial({map:tex,side:THREE.DoubleSide}));
  ground.rotation.x=-Math.PI/2;ground.position.y=0;scene.add(ground);
})();

// 骨骼网格（每个 Body 一组，变换由 TR 驱动）
const boneMat=new THREE.MeshStandardMaterial({color:0xd8cec2,roughness:0.85,metalness:0.05});
// 上肢骨骼独立材质，按上肢肌肉激活着色（基色 → 红）
const armMat={};
for(const bn in ARM_BONES)armMat[bn]=boneMat.clone();
const bodyMeshes={};
for(const bn in MESHES){
  bodyMeshes[bn]=[];
  for(const part of MESHES[bn]){
    const g=new THREE.BufferGeometry();
    g.setAttribute("position",new THREE.Float32BufferAttribute(part.p,3));
    g.setIndex(part.i);g.computeVertexNormals();
    const m=new THREE.Mesh(g,armMat[bn]||boneMat);
    m.matrixAutoUpdate=false;scene.add(m);
    bodyMeshes[bn].push(m);
  }
}

// 肌肉线（全部）：关键肌肉独立材质按激活着色，其余共享暗红材质
let maxPts=1;
for(const f of MUSC_FRAMES)for(const flat of f)maxPts=Math.max(maxPts,flat.length/3);
const otherMat=new THREE.LineBasicMaterial({color:0x7a1010});
const MUSC_LINES=[];
for(let mi=0;mi<MUSC_FRAMES[0].length;mi++){
  const isKey=KEY_IDX.indexOf(mi)>=0;
  const mat=isKey?new THREE.LineBasicMaterial({color:0x306acd}):otherMat;
  const g=new THREE.BufferGeometry();
  const attr=new THREE.BufferAttribute(new Float32Array(maxPts*3),3);
  g.setAttribute("position",attr);g.setDrawRange(0,0);
  const line=new THREE.Line(g,mat);line.frustumCulled=false;scene.add(line);
  MUSC_LINES.push(line);
}
function actColor(v){
  v=Math.max(0,Math.min(1,v));
  let r,gg,b;
  if(v<0.5){const t=v/0.5;r=48+(240-48)*t;gg=106+(200-106)*t;b=205+(60-205)*t;}
  else{const t=(v-0.5)/0.5;r=240+(200-240)*t;gg=200+(40-200)*t;b=60+(40-60)*t;}
  return new THREE.Color(r/255,gg/255,b/255);
}
// 上肢骨骼颜色：基色 #d8cec2 → 高激活红 #c0392b
function armColor(v){
  v=Math.max(0,Math.min(1,v||0));
  return new THREE.Color(0.847+(0.753-0.847)*v,0.808+(0.224-0.808)*v,
                         0.757+(0.169-0.757)*v);
}
const NF=TIMES.length;
const __panPrev=[0,0];
function applyFrame(f){
  const tr=TR[f];
  for(const bn in bodyMeshes){
    const a=tr[bn];if(!a)continue;
    const m4=new THREE.Matrix4();
    m4.set(a[0],a[1],a[2],a[9],a[3],a[4],a[5],a[10],
           a[6],a[7],a[8],a[11],0,0,0,1);
    for(const m of bodyMeshes[bn])m.matrix.copy(m4);
  }
  // 相机水平跟随骨盆（相机与 target 同步平移，用户缩放/环绕关系不变）
  if(window.__pelvisFit){
    const p=tr["pelvis"]||tr["Pelvis"];
    if(p){
      const dx=p[9]-window.__pelvisFit[0]-__panPrev[0];
      const dz=p[11]-window.__pelvisFit[1]-__panPrev[1];
      camera.position.x+=dx;camera.position.z+=dz;
      controls.target.x+=dx;controls.target.z+=dz;
      __panPrev[0]=p[9]-window.__pelvisFit[0];
      __panPrev[1]=p[11]-window.__pelvisFit[1];
    }
  }
  const mf=MUSC_FRAMES[f];
  for(let mi=0;mi<MUSC_LINES.length;mi++){
    const attr=MUSC_LINES[mi].geometry.attributes.position;
    const flat=mf[mi];
    attr.array.set(flat);
    attr.needsUpdate=true;
    MUSC_LINES[mi].geometry.setDrawRange(0,flat.length/3);
  }
  for(let k=0;k<KEY_IDX.length;k++){
    MUSC_LINES[KEY_IDX[k]].material.color.copy(actColor(KEY_ACT[f][k]));
    const sw=document.querySelectorAll("#lg-items .sw")[k];
    if(sw)sw.style.background="#"+MUSC_LINES[KEY_IDX[k]].material.color.getHexString();
  }
  for(const bn in armMat){
    armMat[bn].color.copy(armColor(ARM_ACT[f][ARM_BONES[bn]]));
  }
  const asw=document.querySelectorAll("#lg-arm .sw");
  for(let k=0;k<4;k++){
    if(asw[k])asw[k].style.background="#"+armColor(ARM_ACT[f][k]).getHexString();
  }
  document.getElementById("tl").textContent=TIMES[f].toFixed(2)+" s";
  document.getElementById("sl").value=f;
}
// 图例
(function(){
  const box=document.getElementById("lg-items");
  for(const nm of KEY_NAMES){
    const d=document.createElement("div");
    d.innerHTML='<span class="sw" style="background:#306acd"></span>'+nm;
    box.appendChild(d);
  }
  const abox=document.getElementById("lg-arm");
  for(const nm of ["右三角肌前束（上臂）","右肱二头肌长头（前臂/手）",
                   "左三角肌前束（上臂）","左肱二头肌长头（前臂/手）"]){
    const d=document.createElement("div");
    d.innerHTML='<span class="sw" style="background:#d8cec2"></span>'+nm;
    abox.appendChild(d);
  }
})();
let cur=0,playing=true,lastT=0;
const FRAME_MS=50;
function loop(now){
  requestAnimationFrame(loop);
  if(playing&&now-lastT>FRAME_MS){lastT=now;cur=(cur+1)%NF;applyFrame(cur);}
  controls.update();renderer.render(scene,camera);
}
document.getElementById("btn").onclick=function(){
  playing=!playing;this.textContent=playing?"⏸ 暂停":"▶ 播放";};
document.getElementById("sl").oninput=function(){
  playing=false;document.getElementById("btn").textContent="▶ 播放";
  cur=+this.value;applyFrame(cur);};
window.addEventListener("resize",function(){
  W=window.innerWidth;H=window.innerHeight;
  camera.aspect=W/H;camera.updateProjectionMatrix();renderer.setSize(W,H);});
applyFrame(0);requestAnimationFrame(loop);
</script>
</body>
</html>
"""


def export_model_animation_mesh(model_path, ik_mot, act_df, out_html,
                                max_frames=100):
    """three.js 版动画：真实骨骼网格 + 全部肌肉路径 + 棋盘格地面。
    返回帧数；资源缺失/解析失败抛异常（调用方回退 plotly 版）。"""
    geom_dir = _find_geometry_dir(model_path)
    assets = _find_three_assets()
    if geom_dir is None:
        raise FileNotFoundError("未找到骨骼网格目录（data/Geometry）")
    if assets is None:
        raise FileNotFoundError("未找到 three.js 资源（three_assets）")

    mesh_map = _parse_model_meshes(model_path, geom_dir)
    if not mesh_map:
        raise ValueError("模型中未解析到任何骨骼网格")

    model = osim.Model(str(model_path))
    ik_df = read_storage(ik_mot)
    T = len(ik_df)
    step = max(1, int(np.ceil(T / max_frames)))
    sel = ik_df.iloc[::step]
    times = sel["time"].to_numpy()

    cs = model.getCoordinateSet()
    coord_map = {cs.get(i).getName(): cs.get(i) for i in range(cs.getSize())}
    ang_cols = [c for c in sel.columns if c != "time" and c in coord_map]
    # .mot 存储约定：旋转列为角度制、平移列为米制 —— 必须分列处理，
    # 否则 pelvis_ty（米）被按角度转弧度后模型整体沉入地面。
    trans = {c for c in ang_cols
             if _coord_is_translational(coord_map[c])}
    is_deg = any(np.nanmax(np.abs(sel[c].to_numpy())) > 3.0
                 for c in ang_cols if c not in trans)
    scale = np.pi / 180.0 if is_deg else 1.0

    state = model.initSystem()
    muscles = model.getMuscles()
    bs = model.getBodySet()
    body_names = [bs.get(i).getName() for i in range(bs.getSize())]
    musc_names = [muscles.get(j).getName() for j in range(muscles.getSize())]
    # 全身肌肉版（520 块肌肉）只导出显示集路径，避免 HTML 过大/生成过慢
    disp_idx = [mi for mi, nm in enumerate(musc_names)
                if muscles.getSize() <= 300 or nm in MUSC_DISPLAY_FULL]
    key_idx = [di for di, mi in enumerate(disp_idx)
               if musc_names[mi] in KEY_MUSCLES]
    key_midx = [disp_idx[di] for di in key_idx]  # 显示序 -> 模型肌肉序
    key_names = [MUSCLE_CN.get(musc_names[mi], musc_names[mi])
                 for mi in key_midx]

    frames_tr = []    # 每帧 {body: [R00..R22, tx,ty,tz]}
    musc_frames = []  # 每帧 [每条肌肉 flat (x,y,z)*n]
    # 各 body 网格局部最低点（用于把模型整体抬到脚底贴地）
    body_low = {bn: min(P[:, 1].min() for P, _ in parts)
                for bn, parts in mesh_map.items()}
    frame_ymins = []
    for _, row in sel.iterrows():
        for c in ang_cols:
            v = row[c]
            if np.isnan(v):
                continue
            s = 1.0 if c in trans else scale
            coord_map[c].setValue(state, float(v) * s)
        model.realizePosition(state)
        tr = {}
        for bn in body_names:
            b = bs.get(bn)
            X = b.getTransformInGround(state)
            R = X.R()
            p = X.p()
            tr[bn] = [round(R.get(r, cc), 6) for r in range(3)
                      for cc in range(3)] + [round(p[k], 6) for k in range(3)]
        frames_tr.append(tr)
        frame_ymins.append(min(tr[bn][10] + body_low.get(bn, 0.0)
                               for bn in tr if bn in body_low))
        fm = []
        for mi in disp_idx:
            mu = muscles.get(mi)
            pp = mu.getGeometryPath().getCurrentPath(state)
            n = pp.getSize()
            flat = []
            for k in range(n):
                pt = pp.get(k)
                loc = pt.getParentFrame().findStationLocationInGround(
                    state, pt.getLocation(state))
                flat += [round(loc[q], 4) for q in range(3)]
            fm.append(flat)
        musc_frames.append(fm)

    # 整体刚性上移到脚底贴地（不改变任何关节角）：模式③ TRC 以髋为中心
    # 逐帧重建，IK 解骨盆在 y≈0、脚在 y≈-0.9，骨架整体挂在地面上方为负。
    if frame_ymins:
        dy = 0.002 - float(min(frame_ymins))
        for tr in frames_tr:
            for a in tr.values():
                a[10] = round(a[10] + dy, 6)
        for fm in musc_frames:
            for flat in fm:
                for k in range(1, len(flat), 3):
                    flat[k] = round(flat[k] + dy, 4)

    nf = len(times)

    # 关键肌肉激活（按时间最近邻）
    key_act = []
    for i in range(nf):
        t = times[i]
        if act_df is None or not key_idx:
            key_act.append([0.0] * len(key_idx))
            continue
        r = act_df.iloc[int(np.argmin(np.abs(act_df["time"].to_numpy() - t)))]
        key_act.append([float(r[musc_names[mi]])
                        if musc_names[mi] in act_df.columns
                        and np.isfinite(r[musc_names[mi]]) else 0.0
                        for mi in key_midx])

    # 上肢骨骼着色激活（按时间最近邻）。v2.8.0 模型为全身肌肉版：
    # 上臂 = 三角肌前束（DELT1），前臂/手 = 肱二头肌长头（BIClong_r），
    # 均为真实肌肉激活（0-1）。
    arm_act = []
    for i in range(nf):
        t = times[i]
        if act_df is None:
            arm_act.append([0.0] * 4)
            continue
        r = act_df.iloc[int(np.argmin(np.abs(act_df["time"].to_numpy() - t)))]
        arm_act.append([float(r[c]) if c in act_df.columns
                        and np.isfinite(r[c]) else 0.0
                        for c in ARM_ACT_COLS])

    # 骨骼网格 JSON（顶点 4 位小数 = 0.1mm）
    meshes_json = {}
    for bn, parts in mesh_map.items():
        meshes_json[bn] = []
        for P, tris in parts:
            meshes_json[bn].append(dict(
                p=[round(v, 4) for v in P.reshape(-1).tolist()], i=tris))

    html = _HTML_TEMPLATE
    arm_bones = {bn: ix for bn, ix in ARM_BONE_MAP.items()
                 if bn in meshes_json}
    html = html.replace("__THREE__",
                        (assets / "three.min.js").read_text(encoding="utf-8"))
    html = html.replace("__ORBIT__",
                        (assets / "OrbitControls.js").read_text(
                            encoding="utf-8"))
    html = html.replace("__MESHES__", json.dumps(meshes_json,
                                                 separators=(",", ":")))
    html = html.replace("__TR__", json.dumps(frames_tr, separators=(",", ":")))
    html = html.replace("__TIMES__", json.dumps(
        [round(float(t), 4) for t in times]))
    html = html.replace("__MFRAMES__", json.dumps(musc_frames,
                                                  separators=(",", ":")))
    html = html.replace("__KIDX__", json.dumps(key_idx))
    html = html.replace("__KACT__", json.dumps(key_act,
                                               separators=(",", ":")))
    html = html.replace("__KNAMES__", json.dumps(key_names,
                                                 ensure_ascii=False))
    html = html.replace("__ARMBONES__", json.dumps(arm_bones,
                                                   separators=(",", ":")))
    html = html.replace("__ARMACT__", json.dumps(arm_act,
                                                 separators=(",", ":")))
    Path(out_html).write_text(html, encoding="utf-8")
    return nf


def fig_activations(act_df, title, out_png, ref_df=None):
    fig, axes = _grid_axes(len(KEY_MUSCLES), ncols=5)
    for ax, m in zip(axes, KEY_MUSCLES):
        if m in act_df.columns:
            ax.plot(act_df["time"], act_df[m], lw=1.2, label="本结果")
        if ref_df is not None and m in ref_df.columns:
            ax.plot(ref_df["time"], ref_df[m], lw=1.0, ls="--",
                    label="参考")
        ax.set_title(MUSCLE_CN.get(m, m), fontsize=9)
        ax.set_ylim(-0.05, 1.05)
        ax.grid(alpha=0.3)
    axes[0].legend(fontsize=8)
    for ax in axes[len(KEY_MUSCLES):]:
        ax.axis("off")
    fig.suptitle(title, fontsize=12)
    fig.supxlabel("时间 (s)")
    fig.supylabel("激活 (0-1)")
    fig.tight_layout()
    fig.savefig(out_png, dpi=160)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def main():
    task_path = sys.argv[1]
    with open(task_path, encoding="utf-8-sig") as f:
        task = json.load(f)
    mode = task["mode"]
    out_dir = ensure_dir(task["out_dir"])
    want_noise = bool(task.get("noise", False))
    want_personal = bool(task.get("personalized_compare", False))
    if want_personal and not PERSONAL_MODEL.is_file():
        print(f"WARNING 个性化模型缺失，跳过对比: {PERSONAL_MODEL}",
              flush=True)
    want_personal = want_personal and PERSONAL_MODEL.is_file()

    # ---- 输入确定 ----
    model = TEMPLATE_MODEL
    if mode == "demo":
        trc = CLEAN_TRC
        t0, t1 = DEMO_T0, DEMO_T1
        use_grf = True
        model_name = "官方示例 subject01（gait2392 下肢模型）"
    else:
        trc = Path(task["trc_path"])
        if not trc.is_file():
            print(f"ERROR TRC 文件不存在: {trc}", flush=True)
            return 2
        _t = read_trc(trc)["time"]
        t0, t1 = float(_t[0]), float(_t[-1])
        if t1 - t0 < 0.2:
            print(f"ERROR TRC 时间过短（{t1 - t0:.2f}s），无法分析", flush=True)
            return 2
        use_grf = False
        # 按 TRC marker 名自动选模型：全身近似 marker（RASI/RSJC 等）
        # -> Rajagopal2016；gait2392 近似 marker（R.ASIS 等）-> subject01
        names = set(read_trc(trc)["marker_names"])
        if "RASI" in names or "RSJC" in names:
            if not FULLBODY_MODEL.is_file():
                print(f"ERROR TRC 为全身 marker，但全身模型缺失: "
                      f"{FULLBODY_MODEL}", flush=True)
                return 2
            model = FULLBODY_MODEL
            model_name = "用户输入数据（Rajagopal2016 全身模型）"
        else:
            model_name = "用户输入数据（gait2392 下肢模型）"
    select_model_sets(model)
    if want_personal and _is_fullbody(model):
        print("WARNING 全身模式下跳过个性化对比（个性化模型仅适配 "
              "gait2392 下肢模型）", flush=True)
        want_personal = False

    progress(5, f"模式={mode}，时间窗 {t0:.2f}-{t1:.2f}s")

    # ---- 1) 干净/基线运行 ----
    progress(10, "IK + SO 基线运行（约 2-3 分钟）...")
    ik_base, act_base = run_ik_so(model, trc, out_dir, "base", t0, t1,
                                  use_grf)
    base_df = read_activation(act_base, model)
    progress(45, "基线完成")

    # ---- 2) 噪声对比（可选）----
    noise_metrics = None
    noisy_df = None
    if want_noise:
        progress(50, "噪声注入运行（σ=5mm 高斯 + 3% 丢点）...")
        noisy_trc = make_noisy_trc(out_dir / "noisy_trc.trc", trc,
                                   t0=t0, t1=t1)
        if _is_fullbody(model):
            # 噪声只扰动 marker 坐标，关节角先验沿用原始 TRC 的（全身
            # IK setup 含 from_file 先验任务，缺同名先验文件会直接失败：
            # "value for coordinate hip_flexion_r not found"）
            _nprior = Path(trc).with_suffix(".prior.mot")
            if _nprior.is_file():
                shutil.copy2(_nprior, noisy_trc.with_suffix(".prior.mot"))
        _, act_noisy = run_ik_so(model, noisy_trc, out_dir, "noisy",
                                 t0, t1, use_grf)
        noisy_df = read_activation(act_noisy, model)
        grid = np.arange(t0, t1, 1.0 / 30)
        g_base = align_on_grid(base_df, grid)
        g_noisy = align_on_grid(noisy_df, grid)
        rows = []
        for m in KEY_MUSCLES:
            if m in g_base.columns and m in g_noisy.columns:
                rows.append(dict(
                    muscle=m,
                    muscle_cn=MUSCLE_CN.get(m, m),
                    rmse=rmse(g_base[m], g_noisy[m]),
                    r=pearson_r(g_base[m], g_noisy[m])))
        noise_metrics = pd.DataFrame(rows)
        noise_metrics.to_csv(out_dir / "noise_metrics.csv", index=False,
                             encoding="utf-8-sig")
        progress(70, "噪声对比完成")

    # ---- 3) 个性化模型对比（可选）----
    personal_metrics = None
    if want_personal:
        progress(75, "个性化模型（虚拟受试者）运行...")
        trc_for_p = noisy_trc if want_noise else trc
        _, act_p = run_ik_so(PERSONAL_MODEL, trc_for_p, out_dir,
                             "personal", t0, t1, use_grf)
        p_df = read_activation(act_p, PERSONAL_MODEL)
        grid = np.arange(t0, t1, 1.0 / 30)
        g_p = align_on_grid(p_df, grid)
        g_ref = align_on_grid(noisy_df if want_noise else base_df, grid)
        g_ref_df = g_ref.reset_index().rename(columns={"index": "time"})
        # 直接计算两模型激活差异（同输入下的解差异）与相关
        rows = []
        for m in KEY_MUSCLES:
            if m in g_p.columns and m in g_ref.columns:
                rows.append(dict(
                    muscle=m, muscle_cn=MUSCLE_CN.get(m, m),
                    act_diff_rmse=rmse(g_p[m], g_ref[m]),
                    r=pearson_r(g_p[m], g_ref[m])))
        personal_metrics = pd.DataFrame(rows)
        personal_metrics.to_csv(out_dir / "personal_model_metrics.csv",
                                index=False, encoding="utf-8-sig")
        progress(88, "个性化模型对比完成")

    # ---- 4) 出图 ----
    progress(90, "生成图表...")
    fig_joint_angles(ik_base, f"关节角 — {model_name}（基线仿真参考解）",
                     out_dir / "fig_joint_angles.png")
    ref = noisy_df if want_noise else None
    fig_activations(base_df,
                    f"肌肉激活 — {model_name}（基线仿真参考解）",
                    out_dir / "fig_activations.png")
    if want_noise:
        fig_activations(noisy_df,
                        "肌肉激活 — 带噪输入（σ=5mm + 3% 丢点，虚线=干净参考）",
                        out_dir / "fig_noise_compare.png", ref_df=base_df)
    if want_personal:
        fig_activations(p_df, "肌肉激活 — 个性化模型（虚线=模板模型同输入）",
                        out_dir / "fig_personal_compare.png", ref_df=g_ref_df)
    # ---- 4b) 3D 模型动画（骨骼网格 + 肌肉按激活着色）----
    progress(94, "生成 3D 模型动画（骨骼网格版）...")
    try:
        n_anim = export_model_animation_mesh(model, ik_base, base_df,
                                             out_dir / "opensim_3d.html")
        print(f"INFO 3D 动画（骨骼网格版）{n_anim} 帧 -> opensim_3d.html",
              flush=True)
    except Exception as e:  # 网格版失败回退 plotly 骨架版，均不阻断主流程
        import traceback
        print(f"WARNING 骨骼网格版动画失败（回退简化版）: {e}\n"
              f"{traceback.format_exc()}", flush=True)
        try:
            n_anim = export_model_animation(model, ik_base, base_df,
                                            out_dir / "opensim_3d.html")
            print(f"INFO 3D 动画（简化版）{n_anim} 帧 -> opensim_3d.html",
                  flush=True)
        except Exception as e2:
            print(f"WARNING 3D 动画生成失败: {e2}", flush=True)
    progress(96, "写结果说明...")

    # ---- 5) README ----
    write_readme(out_dir, mode, model_name, t0, t1, want_noise,
                 want_personal, noise_metrics, personal_metrics)
    print(f"DONE {out_dir}", flush=True)
    return 0


def write_readme(out_dir, mode, model_name, t0, t1, want_noise,
                 want_personal, noise_metrics, personal_metrics):
    lines = [
        "OpenSim 肌骨激活估计 — 结果说明",
        "=" * 40,
        f"模式: {mode}   数据: {model_name}   时间窗: {t0:.2f}-{t1:.2f} s",
        "",
        "输出文件:",
        "  fig_joint_angles.png   逆运动学关节角（代表关节）",
        "  fig_activations.png    静态优化肌肉激活（10 块代表肌肉）",
        "  opensim_3d.html        OpenSim 模型 3D 动画（骨骼网格+肌肉按激活着色，浏览器打开）",
    ]
    if want_noise:
        lines += [
            "  fig_noise_compare.png  带噪 vs 干净激活对比（虚线=干净参考）",
            "  noise_metrics.csv      各肌肉 RMSE / Pearson r",
            f"    平均激活 RMSE: {noise_metrics.rmse.mean():.3f}" if noise_metrics is not None else "",
        ]
    if want_personal:
        lines += [
            "  fig_personal_compare.png 个性化模型 vs 模板模型激活对比",
            "  personal_model_metrics.csv 两模型解差异与相关",
        ]
    lines += [
        "",
        "科学口径（务必阅读）:",
        "1. 结果为'基线仿真参考解'，非生理真值；官方流程在 SO 前有 RRA 步骤，",
        "   本流水线统一跳过（弱残差驱动器吸收动力学不一致），日志中的约束违例",
        "   提示属预期现象。",
        "2. SO 个别帧的 Ipopt 次优解警告属预期；激活以各肌肉 Fmax 归一化。",
        "3. 噪声对比口径: σ=5mm 高斯 + 3% marker-frame 随机丢点（模拟视觉姿态",
        "   误差，研究项目任务 2 同口径）。",
        "4. 个性化模型为'虚拟受试者'（Fmax×0.65 + 最优肌束长度×0.95 + 3 块肌肉",
        "   起点偏移 5mm），用于演示个体化参数对激活估计的影响。",
        "5. 本功能为纯计算机仿真研究预览，不构成临床测量工具。",
    ]
    if mode == "video":
        lines += [
            "",
            "特别说明（视频闭环预览）:",
            "- marker 由视频 3D 关节中心 + 固定偏移近似生成（全身 60 点或下肢 "
            "19 点，按捆绑模型自动选择），并非真实解剖标记点；",
            "- 体型缩放未个体化（沿用示例模型缩放），关节角与激活仅为趋势预览；",
            "- 无对应地面反作用力，SO 未施加外载荷。",
        ]
    (out_dir / "README.txt").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        print(f"ERROR {e}", flush=True)
        sys.exit(2)
