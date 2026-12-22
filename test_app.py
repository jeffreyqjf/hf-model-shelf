import tempfile, unittest, hashlib
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import patch
import app

class FakeHub:
    def __init__(self):
        self.sha='a'*40
        self.files={}
        self.commits=0

    def model_info(self,*args,**kwargs):
        return Obj(sha=self.sha,private=True,siblings=list(self.files.values()))

    def create_commit(self,operations,parent_commit,**kwargs):
        assert parent_commit==self.sha
        self.commits+=1
        for op in operations:
            d=op.path_in_repo
            b=Path(op.path_or_fileobj).read_bytes()
            self.files[d]=Obj(rfilename=d,size=len(b),
                lfs=Obj(sha256=hashlib.sha256(b).hexdigest()) if d.endswith('.safetensors') else None,
                blob_id=hashlib.sha1(f'blob {len(b)}\0'.encode()+b).hexdigest())
        self.sha='b'*40
        return Obj(oid=self.sha)

class UploadTest(unittest.TestCase):
    def test_live_does_not_apply_remote_to_plan(self):
        api=FakeHub()
        api.whoami=lambda:dict(name="owner")
        api.list_models=lambda author:iter([Obj(id="owner/real")])
        current={"version":3,"repos":{"owner/local":{}}}
        with tempfile.TemporaryDirectory() as td,patch.multiple(app,DATA=Path(td),plan=current,remote={},report={"results":{}},job={}):
            app.sync_all(api,live_only=True)
            state=app.dispatch("/state",{})
            self.assertEqual(state["report"]["found"],["owner/real"])
            self.assertEqual(list(state["remote"]),["owner/real"])
            self.assertEqual(state["plan"],{"version":3,"repos":{"owner/local":{}}})
            self.assertFalse((Path(td)/"plan.json").exists())
            api.whoami=lambda:1/0
            app.sync_all(api,live_only=True)
            self.assertTrue(app.report["error"])
            self.assertIn("owner/real",app.remote)

    def test_recycle_and_remove(self):
        with tempfile.TemporaryDirectory() as td,patch.multiple(app,DATA=Path(td),plan={"version":3,"repos":{"a/b":{},"a/c":{}}}):
            key=app.snapshot("test",app.plan["repos"])
            app.move_drafts([key])
            self.assertFalse(app.list_drafts())
            app.move_drafts([key],True)
            self.assertEqual(app.read_draft(key)["name"],"test")
            with self.assertRaises(ValueError):app.move_drafts(["../plan"])
            app.remove_local(["a/c"])
            self.assertEqual(app.plan["repos"],{"a/b":{}})
            self.assertEqual(len(app.list_drafts()),2)

    def test_remote_delete_checks(self):
        from unittest.mock import Mock
        repo="owner/test"
        api=Mock()
        api.whoami.return_value={"name":"owner"}
        info=Obj(created_at="created",id=repo,sha="new")
        api.model_info.return_value=info
        opts={"confirm":repo,"sha":"old","permanent":True}
        with tempfile.TemporaryDirectory() as td,patch.multiple(app,DATA=Path(td),plan={"repos":{repo:{}}},remote={repo:{}},report={"results":{}}):
            with self.assertRaises(ValueError):app.perform("delete-remote",repo,opts,api)
            app.save("created.json",{repo:"created"})
            with self.assertRaises(ValueError):app.perform("delete-remote",repo,opts,api)
            opts["sha"]="new"
            with self.assertRaises(ValueError):app.perform("delete-remote",repo,{**opts,"confirm":"wrong"},api)
            api.delete_repo.assert_not_called()
            app.perform("delete-remote",repo,opts,api)
            api.delete_repo.assert_called_once_with(repo_id=repo,repo_type="model",missing_ok=False)
            self.assertNotIn(repo,app.remote)
            self.assertIn(repo,app.plan["repos"])

    def test_drafts(self):
        with tempfile.TemporaryDirectory() as td,patch.multiple(app,DATA=Path(td),files={"a.pt":{},"b.pt":{}},
                job={"busy":False},plan={"version":0,"repos":{"owner/current":{"a.pt":"a.pt"}}}):
            old=app.plan["repos"]
            extra={"owner/new":{"b.pt":"b.pt"}}
            key=app.dispatch("/snapshot",dict(version=0,name="test",repos=extra))["id"]
            self.assertEqual(app.read_draft(key)["repos"],extra)
            self.assertEqual(app.plan["repos"],old)
            with self.assertRaises(ValueError):
                app.combine({"owner/current":{"a.pt":"b.pt"}},"merge")
            with self.assertRaises(ValueError):
                app.combine({"owner/current":{"x.pt":"other.pt"}},"replace")
            app.dispatch("/apply",dict(version=0,mode="merge",repos=extra))
            self.assertEqual(app.plan["repos"],{**old,**extra})
            app.dispatch("/apply",dict(version=1,mode="replace",repos=old))
            self.assertEqual(app.plan["repos"],old)
            self.assertEqual(len(app.list_drafts()),3)

    def test_new_visibility(self):
        from unittest.mock import Mock
        repo="owner/new"
        api=FakeHub()
        api.create_repo=Mock()
        with tempfile.TemporaryDirectory() as td,patch.multiple(app,DATA=Path(td),plan={"repos":{repo:{}}},remote={}):
            app.perform("create",repo,{},api)
            self.assertTrue(api.create_repo.call_args.kwargs["private"])
            with self.assertRaises(ValueError):
                app.perform("create",repo,{"visibility":"public"},api)
            app.perform("create",repo,{"visibility":"public","confirmPublic":True},api)
            self.assertFalse(api.create_repo.call_args.kwargs["private"])
            self.assertEqual(api.create_repo.call_count,2)

    def test_user_folder(self):
        with tempfile.TemporaryDirectory() as td,patch.multiple(app,DATA=Path(td),files={},remote={},cache={},job={"busy":False},warnings=[],
            ROOTS={},plan={"version":0,"repos":{"owner/draft":{}}}):
            root=Path(td).resolve()/"My Models"
            group=root/"text_encoders"/"nested"
            group.mkdir(parents=True)
            weight=group/"demo.gguf"
            for name in ["demo.gguf","demo.metadata.json","unrelated.metadata.json","notes.txt"]:
                (group/name).write_bytes(b"abc")
            app.dispatch("/roots",{"version":0,"path":f'"{root}"'})
            self.assertEqual(app.read("roots.json",{}),{"My Models":str(root)})
            self.assertEqual(len(app.files),3)
            self.assertEqual(app.files[str(weight)]["group"],"text_encoders/nested")
            with self.assertRaises(ValueError):
                app.dispatch("/roots",{"version":1,"path":str(group)})
            app.plan["repos"]["owner/draft"]["test/demo.gguf"]=str(weight)
            self.assertEqual([h["dest"] for h in app.associations("owner/draft")[1]],["test/demo.metadata.json"])
            app.dispatch("/roots",{"version":1,"remove":"My Models"})
            self.assertTrue(weight.is_file())
            self.assertFalse(app.files)
            self.assertEqual(app.status("owner/draft","test/demo.gguf",str(weight)),"缺失")

    def test_account_and_companions(self):
        api=FakeHub()
        api.whoami=lambda:dict(name="owner")
        api.list_models=lambda author:iter([Obj(id=author+"/broken"),Obj(id=author+"/private")])
        original=api.model_info
        def fetch(repo,**kw):
            if repo.endswith("/broken"): raise TimeoutError("offline")
            return original(repo,**kw)
        api.model_info=fetch
        repo="owner/private"
        with tempfile.TemporaryDirectory() as td,patch.multiple(app,DATA=Path(td),files={},remote={},cache={},job={},warnings=[],
            report={"results":{}},ROOTS={"AI Toolkit":Path(td)},plan={"version":0,"repos":{"owner/draft":{}}}):
            group=Path(td)/"trainer"
            group.mkdir()
            for name in ["config.yaml",".job_config.json","a.safetensors","optimizer.pt",".job_pid","log.txt"]:
                (group/name).write_bytes(b"abc")
            for name in ["config.yaml","a.safetensors"]:
                path="character/a/"+name
                api.files[path]=Obj(rfilename=path,size=3,lfs=None,blob_id=hashlib.sha1(b"blob 3\0abc").hexdigest())
            app.sync_all(api)
            self.assertEqual(len(app.files),3)
            self.assertEqual(len(app.plan["repos"]),3)
            self.assertEqual(app.report["results"]["owner/broken"],"offline")
            self.assertTrue(app.remote[repo]["private"])
            matches,hints=app.associations(repo)
            self.assertEqual(len(matches),2)
            self.assertEqual(len(hints),2)
            self.assertEqual(app.plan["repos"][repo],{})
            self.assertEqual(api.commits,0)
            api.whoami=lambda:1/0
            app.sync_all(api)
            self.assertTrue(app.report["error"])
            self.assertEqual(app.associations(repo)[0],matches)
            self.assertIn("owner/draft",app.plan["repos"])

    def test_flow(self):
        api=FakeHub()
        repo='example/repo'
        with tempfile.TemporaryDirectory() as td,patch.multiple(app,DATA=Path(td),files={},remote={},cache={},job={},warnings=[],
            ROOTS={'AI Toolkit':Path(td)},plan={'repos':{repo:{}}}):
            for name in ['config.yaml','model.safetensors','optimizer.pt','log.txt']:
                (Path(td)/name).write_bytes(b'abc')
            app.scan()
            self.assertEqual(len(app.files),2)
            for src in app.files:
                app.plan['repos'][repo]['character/test/'+Path(src).name]=src
            def run(action='upload',**opts):
                return app.perform(action,repo,dict(sha=api.sha,**opts),api)
            run('sync')
            run()
            self.assertEqual(len(api.files),2)
            app.cache.clear()
            run('sync')
            run()
            self.assertEqual(api.commits,1)
            (Path(td)/'model.safetensors').write_bytes(b'xyz')
            app.scan()
            run('sync')
            with self.assertRaises(ValueError):run()
            run(overwrite=True)
            self.assertEqual(api.commits,2)
            with self.assertRaises(ValueError):app.validate({repo:{'../evil.yaml':str(Path(td)/'config.yaml')}})
            with self.assertRaises(ValueError):app.perform('upload',repo,{'sha':'old'},api)
            (Path(td)/'config.yaml').unlink()
            app.scan()
            with self.assertRaises(ValueError):run()

if __name__=='__main__':unittest.main()


