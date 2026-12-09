# -*- coding: utf-8 -*-
"""SO parallel segment worker: opensim + model in its own process."""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, 'C:\\Users\\coxfi\\Desktop\\PoseEstimator\\opensim_env')
import opensim_runner as R

p = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
act = R.run_so(p["model"], p["ik"], p["out"], p["tag"],
               p["t0"], p["t1"], p["grf"])
print("SEG_DONE", act, flush=True)
# OpenSim Python 解释器退出清理可能间歇性挂起（实测 30 分钟+），结果
# 已落盘，直接硬退出；正常 return 会让父进程 p.wait() 永久阻塞
sys.stdout.flush()
os._exit(0)
