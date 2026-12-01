"""Camera comparison: video frames and body poses of recorded attempts.

``video`` selects decoded frames of a recorded session by host monotonic time,
the clock of the CSI windows, for both the per-attempt clips of migrated
sessions and the continuous segments of newer ones. ``poses`` turns pose
estimator results into one table row per detected person. Person selection,
features, labels, models and evaluation live in
``notebooks/latest/07_camera_pose.ipynb``.
"""
