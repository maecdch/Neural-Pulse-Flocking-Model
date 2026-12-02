# 深度学习实践 · 两类手势操控鸟群

在课程演示入口中，摄像头画面由本机 YOLO11n 检测器处理。张掌（`open`）驱散鸟群，握拳（`fist`）产生漩涡。把手移出画面，或没有检出指定手势时，鸟群恢复自由飞行。演示显示检测框、类别和置信度，只需要摄像头权限。

## 准备数据并重复实验

在仓库根目录运行以下 PowerShell 命令。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r course/requirements.txt
.\.venv\Scripts\python.exe course/prepare_data.py
.\.venv\Scripts\python.exe course/detect.py train
.\.venv\Scripts\python.exe course/detect.py evaluate
```

`prepare_data.py` 将 [HaGRID 子集的图片](https://huggingface.co/datasets/ntsrigaud/hagrid-subset) 和 [HaGRID 原始框标注](https://github.com/hukenovs/hagrid) 按图片 ID 匹配。保留原始受试者划分，将归一化左上角坐标转成 YOLO 的归一化中心坐标。张掌用 `palm`，握拳用 `fist`，食指手势 `one` 用作背景负样本。

| 集合 | 张掌来源图片 | 握拳来源图片 | 负样本 | 合计 |
| --- | ---: | ---: | ---: | ---: |
| 训练 | 80 | 80 | 20 | 180 |
| 验证 | 20 | 20 | 10 | 50 |
| 测试 | 25 | 25 | 15 | 65 |

训练从 [Ultralytics YOLO11n](https://docs.ultralytics.com/models/yolo11/) 预训练权重开始，默认 CPU、320 像素、12 轮、批大小 8、随机种子 42，冻结骨干网络的前 10 层。最佳模型保存在 `course/runs/gesture-yolo/weights/best.pt`。

评估对同一批留出测试图片推理一次，分别筛选置信度至少为 0.25 和 0.50 的结果。同类预测框与标注框的一对一 IoU 达到 0.50 时为正确检出，剩余预测框计误检，剩余标注框计漏检。结果写入 `course/runs/threshold-comparison.csv`。

## 运行摄像头演示

```powershell
npm.cmd install
npm.cmd run build
.\.venv\Scripts\python.exe course/detect.py serve
```

打开 [课程演示](http://127.0.0.1:8765/?course=1)，点击「启动摄像头」。将张开的手掌正对镜头，保持约一秒，再握拳，最后移开手，依次展示检测框、鸟群散开、漩涡与自由飞行。实时画面仅发送到本机推理服务，服务不会保存摄像头帧。

课程版新增了样本转换、阈值评估、本地推理以及界面接入，复用本仓库的 `Murmuration` 鸟群模拟。默认首页保留原项目体验。课程项目引用 HaGRID 数据及其标注、Ultralytics 训练库与 YOLO11n 预训练权重。
