/**
 * 预览通道的空壳实现 —— **默认构建**里 `@preview/data` 指向本文件。
 *
 * 这里不存在任何示例数据：没有示例报告、没有示例评语、没有伪造成绩的可能。
 * 真身是 preview-data.ts，只有 `VITE_ENABLE_PREVIEW=1` 的构建才会被 alias 进来。
 *
 * 保留同名导出，是为了让页面代码在两种构建下完全一致（零条件编译）。
 */
import type { IeltsReport } from './ielts-api'

export const PREVIEW_REPORT: IeltsReport | null = null

export function previewReport(): IeltsReport {
  // 正常永远走不到这里：调用点被 __ENABLE_PREVIEW__（字面量 false）守着。
  throw new Error('预览通道未开启（本构建不含示例数据）')
}
