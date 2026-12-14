//! Linux serial ownership shared by native headless consumers.
use crate::framing::{Decoder, Frame, encode};
use std::{
    fs::{File, OpenOptions},
    io::{self, Read, Write},
    os::fd::AsRawFd,
    path::Path,
    sync::{
        Arc,
        atomic::{AtomicBool, AtomicU64, Ordering},
        mpsc::{self, Receiver, RecvTimeoutError, SyncSender},
    },
    thread::{self, JoinHandle},
    time::{Duration, Instant},
};

/// Port reads held while the consumer is busy. Each read is at most 4 KiB, so
/// the backlog is bounded at 64 MiB: minutes of gateway traffic (~290 KiB/s).
const BACKLOG_READS: usize = 16_384;
/// The consumer waits this long for data, matching the port's 200 ms VTIME.
const READ_TIMEOUT: Duration = Duration::from_millis(200);

/// Exclusive serial connection. Timeout-bounded reads retain native framing state.
///
/// A dedicated thread drains the port continuously into a bounded in-memory
/// backlog. The consumer also journals to disk; a write blocked by page-cache
/// writeback (for example while video is recorded) must not stop the port
/// being read. When reads stop, the gateway's USB transmit buffer fills within
/// tens of milliseconds and the gateway faults the reference relay.
pub struct Serial {
    file: File,
    frames: Option<Receiver<io::Result<Vec<Frame>>>>,
    stop: Arc<AtomicBool>,
    reader: Option<JoinHandle<()>>,
    malformed: Arc<AtomicU64>,
    oversized: Arc<AtomicU64>,
}

impl Serial {
    /// Open raw 115200 baud USB serial without changing firmware configuration.
    pub fn open(path: &Path) -> io::Result<Self> {
        let file = OpenOptions::new().read(true).write(true).open(path)?;
        let fd = file.as_raw_fd();
        // SAFETY: the owned descriptor remains valid, and termios storage is initialized.
        unsafe {
            if libc::ioctl(fd, libc::TIOCEXCL) < 0 {
                return Err(io::Error::last_os_error());
            }
            let mut settings: libc::termios = std::mem::zeroed();
            if libc::tcgetattr(fd, &mut settings) < 0 {
                return Err(io::Error::last_os_error());
            }
            libc::cfmakeraw(&mut settings);
            settings.c_cflag |= libc::CLOCAL | libc::CREAD;
            settings.c_cflag &= !libc::CRTSCTS;
            settings.c_cc[libc::VMIN] = 0;
            settings.c_cc[libc::VTIME] = 2;
            if libc::cfsetispeed(&mut settings, libc::B115200) < 0
                || libc::cfsetospeed(&mut settings, libc::B115200) < 0
                || libc::tcsetattr(fd, libc::TCSANOW, &settings) < 0
            {
                return Err(io::Error::last_os_error());
            }
        }
        let port = file.try_clone()?;
        let (sender, frames) = mpsc::sync_channel(BACKLOG_READS);
        let stop = Arc::new(AtomicBool::new(false));
        let malformed = Arc::new(AtomicU64::new(0));
        let oversized = Arc::new(AtomicU64::new(0));
        let reader = {
            let (stop, malformed, oversized) = (stop.clone(), malformed.clone(), oversized.clone());
            thread::Builder::new()
                .name("radio-serial".into())
                .spawn(move || drain(port, &sender, &stop, &malformed, &oversized))?
        };
        Ok(Self {
            file,
            frames: Some(frames),
            stop,
            reader: Some(reader),
            malformed,
            oversized,
        })
    }

    /// Return the next complete validated frames, waiting at most 200 ms.
    ///
    /// A read error ends the reader; it is returned once, and later reads
    /// report the closed port.
    pub fn read(&mut self) -> io::Result<Vec<Frame>> {
        let Some(frames) = &self.frames else {
            return Err(closed());
        };
        match frames.recv_timeout(READ_TIMEOUT) {
            Ok(result) => result,
            Err(RecvTimeoutError::Timeout) => Ok(Vec::new()),
            Err(RecvTimeoutError::Disconnected) => Err(closed()),
        }
    }

    /// Write one complete CRC-protected control frame or report the I/O failure.
    pub fn write(&mut self, kind: u8, payload: &[u8]) -> io::Result<()> {
        let encoded =
            encode(kind, payload).map_err(|e| io::Error::new(io::ErrorKind::InvalidInput, e))?;
        self.file.write_all(&encoded)
    }

    /// Return cumulative framing health without exposing packet callbacks.
    ///
    /// The reader decodes ahead of the consumer, so a framing error is
    /// reported as soon as it is read, possibly before earlier frames are.
    pub fn framing_errors(&self) -> (u64, u64) {
        (
            self.malformed.load(Ordering::Acquire),
            self.oversized.load(Ordering::Acquire),
        )
    }
}

fn closed() -> io::Error {
    io::Error::new(io::ErrorKind::BrokenPipe, "serial reader stopped")
}

/// Read the port until stopped, an error, or the consumer is gone.
fn drain(
    mut port: File,
    frames: &SyncSender<io::Result<Vec<Frame>>>,
    stop: &AtomicBool,
    malformed: &AtomicU64,
    oversized: &AtomicU64,
) {
    let mut decoder = Decoder::default();
    let mut bytes = [0; 4096];
    while !stop.load(Ordering::Acquire) {
        let started = Instant::now();
        match port.read(&mut bytes) {
            Ok(0) => {
                // VTIME expiry. A hung-up port returns at once: do not spin.
                if started.elapsed() < Duration::from_millis(20) {
                    thread::sleep(Duration::from_millis(20));
                }
            }
            Ok(count) => {
                let decoded = decoder.feed(&bytes[..count]);
                malformed.store(decoder.malformed, Ordering::Release);
                oversized.store(decoder.oversized, Ordering::Release);
                // Blocks only when the backlog is full; dropping the receiver
                // releases it.
                if !decoded.is_empty() && frames.send(Ok(decoded)).is_err() {
                    return;
                }
            }
            Err(error) if error.kind() == io::ErrorKind::Interrupted => {}
            Err(error) => {
                let _ = frames.send(Err(error));
                return;
            }
        }
    }
}

impl Drop for Serial {
    fn drop(&mut self) {
        // Stop the reader before releasing exclusivity: a reader outliving this
        // connection would take bytes meant for the next one.
        self.stop.store(true, Ordering::Release);
        drop(self.frames.take());
        if let Some(reader) = self.reader.take() {
            let _ = reader.join();
        }
        // SAFETY: the descriptor is still owned and valid during drop.
        unsafe {
            libc::ioctl(self.file.as_raw_fd(), libc::TIOCNXCL);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::ffi::CStr;

    /// A pseudo-terminal pair: the master plays the gateway.
    fn pty() -> (File, std::path::PathBuf) {
        // SAFETY: openpty initializes both descriptors on success; ptsname_r
        // writes a NUL-terminated name within the buffer.
        unsafe {
            let (mut master, mut slave) = (0, 0);
            assert_eq!(
                libc::openpty(
                    &mut master,
                    &mut slave,
                    std::ptr::null_mut(),
                    std::ptr::null(),
                    std::ptr::null()
                ),
                0
            );
            let mut name = [0 as libc::c_char; 128];
            assert_eq!(libc::ptsname_r(master, name.as_mut_ptr(), name.len()), 0);
            libc::close(slave);
            let path = CStr::from_ptr(name.as_ptr()).to_str().unwrap().into();
            (std::os::fd::FromRawFd::from_raw_fd(master), path)
        }
    }

    #[test]
    fn the_port_is_drained_while_the_consumer_is_busy() {
        let (mut gateway, path) = pty();
        let mut serial = Serial::open(&path).unwrap();
        // About 4 MB: far beyond what the kernel buffers for an unread tty.
        let payload = vec![0x5a; 1400];
        let frame = encode(23, &payload).unwrap();
        let count = 3000usize;
        let (done, finished) = mpsc::channel();
        thread::spawn(move || {
            for _ in 0..count {
                gateway.write_all(&frame).unwrap();
            }
            done.send(gateway).unwrap();
        });
        // The consumer is "blocked on disk" until the gateway has sent it all.
        let _gateway = finished
            .recv_timeout(Duration::from_secs(10))
            .expect("the gateway's writes blocked: the port was not drained");
        let mut received = 0;
        while received < count {
            let frames = serial.read().unwrap();
            assert!(!frames.is_empty(), "frames lost after {received}");
            for frame in frames {
                assert_eq!((frame.kind, frame.data.as_slice()), (23, payload.as_slice()));
                received += 1;
            }
        }
        assert_eq!(serial.framing_errors(), (0, 0));
        assert!(serial.read().unwrap().is_empty());
    }

    #[test]
    fn closing_stops_the_reader_and_releases_the_port() {
        let (_gateway, path) = pty();
        let serial = Serial::open(&path).unwrap();
        let started = Instant::now();
        drop(serial);
        assert!(started.elapsed() < Duration::from_secs(1));
        drop(Serial::open(&path).unwrap());
    }
}
