"""Lightweight transfer telemetry. No network requests or extra model reads."""
import ctypes
import os
import threading
import time
from contextlib import contextmanager
from importlib.metadata import version, PackageNotFoundError

import huggingface_hub as hf


def read_counter():
    """Windows process I/O includes cached reads and non-disk handles."""
    if os.name != "nt":
        return None
    try:
        counts = (ctypes.c_uint64 * 6)()
        if ctypes.windll.kernel32.GetProcessIoCounters(ctypes.c_void_p(-1), ctypes.byref(counts)):
            return counts[3]
    except (AttributeError, OSError):
        pass
    return None


class Transfer:
    def __init__(self, repo):
        self.lock = threading.RLock()
        self.start = self.last_io = self.changed = time.monotonic()
        self.io = read_counter()
        self.end = None
        self.items = {}
        self.stats = dict(repo=repo, phase="核对远端", total=0, count=0, cached=0,
                          reused=0, copied=0, done=0, completed=0, skipped=0,
                          sent=None, rate=None, processed=None, readRate=None)

    def update(self, **values):
        with self.lock:
            self.stats.update(values)
            self.changed = time.monotonic()

    def progress(self, group, items):
        with self.lock:
            for key, item in items.items():
                self.items[str(key)] = (os.path.basename(item.item_name), int(item.bytes_completed),
                                        int(item.total_bytes))
            done = int(group.total_bytes_completed)
            sent = int(group.total_transfer_bytes_completed)
            shard = getattr(group, "shard", None)
            phase = "分块与去重"
            if sent or group.total_transfer_bytes:
                phase = "去重与传输"
            if shard and shard.total_shards and done >= group.total_bytes:
                phase = "校验分块"
            if (done, sent, phase) != (self.stats["done"]-self.stats["copied"], self.stats["sent"], self.stats["phase"]):
                self.changed = time.monotonic()
            self.stats.update(phase=phase, done=done+self.stats["copied"], sent=sent,
                              completed=self.stats["reused"]+sum(d >= n for _,d,n in self.items.values()),
                              rate=int(group.total_transfer_bytes_completion_rate or 0),
                              processed=int(group.total_bytes_completion_rate or 0))

    def metrics(self, result):
        m = result.dedup_metrics
        self.update(new=int(m.new_bytes), dedup=int(m.deduped_bytes), measured=int(m.total_bytes),
                    transferred=int(m.total_bytes_uploaded))

    def finish(self, phase):
        with self.lock:
            self.end = time.monotonic()
            self.stats.update(phase=phase, rate=None, processed=None, readRate=None, current=None)
            if phase=="完成":
                self.stats.update(done=self.stats["total"],completed=self.stats["count"])

    def snapshot(self):
        with self.lock:
            now = self.end or time.monotonic()
            if not self.end and now-self.last_io >= .5:
                value = read_counter()
                if value is not None and self.io is not None:
                    self.stats["readRate"] = max(0,int((value-self.io)/(now-self.last_io)))
                self.io,self.last_io = value,now
            active = [x for x in self.items.values() if x[1]<x[2]]
            return dict(self.stats, elapsed=int(now-self.start),idle=int(now-self.changed),
                        active=active[:4] if not self.end else [],finished=self.end is not None)


class SessionView:
    """Observe the SDK's upload session, retaining its auth, operations and callbacks."""
    def __init__(self, session, monitor):
        self.session = session
        self.monitor = monitor

    def __getattr__(self, key):
        return getattr(self.session, key)

    @contextmanager
    def new_upload_commit(self, *args, **kwargs):
        original = kwargs.get("progress_callback")
        def progress(group, items):
            try:
                self.monitor.progress(group, items)
            except Exception:
                pass  # Optional metrics must not interrupt an upload.
            if original:
                original(group, items)
        kwargs["progress_callback"] = progress
        commit = self.session.new_upload_commit(*args, **kwargs)
        # hf_xet 1.8 exposes the dedup report only via explicit finalization.
        # Do not also invoke __exit__, which would finalize the same batch twice.
        try:
            yield commit
            result = commit.wait_to_finish()
        except BaseException:
            try:
                commit.abort()
            except Exception:
                pass
            raise
        try:
            self.monitor.metrics(result)
        except Exception:
            pass


@contextmanager
def observe(monitor):
    # The Hub SDK does not expose a create_commit progress argument. Adapt
    # the tested versions only, on this worker thread, for the upload duration.
    try:
        from huggingface_hub.utils import _xet
        compatible = (hf.__version__.startswith("2.6.") and version("hf-xet").startswith("1.8."))
        original = _xet.get_xet_session
    except (ImportError, AttributeError, PackageNotFoundError):
        compatible = False
    if not compatible:
        yield
        return
    owner = threading.get_ident()
    def factory():
        session = original()
        return SessionView(session, monitor) if threading.get_ident()==owner else session
    _xet.get_xet_session = factory
    try:
        yield
    finally:
        _xet.get_xet_session = original


class UploadApi(hf.HfApi):
    monitor = None
    before_commit = None

    def preupload_lfs_files(self, *args, **kwargs):
        if self.monitor is None:
            return super().preupload_lfs_files(*args, **kwargs)
        with observe(self.monitor):
            result = super().preupload_lfs_files(*args, **kwargs)
        self.monitor.update(phase="提交仓库", rate=None, processed=None)
        if self.before_commit:
            self.before_commit()
        return result

