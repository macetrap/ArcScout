# Model provenance and rebuild instructions

The app runs locally with the supplied ONNX graphs. It does not need PyTorch, the original checkpoints, or a Hugging Face account. The separate **ArcScout-Model-Sources.zip** contains the original checkpoints, model cards, licenses, hashes and conversion scripts. The main distribution includes the application source and the same conversion scripts.

| Role | Source | Files |
| --- | --- | --- |
| Primary FUEL detector | [Team 9550, 2026 game piece](https://huggingface.co/frc9550/2026-game-piece/tree/da2f9c9b3fad702c4b6579a5a4d5d4d4f3fddf42) | fuel.pt, fuel.onnx and fuel-half.onnx |
| Second opinion for paused-frame FUEL preview | [TeamParadox, fuel detector](https://huggingface.co/TeamParadox/parallax-fuel-detector/blob/32ee8e042c815e3b1d1ea3ae1b939a904c89ccbf/fuel_yolo26s.pt) | fuel-detector-fuel_yolo26s.pt and fuel-detector-960-half.onnx |
| Blue and red bumper proposals | [TeamParadox, det v5](https://huggingface.co/TeamParadox/parallax-det-v5/blob/1f3c9fe3961494b9741ba7ba506f91847fcadb9e/det_v5_main_yolo26l.pt) | det-v5-det_v5_main_yolo26l.pt and det-v5-960-half.onnx |
| Optional number suggestion | [TeamParadox, team number reader](https://huggingface.co/TeamParadox/parallax-team-number-reader/blob/aa7424e81be2b4ed326bc491d90e9873e39c0dd5/s1_digits.pt) | team-number-reader-s1_digits.pt and digits-half.onnx |
| Camera alignment when tags are missing or clustered | [TeamParadox, field keypoints 2026](https://huggingface.co/TeamParadox/parallax-field-keypoints-2026/blob/1727be9eb2f35bdcbfa175b0193beabd356a1c82/field_keypoints_2026.pt) | field_keypoints_2026.pt and landmarks-half.onnx |

Team 9550 identifies the primary weights as Apache 2.0. The license is in LICENSE-9550.txt. TeamParadox identifies the four Parallax models as AGPL-3.0. Their model cards and AGPL-3.0.txt are included. Keep attribution and the corresponding sources with any redistribution. The supplied conversion scripts change the format and precision for local inference. They do not retrain the models. Third-party training metrics do not represent ArcScout's accuracy.

The 55 landmark indices, network architecture and image normalization follow Team 2102's [Parallax field detector](https://github.com/Paradox2102/frc-vision-scorer/blob/a0a9962e94df67afa2b5b34543f7ca137e085553/web/students/field_keypoints.py) and [field point definitions](https://github.com/Paradox2102/frc-vision-scorer/blob/a0a9962e94df67afa2b5b34543f7ca137e085553/web/field/keypoints_2026.py). ArcScout provides a standalone inference exporter, local ONNX runtime integration, and a robust camera fit using the selected WPILib layout.

## Reproduce the conversions

Extract the companion source archive to an empty directory. Work in its ModelSources folder. Use a separate Python environment with compatible PyTorch and ONNX export tools. The conversion environment included torch 2.15.0, ultralytics 8.4.203, onnx 1.23.2 and onnxruntime 1.31.1. Only use checkpoints from the named project revisions. SHA256SUMS records the files shipped with this build. A different ONNX export toolchain can change graph bytes.

    python export_detectors.py
    python export_digits.py
    python export_landmarks.py
    python half.py fuel fuel-detector-960 det-v5-960 digits landmarks

The detectors export YOLO26 raw boxes at 640 × 384 for Team 9550 and 960 × 544 for Parallax. The number reader exports the PARSeq encoder and decoder at 128 × 32 with six candidate sequences. The landmark network uses 1024 × 512 and emits normalized coordinates, visibility and peak confidence. The precision converter retains the input and output types. Copy fuel.onnx into the app root and the five *-half.onnx files into models. The CPU path uses the full-precision primary graph.

The optional Windows accelerator is the [ONNX Runtime DirectML 1.24.4 CPython 3.14 x64 distribution](https://pypi.org/project/onnxruntime-directml/1.24.4/). The original package notices are in .directml-cpython-314/onnxruntime in the Windows build. Other Python versions use their installed ONNX Runtime. No video or team data is sent to these projects.

