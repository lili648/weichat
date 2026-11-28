"""ResNet-18，ImageNet 预训练权重，最后一层换成 20 类。"""

import torch.nn as nn
from torchvision.models import ResNet18_Weights, resnet18 #把模型引入项目


def build_model(num_classes, pretrained=True):  # 训练时默认 True；推理时由 app/infer.py 传入 False，避免联网下载
    model = resnet18(weights=ResNet18_Weights.IMAGENET1K_V1 if pretrained else None)
    model.fc = nn.Linear(model.fc.in_features, num_classes)
    return model
