"""Local-only ComfyUI inventory. Never calls the Hub or changes the live plan."""
import json, collections, tempfile, re, hashlib
from pathlib import Path
import app

ROOT=app.ROOTS["ComfyUI"].parent
OUT=app.DATA/"inventory"
OUT.mkdir(exist_ok=True)
def dump(name,d):
    (OUT/name).write_text(json.dumps(d,ensure_ascii=False,indent=2),"utf8")

def refs(obj):
    if isinstance(obj,dict):
        for k,v in obj.items():
            if k not in ("extra","links","groups","properties","_meta","outputs"): yield from refs(v)
    elif isinstance(obj,list):
        for v in obj: yield from refs(v)
    elif isinstance(obj,str):
        v=obj.strip().replace("\\","/").strip('"')
        if len(v)<360 and "\n" not in v and not v.startswith(("http:","https:")) and v.lower().endswith(tuple(app.EXT)):
            yield v

def workflows():
    result={}
    skipped=[]
    for kind,folder in [('用户',ROOT/'user'),('内置',ROOT/'blueprints'),('插件',ROOT/'custom_nodes'),('默认',ROOT)]:
        paths=folder.rglob("*.json") if folder!=ROOT else [ROOT/'default_workflow.json']
        for p in paths:
            if kind=='用户' and 'workflows' not in p.parts: continue
            key=p.relative_to(ROOT).as_posix()
            try: doc=json.loads(p.read_text("utf-8-sig"))
            except Exception:
                skipped.append(key)
                continue
            graph=isinstance(doc,dict) and (isinstance(doc.get("nodes"),list) or
                any(isinstance(x,dict) and "class_type" in x for x in doc.values()))
            if kind=='插件' and not graph:continue
            result[key]=dict(kind=kind,graph=graph,refs=sorted(set(refs(doc))))
        print(kind,len(result),flush=True)
        dump('references.json',result)
    dump("skipped.json",skipped)

if __name__=='__main__':
    workflows()

