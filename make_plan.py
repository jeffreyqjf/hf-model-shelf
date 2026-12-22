"""Create a local inventory and draft without editing the active plan."""
from inventory import app, OUT, Path, collections, json, tempfile, dump
from datetime import datetime
from families import placement

def build():
    graphs=json.loads((OUT/'references.json').read_text('utf8'))
    original=app.DATA
    with tempfile.TemporaryDirectory() as temp:
        app.DATA=Path(temp)
        app.scan()
        models={k:v for k,v in app.files.items() if not v['cfg'] and v['source']=='ComfyUI'}
        names=collections.defaultdict(list)
        sizes=collections.Counter(v["size"] for v in models.values())
        for k,v in app.files.items():
            if not v["cfg"]: names[v["name"].casefold()].append(k)
        uses=collections.defaultdict(set)
        unmatched=collections.defaultdict(set)
        for graph,meta in graphs.items():
            for ref in meta['refs']:
                norm=ref.split(' | ')[-1].casefold()
                candidates=names[Path(norm).name]
                hits=[p for p in candidates if p.replace('\\','/').casefold().endswith('/'+norm)]
                if meta['kind']=='用户' and not candidates: unmatched[ref].add(graph)
                for p in hits or candidates: uses[p].add(graph)
        def personal(src):
            return sorted(k.removeprefix("user/default/workflows/") for k in uses[src] if graphs[k]["kind"]=="用户")
        remote={}
        for r,t in app.remote.items():
            for d,obj in t['tree'].items():
                if obj["algo"]=="sha256":remote.setdefault(obj["size"],{})[obj["oid"]]=r+'/'+d
        seen={}
        rows=[]
        repos={}
        for src in sorted(models,key=lambda s:(-len(personal(s)),s)):
            f=models[src]
            n=f['size']
            rel=Path(src).relative_to(app.ROOTS['ComfyUI']).as_posix()
            user=personal(src)
            sha=None
            if n in remote or sizes[n]>1:
                info=app.cache.get(src,{})
                if info.get('stamp')!=f['stamp'] or not info.get("sha256"):
                    app.digest(src,'sha256')
                sha=app.cache[src]['sha256']
            if sha and sha in remote.get(n,{}):
                target=remote[n][sha]
                lane='远端已有'
            elif sha and sha in seen:
                target=seen[sha]
                lane='本地重复'
            else:
                repo,dest=placement(rel)
                lane=repo.split('/')[1]
                if dest in repos.setdefault(repo,{}):raise ValueError("重复目标 "+dest)
                repos[repo][dest]=src
                target=repo+'/'+dest
                if sha:seen[sha]=rel
            rows.append(dict(path=rel,bytes=n,category=lane,target=target,workflows=user,examples=len(uses[src])-len(user)))
    app.DATA=original
    return publish(rows,graphs,uses,unmatched)

def publish(rows,graphs,uses,unmatched):
    repos={}
    for row in rows:
        if row["category"] in ("远端已有","本地重复"):continue
        repo,dest=placement(row["path"])
        row["category"]=repo.split("/")[1]
        row["target"]=repo+"/"+dest
        if dest in repos.setdefault(repo,{}):raise ValueError("重复目标 "+dest)
        repos[repo][dest]=str(app.ROOTS["ComfyUI"]/row["path"])
    repos=dict(sorted(repos.items(),key=lambda kv:kv[0].lower()))
    app.validate(repos)
    dump('models.json',rows)
    dump('unmatched.json',{k:sorted(v) for k,v in unmatched.items()})
    report=['# ComfyUI 模型家族索引','',f'盘点日期 {datetime.now():%Y-%m-%d}。远端依据本机快照。目录按用途整理，安装时请恢复表中本地相对路径。','',
    'ControlNet 与 MinimaxH3 为已有公开仓库，补充前请检查分发权限。新增仓库建议设为私有。单独保留 krea2-lora 的个人训练数据。','',
    '共用资源只存一份。Anima 与 Krea2 使用的 qwen_image_vae 见 Shared-Encoders。Anima、Illustrious、Wan 的既有主模型见 Base_Model。Anima 姿势控制见 ControlNet。MiniMax H3 另有两项外部模型来自 D 盘，原仓库保留。','',
    '静态工作流引用也可能来自禁用节点或选项，不能证明实际调用。重复项保留一个副本，目标列注明需要复用的路径。','',
    '| 仓库或状态 | 文件数 | GB |','|---|---:|---:|']
    groups=[r.split('/')[1] for r in repos]+['远端已有','本地重复']
    for group in groups:
        selected=[row for row in rows if row["category"]==group]
        line=f"| {group} | {len(selected)} | {sum(row['bytes'] for row in selected)/1e9:.3f} |"
        print(line)
        report.append(line)
    for group in groups:
        report+=['','## '+group,'','| 本地相对路径 | GB | 个人工作流数 | 样例数 | 目标或保留位置 |','|---|---:|---:|---:|---|']
        for row in rows:
            if row['category']==group:
                report.append(f"| {row['path']} | {row['bytes']/1e9:.3f} | {len(row['workflows'])} | {row['examples']} | {row['target']} |")
    report+=['','## 个人工作流引用核对','','未匹配可能是节点自动下载资源、备用选择、旧版本路径或目录外文件。','']
    for k,v in graphs.items():
        if v['kind']!='用户':continue
        report+=['### '+k.removeprefix('user/default/workflows/'),'']
        for title,items in [('本地匹配',[Path(s).name for s,u in uses.items() if k in u]),('待核实',[s for s,u in unmatched.items() if k in u])]:
            report.append(title+'　'+('、'.join(sorted(items)) or '无'))
            report.append('')
    (OUT/'ComfyUI-plan.md').write_text('\n'.join(report),'utf8')
    key=app.snapshot("ComfyUI · 模型家族完整版",repos)
    (OUT/'ComfyUI-plan.json').write_bytes((app.DATA/'drafts'/(key+'.json')).read_bytes())
    return repos

if __name__=='__main__':build()
