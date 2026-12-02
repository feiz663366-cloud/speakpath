<script setup lang="ts">
import { computed, ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import { guardEntry } from '../../services/activation-guard'

type Report = {
  total_score: number; overall_comment: string; level_observation: string;
  dimensions: { name: string; score: number; comment: string; evidence: string }[];
  corrections: { original: string; revised: string; reason: string }[];
  useful_phrases: string[]; strengths: string[]; improvements: string[]; next_practice: string;
  config?: { levelLabel?: string; topic?: string }; durationSeconds?: number;
}
const report = ref<Report | null>(null)
const durationText = computed(() => {
  const seconds = report.value?.durationSeconds || 0
  const minutes = Math.floor(seconds / 60)
  const remaining = seconds % 60
  return minutes ? `${minutes} 分 ${remaining} 秒` : `${remaining} 秒`
})

onShow(async () => {
  if (!(await guardEntry())) return
  report.value = uni.getStorageSync('yanlianEnglishLastReport') as Report | null
})
const DIM_LABELS: Record<string, string> = {
  task_completion: '任务完成度',
  grammar: '语法准确度',
  vocabulary: '词汇丰富度',
  naturalness: '表达自然度',
  relevance: '内容相关性',
}
function dimLabel(name: string) {
  return DIM_LABELS[name] || name
}
function backHome() { uni.reLaunch({ url: '/pages/index/index' }) }
</script>

<template>
  <view v-if="report" class="page">
    <view class="hero">
      <text class="eyebrow">YOUR PRACTICE REVIEW</text>
      <text class="hero-title">本次口语复盘</text>
      <view class="score-line"><text class="score">{{ report.total_score }}</text><text class="score-unit">/ 100</text></view>
      <text class="summary">{{ report.overall_comment }}</text>
      <view class="meta"><text>{{ report.config?.levelLabel || '英语练习' }}</text><text>{{ report.config?.topic || '自由交流' }}</text><text>{{ durationText }}</text></view>
    </view>

    <view class="section-title">能力维度</view>
    <view class="panel dimensions">
      <view v-for="item in report.dimensions" :key="item.name" class="dimension">
        <view class="dimension-head"><text class="dimension-name">{{ dimLabel(item.name) }}</text><text class="dimension-score">{{ item.score }}/20</text></view>
        <view class="bar"><view class="bar-fill" :style="{ width: `${item.score * 5}%` }"></view></view>
        <text class="dimension-comment">{{ item.comment }}</text>
        <text v-if="item.evidence" class="evidence">对话依据：{{ item.evidence }}</text>
      </view>
    </view>

    <view class="section-title">你的表达亮点</view>
    <view class="panel"><view v-for="(item, index) in report.strengths" :key="index" class="list-line"><text class="bullet green">✓</text><text>{{ item }}</text></view><view v-if="!report.strengths?.length" class="muted">继续保持练习。</view></view>

    <view class="section-title">建议改进</view>
    <view class="panel"><view v-for="(item, index) in report.improvements" :key="index" class="list-line"><text class="bullet orange">{{ index + 1 }}</text><text>{{ item }}</text></view></view>

    <view v-if="report.corrections?.length" class="section-title">重点句子优化</view>
    <view v-if="report.corrections?.length" class="panel corrections">
      <view v-for="(item, index) in report.corrections" :key="index" class="correction-item">
        <text class="caption">你的表达</text><text class="original">{{ item.original }}</text>
        <text class="caption revised-caption">更自然的表达</text><text class="revised">{{ item.revised }}</text>
        <text class="reason">{{ item.reason }}</text>
      </view>
    </view>

    <view v-if="report.useful_phrases?.length" class="section-title">值得记住的表达</view>
    <view v-if="report.useful_phrases?.length" class="panel phrase-panel"><text v-for="(item, index) in report.useful_phrases" :key="index" class="phrase">{{ item }}</text></view>

    <view class="section-title">下一次练习任务</view>
    <view class="next-task">{{ report.next_practice }}</view>
    <view class="level-note">{{ report.level_observation }}
      <text class="disclaimer">本报告依据对话文本生成，不包含发音、口音和语调的声学评分，不代表任何官方语言考试成绩。</text>
    </view>
    <button class="home-button" @click="backHome">返回首页</button>
  </view>
  <view v-else class="empty"><text class="empty-title">还没有口语报告</text><text class="empty-desc">完成一次英语口语练习后，报告会显示在这里。</text><button class="home-button" @click="backHome">返回首页</button></view>
</template>


<style lang="scss" scoped>
/* ============================================================
   英语口语 · 复盘报告（纸面成绩单体系，结构照 pages/report/report.vue）
   纸白面 + 1px 描边 + 直角 + 发丝分隔线，无阴影无渐变。
   朱砂本页零使用（数据里没有 target，不伪造「未达标」判定），
   强调一律靠字重与墨色浓淡表达。
   AI 文本（总评 / 维度点评 / 批改原因 / 下次任务 / 水平观察）唯一形态 = quote-block。
   ============================================================ */

.page {
  @include page-shell;
  padding: $page-top $page-x $sp-9;
}

/* ---------------- 总分块 ---------------- */
.hero {
  padding: $card-pad;
  background: $paper-000;
  border: $border-default;
  border-radius: $r-0;
}

.eyebrow {
  display: block;
  @include label;
  color: $ink-500;
}

.hero-title {
  display: block;
  margin-top: $sp-3;
  font-family: $font-cn;
  font-size: $fs-h2;
  font-weight: $fw-semibold;
  line-height: $lh-h2;
  color: $ink-900;
}

/* 全页唯一一条粗基准线（2rpx 墨线，与 score-rule 的粗线同值） */
.score-line {
  display: flex;
  align-items: baseline;
  margin-top: $sp-4;
  padding-bottom: $sp-3;
  border-bottom: $rule-thick solid $ink-900;
}

.score {
  @include num($fs-display, $fw-regular);
  line-height: $lh-display;
}

.score-unit {
  margin-left: $sp-2;
  @include meta;
  color: $ink-600;
}

/* 总评 = AI 文本 */
.summary {
  display: block;
  margin-top: $sp-5;
  @include quote-block;
}

/* 元信息：等宽文字行，不用胶囊底色 */
.meta {
  display: flex;
  flex-wrap: wrap;
  gap: $sp-4;
  margin-top: $sp-5;
}

.meta text {
  @include meta;
  font-variant-numeric: tabular-nums;
  color: $ink-600;
}

/* ---------------- 分区标题 ---------------- */
.section-title {
  margin: $section-gap 0 $sp-4;
  font-family: $font-cn;
  font-size: $fs-h3;
  font-weight: $fw-semibold;
  line-height: $lh-h3;
  color: $ink-900;
}

.panel {
  padding: $card-pad;
  background: $paper-000;
  border: $border-default;
  border-radius: $r-0;
}

/* ---------------- 能力维度 ---------------- */
.dimension {
  margin-bottom: $sp-6;
}

.dimension:last-child {
  margin-bottom: 0;
}

.dimension-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
}

.dimension-name {
  font-family: $font-cn;
  font-size: $fs-body-sm;
  font-weight: $fw-medium;
  line-height: $lh-h3;
  color: $ink-900;
}

.dimension-score {
  @include num($fs-caption, $fw-medium);
}

/* 4rpx 直角分数条：paper-200 轨道 + ink-900 填充，不套 hairline */
.bar {
  height: 4rpx;
  margin: $sp-3 0;
  background: $paper-200;
  border-radius: $r-0;
}

.bar-fill {
  height: 4rpx;
  background: $ink-900;
  border-radius: $r-0;
}

/* 维度点评 = AI 文本 */
.dimension-comment {
  display: block;
  @include quote-block;
}

.evidence {
  display: block;
  margin-top: $sp-2;
  @include meta;
  color: $ink-500;
}

/* ---------------- 亮点 / 改进（文字行） ---------------- */
.list-line {
  display: flex;
  align-items: flex-start;
  gap: $sp-3;
  margin: $sp-3 0;
  font-family: $font-cn;
  font-size: $fs-body-sm;
  line-height: $lh-body;
  color: $ink-700;
}

/* 语义：好 = 更黑，不用绿；序号 = 更浅 */
.bullet {
  flex: none;
  width: 32rpx;
  border-radius: $r-0;
  background: transparent;
  @include meta;
}

.bullet.green {
  color: $ink-900;
}

.bullet.orange {
  color: $ink-500;
}

.muted {
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: $lh-body;
  color: $ink-500;
}

/* ---------------- 逐句批改 ---------------- */
.correction-item {
  padding: $sp-5 0;
  border-bottom: $border-default;
}

.correction-item:last-child {
  padding-bottom: 0;
  border-bottom: 0;
}

.caption {
  display: block;
  @include label;
  color: $ink-500;
}

/* 原句：等宽 + 删除线（不靠颜色区分） */
.original {
  display: block;
  margin-top: $sp-2;
  font-family: $font-meta;
  font-size: $fs-caption;
  line-height: $lh-body;
  color: $ink-600;
  text-decoration: line-through;
  text-decoration-thickness: 1px;
  word-break: break-word;
}

.revised-caption {
  margin-top: $sp-4;
}

/* 改句：等宽，无删除线，墨色最重 */
.revised {
  display: block;
  margin-top: $sp-2;
  font-family: $font-meta;
  font-size: $fs-caption;
  line-height: $lh-body;
  color: $ink-900;
  word-break: break-word;
}

/* 批改原因 = AI 点评 */
.reason {
  display: block;
  margin-top: $sp-3;
  @include quote-block;
}

/* ---------------- 值得记住的表达（纯文字行） ---------------- */
.phrase-panel {
  display: flex;
  flex-direction: column;
}

.phrase {
  display: block;
  padding: $sp-2 0;
  font-family: $font-en;
  font-size: $fs-body-sm;
  line-height: $lh-body;
  color: $ink-800;
  word-break: break-word;
}

/* ---------------- 下次练习 ---------------- */
.next-task {
  border: 1px solid $border-hairline;
  @include quote-block;
  display: block;
  max-width: none;
  padding: $sp-5;
  background: $paper-000;
}

/* 水平观察 = AI 文本；声明是系统文案，降为 caption */
.level-note {
  margin-top: $sp-6;
  @include quote-block;
  max-width: none;
}

.disclaimer {
  display: block;
  margin-top: $sp-4;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: $lh-body;
  color: $ink-500;
}

/* ---------------- 主按钮 ---------------- */
.home-button {
  display: block;
  width: 100%;
  height: $btn-h;
  line-height: $btn-h;
  margin-top: $section-gap;
  padding: 0;
  text-align: center;
  background: $ink-900;
  border: 0;
  border-radius: $r-2;
  font-family: $font-cn;
  font-size: $fs-body;
  font-weight: $fw-semibold;
  color: $paper-050;
}

/* ---------------- 空状态 ---------------- */
.empty {
  @include page-shell;
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: $sp-11 $page-x;
}

.empty-title {
  font-family: $font-cn;
  font-size: $fs-h3;
  font-weight: $fw-semibold;
  line-height: $lh-h3;
  color: $ink-900;
}

.empty-desc {
  margin-top: $sp-2;
  text-align: center;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: $lh-body;
  color: $ink-600;
}

.empty .home-button {
  width: 100%;
  margin-top: $sp-7;
}
</style>
