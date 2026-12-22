import hashlib, json, os, re, threading, webbrowser, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from datetime import datetime
import huggingface_hub as hf
from transfer import Transfer, UploadApi
from families import placement
from huggingface_hub.utils import validate_repo_id

BASE = Path(__file__).resolve().parent
DATA = BASE / ".local"
DATA.mkdir(exist_ok=True)
PORT = 7868
ROOTS = {"AI Toolkit": Path(r"G:\ai-toolkit\output"), "ComfyUI": Path(r"G:\ComfyUI\models")}
BUILTINS = frozenset(ROOTS)
EXT = {".safetensors",".gguf",".pt",".pth",".bin",".ckpt",".onnx",".sft",".pt2"}
lock = threading.RLock()
job = {"busy":False, "message":"", "action":""}
monitor = None

def job_state():
    return dict(job,transfer=monitor.snapshot() if monitor else None)
AUX = {name:label for label,names in [
    ("训练配置 · 推荐",("config.yaml","config.yml","config.json","training_config.json","training_args.json","config.toml")),
    ("训练说明 · 推荐",("readme.md","trigger_words.txt","trigger.txt")),
    ("可选备份",(".job_config.json","metadata.json","dataset.toml","dataset_config.toml"))]
    for name in names}

def read(name, default):
    path = DATA / name
    return json.loads(path.read_text("utf8")) if path.exists() else default

def save(name, obj):
    tmp = DATA / (name+".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2),"utf8")
    tmp.replace(DATA / name)

ROOTS.update({key:Path(value) for key,value in read("roots.json",{"MinimaxModel":r"D:\MinimaxModel"}).items()})
plan = read("plan.json", {"version":0,"repos":{"jeffreying/krea2-lora":{}}})
remote = read("remote.json", {})
cache = read("hash.json", {})
report = read("sync.json", {"owner":"","error":"","results":{}})
files, warnings = {}, []

def scan():
    result, errors = {}, []
    for label, root in ROOTS.items():
        if not root.is_dir():
            errors.append(f"目录不可用 {root}")
            continue
        for directory, dirs, names in os.walk(root,onerror=lambda e:errors.append(str(e))):
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and not os.path.isjunction(Path(directory)/d) and
                             (label!="AI Toolkit" or d.lower() not in ("logs","samples","optimizer","optimizer_state")))
            folder = Path(directory)
            for name in sorted(names):
                p = folder / name
                aux = AUX.get(name.lower()) if label=="AI Toolkit" else None
                if label!="AI Toolkit" and name.lower().endswith(".metadata.json") and not name.startswith("."):
                    aux="可选元数据"
                cfg = bool(aux)
                if not cfg and name.startswith((".","optimizer","scheduler","training_state")): continue
                if not cfg and p.suffix.lower() not in (EXT if label!="AI Toolkit" else {".safetensors",".sft"}): continue
                try:
                    if not p.resolve().is_relative_to(root.resolve()) or not p.is_file(): continue
                    st = p.stat()
                    result[str(p)] = dict(source=label, group=folder.relative_to(root).as_posix(), name=name,
                        size=st.st_size, stamp=f"{st.st_size}/{st.st_mtime_ns}/{st.st_ctime_ns}", cfg=cfg,aux=aux)
                except OSError as exc:
                    errors.append(str(exc))
    files.clear()
    files.update(result)
    warnings[:] = errors
    for repo in plan["repos"]:
        verify_extras(repo)

def check(yes, msg):
    if not yes: raise ValueError(msg)

def change_root(data):
    updated=ROOTS.copy()
    if "remove" in data:
        label=data["remove"]
        check(label in updated and label not in BUILTINS,"不能移除此目录")
        del updated[label]
    else:
        path=Path(data.get("path","").strip().strip('"'))
        check(path.is_absolute() and not str(path).startswith("\\\\"),"请填写本机文件夹绝对路径")
        path=path.resolve()
        check(path.is_dir() and path.parent!=path,"目录不存在或选择了整个磁盘")
        for other in updated.values():
            base=other.resolve()
            check(not (base.is_relative_to(path) or path.is_relative_to(base)),f"目录与已有来源重叠 · {base}")
        label=path.name
        n=2
        while label in updated:
            label=f"{path.name} ({n})"
            n+=1
        updated[label]=path
    save("roots.json",{k:str(v) for k,v in updated.items() if k not in BUILTINS})
    ROOTS.clear()
    ROOTS.update(updated)
    return label

def validate(repos):
    check(isinstance(repos,dict) and repos,"至少保留一个仓库")
    for repo, entries in repos.items():
        validate_repo_id(repo)
        check(repo.count("/")==1 and isinstance(entries,dict),"请输入 用户名/仓库名")
        for dest, src in entries.items():
            check(isinstance(src,str) and isinstance(dest,str),"文件映射格式错误")
            parts = dest.split("/")
            check(len(dest)<=900 and all(s.strip()==s and s and s not in (".","..") and not s.lower().startswith(".git")
                and not re.search(r'[\\:*?"<>|\x00-\x1f]',s) for s in parts),f"无效路径 {dest}")
            check(all("/".join(parts[:i]) not in entries for i in range(1,len(parts))),"文件与目录重名")
            check(src in files or src in plan["repos"].get(repo,{}).values(),"文件不在扫描范围")
            check(Path(src).suffix.lower()==Path(dest).suffix.lower(),"请保留文件扩展名")

def snapshot(name,repos):
    check(isinstance(name,str) and 0<len(name.strip())<=100,"草稿名称应在 1 到 100 字之间")
    draft={"format":"model-shelf/1","name":name.strip(),"time":datetime.now().strftime("%Y-%m-%d %H:%M:%S"),"repos":repos}
    (DATA/"drafts").mkdir(exist_ok=True)
    key=uuid.uuid4().hex
    save("drafts/"+key+".json",draft)
    return key

def read_draft(key):
    check(isinstance(key,str) and re.fullmatch("[0-9a-f]{32}",key),"草稿编号无效")
    obj=read("drafts/"+key+".json",None)
    check(obj and obj.get("format")=="model-shelf/1","无法读取草稿")
    return obj

def list_drafts():
    result=[]
    for f in (DATA/"drafts").glob("*.json"):
        try:
            obj=read_draft(f.stem)
            result.append(dict(id=f.stem,name=obj["name"],time=obj["time"],count=sum(map(len,obj["repos"].values()))))
        except (ValueError,TypeError,KeyError,OSError,AttributeError): continue
    return sorted(result,key=lambda x:x["time"],reverse=True)

def move_drafts(keys,restore=False):
    check(isinstance(keys,list) and keys and all(isinstance(k,str) and re.fullmatch('[a-f0-9]{32}',k) for k in keys),"草稿编号无效")
    src,dst=DATA/"drafts",DATA/"draft-trash"
    if restore: src,dst=dst,src
    dst.mkdir(exist_ok=True)
    pairs=[(src/(k+".json"),dst/(k+".json")) for k in set(keys)]
    check(all(a.is_file() and not b.exists() for a,b in pairs),"草稿已变化，请重新打开")
    for a,b in pairs:a.rename(b)

def remove_local(repos):
    check(isinstance(repos,list) and repos and all(r in plan["repos"] for r in repos),"请选择仓库")
    remaining={r:m for r,m in plan["repos"].items() if r not in repos}
    check(remaining,"至少保留一个本地仓库")
    snapshot("移除仓库前备份",plan["repos"])
    updated=dict(version=plan["version"]+1,repos=remaining)
    save("plan.json",updated)
    plan.update(updated)

def combine(repos,mode):
    check(mode in ("merge","replace"),"请选择合并或替换")
    validate(repos)
    if mode=="replace": return repos
    merged={r:m.copy() for r,m in plan["repos"].items()}
    for r,m in repos.items():
        current=merged.setdefault(r,{})
        for dest,src in m.items():
            check(dest not in current or current[dest]==src,f"目标冲突，未合并 · {r}/{dest}")
            current[dest]=src
    validate(merged)
    return merged

def ensure_file(src):
    check(src in files, "本地缺失 "+src)
    st = Path(src).stat()
    check(files[src]["stamp"]==f"{st.st_size}/{st.st_mtime_ns}/{st.st_ctime_ns}" and
          Path(src).resolve().is_relative_to(ROOTS[files[src]["source"]].resolve()),"文件已变化，请重新扫描 "+src)
    check(st.st_size>0,"空文件 "+src)

def status(repo,dest,src):
    if src not in files: return "缺失"
    if repo not in remote: return "未核对"
    tree = remote[repo]["tree"]
    if dest not in tree: return "待上传"
    obj = tree[dest]
    if obj["size"]!=files[src]["size"]: return "差异"
    info = cache.get(src,{})
    if info.get("stamp")!=files[src]["stamp"] or not obj["oid"]: return "待校验"
    return "已上传" if info.get(obj["algo"])==obj["oid"] else "差异"

def digest(src,algo):
    ensure_file(src)
    previous=cache.get(src,{})
    if previous.get("stamp")==files[src]["stamp"] and previous.get(algo):return
    h = hashlib.new(algo)
    tracking=monitor if job.get("action")=="upload" else None
    if tracking:tracking.update(phase="计算哈希",current=(Path(src).name,0,files[src]["size"]))
    if algo=="sha1": h.update(f"blob {files[src]['size']}\0".encode())
    with open(src,"rb") as f:
        while chunk:=f.read(8*1024*1024):
            h.update(chunk)
            if tracking:tracking.update(current=(Path(src).name,f.tell(),files[src]["size"]))
    if tracking:tracking.update(current=None)
    ensure_file(src)
    with lock:
        if cache.get(src,{}).get("stamp")!=files[src]["stamp"]:
            cache[src]={"stamp":files[src]["stamp"]}
        cache[src][algo]=h.hexdigest()
        save("hash.json",cache)

def fetch(api,repo):
    info = api.model_info(repo,revision="main",files_metadata=True,timeout=20)
    check(info.sha and info.siblings is not None,"无法确认远端版本")
    tree = {f.rfilename:dict(size=f.size,algo="sha256" if f.lfs else "sha1",
        oid=f.lfs.sha256 if f.lfs else f.blob_id) for f in info.siblings}
    with lock:
        remote[repo]=dict(tree=tree, private=info.private, sha=info.sha,created=str(getattr(info,"created_at",None) or ""),
                          time=datetime.now().strftime("%m-%d %H:%M"))
        save("remote.json",remote)

def prepare_operations(repo,todo,tracking):
    tree=remote[repo]["tree"]
    sources={(v["size"],v["oid"]):d for d,v in tree.items()
             if v["algo"]=="sha256" and v["oid"]}
    ops=[]
    copied=reused=cached=0
    tracking.update(phase="准备文件",total=sum(files[s]["size"] for _,s in todo),count=len(todo))
    for i,(dest,src) in enumerate(todo,1):
        job["message"]=f"准备 {i}/{len(todo)} · {dest}"
        ensure_file(src)
        f=files[src]
        entry=cache.get(src,{})
        sha=entry.get("sha256") if entry.get("stamp")==f["stamp"] else None
        if not isinstance(sha,str) or not re.fullmatch("[a-f0-9]{64}",sha):sha=None
        existing=sources.get((f["size"],sha))
        if existing and existing!=dest:
            # Pin the source to the verified revision, even when it is being replaced.
            op=hf.CommitOperationCopy(src_path_in_repo=existing,path_in_repo=dest,src_revision=remote[repo]["sha"])
            reused+=1
            copied+=f["size"]
        else:
            op=hf.CommitOperationAdd(path_in_repo=dest,path_or_fileobj=src)
            if sha and hasattr(op.upload_info,"is_hashed"):
                op.upload_info.sha256=bytes.fromhex(sha)
                cached+=1
        ops.append(op)
    tracking.update(phase="准备传输",cached=cached,reused=reused,copied=copied,done=copied,completed=reused)
    return ops

def cache_uploaded(todo,ops):
    changed=False
    for (_,src),op in zip(todo,ops):
        ensure_file(src)
        info=getattr(op,"upload_info",None)
        if info is None or not getattr(info,"is_hashed",False):continue
        stamp=files[src]["stamp"]
        digest_hex=info.sha256.hex()
        with lock:
            if cache.get(src,{}).get("stamp")!=stamp:cache[src]={"stamp":stamp}
            if cache[src].get("sha256")!=digest_hex:
                cache[src]["sha256"]=digest_hex
                changed=True
    if changed:save("hash.json",cache)

def perform(action,repo,options,api):
    approved = {d:status(repo,d,s) for d,s in plan["repos"][repo].items()}
    if action=="delete-remote":
        check(options.get("confirm")==repo and options.get("permanent") is True,"请确认完整仓库名")
        created=read("created.json",{})
        check(created.get(repo),"仅支持删除由本工具新建并已登记的仓库")
        check(api.whoami()["name"].casefold()==repo.split("/")[0].casefold(),"当前账号不是仓库所有者")
        info=api.model_info(repo,revision="main",timeout=20)
        check(info.id==repo and str(info.created_at)==created[repo] and info.sha and info.sha==options.get("sha"),"仓库身份或内容发生变化，请重新核对")
        api.delete_repo(repo_id=repo,repo_type="model",missing_ok=False)
        with lock:
            remote.pop(repo,None)
            created.pop(repo,None)
            report["results"].pop(repo,None)
            report["found"]=[r for r in report.get("found",[]) if r!=repo]
            save("created.json",created)
            save("remote.json",remote)
            save("sync.json",report)
        return "已删除远端仓库，保留本地计划 · "+repo
    if action=="create":
        visibility=options.get("visibility","private")
        check(visibility in ("private","public"),"仓库可见性无效")
        check(visibility=="private" or options.get("confirmPublic") is True,"请确认公开创建")
        api.create_repo(repo_id=repo,private=visibility=="private",repo_type="model",exist_ok=False)
    fetch(api,repo)
    if action=="create" and remote[repo]["created"]:
        save("created.json",{**read("created.json",{}),repo:remote[repo]["created"]})
    if action=="upload":
        check(options.get("sha")==remote[repo]["sha"],"远端版本已变化，请重新确认上传清单")
    entries=plan["repos"][repo]
    todo=[]
    for dest,src in entries.items():
        if status(repo,dest,src)=="待校验":
            job["message"]="校验中 · "+dest
            digest(src,remote[repo]["tree"][dest]["algo"])
        if action!="upload": continue
        ensure_file(src)
        state=status(repo,dest,src)
        if state=="已上传": continue
        check(approved[dest]==state,"清单状态已变化，请重新确认 "+dest)
        check(state=="待上传" or (state=="差异" and options.get("overwrite") is True and 
              options.get("sha")==remote[repo]["sha"]), "存在差异或远端已更新，请核对后再提交 "+dest)
        todo.append((dest,src))
    if action!="upload": return ("已创建私有仓库" if remote[repo]["private"] else "已创建公开仓库") if action=="create" else "核对完成"
    tracking=getattr(api,"monitor",None) if isinstance(api,UploadApi) else None
    tracking=tracking or Transfer(repo)
    tracking.update(skipped=len(entries)-len(todo))
    if not todo: return "文件均已上传"
    check(remote[repo]["private"] or options.get("public") is True,"仓库公开，请重新确认")
    ops=prepare_operations(repo,todo,tracking)
    if isinstance(api,UploadApi):
        api.before_commit=lambda:cache_uploaded(todo,ops)
    for _,src in todo: ensure_file(src)
    job["message"]=f"正在上传 {len(ops)} 个文件 · {repo}"
    commit=api.create_commit(repo_id=repo,operations=ops,revision="main",
            parent_commit=remote[repo]["sha"],commit_message=options.get("message","").strip() or f"Add {len(ops)} model files")
    try:
        tracking.update(phase="核对提交",commit=commit.oid[:8],rate=None,processed=None)
        job["message"]="核对远端提交 · "+commit.oid[:8]
        cache_uploaded(todo,ops)
        fetch(api,repo)
        for (dest,src),op in zip(todo,ops):
            ensure_file(src)
            if status(repo,dest,src)=="待校验":digest(src,remote[repo]["tree"][dest]["algo"])
        check(all(status(repo,d,s)=="已上传" for d,s in todo),"内容不一致")
    except Exception as exc:
        tracking.finish("已提交 · 待复核")
        return f"已提交 {commit.oid[:8]}，请重新核对 · {exc}"
    return f"已上传并核对 {len(todo)} 个文件 · {commit.oid[:8]}"

def associations(repo):
    """Derive matches from verified contents without modifying the upload plan."""
    entries = plan["repos"][repo]
    tree = remote.get(repo,{}).get("tree",{})
    by_name, extras, matches, hints = {}, {}, {}, []
    for src,f in files.items():
        if f["cfg"]:
            extras.setdefault((f["source"],f["group"]),[]).append(src)
        else:
            by_name.setdefault((f["name"].lower(),f["size"]),[]).append(src)
    groups=set()
    for dest,obj in tree.items():
        if dest in entries: continue
        candidates=by_name.get((dest.split("/")[-1].lower(),obj["size"]),[])
        for src in candidates:
            state=status(repo,dest,src)
            if state=="已上传":
                matches[dest]=src
                break
    for dest,src in {**entries,**matches}.items():
        f=files.get(src)
        if f and not f["cfg"]:
            groups.add((dest.rpartition("/")[0],f["source"],f["group"],"" if f["source"]=="AI Toolkit" else Path(src).stem.lower()))
    for folder,source,group,stem in sorted(groups):
        for src in extras.get((source,group),[]):
            if stem and files[src]["name"].lower()!=stem+".metadata.json": continue
            dest=(folder+"/" if folder else "")+files[src]["name"]
            state=status(repo,dest,src)
            if state=="已上传" and dest not in entries: matches[dest]=src
            hints.append(dict(dest=dest,src=src,state=state,planned=entries.get(dest)==src,
                              conflict=dest in entries and entries[dest]!=src))
    return matches,hints

def verify_repo(api,repo):
    fetch(api,repo)
    index={}
    for src,f in files.items():
        if not f["cfg"]: index.setdefault((f["name"].lower(),f["size"]),[]).append(src)
    for dest,obj in remote[repo]["tree"].items():
        planned=plan["repos"][repo].get(dest)
        candidates=[planned] if planned else index.get((dest.split("/")[-1].lower(),obj["size"]),[])
        for src in candidates:
            if status(repo,dest,src)=="待校验" and obj["oid"]:
                job["message"]=f"核对 {repo} · {dest}"
                digest(src,obj["algo"])
            if status(repo,dest,src)=="已上传": break
    verify_extras(repo)

def verify_extras(repo):
    if repo not in remote: return
    for hint in associations(repo)[1]:
        obj=remote[repo]["tree"].get(hint["dest"])
        if obj and obj["oid"] and hint["state"]=="待校验":
            try:
                digest(hint["src"],obj["algo"])
            except (ValueError,OSError) as exc:
                warnings.append(str(exc))

def brief(exc):
    return re.sub(r"hf_[\w-]+","***",str(exc))[:240] or type(exc).__name__

def sync_all(api,live_only=False):
    if not live_only:
        with lock:
            previous=files.copy()
            scan()
            if files!=previous:
                plan["version"]+=1
                save("plan.json",plan)
    job["message"]="正在读取当前账号的模型仓库…"
    try:
        owner=api.whoami()["name"]
        found={m.id for m in api.list_models(author=owner)
               if m.id.split("/")[0].casefold()==owner.casefold()}
    except Exception as exc:
        with lock:
            report["error"]="账号仓库发现失败 · "+brief(exc)
            save("sync.json",report)
        return report["error"]+" · 保留原快照，可单独核对仓库"
    with lock:
        report.update(owner=owner,error="",time=datetime.now().strftime("%Y-%m-%d %H:%M"),found=sorted(found))
        added=set() if live_only else found-plan["repos"].keys()
        if added:
            updated=dict(version=plan["version"]+1,repos={**plan["repos"],**{r:{} for r in sorted(added)}})
            save("plan.json",updated)
            plan.update(updated)
        targets=sorted(found if live_only else found | (plan["repos"].keys() & remote.keys()))
        save("sync.json",report)
    failed=0
    for i,r in enumerate(targets,1):
        job["message"]=f"自动核对 {i}/{len(targets)} · {r}"
        try:
            if live_only: fetch(api,r)
            else: verify_repo(api,r)
            err=""
        except Exception as exc:
            failed+=1
            err=brief(exc)
        with lock:
            report["results"][r]=err
            save("sync.json",report)
    if live_only: return f"{owner} · 远端 {len(found)} 个仓库，已刷新 {len(targets)-failed} 个，失败 {failed} 个"
    return f"{owner} · 发现 {len(found)} 个模型仓库，新增 {len(added)} 个，核对成功 {len(targets)-failed} 个，失败 {failed} 个"

def worker(action,repo,options):
    outcome="完成"
    try:
        api=UploadApi(endpoint="https://huggingface.co",token=True)
        if action=="upload":api.monitor=monitor
        if action in ("all","live"): msg=sync_all(api,live_only=action=="live")
        elif action=="sync":
            verify_repo(api,repo)
            msg="核对完成 · "+repo
        else: msg=perform(action,repo,options,api)
        if action in ("sync","create","upload"):
            with lock:
                report["results"][repo]=""
                if report.get("owner")==repo.split("/")[0] and "found" in report:
                    report["found"]=sorted(set(report["found"])|{repo})
                save("sync.json",report)
    except Exception as e:
        outcome="失败"
        msg="操作失败 · "+re.sub(r"hf_[\w-]+","***",str(e))[:400]+" · 请检查网络、hf auth login 和仓库权限。远端状态以最近成功核对为准。"
        if action=="sync": report["results"][repo]=brief(e)
    with lock:
        if action=="upload" and monitor and monitor.end is None:monitor.finish(outcome)
        job.update(busy=False,message=msg,action="")
        if action=="sync": save("sync.json",report)

def dispatch(path,data):
    global monitor
    with lock:
        if path=="/job": return job_state()
        if path=="/drafts":
            trash=[]
            for f in (DATA/"draft-trash").glob("*.json"):
                if re.fullmatch('[a-f0-9]{32}',f.stem):
                    d=read("draft-trash/"+f.name,{})
                    trash.append(dict(id=f.stem,name=d["name"],time=d["time"]))
            return {"drafts":list_drafts(),"trash":trash}
        if path=="/trash":
            move_drafts(data.get("ids"),data.get("restore") is True)
            return {}
        if path=="/inventory":
            path_report=DATA/"inventory"/"ComfyUI-plan.md"
            check(path_report.exists(),"尚未生成盘点报告")
            return {"text":path_report.read_text("utf8")}
        if path=="/draft": return read_draft(data.get("id"))
        if path=="/snapshot":
            check(data.get("version")==plan["version"],"当前计划已有变化，请刷新")
            repos=data.get("repos",plan["repos"])
            validate(repos)
            return {"id":snapshot(data.get("name"),repos)}
        if path=="/state":
            links={r:associations(r) for r in plan["repos"]}
            return dict(plan=plan,files=files,warnings=warnings,remote={r:remote[r] for r in set(plan["repos"])|set(report.get("found",remote)) if r in remote},
                drafts=list_drafts(),
                suggestions={src:placement(str(Path(src).relative_to(ROOTS["ComfyUI"])).replace(chr(92),"/"))
                  for src,f in files.items() if f["source"]=="ComfyUI" and not f["cfg"]},
                links=links,report=report,apiVersion=7,builtins=sorted(BUILTINS),
                deletable=[r for r,t in read("created.json",{}).items() if t and remote.get(r,{}).get("created")==t],
                states={r:{d:status(r,d,s) for d,s in entries.items()} for r,entries in plan["repos"].items()},
                job=job_state(),login=bool(hf.get_token()),roots={k:str(v) for k,v in ROOTS.items()})
        check(not job["busy"] or (job.get("action")=="live" and path in ("/apply","/save")) or (path=="/save" and job["action"]=="all" and
              plan["repos"].keys()<=data["repos"].keys()),"请等待当前操作完成")
        check(data.get("version")==plan["version"],"计划已在其他窗口修改，请刷新")
        if path=="/remove-local":
            remove_local(data.get("remove"))
            job.update(message="已移除本地仓库并备份，远端文件未变。")
        elif path=="/apply":
            merged=combine(data.get("repos"),data.get("mode"))
            backup=snapshot("应用前自动备份",plan["repos"])
            updated=dict(version=plan["version"]+1,repos=merged)
            save("plan.json",updated)
            plan.update(updated)
            job.update(message="计划已应用，原排版已保存为草稿。")
            return {"backup":backup}
        elif path=="/save":
            validate(data["repos"])
            updated=dict(version=plan["version"]+1,repos=data["repos"])
            save("plan.json",updated)
            plan.update(updated)
        elif path in ("/scan","/roots"):
            label=change_root(data) if path=="/roots" else None
            scan()
            plan["version"]+=1
            save("plan.json",plan)
            job.update(message="")
            return {"label":label}
        elif path in ("/sync","/upload","/create","/all","/live","/delete-remote"):
            repo=data.get("repo","")
            check(path in ("/all","/live") or repo in plan["repos"],"仓库不存在")
            check(hf.get_token(),"请先运行 hf auth login")
            if path=="/upload": check(repo in remote and data.get("sha")==remote[repo]["sha"],"请先核对远端")
            if path=="/upload":monitor=Transfer(repo)
            job.update(busy=True,action=path[1:],message="正在连接 Hugging Face · "+repo)
            threading.Thread(target=worker,args=(path[1:],repo,data),daemon=True).start()
        else: raise ValueError("此版本不支持该操作，请重启 start.bat 并刷新页面")
        return {}

class Handler(BaseHTTPRequestHandler):
    def send(self,body,mime,code=200):
        self.send_response(code)
        self.send_header("Content-Type",mime+"; charset=utf-8")
        self.send_header("Content-Length",str(len(body)))
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Security-Policy","default-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        path=urlsplit(self.path).path
        if path not in ("/","/ui.js","/style.css"): return self.send_error(404)
        self.send(self.server.assets[path],{"/":"text/html","/ui.js":"text/javascript","/style.css":"text/css"}[path])
    def do_POST(self):
        try:
            origin=f"127.0.0.1:{PORT}"
            check(self.headers.get("Host")==origin and self.headers.get("Origin")=="http://"+origin and
                  self.headers.get("Content-Type")=="application/json","仅允许本机页面操作")
            n=int(self.headers["Content-Length"])
            check(0<n<8_000_000,"请求大小异常")
            body=json.dumps(dispatch(self.path,json.loads(self.rfile.read(n))),ensure_ascii=False).encode()
        except Exception as exc:
            return self.send(json.dumps({"error":str(exc)}).encode(),"application/json",400)
        self.send(body,"application/json")

def make_server():
    server=ThreadingHTTPServer(("127.0.0.1",PORT),Handler)
    server.assets={p:(BASE/(p[1:] or "index.html")).read_bytes() for p in ("/","/ui.js","/style.css")}
    return server

if __name__=="__main__":
    url=f"http://127.0.0.1:{PORT}/"
    try:
        server=make_server()
    except OSError as exc:
        if exc.winerror!=10048: raise
        print("7868 端口已有服务。若 Model Shelf 已运行，请关闭旧服务窗口再重新启动。")
        raise SystemExit(1)
    scan()
    print(url,flush=True)
    if "--no-browser" not in __import__("sys").argv: webbrowser.open(url)
    server.serve_forever()
