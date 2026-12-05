"""打包可分发源码与数据；不包含 Key、依赖、缓存、截图或验证输出。"""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

root = Path(__file__).resolve().parents[1]
out = root / 'dist/fde-visual-workbench-source.zip'
out.parent.mkdir(exist_ok=True)
excluded = {'.venv', 'node_modules', '.cache', '.pytest_cache', '__pycache__', 'artifacts', 'dist', '.git', 'pdf-assets'}
with ZipFile(out, 'w', ZIP_DEFLATED) as archive:
    for file in sorted(root.rglob('*')):
        if not file.is_file():
            continue
        relative = file.relative_to(root)
        if set(relative.parts) & excluded or file.name == '.env' or file.suffix in {'.pyc', '.tsbuildinfo'}:
            continue
        archive.write(file, Path('fde-visual-workbench') / relative)
print(out)
print(f'{out.stat().st_size/1024/1024:.2f} MiB')
