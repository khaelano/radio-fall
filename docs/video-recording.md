# Synchronized collection video

Video is optional. In **New session**, enable **Record synchronized video** and
choose a V4L2 capture device. `csi-sessions --new --camera /dev/video1` prefills
that setting. A resumed session uses its recorded camera configuration. Use
**Continue without camera** if the device cannot recover. The console shows
camera health and a preview when frames arrive.

## DroidCam over USB

On Linux the collector opens the local V4L2 webcam created by the DroidCam
client. Connect the phone by USB, start the phone app, and select USB in the
DroidCam desktop client. Android USB mode requires USB debugging and an
authorized ADB connection; the Linux client uses a V4L2 loopback driver to
provide the webcam. Follow the [official Linux instructions](https://www.dev47apps.com/droidcam/linux/)
for the appropriate app/client version and driver setup.

Select the DroidCam device explicitly, for example `/dev/video2`. Device
numbers can change, so verify its identity in the client or with
`v4l2-ctl --list-devices` if that utility is installed. The collector does not
choose the integrated webcam automatically or manage the phone's USB link.
A V4L2 device alone does not prove whether the upstream client uses USB or Wi-Fi.

Install the optional recording dependency:

```sh
uv sync --extra radio
```

In **New session**, enable **Record synchronized video**, enter the capture
node and choose the width, height and frame rate. To prefill a phone camera
with an active 720p producer, use:

```sh
uv run --no-sync csi-sessions --new --camera /dev/video10 \
  --video-width 1280 --video-height 720 --video-fps 30
```

The camera connects while the console is open. The console checks that frames
are arriving before starting a trial. The camera reconnects in the background
after a device failure. If it drops during a trial, the review can report the
camera warning and the associated CSI remains available.

## Timing and alignment

A separate PyAV process captures frames and writes H.264 in Matroska segments.
The engine opens the write gate at attempt start. Guided recording closes it
after the review tail, and continuous recording keeps it open while capturing.
Each `video/<NNNN>.frames.csv` row connects a frame index and presentation
timestamp to the host monotonic times immediately before and after camera read.
The completion time is the observation on the capture host. The device's
exposure time and USB delay are unknown.

The Review timeline uses the host observation time to select a frame alongside
CSI capture time. Only the selected archive segment is extracted into the
derived media cache. A clean shutdown drains the final segment event before
releasing the log lock. Format-3 migration preserves older MP4 clips and their
indexes.

On 30 November 2026 the integrated `/dev/video1` camera and four receivers
completed two three-second continuous segments. The sealed archive contained
61 indexed video frames in one closed segment. The `/dev/video10` phone-camera
loopback had no active producer during the check. See the
[verification report](reports/sessions-rewrite-2026-11-30.md).
