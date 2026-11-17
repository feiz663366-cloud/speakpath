<script setup lang="ts">
import { computed, ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'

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

onShow(() => {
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
  <view v-else class="empty"><text class="empty-title">还没有口语报告</text><text class="empty-desc">完成一次英语口语练习后，报告会显示在这里。</text><button @click="backHome">返回首页</button></view>
</template>


<style scoped>
.page{padding:26rpx 28rpx 54rpx;color:#1e2b3e}.hero{background:linear-gradient(135deg,#172b4d,#315a86);border-radius:25rpx;padding:30rpx;color:#fff}.eyebrow{font-size:17rpx;letter-spacing:2rpx;color:#c0d0e4}.hero-title{display:block;font-size:33rpx;font-weight:800;margin-top:15rpx}.score-line{display:flex;align-items:baseline;margin-top:16rpx}.score{font-size:76rpx;font-weight:900}.score-unit{font-size:25rpx;color:#cfdaea;margin-left:8rpx}.summary{display:block;font-size:23rpx;color:#e0e8f3;line-height:1.65;margin-top:12rpx}.meta{display:flex;gap:12rpx;margin-top:22rpx}.meta text{font-size:19rpx;color:#d4e0ee;background:rgba(255,255,255,.12);padding:8rpx 13rpx;border-radius:30rpx}.section-title{font-size:28rpx;font-weight:850;margin:30rpx 2rpx 16rpx}.panel{background:#fff;border-radius:19rpx;padding:22rpx;box-shadow:0 6rpx 24rpx rgba(30,45,70,.035)}.dimension{margin-bottom:22rpx}.dimension:last-child{margin-bottom:0}.dimension-head{display:flex;justify-content:space-between;align-items:center}.dimension-name{font-size:24rpx;font-weight:750}.dimension-score{font-size:22rpx;color:#5276aa;font-weight:800}.bar{height:10rpx;background:#edf0f4;border-radius:20rpx;margin:12rpx 0}.bar-fill{height:100%;background:#668bbd;border-radius:20rpx}.dimension-comment{display:block;font-size:21rpx;color:#687487;line-height:1.5}.evidence{display:block;margin-top:7rpx;font-size:19rpx;color:#9aa3b0;line-height:1.5}.list-line{display:flex;gap:13rpx;margin:8rpx 0;font-size:22rpx;line-height:1.55;color:#566276}.bullet{width:32rpx;height:32rpx;display:flex;align-items:center;justify-content:center;border-radius:50%;font-size:18rpx;flex:none}.bullet.green{background:#e8f5ed;color:#428262}.bullet.orange{background:#fff2e5;color:#bf8348}.correction-item{padding:5rpx 0 20rpx;margin-bottom:17rpx;border-bottom:1rpx solid #edf0f4}.correction-item:last-child{border:0;margin:0;padding-bottom:0}.caption{display:block;color:#929baa;font-size:19rpx}.original{display:block;color:#a4514e;font-size:22rpx;margin:7rpx 0 12rpx}.revised-caption{color:#548566}.revised{display:block;color:#2b6346;font-size:23rpx;font-weight:750;margin:7rpx 0}.reason{display:block;color:#7d8797;font-size:20rpx;line-height:1.5;margin-top:6rpx}.phrase-panel{display:flex;flex-wrap:wrap;gap:10rpx}.phrase{background:#edf5ef;color:#4e7d5f;padding:10rpx 14rpx;border-radius:9rpx;font-size:20rpx}.next-task{background:#edf3ff;color:#365d94;border:1rpx solid #dce7f8;border-radius:17rpx;padding:22rpx;font-size:23rpx;line-height:1.65}.level-note{font-size:20rpx;color:#7d8797;line-height:1.6;margin:22rpx 4rpx}.disclaimer{display:block;margin-top:12rpx;color:#9ba3af;font-size:18rpx}.home-button{margin-top:28rpx;background:#172b4d;color:#fff;border-radius:16rpx;font-weight:750;font-size:26rpx}.empty{padding:150rpx 40rpx;text-align:center}.empty-title{display:block;font-size:35rpx;font-weight:800}.empty-desc{display:block;color:#8d97a6;font-size:23rpx;margin:18rpx 0 34rpx}
</style>
