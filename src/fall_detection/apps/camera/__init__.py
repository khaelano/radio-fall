"""Live camera fall detector for the thesis live test.

``python -m fall_detection.apps.camera`` scores pose windows of a camera feed
with the pose model exported by ``07_camera_pose`` and logs them in the CSI
detector's ``predictions.jsonl`` format. It needs the ``pose`` and ``cuda``
extras (Ultralytics, PyTorch, OpenCV) and ONNX Runtime.
"""
