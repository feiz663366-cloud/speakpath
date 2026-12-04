"""插画 PNG 体积压缩（构建前跑一次，不进包体）。

build_illustrations.mjs 渲染出来的是 3 倍图、24 位真彩带 alpha，14 张约 411 KB。
插画是扁平色 + 很少的渐变，量化到 256 色肉眼无差，能压到 68 KB 左右
（小程序主包 2 MB 上限，省下来的都是钱）。

    python docs/art/optimize_png.py
"""
import glob
import os

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TARGET = os.path.join(ROOT, 'frontend', 'src', 'static', 'illustrations')

before = after = 0
for path in sorted(glob.glob(os.path.join(TARGET, '*.png'))):
    b = os.path.getsize(path)
    img = Image.open(path).convert('RGBA')
    # RGBA 只支持 FASTOCTREE / libimagequant 两种量化
    img.quantize(colors=256, method=Image.FASTOCTREE).save(path, optimize=True)
    a = os.path.getsize(path)
    before += b
    after += a
    print(f'{os.path.basename(path):24} {b // 1024:>4}K -> {a // 1024:>4}K')
print(f'TOTAL {before // 1024}K -> {after // 1024}K')
