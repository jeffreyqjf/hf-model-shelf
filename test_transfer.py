import hashlib
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import patch, Mock
import app
import transfer


class TransferTests(unittest.TestCase):
    def test_sdk_callback_and_single_finalize(self):
        from huggingface_hub import _commit_api
        from huggingface_hub.utils import _xet
        group=Obj(total_bytes=120,total_bytes_completed=100,total_transfer_bytes=40,
                  total_transfer_bytes_completed=35,total_transfer_bytes_completion_rate=12,
                  total_bytes_completion_rate=80)
        item=Obj(item_name="weights.bin",bytes_completed=100,total_bytes=120)
        metrics=Obj(total_bytes=120,new_bytes=40,deduped_bytes=80,total_bytes_uploaded=36)
        m=transfer.Transfer("demo/models")
        m.update(total=120,count=1)
        session=Mock()
        commit=Mock()
        sha=hashlib.sha256(b"a"*120).hexdigest()
        commit.start_upload_file.return_value.result.return_value.xet_info.sha256=sha
        commit.wait_to_finish.return_value=Obj(dedup_metrics=metrics)
        def create(**kwargs):
            kwargs["progress_callback"](group,{1:item})
            return commit
        session.new_upload_commit.side_effect=create
        with tempfile.TemporaryDirectory() as tmp,patch.object(_xet,"get_xet_session",return_value=session) as factory,patch("huggingface_hub.utils.are_progress_bars_disabled",return_value=True):
            src=Path(tmp)/"weights.bin"
            src.write_bytes(b"a"*120)
            op=app.hf.CommitOperationAdd(path_in_repo=src.name,path_or_fileobj=str(src))
            self.assertFalse(op.upload_info.is_hashed)
            with transfer.observe(m):
                _commit_api._upload_xet_files(additions=[op],repo_type="model",repo_id="demo/models",headers={})
            self.assertIs(_xet.get_xet_session,factory)
            self.assertEqual(op.upload_info.sha256.hex(),sha)
            commit.wait_to_finish.assert_called_once()
            self.assertEqual(m.snapshot()["active"],[("weights.bin",100,120)])
            self.assertEqual(m.snapshot()["dedup"],80)
            self.assertEqual(m.snapshot()["transferred"],36)
            self.assertEqual(m.snapshot()["rate"],12)

    def test_abort(self):
        session=Mock()
        with self.assertRaises(ValueError):
            with transfer.SessionView(session,transfer.Transfer("demo/test")).new_upload_commit():
                raise ValueError("simulated")
        session.new_upload_commit.return_value.abort.assert_called_once()
        session.new_upload_commit.return_value.wait_to_finish.assert_not_called()

    def test_cache_and_copy(self):
        repo="demo/models"
        with tempfile.TemporaryDirectory() as tmp,patch.multiple(app,DATA=Path(tmp),cache={},files={},warnings=[],job={},
            ROOTS={"ComfyUI":Path(tmp)},remote={},plan={"repos":{repo:{}}}):
            path=Path(tmp)/"source.safetensors"
            src=str(path)
            path.write_bytes(b"test")
            app.scan()
            app.digest(src,"sha256")
            sha=app.cache[src]["sha256"]
            m=transfer.Transfer(repo)
            app.remote[repo]=dict(sha="a"*40,tree={"old.safetensors":dict(size=4,algo="sha256",oid=sha)})
            with patch("builtins.open",side_effect=AssertionError("unexpected model read")):
                app.digest(src,"sha256")
                ops=app.prepare_operations(repo,[("new.safetensors",src)],m)
            self.assertIsInstance(ops[0],app.hf.CommitOperationCopy)
            self.assertEqual(ops[0].src_revision,"a"*40)
            self.assertEqual(m.snapshot()["copied"],4)
            app.remote[repo]["tree"].clear()
            ops=app.prepare_operations(repo,[("new.safetensors",src)],m)
            self.assertTrue(ops[0].upload_info.is_hashed)
            self.assertEqual(ops[0].upload_info.sha256.hex(),sha)
            path.write_bytes(b"updated")
            with self.assertRaises(ValueError):app.prepare_operations(repo,[("new.safetensors",src)],m)
            app.scan()
            ops=app.prepare_operations(repo,[("new.safetensors",src)],m)
            self.assertFalse(ops[0].upload_info.is_hashed)
            self.assertEqual(m.snapshot()["cached"],0)
            app.cache_uploaded([("new.safetensors",src)],ops)
            self.assertFalse(ops[0].upload_info.is_hashed)

