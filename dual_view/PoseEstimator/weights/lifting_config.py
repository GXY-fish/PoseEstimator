# -*- coding: utf-8 -*-
"""MotionBERT (DSTFormer) 3D lifting 推理配置（自包含，无 _base_ 相对路径依赖）。

来源：mmpose 1.3.2 官方配置
  configs/body_3d_keypoint/motionbert/h36m/
  motionbert_dstformer-ft-243frm_8xb32-120e_h36m.py
本文件只保留推理必需字段（模型结构、解码器、测试管线），不做任何训练相关设置。
权重：motionbert_ft_h36m-d80af323_20230531.pth（H36M，MPJPE 26.9mm）
"""

default_scope = "mmpose"

model = dict(
    type="PoseLifter",
    backbone=dict(
        type="DSTFormer",
        in_channels=3,
        feat_size=512,
        depth=5,
        num_heads=8,
        mlp_ratio=2,
        seq_len=243,
        att_fuse=True,
    ),
    head=dict(
        type="MotionRegressionHead",
        in_channels=512,
        out_channels=3,
        embedding_size=512,
        loss=dict(type="MPJPEVelocityJointLoss"),
        decoder=dict(
            type="MotionBERTLabel",
            num_keypoints=17,
            concat_vis=True,
            rootrel=True),
    ),
    # 官方配置默认开启水平翻转 TTA（推理耗时约 2 倍，精度更稳）
    test_cfg=dict(flip_test=True),
)

# 3D 模块不使用该 dataloader（自行构造 243 帧窗口），
# 保留 pipeline 定义便于对照官方 inference_pose_lifter_model 的行为。
test_dataloader = dict(
    dataset=dict(
        type="Human36mDataset",
        seq_len=1,
        seq_step=1,
        multiple_target=243,
        test_mode=True,
        pipeline=[
            dict(
                type="GenerateTarget",
                encoder=dict(
                    type="MotionBERTLabel",
                    num_keypoints=17,
                    concat_vis=True,
                    rootrel=True)),
            dict(
                type="PackPoseInputs",
                meta_keys=("id", "category_id", "target_img_path",
                           "flip_indices", "factor", "camera_param")),
        ],
    ))
