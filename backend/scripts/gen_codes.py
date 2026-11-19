"""批量生成 / 查询激活码（命令行版，不需要启动后端服务）。

用法（在 backend 目录下执行）：

    # 生成 20 张年卡
    .venv\\Scripts\\python.exe scripts\\gen_codes.py --count 20 --days 365 --name 年卡 --batch 2026-11-首发

    # 生成 5 张永久卡
    .venv\\Scripts\\python.exe scripts\\gen_codes.py --count 5 --days 0 --name 永久卡

    # 查看库存与激活人数
    .venv\\Scripts\\python.exe scripts\\gen_codes.py --stats

    # 导出未使用的码到 txt（方便发给买家）
    .venv\\Scripts\\python.exe scripts\\gen_codes.py --export-unused codes.txt

    # 停用某张码
    .venv\\Scripts\\python.exe scripts\\gen_codes.py --revoke YL-XXXX-XXXX-XXXX
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from app.services import activation_service  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="言练 AI 激活码工具")
    parser.add_argument("--count", type=int, default=0, help="生成数量")
    parser.add_argument("--days", type=int, default=0, help="有效天数，0 表示永久")
    parser.add_argument("--name", type=str, default=None, help="卡名，如 月卡/季卡/年卡/永久卡")
    parser.add_argument("--batch", type=str, default=None, help="批次标记，便于日后按批次查询")
    parser.add_argument("--note", type=str, default=None, help="备注")
    parser.add_argument("--stats", action="store_true", help="查看库存统计")
    parser.add_argument("--list", dest="list_status", type=str, default=None,
                        help="列出指定状态的码：unused / used / revoked")
    parser.add_argument("--export-unused", type=str, default=None, help="把未使用的码导出到文件")
    parser.add_argument("--revoke", type=str, default=None, help="停用指定激活码")
    args = parser.parse_args()

    did_something = False

    if args.count > 0:
        did_something = True
        try:
            codes = activation_service.create_codes(
                count=args.count,
                plan_days=args.days,
                plan_name=args.name,
                batch=args.batch,
                note=args.note,
            )
        except ValueError as exc:
            print(f"[错误] {exc}")
            return 1
        label = args.name or ("永久卡" if args.days == 0 else f"{args.days} 天卡")
        print(f"已生成 {len(codes)} 张【{label}】激活码：\n")
        for code in codes:
            print("  " + code)
        print("\n提示：这些码只显示这一次，请立即复制保存。")

    if args.stats:
        did_something = True
        stats = activation_service.code_stats()
        print("激活码统计：")
        print(f"  未使用：{stats['unused']}")
        print(f"  已使用：{stats['used']}")
        print(f"  已停用：{stats['revoked']}")
        print(f"  合计  ：{stats['total']}")
        print(f"  当前有效激活用户：{stats['activated_users']}")

    if args.list_status:
        did_something = True
        items = activation_service.list_codes(status=args.list_status, limit=2000)
        print(f"状态为 {args.list_status} 的激活码（{len(items)} 条）：")
        for item in items:
            print(f"  {item['code']}  {item['plan_name']}  批次={item['batch'] or '-'}  使用时间={item['used_at'] or '-'}")

    if args.export_unused:
        did_something = True
        items = activation_service.list_codes(status="unused", limit=2000)
        target = Path(args.export_unused)
        if not target.is_absolute():
            target = BACKEND_DIR / target
        target.write_text("\n".join(item["code"] for item in items) + "\n", encoding="utf-8")
        print(f"已导出 {len(items)} 个未使用激活码到：{target}")

    if args.revoke:
        did_something = True
        changed = activation_service.revoke_codes([args.revoke])
        print(f"已停用 {changed} 张（只有未使用的码会被停用，已使用的不受影响）")

    if not did_something:
        parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
