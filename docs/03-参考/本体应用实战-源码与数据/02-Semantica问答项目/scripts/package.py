"""生成可分发 ZIP；只采用明确允许的源文件，拒绝收进环境与凭证。"""
from pathlib import Path
import zipfile
root=Path(__file__).resolve().parents[1]
target=root/'dist/semantica-ontology-qa.zip';target.parent.mkdir(exist_ok=True)
files=[root/n for n in ['README.md','.gitignore','pyproject.toml','uv.lock','.env.example','main.py','demo.py','NOTICE.md']]
for dirname in ['ontology_qa','tests','scripts','data']:
    files.extend(p for p in (root/dirname).rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix in ['.py','.owl','.json'])
with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
    for p in sorted(set(files)):
        if p.exists():z.write(p,Path('semantica-ontology-qa')/p.relative_to(root))
print(f'{target}\n大小：{target.stat().st_size/1024/1024:.2f} MiB')
