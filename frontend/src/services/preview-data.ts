/**
 * 预览示例数据（**只在 VITE_ENABLE_PREVIEW=1 的构建里存在**）
 *
 * 这个文件用 vite alias 挂在 `@preview/data` 上：
 *   构建开关开 → 指向本文件；
 *   构建开关关 → 指向 preview-stub.ts（没有这段数据，previewReport() 直接抛错）。
 *
 * 为什么要拆文件而不是用 `if (__ENABLE_PREVIEW__)` 包住常量：
 * 小程序构建是 preserveModules，每个源文件独立产出、跨文件不做 tree-shaking，
 * 一个 `if (false)` 只能删掉分支，删不掉模块里已经写好的导出常量。
 * 让这个模块**根本不进依赖图**，才是与压缩器无关的确定性保证。
 * 验收：dist/build/mp-weixin 下 grep 本文件里的任意一句文案必须 0 处.
 */
import type { IeltsReport } from './ielts-api'

export const PREVIEW_REPORT: IeltsReport = {
  id: 'r_preview_0001',
  mode: 'mock',
  created_at: '2025-03-14 21:08',
  duration_sec: 761,
  topic: 'A decision that changed your life',
  transcript: '',
  audio_url: null,
  overall: {
    band: 6.5,
    mean: 6.42,
    rule: '3dims_round_half',
    descriptor: 'Competent User',
    target_band: 7.0,
    gap: 0.5,
  },
  dimensions: [
    {
      key: 'fc',
      label_en: 'FLUENCY & COHERENCE',
      label_cn: '流利度与连贯性',
      band: 6.5,
      source: 'assessed+measured',
      comment:
        '你几乎没有非必要停顿，但连接词集中在 however 和 so 两个。第二段有两次自我纠正打断了原本完整的因果链，把「因为」说完再补充细节会更顺。',
    },
    {
      key: 'lr',
      label_en: 'LEXICAL RESOURCE',
      label_cn: '词汇多样性',
      band: 6.0,
      source: 'assessed',
      comment:
        '描述感受时反复用 good 和 very nice。换成 rewarding、make me feel settled 这一类具体词，能把 6 分推到 6.5。',
    },
    {
      key: 'gra',
      label_en: 'GRAMMATICAL RANGE & ACCURACY',
      label_cn: '语法多样性与准确性',
      band: 6.5,
      source: 'assessed',
      comment:
        '时态基本稳定，条件句只用了一次。多加两处 if I had… I would have… 的虚拟语气，句式宽度会明显变好。',
    },
  ],
  pronunciation: {
    status: 'unavailable',
    reason_code: 'no_phoneme_engine',
    metrics: { wpm: 128, long_pause_count: 4, speech_ratio: 0.82 },
  },
  measured: {
    wpm_avg: 128,
    wpm_min_15s: 96,
    wpm_max_15s: 168,
    pause_long_count: 4,
    pause_max_ms: 3200,
    speech_ratio: 0.82,
    words: 214,
    duration_sec: 761,
  },
  part2: {
    speak_sec: 72,
    target_sec: 120,
    gap_markers: [{ at_sec: 40, ms: 2600 }],
    notes_used: false,
    prep_sec_used: 60,
  },
  corrections: [
    {
      part: 'p2',
      original: 'I want to talk about a decision what changed my life.',
      revised: 'I want to talk about a decision that changed my life.',
      reason: '先行词是物时关系代词用 that，不用 what。',
      type: 'grammar',
      at_sec: 8,
    },
    {
      part: 'p2',
      original: 'It was very good for me.',
      revised: 'It was genuinely rewarding for me.',
      reason: 'good 属于泛化评价词，换成具体的感受描述能提高词汇项。',
      type: 'vocab',
      at_sec: 33,
    },
    {
      part: 'p2',
      original: 'So, er, and then I decided to move.',
      revised: 'So I decided to move.',
      reason: '连接词叠加（so + and then）会让听者等待句子重心。',
      type: 'coherence',
      at_sec: 51,
    },
  ],
  meta: {
    asr: 'vosk-en-0.15',
    assessor: 'deepseek-v3',
    rubric_version: 'ielts_speaking_v1',
    user_edited_transcript: true,
    edited_spans: 3,
    text_mode: false,
    synced: true,
    preview: true,
  },
  next_task: {
    text: '重录 Part 2 同一题，先说满 1 分 50 秒，中间允许一次停顿，不要自我纠正。',
    script_id: 's_preview_1024',
    mode: 'drill_p2',
  },
}

/** 预览报告（深拷贝一份，避免页面改动污染常量） */
export function previewReport(): IeltsReport {
  return JSON.parse(JSON.stringify(PREVIEW_REPORT)) as IeltsReport
}
