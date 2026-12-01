2026-12-01 下架「中文训练内容」时，从 frontend/src/pages.json 的 pages 数组里移除的 3 条注册（growth / practice-train / practice-report）。
恢复时把本数组的元素原样粘回 pages.json 的 pages 数组，并把 src/config/features.ts 的 CHINESE_CONTENT_ENABLED 改回 true。
顺序建议按原位置插入：growth 在 reading 之后、practice-train 在 exam 之后、practice-report 在 report 之后。
