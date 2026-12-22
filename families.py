"""Map a ComfyUI model's relative path to a searchable repository and folder."""
from pathlib import PurePosixPath

OWNER='jeffreying'
def placement(rel):
    p=PurePosixPath(rel)
    group=p.parts[0].lower()
    name=p.name.lower()
    tail='/'.join(p.parts[1:-1])
    family,folder='Comfy-Utilities',group
    if group=='controlnet':
        family='ControlNet'
        folder=('Anima/LLLite' if tail.lower()=='anima' else
                'SDXL/Control-LoRA' if name.startswith('control-lora') else
                'Illustrious_ControlNet')
    elif group=='model_patches':
        family,folder='ControlNet','Anima/Pose'
    elif group=='loras':
        key=tail.split('/')[0].lower()
        family={'moss':'MOSS','anima':'Anima','illustrious':'Illustrious',
                'minimaxh3':'MinimaxH3','wan-n':'Wan','wan':'Wan','krea2':'Krea2'}.get(key)
        if not family:
            family='Anima' if 'anima' in name else 'Wan' if 'wan' in name else 'Illustrious' if 'smooth' in name else 'LoRA-Other'
        sub=tail.partition('/')[2]
        if family=='Wan':sub='2.1' if key=='wan' else '2.2'
        if family=='MinimaxH3' and name.startswith('p-h3'):family='PH3-Image'
        folder='loras'+('/'+sub if sub else '')
    elif name.startswith('smoothmix_illustrious'):
        family,folder='Illustrious','loras'
    elif group=='diffusion_models':
        family=('Krea2' if 'krea' in name else 'MOSS' if 'moss' in name else
                'Anima' if 'anima' in name else 'Wan' if 'wan' in name else 'Other-Models')
        folder='VACE' if tail=='vace' else 'diffusion_models'
    elif group in ('text_encoders','vae','vae_approx','latent_upscale_models'):
        family=('PH3-Image' if name.startswith('p-h3') else 'MinimaxH3' if 'minimax' in name or 'taeh3' in name else
                'Wan' if 'umt5' in name or 'wan' in name else 'Krea2' if 'qwen3-vl-4b' in name else
                'MOSS' if 'qwen3.5_9b' in name or 'flux2-vae' in name else 'Anima' if 'qwen_3_06b' in name else
                'Shared-Encoders')
    elif group=='checkpoints':
        family='SDXL' if name.startswith('sd_xl') else 'Segmentation' if name.startswith('sam') else 'Illustrious'
    elif group in ('sams','ultralytics','rembg'):
        family,folder='Segmentation',p.parent.as_posix()
    elif group in ('seedvr2','upscale_models'):
        family='Krea2' if tail=='krea2' else 'Upscale'
        folder='SeedVR2' if group=='seedvr2' else 'upscale_models'
    elif group in ('ipadapter','clip_vision'):family='Illustrious'
    elif group in ('kgen','pixai_tagger'):family,folder='Prompt-Tools',p.parent.as_posix()
    return OWNER+'/'+family,folder+'/'+p.name

def regroup(rows):
    repos={}
    for row in rows:
        if row['category'] in ('本地重复','远端已有'):continue
        r,d=placement(row['path'])
        if d in repos.setdefault(r,{}):raise ValueError('目标冲突 '+d)
        repos[r][d]=row['path']
    return dict(sorted(repos.items(),key=lambda pair:pair[0].lower()))

